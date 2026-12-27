"""Checks the integer filters against floating point and writes test vectors.

    python3 filters/verification/verify_fixed_point.py

Checks coefficient rounding, accumulator size, overflow, IIR stability and start-up.
Uses made-up worst-case signals, and the training and validation recordings when
they exist.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "filters"), str(ROOT / "training")]
import fixed_point as fx  # noqa: E402
from preprocessing.dataset import RAW_DIR, SPLIT, load_split  # noqa: E402

FULL = 32767


def float_fir(x, h):
    x = np.asarray(x, float)
    padded = np.vstack([np.repeat(x[:1], len(h) - 1, axis=0), x])
    return signal.lfilter(h, 1, padded, axis=0)[len(h) - 1:]


def float_iir(x, rows):
    x = np.asarray(x, float)
    sos = np.insert(np.asarray(rows), 3, 1.0, axis=1)
    zi = signal.sosfilt_zi(sos)[:, :, None] * x[0]
    return signal.sosfilt(sos, x, axis=0, zi=zi)[0]


def test_signals():
    rng = np.random.default_rng(0)
    n = 600
    impulse = np.zeros(n)
    impulse[50] = FULL
    step = np.where(np.arange(n) < 50, -FULL, FULL)
    noise = rng.integers(-FULL, FULL + 1, n)
    worst = np.sign(rng.normal(size=n)) * FULL
    gravity = np.full(n, -4098) + rng.integers(-4, 5, n)
    return {"impulse": impulse, "full-scale step": step, "full-scale noise": noise,
            "random full-scale square wave": worst, "gravity with noise": gravity}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, default=RAW_DIR)
    p.add_argument("--split", type=Path, default=SPLIT)
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    a = p.parse_args()
    c = fx.load_coefficients()
    h, sections = np.array(c["fir"]["fixed"]), np.array(c["iir"]["fixed"])
    failed = []

    def check(name, ok, text):
        print(f"{'ok  ' if ok else 'FAIL'}  {name}: {text}")
        if not ok:
            failed.append(name)

    check("FIR gain at 0 Hz", h.sum() == 1 << fx.FIR_FRAC, f"{h.sum() / 2**fx.FIR_FRAC:.6f}")
    fir_bits = int(np.ceil(np.log2(np.abs(h).sum() * 32768.0))) + 1
    check("FIR accumulator", fir_bits <= 48, f"needs {fir_bits} bits, a DSP48 has 48")
    radii = [float(np.abs(np.roots([1 << fx.IIR_FRAC, r[3], r[4]])).max()) for r in sections]
    check("IIR stability", max(radii) < 1, f"largest pole radius after rounding {max(radii):.4f}, must be below 1")
    check("IIR gain at 0 Hz", all(r[:3].sum() == (1 << fx.IIR_FRAC) + r[3:].sum() for r in sections), "exactly 1 per section")
    # Bound on every state for any int16 input: input peak times the sum of the impulse
    # response. The start-up state equals a constant input, so this covers it too.
    bound, impulse = 0.0, np.zeros(4000)
    impulse[0] = 1
    y = impulse
    for r in sections / 2**fx.IIR_FRAC:
        y = signal.lfilter(r[:3], [1, *r[3:]], y)
        bound = max(bound, np.abs(y).sum())
    state_bits = int(np.ceil(np.log2(bound * 2.0 ** (15 + fx.STATE_FRAC)))) + 1
    check("IIR state", state_bits <= 25, f"needs {state_bits} bits for any input, a DSP48 input has 25")
    acc_bound = max(np.abs(r).sum() for r in sections) * bound * 2.0 ** (15 + fx.STATE_FRAC)
    acc_bits = int(np.ceil(np.log2(acc_bound))) + 1
    check("IIR accumulator", acc_bits <= 48, f"needs {acc_bits} bits")

    signals = {k: np.column_stack([v, -np.asarray(v)]).astype(np.int64) for k, v in test_signals().items()}
    if a.split.exists():
        parts = load_split(a.raw, a.split)
        for r in parts["train"] + parts["val"]:
            signals[r.path.name] = r.counts
    else:
        print("      no recordings yet, using made-up signals only")
    for name in ("fir", "iir"):
        rounding = full = 0.0
        for x in signals.values():
            fixed = fx.apply(name, x, c)
            same = float_fir(x, h / 2**fx.FIR_FRAC) if name == "fir" else float_iir(x, sections / 2**fx.IIR_FRAC)
            ideal = float_fir(x, c["fir"]["float"]) if name == "fir" else float_iir(x, c["iir"]["float"])
            scale = max(1.0, np.abs(x).max() / FULL)
            rounding = max(rounding, np.abs(fixed - np.clip(same, -32768, 32767)).max())
            full = max(full, np.abs(fixed - np.clip(ideal, -32768, 32767)).max() / max(np.abs(x).max(), 1) / scale)
        check(f"{name.upper()} arithmetic", rounding <= 1.0, f"at most {rounding:.2f} counts from floating point with the same coefficients")
        check(f"{name.upper()} coefficients", full <= 1e-3, f"at most {full * 100:.3f} % of the signal peak from the unrounded design")
    constant = np.full((400, 1), -4098)
    check("start-up", all((fx.apply(n, constant, c) == constant).all() for n in ("fir", "iir")),
          "a constant input comes out unchanged from the first sample")

    x = np.column_stack([v for v in test_signals().values()]).astype(np.int64)[:256]
    rows = np.hstack([x, fx.apply("fir", x, c), fx.apply("iir", x, c)])
    names = [f"{kind}{i}" for kind in ("x", "fir", "iir") for i in range(x.shape[1])]
    a.out.mkdir(parents=True, exist_ok=True)
    np.savetxt(a.out / "filter_vectors.csv", rows, fmt="%d", delimiter=",", header=",".join(names), comments="")
    summary = {"fir_accumulator_bits": fir_bits, "iir_state_bits": state_bits, "iir_accumulator_bits": acc_bits,
               "iir_pole_radii": radii, "signals_checked": len(signals), "failed": failed}
    (a.out / "verification.json").write_text(json.dumps(summary, indent=1) + "\n")
    if failed:
        sys.exit("FAIL: " + ", ".join(failed))
    print("PASS")


if __name__ == "__main__":
    main()
