"""From CSV files to network input. Used by both models and all three filters.

Order: counts -> filter -> window -> keep every 2nd sample -> normalize.
Filtering runs over a whole recording from its first sample and never continues
into the next recording.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "filters"))
import fixed_point  # noqa: E402

LABELS = ("circle", "square", "triangle", "line", "idle")
CHANNELS = ("ax", "ay", "az", "gx", "gy", "gz")
FILTERS = ("raw", "fir", "iir")
CONFIG = ROOT / "training" / "configs" / "config.json"
THRESHOLDS = ROOT / "training" / "configs" / "thresholds.json"
SPLIT = ROOT / "data" / "splits" / "split.json"
RAW_DIR = ROOT / "data" / "raw"

INPUT_FRAC = 8          # network input: 256 = one standard deviation
INPUT_MAX = 2047        # clipped at about 8 standard deviations
GAIN_FRAC = 16


def load_config(overrides=(), path=CONFIG):
    """overrides: strings such as window=256 or snn.threshold=0.1"""
    cfg = json.loads(Path(path).read_text())
    for item in overrides or ():
        key, _, value = item.partition("=")
        *parents, last = key.split(".")
        node = cfg
        for p in parents:
            node = node[p]
        if last not in node:
            raise KeyError(f"no setting called {key}")
        node[last] = json.loads(value)
    if cfg["window"] % (32 * cfg["decimate"]):
        raise ValueError("window must be a multiple of 32 * decimate")
    return cfg


class Recording:
    def __init__(self, path):
        self.path = Path(path)
        self.label, self.session, self.user, _ = self.path.stem.rsplit("_", 3)
        if self.label not in LABELS:
            raise ValueError(f"{self.path.name}: unknown label {self.label}")
        lines = [s for s in self.path.read_text().splitlines() if s and not s.startswith("#")]
        header = lines[0].split(",")
        table = np.array([s.split(",") for s in lines[1:]], dtype=np.int64)
        seq = table[:, header.index("seq")]
        if np.any(np.diff(seq) != 1):
            raise ValueError(f"{self.path.name}: samples are missing")
        self.t_us = (table[:, header.index("t_us")] - table[0, header.index("t_us")]) % 2**32
        self.counts = table[:, [header.index(c) for c in CHANNELS]]

    @property
    def rate_hz(self):
        return (len(self.t_us) - 1) / (self.t_us[-1] / 1e6)


def load_split(raw_dir=RAW_DIR, split=SPLIT, parts=("train", "val")):
    """{part: [Recording, ...]}. The test part is only loaded when asked for by name."""
    names = json.loads(Path(split).read_text())
    return {p: [Recording(Path(raw_dir) / n) for n in names[p]] for p in parts}


class Filtered:
    """All recordings of one part after one filter, padded to equal length."""

    def __init__(self, recordings, filter_name, cfg):
        coefficients = None if filter_name == "raw" else fixed_point.load_coefficients()
        done = [fixed_point.apply(filter_name, r.counts, coefficients) for r in recordings]
        self.names = [r.path.name for r in recordings]
        self.length = np.array([len(d) for d in done])
        need = cfg["window"] + cfg["max_start"]
        short = [n for n, l in zip(self.names, self.length) if l < need]
        if short:
            raise ValueError(f"{len(short)} recordings are shorter than {need} samples, for example {short[0]}")
        self.x = np.stack([np.pad(d, ((0, self.length.max() - len(d)), (0, 0)), "edge") for d in done])
        self.y = np.array([LABELS.index(r.label) for r in recordings])
        self.cfg = cfg

    def windows(self):
        """(windows, labels, recording index). Starts are 0, stride, ... max_start,
        the same for every class, so every window holds the whole gesture."""
        c = self.cfg
        starts = range(0, c["max_start"] + 1, c["stride"])
        w = np.stack([self.x[:, s:s + c["window"]:c["decimate"]] for s in starts], axis=1)
        n = len(starts)
        return w.reshape(-1, *w.shape[2:]), np.repeat(self.y, n), np.repeat(np.arange(len(self.y)), n)

    def augmented(self, rng):
        """One random window per recording, in counts, for training only."""
        c, a = self.cfg, self.cfg["augment"]
        n = len(self.x)
        steps = c["window"] // c["decimate"]
        start = rng.uniform(0, c["max_start"], n)
        speed = rng.uniform(1 - a["speed"], 1 + a["speed"], n)
        pos = start[:, None] + np.arange(steps) * c["decimate"] * speed[:, None]
        pos = np.minimum(pos, self.length[:, None] - 1.001)
        i = pos.astype(int)
        f = (pos - i)[..., None]
        row = np.arange(n)[:, None]
        w = self.x[row, i] * (1 - f) + self.x[row, i + 1] * f
        mean = w.mean(axis=1, keepdims=True)
        w = mean + (w - mean) * rng.uniform(1 - a["scale"], 1 + a["scale"], (n, 1, 1))
        r = random_rotations(n, a["rotation_deg"], rng)
        return np.concatenate([w[..., :3] @ r, w[..., 3:] @ r], axis=-1)


def random_rotations(n, max_deg, rng):
    """Small rotations about random axes: the board is never held at exactly the same angle."""
    axis = rng.normal(size=(n, 3))
    axis /= np.linalg.norm(axis, axis=1, keepdims=True)
    angle = np.radians(rng.uniform(0, max_deg, n))[:, None, None]
    k = np.zeros((n, 3, 3))
    k[:, 0, 1], k[:, 0, 2], k[:, 1, 2] = -axis[:, 2], axis[:, 1], -axis[:, 0]
    k -= k.transpose(0, 2, 1)
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * (k @ k)


def fit_normalization(train_windows):
    """Integer mean and gain per channel, from training windows only."""
    flat = train_windows.reshape(-1, len(CHANNELS)).astype(float)
    std = np.maximum(flat.std(axis=0), 1.0)
    return {"mean": np.round(flat.mean(axis=0)).astype(int).tolist(),
            "gain": np.round((1 << (INPUT_FRAC + GAIN_FRAC)) / std).astype(int).tolist()}


def normalize(windows, norm):
    """Integer network input, computed exactly as on the board."""
    x = (np.asarray(windows, np.int64) - np.array(norm["mean"])) * np.array(norm["gain"])
    return np.clip((x + (1 << (GAIN_FRAC - 1))) >> GAIN_FRAC, -INPUT_MAX, INPUT_MAX)


def encode(x, threshold):
    """Signed threshold (send-on-delta) encoding of integer input (N, T, 6).

    Each channel remembers a reference, starting at the first sample. When the
    input is at least one threshold above it, the ON line spikes and the reference
    moves up one threshold; below it, the OFF line spikes and it moves down.
    Returns (N, T, 12): six ON lines, then six OFF lines.
    """
    x = np.asarray(x, np.int64)
    ref = x[:, 0].copy()
    out = np.zeros((x.shape[0], x.shape[1], 2 * x.shape[2]), np.uint8)
    c = x.shape[2]
    for t in range(x.shape[1]):
        on, off = x[:, t] - ref >= threshold, ref - x[:, t] >= threshold
        out[:, t, :c], out[:, t, c:] = on, off
        ref += threshold * (on.astype(np.int64) - off)
    return out
