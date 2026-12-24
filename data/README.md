# Data

- `raw/`: original recordings. Never edit or filter these files in place.
- `splits/`: which recording belongs to train, validation or test.

Rules from the brief:

- Split by whole recording before cutting overlapping windows.
- Fit normalization on training data only.
- Record at least four gesture classes plus idle, over several sessions.

To document here: gesture definitions, sensor placement and axes, start/end
procedure, sampling rate, units, recording duration, file format, class counts.
