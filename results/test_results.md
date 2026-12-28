# Results on the test recordings

Integer networks, as computed on the board. Interval: 95 %, redrawing whole recordings.

| Model | Filter | Window accuracy | Interval | Recording accuracy | Idle false detections | Agreement with float | Operations per window |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 95.8% | 92.8% to 98.4% | 98.0% | 6.0% | 100.0% | 104,560 multiplications |
| CNN | fir | 98.6% | 96.2% to 100.0% | 99.0% | 5.0% | 100.0% | 104,560 multiplications |
| CNN | iir | 98.8% | 96.6% to 100.0% | 99.0% | 5.0% | 100.0% | 104,560 multiplications |
| SNN | raw | 94.4% | 89.8% to 98.2% | 95.0% | 0.0% | 100.0% | 48,781 additions + 16,160 neuron updates |
| SNN | fir | 97.6% | 95.0% to 99.4% | 99.0% | 0.0% | 100.0% | 60,513 additions + 16,160 neuron updates |
| SNN | iir | 98.4% | 96.4% to 100.0% | 98.0% | 0.0% | 99.8% | 40,900 additions + 16,160 neuron updates |

## Precision per class

| Model | Filter | circle | square | triangle | line | idle |
| --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 95.2% | 90.9% | 100.0% | 94.3% | 100.0% |
| CNN | fir | 100.0% | 100.0% | 100.0% | 94.3% | 99.0% |
| CNN | iir | 100.0% | 100.0% | 99.0% | 95.2% | 100.0% |
| SNN | raw | 100.0% | 81.3% | 93.9% | 100.0% | 100.0% |
| SNN | fir | 100.0% | 94.3% | 95.0% | 100.0% | 99.0% |
| SNN | iir | 100.0% | 92.6% | 100.0% | 100.0% | 100.0% |

## Recall per class

| Model | Filter | circle | square | triangle | line | idle |
| --- | --- | --- | --- | --- | --- | --- |
| CNN | raw | 100.0% | 100.0% | 85.0% | 100.0% | 94.0% |
| CNN | fir | 99.0% | 100.0% | 100.0% | 99.0% | 95.0% |
| CNN | iir | 99.0% | 100.0% | 100.0% | 100.0% | 95.0% |
| SNN | raw | 95.0% | 100.0% | 77.0% | 100.0% | 100.0% |
| SNN | fir | 95.0% | 100.0% | 94.0% | 99.0% | 100.0% |
| SNN | iir | 100.0% | 100.0% | 92.0% | 100.0% | 100.0% |
