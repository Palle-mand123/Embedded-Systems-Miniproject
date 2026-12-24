# Data

- `raw/<session>/`: original recordings. Never edit or filter these files in place.
- `splits/`: which recording belongs to train, validation or test.

Rules from the brief:

- Split by whole recording before cutting overlapping windows.
- Fit normalization on training data only.
- Record at least four gesture classes plus idle, over several sessions.

## Gestures (proposal, settle this before the first session)

Hold the sensor flat against the back of the hand, always with the same side up and the
same edge towards the fingers. Draw in the air in front of you, as if on a wall, about
30 cm wide, and finish within the 3 seconds.

| Label | Movement |
| --- | --- |
| `circle` | One circle, clockwise, starting at the top |
| `square` | One square, clockwise, starting in the top left corner |
| `triangle` | One triangle, clockwise, starting at the top |
| `line` | One straight stroke from left to right |
| `idle` | No gesture: hold still, or make small everyday movements |

**Start and end:** hold still, press Enter with the other hand, start at GO, and hold
still again until the script says stop.

## Recording

Do [the board check](../hardware/imu/README.md) first, then:

```
python3 software/host/record_gestures.py --port /dev/ttyUSB1 --session s1 --count 20
```

This asks for 20 recordings of each label in random order: 100 recordings, roughly
15 to 20 minutes. Do at least three sessions (`s1`, `s2`, `s3`) at different times and
take the sensor off in between, so that one whole session can be kept for testing. If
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

To document here after recording: measured sampling rate, sensor placement with a photo,
and class counts per session.
