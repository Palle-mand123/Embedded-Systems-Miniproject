# Time per step on the board

| Step | Runs on | Filter | Runs | Mean [µs] | SD [µs] | Min [µs] | Max [µs] |
| --- | --- | --- | --- | --- | --- | --- | --- |
| filter one sample | ARM | raw | 100 | 0.12 | 0.03 | 0.09 | 0.31 |
| filter one sample | ARM | fir | 100 | 2.32 | 0.10 | 2.29 | 3.27 |
| filter one sample | ARM | iir | 100 | 1.13 | 0.04 | 1.09 | 1.28 |
| inference | CNN | raw | 100 | 55.82 | 0.18 | 55.61 | 56.03 |
| inference | SNN | raw | 100 | 210.34 | 0.04 | 210.27 | 210.47 |
| inference | CNN | fir | 100 | 55.93 | 0.11 | 55.59 | 56.02 |
| inference | SNN | fir | 100 | 210.32 | 0.03 | 210.27 | 210.44 |
| inference | CNN | iir | 100 | 55.95 | 0.07 | 55.61 | 56.02 |
| inference | SNN | iir | 100 | 210.32 | 0.03 | 210.26 | 210.43 |
| inference on ARM | CNN | raw | 100 | 1279.08 | 1.44 | 1277.29 | 1288.05 |
| inference on ARM | SNN | raw | 100 | 4586.00 | 0.84 | 4582.29 | 4589.57 |
| inference on ARM | CNN | fir | 100 | 1277.31 | 1.27 | 1275.15 | 1284.70 |
| inference on ARM | SNN | fir | 100 | 4611.11 | 0.91 | 4608.59 | 4619.66 |
| inference on ARM | CNN | iir | 100 | 1278.35 | 1.15 | 1276.73 | 1286.01 |
| inference on ARM | SNN | iir | 100 | 4585.36 | 21.55 | 4562.50 | 4615.78 |
| load weights | CNN | raw | 100 | 40.03 | 0.22 | 39.70 | 40.59 |
| load weights | SNN | raw | 100 | 41.75 | 0.16 | 41.38 | 41.85 |
| load weights | CNN | fir | 100 | 40.04 | 0.21 | 39.70 | 40.57 |
| load weights | SNN | fir | 100 | 41.81 | 0.08 | 41.38 | 41.85 |
| load weights | CNN | iir | 100 | 40.03 | 0.20 | 39.69 | 40.58 |
| load weights | SNN | iir | 100 | 41.81 | 0.10 | 41.41 | 41.97 |
| prepare window | ARM | raw | 100 | 41.69 | 0.07 | 41.62 | 41.99 |
| prepare window | ARM | fir | 100 | 41.70 | 0.11 | 41.63 | 42.51 |
| prepare window | ARM | iir | 100 | 41.61 | 0.47 | 37.80 | 41.82 |
| transfer window | CNN | raw | 100 | 10.78 | 0.32 | 10.69 | 13.84 |
| transfer window | SNN | raw | 100 | 10.76 | 0.11 | 10.69 | 11.18 |
| transfer window | CNN | fir | 100 | 10.79 | 0.33 | 10.69 | 13.85 |
| transfer window | SNN | fir | 100 | 10.75 | 0.11 | 10.69 | 11.17 |
| transfer window | CNN | iir | 100 | 10.78 | 0.32 | 10.69 | 13.84 |
| transfer window | SNN | iir | 100 | 10.74 | 0.08 | 10.70 | 11.15 |
