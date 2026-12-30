# Training

## Run it

Once, from the repository folder:

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r training/requirements.txt
```

Then, after recording:

```
python3 training/make_split.py --test-session s3
python3 filters/design/design_filters.py
python3 filters/verification/verify_fixed_point.py
python3 training/train.py --sweep
python3 training/train.py
python3 training/evaluate.py --part val
python3 training/export_c.py
python3 training/pack_params.py
```

Only when all choices are final: `python3 training/evaluate.py --part test`.

## What it does

| Step | Choice | Why |
| --- | --- | --- |
| Split | `s3` is the test set, 20 % of `s1` and `s2` is validation | Tests on a session the networks never saw. Made before windows are cut |
| Filter | raw, FIR or IIR, over the whole recording | Restarts for every recording |
| Window | 320 samples (3.2 s), starting 0 to 0.4 s after GO in steps of 0.1 s | Holds the whole gesture. Same starts for every class, so no window is picked by hand |
| Downsampling | every 2nd sample, 160 steps | Halves the work. The filters remove what would alias; raw data has no such protection |
| Normalization | mean and standard deviation per channel | From training windows only |
| Augmentation | tilt up to 10°, size and speed ±10 %, start | Training only |

**CNN**, 2,813 parameters: 1-D convolutions along time, depthwise separable as in Lecture 7.

**SNN**, 3,178 parameters: 12 spike lines, 64 and 32 LIF neurons, 5 outputs read from the
mean membrane potential. Each channel gives an ON spike when it has risen by one threshold
and an OFF spike when it has fallen by one. Trained directly with a surrogate gradient as in
Lecture 8, not converted from the CNN. `--sweep` measures accuracy against spike count and
picks the threshold on validation data.

Both use cross-entropy, AdamW, 60 epochs and three seeds. Epoch and seed are chosen by
validation loss. Settings are in `configs/config.json`.

`pack_params.py` puts the six networks into the board program.

**Choices made on validation data**, before the test session was opened:

- Spike threshold: 0.2 for raw, 0.1 for FIR and 0.3 for IIR. The rule is the largest
  threshold within one point of the best validation accuracy.
- Live filter: FIR. Validation does not separate the filters: the chosen CNN and SNN both get
  every FIR window right, and the SNN 98.5 % with IIR. FIR has a constant delay and changes the
  movement less (0.9 to 2.2 % against 3.5 to 7.9 %). It costs 30 ms more delay than IIR and
  about 1.2 µs more ARM time per sample.

## Folders

- `preprocessing/`: windows, normalization, augmentation and spike encoding, shared by both.
- `cnn/`, `snn/`: the two models.
- `quantize.py`: integer versions of both, the reference for the hardware.
- `params.py`: the weights in the layout that the accelerators read.
- `weights/<model>_<filter>/`: trained weights, `weights.h` and `vectors.h` for HLS.
- `tests/`: `python3 -m pytest training/tests`. `tests/reference.c` runs both networks in C
  and compares them with `vectors.h`. The tests use made-up data, never for results.

Both networks take `short x[160][6]` and return `int score[5]`, so the accelerators can
share one interface.

## Results

Accuracy on the test session `s3`, all on the same splits and windows
([details](../results/test_results.md)):

| | Raw | FIR | IIR |
| --- | --- | --- | --- |
| CNN | 95.8 % | 98.6 % | 98.8 % |
| SNN | 94.4 % | 97.6 % | 98.4 % |
