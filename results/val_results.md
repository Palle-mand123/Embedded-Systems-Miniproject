# Results on the val recordings

Integer networks, as computed on the board. Interval: 95 %, redrawing whole recordings.

| Model | Filter | Window accuracy | Interval | Recording accuracy | Idle false detections | Agreement with float | Operations per window |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 100.0% | 100.0% to 100.0% | 100.0% | 0.0% | 100.0% | 104,560 multiplications |
| CNN | fir | 100.0% | 100.0% to 100.0% | 100.0% | 0.0% | 100.0% | 104,560 multiplications |
| CNN | iir | 100.0% | 100.0% to 100.0% | 100.0% | 0.0% | 100.0% | 104,560 multiplications |
| SNN | raw | 100.0% | 100.0% to 100.0% | 100.0% | 0.0% | 100.0% | 52,198 additions + 16,160 neuron updates |
| SNN | fir | 100.0% | 100.0% to 100.0% | 100.0% | 0.0% | 100.0% | 68,607 additions + 16,160 neuron updates |
| SNN | iir | 98.5% | 96.5% to 100.0% | 100.0% | 0.0% | 100.0% | 40,785 additions + 16,160 neuron updates |

## Precision per class

| Model | Filter | circle | square | triangle | line | idle |
| --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| CNN | fir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| CNN | iir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | raw | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | fir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | iir | 97.6% | 97.5% | 97.4% | 100.0% | 100.0% |

## Recall per class

| Model | Filter | circle | square | triangle | line | idle |
| --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| CNN | fir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| CNN | iir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | raw | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | fir | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| SNN | iir | 100.0% | 97.5% | 95.0% | 100.0% | 100.0% |
