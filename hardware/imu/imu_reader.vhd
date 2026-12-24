----------------------------------------------------------------------------------
-- imu_reader: reads all six LSM6DSO32 channels over SPI and stores every sample,
-- with a sequence number and a timestamp, in a BRAM ring buffer for the PS.
--
-- Extends the Assignment 1 design (CTRL, Addr_ctrl, bram_writer):
--   * accelerometer and gyroscope are both switched on,
--   * all channels come from one burst read, so they belong to the same instant,
--   * a sample is stored once, when the sensor reports new data,
--   * everything runs in one clock domain.
--
-- Sequence:
--   1. Read WHO_AM_I until it is 0x6C.
--   2. Write CTRL1..CTRL4, read them back and check them.
--   3. Poll STATUS_REG. When both sensors have new data, burst-read 14 bytes from
--      0x20 (temperature, gyro XYZ, accel XYZ) and write one record to BRAM.
--   4. If no sample arrives within TIMEOUT_US, start again from 1.
--
-- SPI mode 3: SCLK idles high, MOSI changes on the falling edge and MISO is
-- sampled on the rising edge.
--
-- BRAM layout (32-bit words, byte address = word * 4):
--   word 0    : 0x494D5532 ("IMU2")
--   word 1    : head = number of records written
--   word 2    : [8] running, [7:0] last WHO_AM_I value
--   word 3    : CTRL1_XL, CTRL2_G, CTRL3_C, CTRL4_C as read back (MSB first)
--   word 4    : number of restarts caused by a timeout
--   word 1024 + 8 * (n mod 128) : record n
--     +0 sequence number n         +4 {gyro Z,  gyro Y}
--     +1 timestamp in us           +5 {0, STATUS_REG, temperature}
--     +2 {accel Y, accel X}        +6 0
--     +3 {gyro X,  accel Z}        +7 sequence number n again
--   The head is written after the record, so records below the head are complete.
----------------------------------------------------------------------------------
library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;

entity imu_reader is
    Generic (
        CLK_HZ     : integer := 100000000;
        SPI_HALF   : integer := 50;        -- clocks per half SCLK period: 1 MHz
        STARTUP_US : integer := 20000;     -- wait before the first access
        POLL_US    : integer := 250;       -- time between STATUS_REG reads
        TIMEOUT_US : integer := 100000;    -- restart if no sample for this long
        CTRL1_XL   : std_logic_vector(7 downto 0) := x"48";   -- 104 Hz, +/-8 g
        CTRL2_G    : std_logic_vector(7 downto 0) := x"48");  -- 104 Hz, +/-1000 dps
    Port (
        clk       : in  STD_LOGIC;
        resetn    : in  STD_LOGIC;

        CS        : out STD_LOGIC;
        SCLK      : out STD_LOGIC;
        MOSI      : out STD_LOGIC;
        MISO      : in  STD_LOGIC;

        led       : out STD_LOGIC_VECTOR (1 downto 0);  -- 0: running, 1: blinks with samples

        -- BRAM port B (connect to Block Memory Generator BRAM_PORTB)
        bram_clk  : out STD_LOGIC;
        bram_rst  : out STD_LOGIC;
        bram_en   : out STD_LOGIC;
        bram_we   : out STD_LOGIC_VECTOR (3 downto 0);
        bram_addr : out STD_LOGIC_VECTOR (31 downto 0);
        bram_din  : out STD_LOGIC_VECTOR (31 downto 0);
        bram_dout : in  STD_LOGIC_VECTOR (31 downto 0));
end imu_reader;

architecture Behavioral of imu_reader is

    -- Group the bram_* pins into one BRAM_PORT interface in IP Integrator
    ATTRIBUTE X_INTERFACE_INFO : STRING;
    ATTRIBUTE X_INTERFACE_MODE : STRING;
    ATTRIBUTE X_INTERFACE_PARAMETER : STRING;
    ATTRIBUTE X_INTERFACE_MODE      of bram_addr : SIGNAL is "Master";
    ATTRIBUTE X_INTERFACE_PARAMETER of bram_addr : SIGNAL is "MASTER_TYPE BRAM_CTRL, MEM_WIDTH 32, MEM_ECC NONE, READ_LATENCY 1";
    ATTRIBUTE X_INTERFACE_INFO of bram_clk  : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT CLK";
    ATTRIBUTE X_INTERFACE_INFO of bram_rst  : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT RST";
    ATTRIBUTE X_INTERFACE_INFO of bram_en   : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT EN";
    ATTRIBUTE X_INTERFACE_INFO of bram_we   : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT WE";
    ATTRIBUTE X_INTERFACE_INFO of bram_addr : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT ADDR";
    ATTRIBUTE X_INTERFACE_INFO of bram_din  : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT DIN";
    ATTRIBUTE X_INTERFACE_INFO of bram_dout : SIGNAL is "xilinx.com:interface:bram:1.0 BRAM_PORT DOUT";

    constant MAGIC    : std_logic_vector(31 downto 0) := x"494D5532";
    constant WHO_OK   : std_logic_vector(7 downto 0)  := x"6C";
    constant CTRL3_C  : std_logic_vector(7 downto 0)  := x"44";  -- BDU, address auto-increment
    constant CTRL4_C  : std_logic_vector(7 downto 0)  := x"04";  -- I2C interface off
    constant CTRL_ALL : std_logic_vector(31 downto 0) := CTRL1_XL & CTRL2_G & CTRL3_C & CTRL4_C;

    -- time base
    signal us_div     : integer range 0 to CLK_HZ / 1000000 - 1;
    signal us_tick    : std_logic;
    signal time_us    : unsigned(31 downto 0);

    -- SPI engine: 8 address bits followed by 8 * spi_bytes data bits
    type spi_state_type is (sp_idle, sp_setup, sp_low, sp_high, sp_gap);
    signal spi_state  : spi_state_type;
    signal spi_start  : std_logic;
    signal spi_done   : std_logic;
    signal spi_cmd    : std_logic_vector(15 downto 0);           -- address, write data
    signal spi_bytes  : integer range 1 to 14;
    signal spi_div    : integer range 0 to SPI_HALF - 1;
    signal spi_bits   : integer range 0 to 120;
    signal tx         : std_logic_vector(15 downto 0);
    signal rx         : std_logic_vector(111 downto 0);          -- first byte ends up highest
    signal miso_meta  : std_logic;
    signal miso_sync  : std_logic;
    ATTRIBUTE ASYNC_REG : STRING;
    ATTRIBUTE ASYNC_REG of miso_meta : SIGNAL is "TRUE";
    ATTRIBUTE ASYNC_REG of miso_sync : SIGNAL is "TRUE";

    -- main control
    type state_type is (s_wait, s_who, s_write, s_readback,
                        s_poll_wait, s_status, s_data, s_record, s_header);
    signal state      : state_type;
    signal after_hdr  : state_type;
    signal wait_us    : integer range 0 to 1000000;
    signal idle_us    : integer range 0 to 1000000;              -- time since the last sample
    signal cfg_step   : integer range 0 to 3;
    signal busy       : std_logic;                               -- SPI access started, not done
    signal idx        : integer range 0 to 7;
    signal running    : std_logic;
    signal who        : std_logic_vector(7 downto 0);
    signal ctrl_rb    : std_logic_vector(31 downto 0);
    signal status     : std_logic_vector(7 downto 0);
    signal restarts   : unsigned(31 downto 0);
    signal head       : unsigned(31 downto 0);
    signal stamp      : unsigned(31 downto 0);

    signal en_reg     : std_logic;
    signal addr_reg   : std_logic_vector(31 downto 0);
    signal din_reg    : std_logic_vector(31 downto 0);

    -- 16-bit little-endian word i of the 14-byte burst:
    -- 0 temperature, 1..3 gyro XYZ, 4..6 accel XYZ
    function burst_word(b : std_logic_vector(111 downto 0); i : integer)
        return std_logic_vector is
        variable top : integer := 111 - 16 * i;
    begin
        return b(top - 8 downto top - 15) & b(top downto top - 7);
    end function;

begin

    ------------------------------------------------------------------------------
    timebase : process(clk)
    ------------------------------------------------------------------------------
    begin
        if rising_edge(clk) then
            us_tick <= '0';
            if resetn = '0' then
                us_div  <= 0;
                time_us <= (others => '0');
            elsif us_div = CLK_HZ / 1000000 - 1 then
                us_div  <= 0;
                us_tick <= '1';
                time_us <= time_us + 1;
            else
                us_div  <= us_div + 1;
            end if;
        end if;
    end process timebase;

    ------------------------------------------------------------------------------
    spi : process(clk)
    ------------------------------------------------------------------------------
    begin
        if rising_edge(clk) then
            miso_meta <= MISO;
            miso_sync <= miso_meta;
            spi_done  <= '0';

            if resetn = '0' then
                spi_state <= sp_idle;
                CS        <= '1';
                SCLK      <= '1';
                MOSI      <= '0';
                spi_div   <= 0;
                spi_bits  <= 0;
            else
                case spi_state is
                when sp_idle =>
                    CS      <= '1';
                    SCLK    <= '1';
                    spi_div <= 0;
                    if spi_start = '1' then
                        CS        <= '0';
                        tx        <= spi_cmd;
                        spi_bits  <= 8 + 8 * spi_bytes;
                        spi_state <= sp_setup;
                    end if;

                when sp_setup =>                    -- CS low, SCLK still high
                    if spi_div = SPI_HALF - 1 then
                        spi_div   <= 0;
                        SCLK      <= '0';
                        MOSI      <= tx(15);
                        spi_state <= sp_low;
                    else
                        spi_div   <= spi_div + 1;
                    end if;

                when sp_low =>
                    if spi_div = SPI_HALF - 1 then
                        spi_div   <= 0;
                        SCLK      <= '1';
                        rx        <= rx(110 downto 0) & miso_sync;
                        tx        <= tx(14 downto 0) & '0';
                        spi_bits  <= spi_bits - 1;
                        spi_state <= sp_high;
                    else
                        spi_div   <= spi_div + 1;
                    end if;

                when sp_high =>
                    if spi_div = SPI_HALF - 1 then
                        spi_div   <= 0;
                        if spi_bits = 0 then
                            CS        <= '1';
                            spi_state <= sp_gap;
                        else
                            SCLK      <= '0';
                            MOSI      <= tx(15);
                            spi_state <= sp_low;
                        end if;
                    else
                        spi_div   <= spi_div + 1;
                    end if;

                when sp_gap =>                      -- minimum CS high time
                    if spi_div = SPI_HALF - 1 then
                        spi_div   <= 0;
                        spi_done  <= '1';
                        spi_state <= sp_idle;
                    else
                        spi_div   <= spi_div + 1;
                    end if;
                end case;
            end if;
        end if;
    end process spi;

    ------------------------------------------------------------------------------
    main : process(clk)
    ------------------------------------------------------------------------------
        -- start an SPI read once; the caller waits for spi_done
        procedure spi_read(addr : std_logic_vector(7 downto 0); n : integer) is
        begin
            if busy = '0' then
                spi_cmd   <= ('1' & addr(6 downto 0)) & x"00";
                spi_bytes <= n;
                spi_start <= '1';
                busy      <= '1';
            end if;
        end procedure;

        procedure bram_write(word : unsigned(10 downto 0); data : std_logic_vector(31 downto 0)) is
        begin
            en_reg   <= '1';
            addr_reg <= std_logic_vector(resize(word, 30)) & "00";
            din_reg  <= data;
        end procedure;

        procedure restart is
        begin
            running   <= '0';
            wait_us   <= TIMEOUT_US;
            idx       <= 0;
            after_hdr <= s_wait;
            state     <= s_header;
        end procedure;
    begin
        if rising_edge(clk) then
            spi_start <= '0';
            en_reg    <= '0';

            if resetn = '0' then
                state     <= s_wait;
                after_hdr <= s_wait;
                wait_us   <= STARTUP_US;
                idle_us   <= 0;
                cfg_step  <= 0;
                busy      <= '0';
                idx       <= 0;
                running   <= '0';
                who       <= (others => '0');
                ctrl_rb   <= (others => '0');
                status    <= (others => '0');
                restarts  <= (others => '0');
                head      <= (others => '0');
                stamp     <= (others => '0');
            else
                if spi_done = '1' then
                    busy <= '0';
                end if;
                if us_tick = '1' and idle_us < TIMEOUT_US then
                    idle_us <= idle_us + 1;
                end if;

                case state is
                -- start-up and pause between attempts
                when s_wait =>
                    if wait_us = 0 then
                        state   <= s_who;
                    elsif us_tick = '1' then
                        wait_us <= wait_us - 1;
                    end if;

                when s_who =>
                    spi_read(x"0F", 1);
                    if spi_done = '1' then
                        who <= rx(7 downto 0);
                        if rx(7 downto 0) = WHO_OK then
                            cfg_step <= 0;
                            state    <= s_write;
                        else
                            restart;
                        end if;
                    end if;

                -- CTRL3_C and CTRL4_C first, then switch the two sensors on
                when s_write =>
                    if busy = '0' then
                        case cfg_step is
                        when 0      => spi_cmd <= x"12" & CTRL3_C;
                        when 1      => spi_cmd <= x"13" & CTRL4_C;
                        when 2      => spi_cmd <= x"10" & CTRL1_XL;
                        when others => spi_cmd <= x"11" & CTRL2_G;
                        end case;
                        spi_bytes <= 1;
                        spi_start <= '1';
                        busy      <= '1';
                    end if;
                    if spi_done = '1' then
                        if cfg_step = 3 then
                            state    <= s_readback;
                        else
                            cfg_step <= cfg_step + 1;
                        end if;
                    end if;

                when s_readback =>
                    spi_read(x"10", 4);
                    if spi_done = '1' then
                        ctrl_rb <= rx(31 downto 0);
                        if rx(31 downto 0) = CTRL_ALL then
                            running   <= '1';
                            idle_us   <= 0;
                            wait_us   <= POLL_US;
                            idx       <= 0;
                            after_hdr <= s_poll_wait;
                            state     <= s_header;
                        else
                            restart;
                        end if;
                    end if;

                -- sampling loop
                when s_poll_wait =>
                    if idle_us = TIMEOUT_US then
                        restarts <= restarts + 1;
                        restart;
                    elsif wait_us = 0 then
                        state    <= s_status;
                    elsif us_tick = '1' then
                        wait_us  <= wait_us - 1;
                    end if;

                when s_status =>
                    spi_read(x"1E", 1);
                    if spi_done = '1' then
                        status  <= rx(7 downto 0);
                        wait_us <= POLL_US;
                        -- bits 7:3 always read 0, so a line stuck high is rejected
                        if rx(7 downto 3) = "00000" and rx(1 downto 0) = "11" then
                            stamp <= time_us;
                            state <= s_data;
                        else
                            state <= s_poll_wait;
                        end if;
                    end if;

                when s_data =>
                    spi_read(x"20", 14);
                    if spi_done = '1' then
                        idle_us <= 0;
                        idx     <= 0;
                        state   <= s_record;
                    end if;

                -- BRAM writes, one word per clock
                when s_record =>
                    case idx is
                    when 1      => bram_write("1" & head(6 downto 0) & "001", std_logic_vector(stamp));
                    when 2      => bram_write("1" & head(6 downto 0) & "010", burst_word(rx, 5) & burst_word(rx, 4));
                    when 3      => bram_write("1" & head(6 downto 0) & "011", burst_word(rx, 1) & burst_word(rx, 6));
                    when 4      => bram_write("1" & head(6 downto 0) & "100", burst_word(rx, 3) & burst_word(rx, 2));
                    when 5      => bram_write("1" & head(6 downto 0) & "101", x"00" & status & burst_word(rx, 0));
                    when 6      => bram_write("1" & head(6 downto 0) & "110", x"00000000");
                    when others => bram_write("1" & head(6 downto 0) & to_unsigned(idx, 3), std_logic_vector(head));
                    end case;
                    if idx = 7 then
                        idx       <= 0;
                        head      <= head + 1;
                        after_hdr <= s_poll_wait;
                        state     <= s_header;
                    else
                        idx       <= idx + 1;
                    end if;

                when s_header =>
                    case idx is
                    when 0      => bram_write(to_unsigned(0, 11), MAGIC);
                    when 1      => bram_write(to_unsigned(1, 11), std_logic_vector(head));
                    when 2      => bram_write(to_unsigned(2, 11), x"00000" & "000" & running & who);
                    when 3      => bram_write(to_unsigned(3, 11), ctrl_rb);
                    when others => bram_write(to_unsigned(4, 11), std_logic_vector(restarts));
                    end case;
                    if idx = 4 then
                        idx   <= 0;
                        state <= after_hdr;
                    else
                        idx   <= idx + 1;
                    end if;
                end case;
            end if;
        end if;
    end process main;

    led(0)    <= running;
    led(1)    <= head(5);

    bram_clk  <= clk;
    bram_rst  <= '0';
    bram_en   <= en_reg;
    bram_we   <= (others => en_reg);
    bram_addr <= addr_reg;
    bram_din  <= din_reg;

end Behavioral;
