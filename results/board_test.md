# Board results on 100 recordings (test)

| Model | Filter | Windows | Accuracy | Same prediction as reference | Exactly the same scores | Prepare window [µs] | Transfer [µs] | Inference [µs] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 500 | 95.8% | 100.0% | 100.0% | 41.0 ± 1.5 | 13.8 ± 0.1 | 55.8 ± 0.2 |
| CNN | fir | 500 | 98.6% | 100.0% | 100.0% | 41.5 ± 1.0 | 13.8 ± 0.1 | 55.8 ± 0.2 |
| CNN | iir | 500 | 98.8% | 100.0% | 100.0% | 41.4 ± 1.1 | 13.9 ± 0.1 | 55.8 ± 0.2 |
| SNN | raw | 500 | 94.4% | 100.0% | 100.0% | 41.0 ± 1.5 | 10.7 ± 0.1 | 210.4 ± 0.0 |
| SNN | fir | 500 | 97.6% | 100.0% | 100.0% | 41.5 ± 1.0 | 10.8 ± 0.1 | 210.4 ± 0.0 |
| SNN | iir | 500 | 98.4% | 100.0% | 100.0% | 41.4 ± 1.1 | 10.8 ± 0.1 | 210.4 ± 0.0 |

Times: mean ± standard deviation. Recordings with wrong filter output: 0 of 100.

## CNN, raw

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 100 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 5 | 10 | 85 | 0 | 0 | 85.0% |
| line | 0 | 0 | 0 | 100 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 6 | 94 | 94.0% |
| Precision | 95.2% | 90.9% | 100.0% | 94.3% | 100.0% | |

## CNN, fir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 99 | 0 | 0 | 1 | 0 | 99.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 100 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 99 | 1 | 99.0% |
| idle | 0 | 0 | 0 | 5 | 95 | 95.0% |
| Precision | 100.0% | 100.0% | 100.0% | 94.3% | 99.0% | |

## CNN, iir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 99 | 0 | 1 | 0 | 0 | 99.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 0 | 100 | 0 | 0 | 100.0% |
| line | 0 | 0 | 0 | 100 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 5 | 95 | 95.0% |
| Precision | 100.0% | 100.0% | 99.0% | 95.2% | 100.0% | |

## SNN, raw

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 95 | 0 | 5 | 0 | 0 | 95.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 23 | 77 | 0 | 0 | 77.0% |
| line | 0 | 0 | 0 | 100 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 100 | 100.0% |
| Precision | 100.0% | 81.3% | 93.9% | 100.0% | 100.0% | |

## SNN, fir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 95 | 0 | 5 | 0 | 0 | 95.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 6 | 94 | 0 | 0 | 94.0% |
| line | 0 | 0 | 0 | 99 | 1 | 99.0% |
| idle | 0 | 0 | 0 | 0 | 100 | 100.0% |
| Precision | 100.0% | 94.3% | 95.0% | 100.0% | 99.0% | |

## SNN, iir

| True \ predicted | circle | square | triangle | line | idle | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| circle | 100 | 0 | 0 | 0 | 0 | 100.0% |
| square | 0 | 100 | 0 | 0 | 0 | 100.0% |
| triangle | 0 | 8 | 92 | 0 | 0 | 92.0% |
| line | 0 | 0 | 0 | 100 | 0 | 100.0% |
| idle | 0 | 0 | 0 | 0 | 100 | 100.0% |
| Precision | 100.0% | 92.6% | 100.0% | 100.0% | 100.0% | |
