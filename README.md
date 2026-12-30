# Embedded Systems Mini Project: IMU gesture recognition on ZYNQ

Recognizes hand-drawn gestures from an IMU on a PYNQ-Z2 board, and compares a
CNN with an SNN, each on raw, FIR-filtered and IIR-filtered data. The predicted
gesture is sent over UART.

**Status:** both networks run on the board. The final weights are trained on sessions `s1` and
`s2` and tested on `s3`: see [`results/test_results.md`](results/test_results.md). All
validation and test recordings were replayed on the board with these weights, and the scores
are exactly those of the Python reference: see [`results/board_test.md`](results/board_test.md).

## Pipeline

```
IMU -> timestamped samples -> raw / FIR / IIR -> normalization -> window
    -> CNN, or spike encoding + SNN -> prediction -> UART
```

## Folders

| Folder | Contents |
| --- | --- |
| [`data/`](data/) | Recordings, labels and the train/validation/test split |
| [`filters/`](filters/) | FIR and IIR design scripts, coefficients and fixed-point checks |
| [`training/`](training/) | Preprocessing, spike encoding, CNN and SNN training, trained weights |
| [`hardware/`](hardware/) | HLS/HDL accelerators, testbenches, Vivado project scripts, utilization and timing |
| [`software/`](software/) | Vitis application on the board, and PC tools for recording and replay |
| [`results/`](results/) | Logs, tables and figures behind the comparison |

## Tools

- Board: PYNQ-Z2 (`xc7z020clg400-1`)
- Vivado, Vitis and Vitis HLS 2026.1
- Python for filter design, training and evaluation

## How to reproduce

1. Build the IMU stream and check it on the board: [`hardware/imu/`](hardware/imu/).
2. Record the gestures: [`data/`](data/).
3. Design the filters, train and compare the networks: [`training/`](training/).
4. Build the accelerators and start the recognizer: [`hardware/`](hardware/).
5. Live recognition, replay and timing on the board: [`software/`](software/).
