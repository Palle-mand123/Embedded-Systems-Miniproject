# Embedded Systems Mini Project: IMU gesture recognition on ZYNQ

Recognizes hand-drawn gestures from an IMU on a PYNQ-Z2 board, and compares a
CNN with an SNN, each on raw, FIR-filtered and IIR-filtered data. The predicted
gesture is sent over UART.

**Status:** folder structure only. No code has been added yet.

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
| [`hardware/`](hardware/) | HLS/HDL accelerators, testbenches, Vivado project scripts, bitstreams |
| [`software/`](software/) | Vitis application on the board, and PC tools for recording and replay |
| [`results/`](results/) | Scripts, logs, tables and figures behind the comparison |

## Tools

- Board: PYNQ-Z2 (`xc7z020clg400-1`)
- Vivado, Vitis and Vitis HLS 2026.1
- Python for filter design, training and evaluation

## How to reproduce

Build and run steps are added here as each part is finished.
