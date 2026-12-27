"""Integer versions of both networks: the reference for the HLS code.

Only integer additions, multiplications and shifts are used, so an HLS C
simulation has to give exactly the same scores.

Weights are int16. Each layer keeps as many fractional bits F (at most 12) as fit
its largest weight. Network input and CNN activations have 8 fractional bits.

CNN layer:  acc = sum(w * x) + b            b has F + 8 fractional bits
            y   = clip((acc + 2^(F-1)) >> F, 0, 32767)
            average of two: (p + q + 1) >> 1.  Scores are the last acc.
SNN layer:  u = ((beta * mem) >> 10) + sum of the weights whose input spiked + b
            spike = u >= 2^F,  mem = u - spike * 2^F
            output layer: no spike, score = sum of mem over time.
"""
import numpy as np

ACT = 8
BETA_FRAC = 10
MAX_FRAC = 12


def _frac(*arrays):
    peak = max(np.abs(a).max() for a in arrays)
    return next(f for f in range(MAX_FRAC, -1, -1) if peak * 2**f <= 32767)


def _q(a, f):
    return np.round(np.asarray(a, float) * 2.0**f).astype(np.int64)


def quantize_cnn(model):
    """Folds batch normalization into the convolutions, then rounds."""
    layers = []
    for seq in model.layers:
        c, bn = seq[0], seq[1]
        g = (bn.weight / (bn.running_var + bn.eps).sqrt()).detach().double().numpy()
        w = c.weight.detach().double().numpy() * g[:, None, None]
        b = bn.bias.detach().double().numpy() - bn.running_mean.double().numpy() * g
        f = _frac(w)
        layers.append({"w": _q(w, f), "b": _q(b, f + ACT), "frac": f, "groups": c.groups})
    w, b = model.fc.weight.detach().double().numpy(), model.fc.bias.detach().double().numpy()
    f = _frac(w)
    return {"kind": "cnn", "layers": layers, "fc": {"w": _q(w, f), "b": _q(b, f + ACT), "frac": f}}


def quantize_snn(model):
    from snn.snn_model import BETA_MAX
    layers = []
    for fc, beta in zip(model.fc, model.beta):
        w, b = fc.weight.detach().double().numpy(), fc.bias.detach().double().numpy()
        f = _frac(w, b)
        beta = beta.detach().double().numpy().clip(0, BETA_MAX)
        layers.append({"w": _q(w, f), "b": _q(b, f), "beta": _q(beta, BETA_FRAC), "frac": f})
    return {"kind": "snn", "layers": layers}


def _conv(x, layer):
    """x: (N, C, T)"""
    w = layer["w"]
    k = w.shape[2]
    p = np.pad(x, ((0, 0), (0, 0), (k // 2, k // 2)))
    win = np.lib.stride_tricks.sliding_window_view(p, k, axis=2)
    if layer["groups"] == 1:
        acc = np.einsum("nctk,ock->not", win, w, optimize=True)
    else:
        acc = np.einsum("nctk,ck->nct", win, w[:, 0])
    f = layer["frac"]
    acc += layer["b"][:, None]
    half = (1 << f) >> 1
    return np.clip((acc + half) >> f, 0, 32767)


def _max4(x):
    return x.reshape(*x.shape[:2], -1, 4).max(axis=3)


def run_cnn(q, x):
    """x: integer input (N, T, 6). Returns integer scores."""
    x = np.asarray(x, np.int64).transpose(0, 2, 1)
    a, b, c, d, e = q["layers"]
    x = _max4(_conv(x, a))
    x = _max4(_conv(_conv(x, b), c))
    x = _conv(_conv(x, d), e)
    x = (x[..., 0::2] + x[..., 1::2] + 1) >> 1
    return x.reshape(len(x), -1) @ q["fc"]["w"].T + q["fc"]["b"]


def run_snn(q, spikes):
    """spikes: 0/1 (N, T, 12). Returns integer scores and spikes per window and hidden layer."""
    spikes = np.asarray(spikes, np.int64)
    layers = q["layers"]
    mem = [np.zeros((len(spikes), len(l["b"])), np.int64) for l in layers]
    count = np.zeros((len(spikes), len(layers) - 1), np.int64)
    score = np.zeros_like(mem[-1])
    for t in range(spikes.shape[1]):
        s = spikes[:, t]
        for i, l in enumerate(layers):
            u = ((mem[i] * l["beta"]) >> BETA_FRAC) + s @ l["w"].T + l["b"]
            if i == len(layers) - 1:
                mem[i] = u
                score += u
                break
            s = (u >= 1 << l["frac"]).astype(np.int64)
            mem[i] = u - (s << l["frac"])
            count[:, i] += s.sum(axis=1)
    return score, count
