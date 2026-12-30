# Results

| File | Contents | Made by |
| --- | --- | --- |
| `val_results`, `test_results` | Accuracy, precision, recall and confusion matrices of the six configurations | `training/evaluate.py` |
| `board_val`, `board_test` | The same recordings replayed on the board, compared with the Python reference | `software/host/replay.py` |
| `board_timing` | Time of every step on the board | `software/host/measure.py` |
| `figures/` | Filter responses, filtered signals and confusion matrices | `filters/design/design_filters.py`, `training/evaluate.py` |
| `logs/` | Training, threshold sweep, filter measurements and every replayed window | the scripts above and `training/train.py` |
| `logs/live/` | Every live gesture with its result | `software/host/live.py` |

FPGA use, timing and power estimates from Vivado are in
[`hardware/release/`](../hardware/release/).

The live folder `2026-12-28_144346` was made with preliminary weights, trained on `s1` only.
