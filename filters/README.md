# Filters

- `design/`: scripts that design the FIR and IIR filters and plot their responses.
- `coefficients/`: exported floating-point and fixed-point coefficients.
- `verification/`: test vectors and fixed-point versus floating-point checks,
  including overflow and IIR stability.

Choose the specifications using training and validation data only. Filters must
be causal, run before normalization, and reset state between recordings.
The deployed versions live in `hardware/` or `software/`, depending on whether
they run in PL or PS.
