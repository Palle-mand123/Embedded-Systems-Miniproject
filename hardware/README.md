# Hardware

- `cnn/`, `snn/`: the two accelerators in C++ for Vitis HLS. `nn.h` is their shared interface.
- `imu/`: IMU interface, with the steps to build and test it.
- `testbench/`: testbenches for the IMU reader and the accelerators.
- `vivado/`: Tcl scripts and constraints that rebuild the block designs.
- `release/`: final bitstream, hardware export (`.xsa`) and utilization/timing reports.

The filters run on the ARM, see [`software/`](../software/), so they use no FPGA resources.

**Status:** the accelerators give exactly the scores of the Python reference in simulation
on a PC. They have not been synthesized or run on the board yet.

## System

```mermaid
flowchart LR
  IMU[LSM6DSO32] -- SPI --> R
  BTN[BTN0, BTN1] --> G
  subgraph PL [PL, 100 MHz]
    R[imu_reader] --> B[(BRAM ring<br/>128 samples)]
    G[AXI GPIO]
    C[CNN accelerator<br/>weights in BRAM]
    S[SNN accelerator<br/>spike encoder, weights<br/>and membranes in BRAM]
  end
  subgraph PS [PS, ARM Cortex-A9]
    F[raw / FIR / IIR] --> N[normalize,<br/>window 160 x 6]
    O[highest score]
  end
  B -- "AXI GP0" --> F
  G -- "AXI GP0" --> F
  N --> D[(DDR)]
  D -- "AXI HP0" --> C
  D -- "AXI HP0" --> S
  C -- "scores, AXI GP0" --> O
  S -- "scores, AXI GP0" --> O
  O -- "UART 115200" --> PC
```

| Data | Format |
| --- | --- |
| Samples | int16 counts, with 32-bit sequence number and time in µs |
| Window | 160 x 6 int16, 256 = one standard deviation, two values per 32-bit word |
| Weights | int16 with up to 12 fractional bits per layer, bias int32 |
| Leak (beta) | 10 fractional bits |
| Scores | int32 |

## Accelerators

Both have the same ports: `s_axi_control` for start, command and result, and `m_axi_gmem` to
read DDR. There are three commands, so each can be timed on its own:

```mermaid
stateDiagram-v2
  [*] --> Empty
  Empty --> Ready: load weights, checksum right
  Empty --> Empty: load weights, checksum wrong
  Ready --> Ready: load window
  Ready --> Running: run
  Running --> Ready: scores ready
  Ready --> Empty: load weights, checksum wrong
```

The weights are **loaded at run time**. One bitstream therefore holds all six
configurations, and new weights need only a new board program.

| | CNN | SNN |
| --- | --- | --- |
| Order of work | layer by layer | all layers, for each of 160 time steps |
| Per clock cycle | one output value | one neuron |
| In parallel | the 30, 5, 16, 3, 24 or 5 products of that value | the 12, 64 or 32 additions of that neuron |
| Multiplications | every weight | only the leak, spikes are 0 or 1 |
| State between steps | none | 101 membranes, cleared for every window |
| Outside the network | nothing | spike encoder, included in the inference time |

The run time of both is fixed. The SNN updates every neuron in every step, so fewer spikes
do not make it faster here. State that in the comparison.

## Build and try it on the board

Run everything from the repository folder. Close other programs that use the serial port.
The first two steps take longest.

**1. Accelerators.** Simulates both, then makes the hardware.

```
./build.sh hls
```

It must print `ALL TESTS PASSED` twice and end with `DONE`.

**2. Bitstream**

```
./build.sh vivado
```

It ends with `DONE` and the timing slack. The reports are in `build/gesture/`.

**3. Board program**

```
./build.sh app
```

**4. Start it.** Boot jumper on JTAG, board on.

```
./build.sh run
```

Use this and not the *Run* button in Vitis. With two HLS accelerators, Vitis picked the wrong
start-up file in Assignment 2 (`invalid command name "ps7_init"`).

**5. Check it**

```
python3 software/host/measure.py --port /dev/ttyUSB1
```

It must end with `PASSED`. Then continue in [`software/`](../software/).

| Problem | Try |
| --- | --- |
| `settings64.sh not found` | `TOOLS=/your/install/folder ./build.sh hls` |
| `Timing is not met` | Send `build/gesture/timing.rpt` |
| `accelerator does not answer` | Run `./build.sh run` again |
| `the board runs other weights` | `./build.sh app` and `./build.sh run` |

`./build.sh cosim` runs the same testbench on the generated hardware (C/RTL
co-simulation). It is slow, but a good figure for the report.

`./build.sh release` copies the final files to `hardware/release/`.
