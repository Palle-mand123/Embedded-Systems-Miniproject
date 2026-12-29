# Data

- `raw/<session>/`: original recordings. Never edit or filter these files in place.
- `splits/`: which recording belongs to train, validation or test.

Rules from the brief:

- Split by whole recording before cutting overlapping windows.
- Fit normalization on training data only.
- Record at least four gesture classes plus idle, over several sessions.

## Gestures

The IMU is plugged straight into the PYNQ-Z2, so the PYNQ-Z2 is taped to a larger wooden
board and the **whole board is moved** with both hands.
The brief describes a hand-mounted sensor; the report must state this difference.

Hold the board flat, the same way every time: same side up, buttons towards you. Draw
about 30 cm wide in about 2 seconds. Make the same movements in every session:

- `circle`, `square` and `triangle` are drawn upright, as if on a wall. This is read from
  the `s1` signals, which move mainly on the sensor's y and z axes.
- `line` goes sideways along the table surface, on the y axis.

![The PYNQ-Z2 taped to a wooden board, with the IMU at its right edge](../report/figures/setup.jpg)

| Label | Movement |
| --- | --- |
| `circle` | One circle, counterclockwise, starting at the bottom and moving right first |
| `square` | One square, counterclockwise, starting in the bottom left corner and moving right first |
| `triangle` | One triangle, counterclockwise, starting in the bottom left corner and moving right first |
| `line` | One straight stroke from left to right |
| `idle` | No gesture. Half of them with the board on the table, half held in the air, still or with small random movements |

**Start and end:** put the board on the table and press Enter. At GO, lift it and draw the
gesture once. Then **hold it still in the air until the script says stop**, and only then put
it down. The bump of putting it down is stronger than the gesture itself.

In `s1`, the board is moving in the hands in all 20 idle recordings; none is on the table.
The half-and-half rule applies from `s2`. Mention this difference in the report.

## Recording

Do [the board check](../hardware/imu/README.md) first, then:

```
python3 software/host/record_gestures.py --port /dev/ttyUSB1 --session s1 --count 20 --seconds 4
```

This asks for 20 recordings of each label in random order: 100 recordings, roughly
20 to 25 minutes. Use 4 seconds in every session. Do three sessions (`s1`, `s2`, `s3`) at
different times and put the board away in between: `s3` is kept only for testing. If
someone else records too, give them a code such as `--user u2`.

Recordings with missing samples are refused. If a gesture went wrong, answer `r` to
redo it. Commit `data/raw/` after each session.

## File format

One CSV file per recording, `<label>_<session>_<user>_<number>.csv`. Lines starting with
`#` hold the label, time, sensor settings and scale. Columns:

| Column | Meaning |
| --- | --- |
| `seq` | Sample number since the board started |
| `t_us` | FPGA timestamp in µs, wraps after 71 minutes |
| `ax ay az` | Acceleration, raw counts. Multiply by 0.000244 for g |
| `gx gy gz` | Rotation rate, raw counts. Multiply by 0.035 for dps |
| `temp` | Sensor temperature, raw counts: °C = 25 + `temp` / 256 |

The measured sampling rate is 99.2 Hz. The sensor's nominal rate is 104 Hz.

Recorded: `s1` on 27 December, `s2` and `s3` on 28 December 2026, all by one user. Each has
20 recordings of every label, 416 samples (4.2 s) each. `splits/split.json` puts 160 in
training, 40 in validation and the 100 from `s3` in the test set. `s3` was recorded about 50
minutes after `s2`, so the test shows a new session but not a new day or a new user.
