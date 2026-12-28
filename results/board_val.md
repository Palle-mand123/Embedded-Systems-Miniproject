# Board results on 40 recordings (val)

| Model | Filter | Windows | Accuracy | Same prediction as reference | Exactly the same scores | Prepare window [µs] | Transfer [µs] | Inference [µs] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 200 | 100.0% | 100.0% | 100.0% | 40.7 ± 1.8 | 13.9 ± 0.1 | 55.8 ± 0.2 |
| CNN | fir | 200 | 100.0% | 100.0% | 100.0% | 41.3 ± 1.2 | 13.9 ± 0.1 | 55.8 ± 0.2 |
| CNN | iir | 200 | 100.0% | 100.0% | 100.0% | 41.2 ± 1.4 | 13.8 ± 0.1 | 55.8 ± 0.2 |
| SNN | raw | 200 | 100.0% | 100.0% | 100.0% | 40.7 ± 1.8 | 10.8 ± 0.1 | 210.4 ± 0.0 |
| SNN | fir | 200 | 100.0% | 100.0% | 100.0% | 41.3 ± 1.2 | 10.8 ± 0.1 | 210.4 ± 0.0 |
| SNN | iir | 200 | 98.5% | 100.0% | 100.0% | 41.2 ± 1.4 | 10.8 ± 0.1 | 210.4 ± 0.0 |

Times: mean ± standard deviation. Recordings with wrong filter output: 0 of 40.

## CNN, raw

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 40 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 40 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | |

## CNN, fir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 40 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 40 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | |

## CNN, iir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 40 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 40 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | |

## SNN, raw

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 40 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 40 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | |

## SNN, fir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 40 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 40 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | |

## SNN, iir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 40 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 39 | 1 | 0 | 0 | 97.5% |
| triangle | 1 | 1 | 38 | 0 | 0 | 95.0% |
| line | 0 | 0 | 0 | 40 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 40 | 100.0% |
| Precision | 97.6% | 97.5% | 97.4% | 100.0% | 100.0% | |
