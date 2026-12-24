# Training

- `preprocessing/`: filtering, normalization, windowing and spike encoding, shared by both models.
- `cnn/`: CNN model and training code.
- `snn/`: SNN model and training code.
- `configs/`: one configuration per experiment.
- `weights/`: trained weights, and the quantized versions exported to hardware.

Six configurations are needed, all on the same splits and windows:

| | Raw | FIR | IIR |
| --- | --- | --- | --- |
| CNN | | | |
| SNN | | | |
