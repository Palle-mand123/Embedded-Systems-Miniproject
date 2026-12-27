"""The two filters exactly as the board must compute them: integers only.

Input and output are int16 sensor counts. These functions make the data the
networks are trained on, so training and deployment use the same numbers, and
they are the reference that the hardware or C version has to match bit for bit.

Every filter starts as if the first sample had been there forever. Gravity is a
constant of about 1 g, and starting from zero would add a large step to it.
"""
import json
from pathlib import Path

import numpy as np

COEFFICIENTS = Path(__file__).resolve().parent / "coefficients" / "filters.json"

FIR_FRAC = 15           # FIR coefficients are Q1.15
IIR_FRAC = 14           # IIR coefficients are Q2.14, because |a1| can be close to 2
STATE_FRAC = 8          # extra fractional bits kept in the IIR state


def load_coefficients(path=COEFFICIENTS):
    return json.loads(Path(path).read_text())


def saturate(x, bits=16):
    return np.clip(x, -(1 << (bits - 1)), (1 << (bits - 1)) - 1)


def round_shift(x, bits):
    return (x + (1 << (bits - 1))) >> bits


def fir(x, h):
    """x: (samples, channels) counts. h: integer coefficients in Q1.15."""
    x, h = np.asarray(x, np.int64), np.asarray(h, np.int64)
    padded = np.vstack([np.repeat(x[:1], len(h) - 1, axis=0), x])
    acc = np.stack([np.convolve(padded[:, c], h, "valid") for c in range(x.shape[1])], axis=1)
    return saturate(round_shift(acc, FIR_FRAC))


def iir(x, sections, track=None):
    """Cascade of second-order sections, direct form I.

    sections: integer rows b0 b1 b2 a1 a2 in Q2.14. Signals between the sections
    keep STATE_FRAC extra bits. track, if given, is a dict that receives the
    largest state and accumulator that occurred.
    """
    signal = np.asarray(x, np.int64) << STATE_FRAC
    largest_state = largest_acc = 0
    for b0, b1, b2, a1, a2 in np.asarray(sections, np.int64):
        x1 = x2 = y1 = y2 = signal[0]
        out = np.empty_like(signal)
        for n, x0 in enumerate(signal):
            acc = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            y0 = round_shift(acc, IIR_FRAC)
            x2, x1, y2, y1 = x1, x0, y1, y0
            out[n] = y0
            if track is not None:
                largest_acc = max(largest_acc, int(np.abs(acc).max()))
        largest_state = max(largest_state, int(np.abs(out).max()))
        signal = out
    if track is not None:
        track.update(state=largest_state, accumulator=largest_acc)
    return saturate(round_shift(signal, STATE_FRAC))


def apply(name, x, coefficients=None):
    """name: raw, fir or iir."""
    if name == "raw":
        return np.asarray(x, np.int64)
    c = coefficients or load_coefficients()
    if name == "fir":
        return fir(x, c["fir"]["fixed"])
    if name == "iir":
        return iir(x, c["iir"]["fixed"])
    raise ValueError(f"unknown filter {name}")
