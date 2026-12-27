"""Made-up recordings, only to test that the code runs. Never use them for results.

    python3 training/tests/synthetic.py /tmp/fake_raw

The board moves along each shape in a vertical plane, with random size, speed, start,
tilt and noise. Real hands are far less regular.
"""
import sys
from pathlib import Path

import numpy as np

LABELS = ("circle", "square", "triangle", "line", "idle")
FS = 99.2


def outline(label, u):
    """Position on the shape at progress u in 0..1; clockwise from the top (or top left)."""
    if label == "circle":
        return np.sin(2 * np.pi * u) / 2, np.cos(2 * np.pi * u) / 2
    corners = {"square": [(-1, 1), (1, 1), (1, -1), (-1, -1), (-1, 1)],
               "triangle": [(0, 1), (1, -1), (-1, -1), (0, 1)],
               "line": [(-1, 0), (1, 0)]}[label]
    c = np.array(corners) / 2
    k = np.minimum((u * (len(c) - 1)).astype(int), len(c) - 2)
    s = u * (len(c) - 1) - k
    s = s**3 * (10 - 15 * s + 6 * s**2)         # slow down at every corner
    p = c[k] + (c[k + 1] - c[k]) * s[:, None]
    return p[:, 0], p[:, 1]


def recording(label, rng, tilt, n=416):
    t = np.arange(n) / FS
    accel, gyro = np.zeros((n, 3)), np.zeros((n, 3))
    if label != "idle":
        start, length = rng.uniform(0.3, 0.6), rng.uniform(1.7, 2.6) * (0.5 if label == "line" else 1)
        x, y = outline(label, np.clip((t - start) / length, 0, 1))
        smooth = np.hanning(17) / np.hanning(17).sum()
        size = rng.uniform(0.22, 0.38)
        for axis, p in ((1, x), (2, y)):
            p = np.convolve(np.pad(p * size, 8, "edge"), smooth, "valid")
            v = np.gradient(p, 1 / FS)
            accel[:, axis] = np.gradient(v, 1 / FS) / 9.81
            gyro[:, 0 if axis == 1 else 1] += 25 * v
    if label != "idle" or rng.random() < 0.5:   # hand tremor and drift
        for i in range(3):
            f, phase = rng.uniform(0.2, 2.5, 4), rng.uniform(0, 6.3, 4)
            wave = np.sin(2 * np.pi * f * t[:, None] + phase).sum(axis=1)
            accel[:, i] += 0.012 * wave
            gyro[:, i] += 1.2 * wave
    a = np.radians(tilt + rng.normal(0, 4))
    turn = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    accel = (accel + [0, 0, -1]) @ turn
    accel += rng.normal(0, 0.01 if label != "idle" else 0.002, accel.shape)
    gyro += rng.normal(0, 0.3, gyro.shape)
    return np.round(np.hstack([accel / 0.000244, gyro / 0.035])).astype(int)


def make(folder, count=20, sessions=("s1", "s2", "s3"), n=416, seed=0):
    rng = np.random.default_rng(seed)
    for session in sessions:
        tilt = rng.normal(0, 5)
        (Path(folder) / session).mkdir(parents=True, exist_ok=True)
        for label in LABELS:
            for i in range(count):
                counts = recording(label, rng, tilt, n)
                rows = [f"{k},{round(k * 1e6 / FS)},{','.join(map(str, r))},900" for k, r in enumerate(counts)]
                (Path(folder) / session / f"{label}_{session}_fake_{i + 1:03d}.csv").write_text(
                    "# made-up data\nseq,t_us,ax,ay,az,gx,gy,gz,temp\n" + "\n".join(rows) + "\n")


if __name__ == "__main__":
    make(sys.argv[1])
