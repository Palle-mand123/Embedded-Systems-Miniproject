# Hardware

- `cnn/`: CNN accelerator source.
- `snn/`: SNN accelerator source.
- `imu/`: IMU interface, with the steps to build and test it.
- `filters/`: FIR and IIR in PL, if they are placed there.
- `testbench/`: simulation testbenches and test vectors.
- `vivado/`: Tcl scripts and constraints that rebuild the block design.
- `release/`: final bitstream, hardware export (`.xsa`) and utilization/timing reports.

Commit sources and Tcl scripts, not generated Vivado or HLS projects.
Give the CNN and SNN accelerators the same interfaces, so that the optional DFX
bonus stays possible.
