"""Compiles the HLS sources with g++ and compares them with the Python reference on random
weights and windows, extreme ones included. Needs numpy and g++, not PyTorch.
"""
import ctypes
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))
import params  # noqa: E402

HW = ROOT / "hardware"


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    out = tmp_path_factory.mktemp("lib") / "nn.so"
    subprocess.run(["g++", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unknown-pragmas", "-shared", "-fPIC", f"-I{HW}",
                    str(HW / "cnn" / "cnn.cpp"), str(HW / "snn" / "snn.cpp"), "-o", str(out)], check=True)
    return ctypes.CDLL(str(out))


def call(lib, kind, cmd, data=()):
    memory = np.zeros(3200, np.int32)
    memory[:len(data)] = data
    result = np.zeros(9, np.int32)
    symbol = {"cnn": "_Z7cnn_topPKiiPi", "snn": "_Z7snn_topPKiiPi"}[kind]
    getattr(lib, symbol)(memory.ctypes.data_as(ctypes.c_void_p), cmd, result.ctypes.data_as(ctypes.c_void_p))
    return result


def random_network(kind, rng, scale):
    layers = []
    for shape in params.CNN_SHAPES if kind == "cnn" else params.SNN_SHAPES:
        f = int(rng.integers(8, 13)) if shape != (5, 160) else 6        # large scores must fit 32 bits
        l = {"frac": f, "w": np.round(rng.normal(0, scale, shape) * 2**f).clip(-32767, 32767).astype(np.int64),
             "b": np.round(rng.normal(0, scale, shape[0]) * 2 ** (f + (8 if kind == "cnn" else 0))).astype(np.int64)}
        if kind == "cnn":
            l["groups"] = shape[0] if shape[1] == 1 else 1
        else:
            l["beta"] = rng.integers(0, 1020, shape[0])
        layers.append(l)
    return ({"kind": "cnn", "layers": layers[:-1], "fc": layers[-1]} if kind == "cnn" else
            {"kind": "snn", "layers": layers})


@pytest.mark.parametrize("kind", ("cnn", "snn"))
@pytest.mark.parametrize("scale", (0.1, 0.4, 1.0))
def test_same_scores_as_the_reference(lib, kind, scale):
    rng = np.random.default_rng(int(scale * 10))
    spiked = 0
    for _ in range(5):
        q, threshold = random_network(kind, rng, scale), int(rng.integers(5, 200)) if kind == "snn" else 0
        words = params.pack(q, threshold)
        back, back_threshold = params.unpack(words)
        assert back_threshold == threshold
        assert call(lib, kind, 0, words)[0] == 0
        x = np.cumsum(rng.normal(0, 60, (6, 160, 6)), axis=1).round().clip(-2047, 2047).astype(np.int64)
        x[4], x[5] = rng.integers(-2047, 2048, (160, 6)), np.where(np.arange(160)[:, None] % 20 < 10, 2047, -2047)
        score, spikes = params.scores(back, threshold, x)
        for i in range(len(x)):
            assert call(lib, kind, 1, x[i].astype("<i2").reshape(-1).view("<i4"))[0] == 0
            result = call(lib, kind, 2)
            assert result.tolist() == [0, *score[i], *spikes[i]]
        spiked += spikes[:, 1:].min(axis=0).sum()
    assert kind == "cnn" or scale < 0.4 or spiked > 0


def test_networks_that_do_not_fit_are_refused():
    q = random_network("snn", np.random.default_rng(0), 0.1)
    q["layers"][0]["w"] = q["layers"][0]["w"][:32]
    with pytest.raises(ValueError, match="built for"):
        params.pack(q, 20)
    q = random_network("cnn", np.random.default_rng(0), 0.1)
    q["fc"]["frac"] = 13
    with pytest.raises(ValueError, match="fractional"):
        params.pack(q)
