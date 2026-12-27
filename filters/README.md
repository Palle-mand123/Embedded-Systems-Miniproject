# Filters

```
python3 filters/design/design_filters.py                    # after the split is made
python3 filters/verification/verify_fixed_point.py
```

Both are low-pass filters for the same specification: pass up to 8 Hz within 0.5 dB, and
at least 40 dB less from 20 Hz. In a trial on 80 recordings from `s1`, 95 % of the movement
was below 6 Hz on all channels except ax (up to 12 Hz) and, for the line, az (13 Hz). Those
are not drawing directions, so 8 Hz keeps the gesture. Check this again with the final
split; the design script prints the numbers. The limits are set in `training/configs/config.json`.

| | FIR | IIR |
| --- | --- | --- |
| Type | equiripple, 19 taps | Butterworth, order 6, three sections |
| Format | Q1.15 | Q2.14, 8 extra bits in the state |
| Multiplications per sample | 19 | 15 |
| Delay from 0 to 8 Hz | 90.7 ms, constant | 63 to 105 ms, varies with frequency |

`fixed_point.py` is the integer version the board must match. The networks are trained on
its output. The state starts as if the first sample had always been there, so gravity
causes no step. The stopband starts below 24.8 Hz because every second sample is dropped
after filtering.


- `design/`: scripts that design the FIR and IIR filters and plot their responses.
- `coefficients/`: exported floating-point and fixed-point coefficients.
- `verification/`: test vectors and fixed-point versus floating-point checks,
  including overflow and IIR stability.

Choose the specifications using training and validation data only. Filters must
be causal, run before normalization, and reset state between recordings.
The deployed versions live in `hardware/` or `software/`, depending on whether
they run in PL or PS.
