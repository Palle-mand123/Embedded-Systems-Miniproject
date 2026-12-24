# IMU stream

Reads acceleration and rotation rate from the LSM6DSO32, 104 times per second, and
sends every sample with a sequence number and a timestamp to the PC. It extends the
Assignment 1 design.

| | Assignment 1 | Now |
| --- | --- | --- |
| Channels | accelerometer, one byte at a time, chosen with a button | accelerometer and gyroscope, all six in one burst read |
| Samples | the same value stored many times | each sensor sample stored once |
| Time | none | timestamp in µs from the FPGA |
| Units | raw | raw counts, with the scale saved in each file |
| Lost connection | not noticed | detected, sensor set up again automatically |

## Data flow

```mermaid
flowchart LR
  IMU[LSM6DSO32] -- "SPI, 1 MHz" --> R
  subgraph PL
    R[imu_reader] -- port B --> B[(BRAM ring<br/>128 samples)]
    B -- port A --> C[AXI BRAM controller]
  end
  subgraph PS
    C -- "AXI GP0" --> A[imu_stream program]
  end
  A -- "UART 115200" --> P[record_gestures.py]
  P --> F[(data/raw)]
```

## State machine of `imu_reader`

```mermaid
stateDiagram-v2
  [*] --> s_wait
  s_wait --> s_who: pause over
  s_who --> s_write: WHO_AM_I = 0x6C
  s_who --> s_wait: wrong value
  s_write --> s_readback: CTRL1..4 written
  s_readback --> s_poll_wait: values correct
  s_readback --> s_wait: wrong value
  s_poll_wait --> s_status: every 250 µs
  s_status --> s_poll_wait: no new data
  s_status --> s_data: new data, take timestamp
  s_data --> s_record: 14 bytes read
  s_record --> s_poll_wait: record and head in BRAM
  s_poll_wait --> s_wait: no sample for 100 ms
```

`s_header`, which writes the status words to BRAM, is left out of the drawing.

## Sensor settings

| Setting | Value | Why |
| --- | --- | --- |
| Rate | 104 Hz | Hand movements are expected well below the 52 Hz limit this gives |
| Accelerometer | ±8 g (0.244 mg per count) | Leaves room above gravity for sharp corners |
| Gyroscope | ±1000 dps (35 mdps per count) | Leaves room for fast wrist rotation |
| Block data update | on | The two bytes of a value always belong together |

The recording script warns if a recording goes out of range.

## Build and test on the board

Run the commands from the repository folder.

**1. Connect the IMU.** Same PMOD B pins as in Assignment 1. Switch the board off first.

| IMU | PMOD B pin | FPGA pin |
| --- | --- | --- |
| CS | 1 (top row) | W14 |
| MISO (DO) | 2 | Y14 |
| MOSI (SDA) | 3 | T11 |
| SCLK (SCL) | 4 | T10 |
| GND | 5 | |
| VIN | 6 (3.3 V) | |

Keep the wires short, about 30 cm, and tape them down so they cannot pull loose.

**2. Build the hardware** (about 10 minutes):

```
source <install folder>/2026.1/Vivado/settings64.sh
vivado -mode batch -source hardware/vivado/build_imu_stream.tcl
```

It ends with `DONE` and the path of `imu_stream.xsa`.

**3. Build the program in Vitis 2026.1**

1. *File > New Component > Platform*: name `imu_platform`, hardware `build/imu_stream/imu_stream.xsa`,
   standalone, `ps7_cortexa9_0`. Build it.
2. *Examples > Hello World*: create `imu_stream_app` on that platform.
3. Replace everything in `src/helloworld.c` with `software/board/imu_stream/main.c`. Build.
4. Set the boot jumper to JTAG, switch the board on and choose *Run*.

LD0 lights when the sensor is found. LD1 blinks while samples arrive.

**4. Check the data.** Close every serial monitor first.

```
pip install -r software/host/requirements.txt
python3 software/host/check_imu.py --port /dev/ttyUSB1
```

Keep the sensor still during the test. It should end with `PASSED`.

**5. Record.** See [`data/README.md`](../../data/README.md).

| Problem | Try |
| --- | --- |
| LD0 stays off, or `WHO_AM_I is 0x00` | Check power, then CS, MISO, MOSI and SCLK |
| `no data from the board` | Use the other port (`/dev/ttyUSB0`), close other serial monitors, press *Run* again |
| `Permission denied` on the port | `sudo usermod -aG dialout $USER`, then log out and in |
| `gaps in time` or restarts | A wire is loose or too long |

## Simulation

`hardware/testbench/tb_imu_reader.vhd` contains a model of the sensor and checks itself.
In the Vivado project, choose *Run Behavioral Simulation* and then `run 120 ms`. With GHDL:

```
mkdir -p build/sim && cd build/sim
ghdl -a --std=08 -frelaxed ../../hardware/imu/imu_reader.vhd ../../hardware/testbench/tb_imu_reader.vhd
ghdl -e --std=08 -frelaxed tb_imu_reader
ghdl -r --std=08 -frelaxed tb_imu_reader
```

It should print `ALL TESTS PASSED`.
