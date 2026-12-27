# Software

- `board/gesture/`: the recognizer on the ARM. `board/imu_stream/`: sends every IMU sample to the PC, for recording.
- `host/`: PC programs.
- `sim/`: runs the board program on a PC, without a board.

| PC program | What it does |
| --- | --- |
| `check_imu.py`, `record_gestures.py` | check the IMU and record the dataset, with `imu_stream` on the board |
| `measure.py` | self test, error handling, and every step timed 100 times |
| `live.py` | live recognition, saves every gesture |
| `replay.py` | sends recordings to the board and compares it with the software reference |

The last three need the gesture program on the board, see [`hardware/`](../hardware/).

## Live recognition

```
python3 software/host/live.py --port /dev/ttyUSB1 --ask
```

Press Enter, or BTN0 on the board. After 3, 2, 1, **GO**, draw the gesture once and hold still
until **STOP**, exactly as in the recordings. `f`, `i` and `r` choose FIR, IIR or raw data
(BTN1: next). LD2 blinks during the countdown, and LD2 and LD3 are on while it records.

The board uses the samples from 0.2 to 3.4 s after GO. That is the middle of the starts used
in training. The filter starts again at GO, as it does for every recording.

With `--ask` the program asks what you drew and counts right answers. Everything is saved in
`results/logs/live/`, including raw, FIR and IIR samples for the figures.

Limits to mention in the report:

- The networks always choose one of five classes. An unknown or half-finished gesture gets
  one of them too; there is no "unknown" answer.
- Recognition starts on a signal, not by itself. Idle is only tested after a GO.

## Replay

```
python3 software/host/replay.py --port /dev/ttyUSB1 --part val
```

Every recording goes through all three filters, five windows and both networks. The
filtered samples, scores and spike counts must be exactly those of the Python reference.
Results are in `results/board_val.md`. Use `--part test` once, at the end.

## Board program

```mermaid
stateDiagram-v2
  [*] --> SelfTest
  SelfTest --> Idle
  Idle --> Countdown: g or BTN0
  Countdown --> Capture: GO
  Capture --> Capture: new sample, filter it
  Capture --> Idle: sample lost, gap, no data or IMU restart, no result
  Capture --> Classify: 340 samples
  Classify --> Idle: CNN and SNN results sent
  Idle --> Replay: p and a recording
  Replay --> Idle: 30 results, or refused if damaged
```

A result line holds number, sequence number and time of the last sample, window start, model,
filter, gesture, five scores, three spike counts and four times in ns:

```
R,1,16039,161680000,20,CNN,fir,circle,...*5A
```

`main.cpp` lists all lines and commands. Each line ends with a checksum.

| Time | From | To |
| --- | --- | --- |
| Filter | sample read | sample filtered |
| Prepare | last sample filtered | window normalized and packed |
| Transfer | cache flush | window inside the accelerator |
| Inference | start | scores read back, with spike encoding for the SNN |
| Response | last sample read | scores ready. The SNN runs after the CNN, so its value includes both |
| UART | first character | last character of both result lines |

The window itself takes 3.4 s after GO, and the filter adds its own delay, see
[`filters/`](../filters/).

## New weights

After the final training:

```
python3 training/pack_params.py
```

This writes `board/gesture/network_params.h`. Commit it, then run `./build.sh app` and
`./build.sh run`. The bitstream stays the same. The weights there now are **preliminary**,
trained on 80 recordings from `s1`. The board shows this when it starts.

## Without a board

```
software/sim/run_sim.sh data/raw/s1/circle_s1_u1_001.csv
```

It prints a port name to use as `--port`. The recording plays at every GO. The accelerators
run as C++, so results are right but times mean nothing. Tests: `python3 -m pytest software/tests`.
