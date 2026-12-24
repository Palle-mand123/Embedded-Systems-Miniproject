----------------------------------------------------------------------------------
-- Testbench for imu_reader with a register-level model of the LSM6DSO32.
--
-- Checked automatically (a failure stops the simulation):
--   1. A wrong WHO_AM_I is reported and retried.
--   2. The control registers get the intended values.
--   3. Every sample of the model is stored exactly once, with all six channels
--      and the temperature from the same instant and the right timestamp step.
--   4. A broken connection (MISO low, then stuck high) stores no false samples,
--      and the reader configures the sensor again and continues afterwards.
--
-- Times are shortened: the model makes a sample every 400 us instead of 9.6 ms.
-- Run for 120 ms, or until "ALL TESTS PASSED".
----------------------------------------------------------------------------------
library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;
library STD;
use STD.ENV.ALL;

entity tb_imu_reader is
end tb_imu_reader;

architecture sim of tb_imu_reader is

    constant CLK_PERIOD : time := 10 ns;
    constant SAMPLE_US  : integer := 400;

    signal clk, resetn      : std_logic := '0';
    signal CS, SCLK, MOSI   : std_logic;
    signal MISO             : std_logic := '0';
    signal miso_model       : std_logic := '0';
    signal led              : std_logic_vector(1 downto 0);
    signal bram_clk, bram_rst, bram_en : std_logic;
    signal bram_we          : std_logic_vector(3 downto 0);
    signal bram_addr, bram_din : std_logic_vector(31 downto 0);

    type mem_type is array (0 to 2047) of std_logic_vector(31 downto 0);
    signal mem              : mem_type := (others => (others => '0'));

    type link_type is (link_ok, link_low, link_high);
    signal link             : link_type := link_ok;
    signal who_value        : std_logic_vector(7 downto 0) := x"00";
    signal power_cycle      : std_logic := '0';      -- clears the model's registers

    type reg_type is array (0 to 127) of std_logic_vector(7 downto 0);
    signal regs             : reg_type := (others => (others => '0'));
    signal sample_no        : integer := 0;          -- samples made by the model

    -- value of channel c (0 temperature, 1..3 gyro, 4..6 accel) in sample k
    function chan(k, c : integer) return integer is
    begin
        return ((k * 257 + c * 4099) mod 65536) - 32768;
    end function;

    function hi(w : std_logic_vector(31 downto 0)) return integer is
    begin
        return to_integer(signed(w(31 downto 16)));
    end function;

    function lo(w : std_logic_vector(31 downto 0)) return integer is
    begin
        return to_integer(signed(w(15 downto 0)));
    end function;

begin

    clk <= not clk after CLK_PERIOD / 2;

    with link select MISO <=
        miso_model when link_ok,
        '0'        when link_low,
        '1'        when link_high;

    uut : entity work.imu_reader
        generic map ( SPI_HALF => 50, STARTUP_US => 100, POLL_US => 20, TIMEOUT_US => 2000 )
        port map ( clk => clk, resetn => resetn,
                   CS => CS, SCLK => SCLK, MOSI => MOSI, MISO => MISO, led => led,
                   bram_clk => bram_clk, bram_rst => bram_rst, bram_en => bram_en,
                   bram_we => bram_we, bram_addr => bram_addr, bram_din => bram_din,
                   bram_dout => (others => '0') );

    bram_p : process(bram_clk)
    begin
        if rising_edge(bram_clk) then
            if bram_en = '1' and bram_we = "1111" then
                assert unsigned(bram_addr) < 8192 report "BRAM address out of range" severity failure;
                mem(to_integer(unsigned(bram_addr(12 downto 2)))) <= bram_din;
            end if;
        end if;
    end process;

    ------------------------------------------------------------------------------
    -- Sensor model: SPI mode 3, address auto-increment, block data update
    ------------------------------------------------------------------------------
    imu_p : process
        variable r         : reg_type := (others => (others => '0'));
        variable bitno     : integer := 0;
        variable shift_in  : std_logic_vector(7 downto 0);
        variable shift_out : std_logic_vector(7 downto 0);
        variable addr      : integer := 0;
        variable rd        : std_logic := '0';
        variable k         : integer := 0;
        variable next_t    : time := SAMPLE_US * 1 us;
        variable v         : std_logic_vector(15 downto 0);
    begin
        wait on CS, SCLK, power_cycle, who_value for 1 us;
        r(16#0F#) := who_value;

        if power_cycle = '1' then
            for i in 16#10# to 16#1E# loop r(i) := x"00"; end loop;
        end if;

        -- new sample, only between accesses and only when both sensors are on
        if now >= next_t and CS = '1' then
            next_t := next_t + SAMPLE_US * 1 us;
            if r(16#10#)(7 downto 4) /= "0000" and r(16#11#)(7 downto 4) /= "0000" then
                for c in 0 to 6 loop
                    v := std_logic_vector(to_signed(chan(k, c), 16));
                    r(16#20# + 2 * c)     := v(7 downto 0);
                    r(16#20# + 2 * c + 1) := v(15 downto 8);
                end loop;
                r(16#1E#) := x"07";
                k := k + 1;
            end if;
        end if;

        if CS = '1' then
            bitno := 0;
            if CS'event then
                assert SCLK = '1' report "SCLK must idle high" severity failure;
            end if;
        elsif SCLK'event and SCLK = '1' then
            shift_in := shift_in(6 downto 0) & MOSI;
            bitno := bitno + 1;
            if bitno = 8 then
                rd   := shift_in(7);
                addr := to_integer(unsigned(shift_in(6 downto 0)));
            elsif bitno > 8 and bitno mod 8 = 0 then
                if rd = '0' then
                    r(addr) := shift_in;
                elsif addr = 16#23# then
                    r(16#1E#)(1) := '0';               -- gyro data read
                elsif addr = 16#29# then
                    r(16#1E#)(0) := '0';               -- accel data read
                end if;
                addr := addr + 1;
            end if;
        elsif SCLK'event and SCLK = '0' and bitno >= 8 and rd = '1' then
            if bitno mod 8 = 0 then
                shift_out := r(addr);
            end if;
            miso_model <= shift_out(7 - bitno mod 8) after 50 ns;
        end if;

        regs      <= r;
        sample_no <= k;
    end process;

    ------------------------------------------------------------------------------
    check_p : process
        variable base, first, k, dt, before : integer;

        -- records a .. b-1 must be the model's samples k0, k0+1, ...
        procedure check_records(a, b, k0 : integer) is
        begin
            for n in a to b - 1 loop
                base := 1024 + 8 * (n mod 128);
                k    := k0 + n - a;
                assert to_integer(unsigned(mem(base))) = n
                   and to_integer(unsigned(mem(base + 7))) = n
                    report "wrong sequence number in record " & integer'image(n) severity failure;
                assert lo(mem(base + 2)) = chan(k, 4) and hi(mem(base + 2)) = chan(k, 5)
                   and lo(mem(base + 3)) = chan(k, 6) and hi(mem(base + 3)) = chan(k, 1)
                   and lo(mem(base + 4)) = chan(k, 2) and hi(mem(base + 4)) = chan(k, 3)
                   and lo(mem(base + 5)) = chan(k, 0)
                    report "wrong data in record " & integer'image(n) severity failure;
                if n > a then
                    dt := to_integer(unsigned(mem(base + 1)))
                        - to_integer(unsigned(mem(1024 + 8 * ((n - 1) mod 128) + 1)));
                    assert abs (dt - SAMPLE_US) <= 60
                        report "wrong time step " & integer'image(dt) severity failure;
                end if;
            end loop;
        end procedure;
    begin
        resetn <= '0';
        wait for 1 us;
        resetn <= '1';

        -- 1. wrong WHO_AM_I
        wait for 1 ms;
        assert mem(0) = x"494D5532" and mem(2) = x"00000000" and led(0) = '0'
            report "missing sensor not reported" severity failure;
        who_value <= x"6C";
        wait until led(0) = '1' for 10 ms;
        assert led(0) = '1' report "sensor not started" severity failure;

        -- 2. configuration
        wait for 1 us;
        assert regs(16#10#) = x"48" and regs(16#11#) = x"48"
           and regs(16#12#) = x"44" and regs(16#13#) = x"04"
            report "wrong control registers" severity failure;
        assert mem(3) = x"48484404" and mem(2) = x"0000016C"
            report "wrong status header" severity failure;
        report "start-up and configuration: ok";

        -- 3. more than one full ring (128 records)
        wait until unsigned(mem(1)) = 150;
        check_records(22, 150, 22);
        report "150 samples, all channels and timestamps: ok";

        -- 4. connection lost, sensor loses its settings
        link <= link_low;
        power_cycle <= '1';
        wait for 1 us;
        power_cycle <= '0';
        wait for 200 us;
        before := to_integer(unsigned(mem(1)));
        wait for 4 ms;
        assert led(0) = '0' and unsigned(mem(4)) = 1
            report "lost connection not detected" severity failure;
        link <= link_high;
        wait for 4 ms;
        assert to_integer(unsigned(mem(1))) = before
            report "false samples stored while disconnected" severity failure;
        first := sample_no;
        link  <= link_ok;
        wait until to_integer(unsigned(mem(1))) = before + 20 for 30 ms;
        assert to_integer(unsigned(mem(1))) = before + 20
            report "did not recover" severity failure;
        check_records(before, before + 20, first);
        report "lost connection and recovery: ok";

        -- line stuck high while running
        link   <= link_high;
        wait for 200 us;
        before := to_integer(unsigned(mem(1)));
        wait for 4 ms;
        assert to_integer(unsigned(mem(1))) = before and led(0) = '0'
            report "false samples stored with MISO stuck high" severity failure;
        report "MISO stuck high: ok";

        report "ALL TESTS PASSED";
        finish;
    end process;

end sim;
