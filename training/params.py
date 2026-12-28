"""The parameter block that the accelerators load from memory. Layout: hardware/nn.h.

One value per 32-bit word: magic, number of words, parameters, sum of all words before it.
Needs only numpy, so the PC replay tools can use it without PyTorch.
"""
import warnings

import numpy as np

import quantize

MAGIC = {"cnn": 0x434E4E31, "snn": 0x534E4E31}
CNN_SHAPES = ((16, 6, 5), (16, 1, 5), (24, 16, 1), (24, 1, 3), (32, 24, 1), (5, 160))
SNN_SHAPES = ((64, 12), (32, 64), (5, 32))
STEPS = 160
INPUT_MAX = 2047


def checksum(words):
    return sum(w & 0xFFFFFFFF for w in words) & 0xFFFFFFFF


def signed(w):
    return w - 2**32 if w >= 2**31 else w


def layers_of(q):
    return q["layers"] + ([q["fc"]] if q["kind"] == "cnn" else [])


def check(q, threshold):
    """The hardware has fixed sizes and widths. Stops if a network does not fit them,
    looking at the largest value that any input could give, not only the recorded ones."""
    shapes = CNN_SHAPES if q["kind"] == "cnn" else SNN_SHAPES
    got = tuple(l["w"].shape for l in layers_of(q))
    if got != shapes:
        raise ValueError(f"the hardware is built for layers {shapes}, but the network has {got}. "
                         "Change hardware/nn.h and training/params.py together")
    for l in layers_of(q):
        if not 0 <= l["frac"] <= 12:
            raise ValueError(f"{l['frac']} fractional bits, the hardware takes 0 to 12")
        if np.abs(l["w"]).max() > 32767 or np.abs(l["b"]).max() >= 2**31:
            raise ValueError("a weight or bias is too large")
    if q["kind"] == "cnn":
        top = np.full(6, float(INPUT_MAX))      # largest value in each channel
        for i, l in enumerate(q["layers"]):
            w = np.abs(l["w"]) if i == 0 else np.maximum(l["w"], 0)      # only the first input can be negative
            w = w.sum(axis=2)
            acc = w[:, 0] * top if l["groups"] > 1 else w @ top
            top = np.clip((acc + l["b"]) / 2.0 ** l["frac"] + 1, 0, 32767)
        w = q["fc"]["w"].reshape(5, 32, 5)
        bound = max((np.maximum(sign * w, 0).sum(axis=2) @ top).max() for sign in (1, -1)) + np.abs(q["fc"]["b"]).max()
    else:
        if not 1 <= threshold <= 2 * INPUT_MAX:
            raise ValueError("bad spike threshold")
        bound = 0
        for i, l in enumerate(q["layers"]):
            if l["beta"].min() < 0 or l["beta"].max() >= 1024:
                raise ValueError("beta must be from 0 to below 1")
            current = np.abs(l["w"]).sum(axis=1) + np.abs(l["b"]) + 1
            grow = np.minimum(1 / (1 - l["beta"] / 1024), STEPS)
            bound = max(bound, ((current + (1 << l["frac"])) * grow).max())
        bound = max(bound, (current * grow).max() * STEPS)
    if bound >= 2**31:
        warnings.warn("an extreme input could overflow the 32-bit scores; compare the board with the reference")


def pack(q, threshold=0):
    """q: from quantize.quantize_cnn or quantize_snn. Returns a list of signed 32-bit words."""
    check(q, threshold)
    body = [] if q["kind"] == "cnn" else [int(threshold)]
    for l in layers_of(q):
        body += [l["frac"], *l["w"].reshape(-1).tolist(), *l["b"].tolist()]
        if q["kind"] == "snn":
            body += l["beta"].tolist()
    words = [MAGIC[q["kind"]], len(body) + 3, *body]
    return words + [signed(checksum(words))]


def unpack(words):
    """The opposite of pack: (q, threshold)"""
    words = [int(w) for w in words]
    kind = {v: k for k, v in MAGIC.items()}[words[0]]
    if words[1] != len(words) or words[-1] & 0xFFFFFFFF != checksum(words[:-1]):
        raise ValueError("damaged parameter block")
    pos = 2

    def take(shape):
        nonlocal pos
        n = int(np.prod(shape))
        pos += n
        return np.array(words[pos - n:pos], np.int64).reshape(shape)

    threshold = int(take(())) if kind == "snn" else 0
    layers = []
    for shape in CNN_SHAPES if kind == "cnn" else SNN_SHAPES:
        l = {"frac": int(take(())), "w": take(shape), "b": take(shape[:1])}
        if kind == "snn":
            l["beta"] = take(shape[:1])
        else:
            l["groups"] = shape[0] if shape[1] == 1 else 1
        layers.append(l)
    if kind == "cnn":
        return {"kind": "cnn", "layers": layers[:-1], "fc": layers[-1]}, 0
    return {"kind": "snn", "layers": layers}, threshold


def scores(q, threshold, x):
    """Software reference for normalized windows (N, 160, 6): scores (N, 5) and spikes
    (N, 3): input, hidden 1, hidden 2. The CNN has none."""
    if q["kind"] == "cnn":
        return quantize.run_cnn(q, x), np.zeros((len(x), 3), np.int64)
    from preprocessing.dataset import encode
    s = encode(x, threshold)
    out, hidden = quantize.run_snn(q, s)
    return out, np.column_stack([s.reshape(len(s), -1).sum(axis=1), hidden])
