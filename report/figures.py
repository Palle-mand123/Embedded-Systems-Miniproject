"""Draws the figures of the report from the repository's own data.

    python3 report/figures.py

Writes report/figures/. Uses training recordings only.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "filters"), str(ROOT / "filters" / "design"), str(ROOT / "training")]
import fixed_point as fx  # noqa: E402
from design_filters import COLORS, SCALE, responses  # noqa: E402
from preprocessing.dataset import RAW_DIR, Recording, load_config  # noqa: E402

OUT = Path(__file__).resolve().parent / "figures"
TRACE = "s2/circle_s2_u1_003.csv"
INK, PL, PS, STORE = "#222222", "#e4eefb", "#fdeede", "#ffffff"
CM = 1 / 2.54
plt.rcParams.update({"font.family": "Liberation Sans", "font.size": 7, "axes.linewidth": 0.6,
                     "svg.fonttype": "none", "pdf.fonttype": 42})


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf")
    plt.close(fig)


def filters():
    c, cfg = fx.load_coefficients(), load_config()
    spec, fs = cfg["filter"], cfg["sample_rate_hz"]
    resp = responses(np.array(c["fir"]["fixed"]), np.array(c["iir"]["fixed"]), fs)
    r = Recording(RAW_DIR / TRACE)
    fig, axes = plt.subplots(1, 4, figsize=(18 * CM, 4.0 * CM), width_ratios=(1, 1, 1.35, 1.35))
    a, b, *traces = axes
    for name, (f, db, delay) in resp.items():
        a.plot(f, db, color=COLORS[name], lw=1.1, label=name.upper())
        keep = f <= spec["passband_hz"]
        b.plot(f[keep], delay[keep], color=COLORS[name], lw=1.1)
    a.axvspan(0, spec["passband_hz"], color="k", alpha=0.06, lw=0)
    a.plot([spec["stopband_hz"], fs / 2], [-spec["stopband_attenuation_db"]] * 2, color="#555555", lw=0.8, ls="--")
    a.set(ylim=(-80, 5), xlim=(0, fs / 2), xlabel="Frequency (Hz)", title="(a) Gain (dB)")
    b.set(ylim=(0, 120), xlim=(0, spec["passband_hz"]), xlabel="Frequency (Hz)", title="(b) Group delay (ms)")
    t = np.arange(len(r.counts)) / fs
    for ax, ch, title in zip(traces, (0, 1), ("(c) Circle, ax (g)", "(d) Circle, ay (g)")):
        for name in ("raw", "fir", "iir"):
            ax.plot(t, fx.apply(name, r.counts, c)[:, ch] * SCALE[ch], color=COLORS[name], lw=0.9,
                    label="Raw" if name == "raw" else name.upper())
        ax.set(xlim=(0, 2.5), xlabel="Time after GO (s)", title=title)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(alpha=0.25, lw=0.5)
        ax.title.set_fontsize(7)
        ax.tick_params(length=2, width=0.6)
    fig.tight_layout(pad=0.4, w_pad=0.8, rect=(0, 0, 0.995, 0.91))
    fig.legend(*traces[0].get_legend_handles_labels(), loc="upper center", ncol=3, frameon=False,
               borderaxespad=0.1, handlelength=1.6)
    save(fig, "filters")


def canvas(w, h):
    fig = plt.figure(figsize=(w * CM, h * CM))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set(xlim=(0, w), ylim=(0, h))
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, text="", fill=STORE, size=6.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.1", fc=fill, ec=INK, lw=0.7))
    lines = text.count("\n") + 1 if text else 0
    top = y + h / 2 + 0.145 * lines
    ax.text(x + w / 2, top, title, ha="center", va="center", fontsize=size, fontweight="bold", color=INK)
    if text:
        ax.text(x + w / 2, top - 0.17, text, ha="center", va="top", fontsize=size - 0.8, color=INK, linespacing=1.15)


def arrow(ax, a, b, text="", at=None, ha="center"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=5.5, lw=0.8, color=INK,
                                 shrinkA=0, shrinkB=0))
    if text:
        x, y = at or ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.16)
        ax.text(x, y, text, ha=ha, va="center", fontsize=5.6, color=INK, linespacing=1.1)


def mark(ax, x, y, n):
    ax.text(x, y, n, ha="center", va="center", fontsize=5.6, color="white", fontweight="bold",
            bbox=dict(boxstyle="circle,pad=0.18", fc="#b3261e", ec="none"))


def wire(ax, *points):
    """Line through all points with an arrow head at the last one"""
    ax.plot(*zip(*points[:-1]), color=INK, lw=0.8, solid_joinstyle="miter")
    arrow(ax, points[-2], points[-1])


def system():
    fig, ax = canvas(18, 5.9)
    for x, y, w, h, fill, label in ((2.4, 3.3, 13.0, 2.5, PL, "PL (FPGA), one 100 MHz clock"),
                                    (2.4, 0.1, 13.0, 2.35, PS, "PS (ARM Cortex-A9, 650 MHz, C++ without operating system)")):
        ax.add_patch(Rectangle((x, y), w, h, fc=fill, ec="#777777", lw=0.6, ls="--"))
        ax.text(x + 0.12, y + h - 0.17 if y > 3 else y + 0.17, label, fontsize=6, va="center", color="#444444")
    box(ax, 0.1, 3.9, 1.5, 1.3, "IMU", "LSM6DSO32\n6 axes")
    box(ax, 2.7, 3.9, 2.2, 1.3, "imu_reader", "VHDL, SPI master\nsequence no. + time")
    box(ax, 5.9, 3.9, 1.9, 1.3, "BRAM ring", "last 128 samples\n8 words each")
    box(ax, 9.1, 3.9, 2.6, 1.3, "CNN accelerator", "HLS, weights and\nwindow in BRAM")
    box(ax, 12.4, 3.9, 2.7, 1.3, "SNN accelerator", "HLS, spike encoder,\nweights, window and\nmembranes in BRAM")
    box(ax, 2.7, 0.75, 1.65, 1.2, "Raw", "unfiltered path")
    box(ax, 4.6, 0.75, 1.8, 1.2, "FIR or IIR", "state in memory,\nreset at GO")
    box(ax, 7.1, 0.75, 1.9, 1.2, "Normalize", "every 2nd sample,\nwindow 160 × 6")
    box(ax, 9.9, 0.75, 1.8, 1.2, "DDR buffer", "480 words,\ncache flushed")
    box(ax, 12.8, 0.75, 2.3, 1.2, "Highest score", "one result line\nper network")
    box(ax, 16.4, 0.75, 1.5, 1.2, "PC", "live, replay,\ntiming")
    arrow(ax, (1.6, 4.55), (2.7, 4.55), "SPI\n1 MHz", (2.0, 4.9))
    arrow(ax, (4.9, 4.55), (5.9, 4.55), "int16", (5.4, 4.72))
    wire(ax, (6.85, 3.9), (6.85, 2.88), (5.5, 2.88), (5.5, 1.95))
    wire(ax, (5.5, 2.88), (3.52, 2.88), (3.52, 1.95))
    ax.text(6.97, 2.88, "AXI GP0, int16", fontsize=5.6, va="center")
    wire(ax, (3.52, 0.75), (3.52, 0.5), (6.75, 0.5), (6.75, 1.05), (7.1, 1.05))
    arrow(ax, (6.4, 1.5), (7.1, 1.5))
    arrow(ax, (9.0, 1.35), (9.9, 1.35), "int16", (9.45, 1.52))
    arrow(ax, (10.6, 1.95), (10.6, 3.9))
    wire(ax, (10.6, 2.88), (12.9, 2.88), (12.9, 3.9))
    ax.text(10.5, 2.88, "AXI HP0", fontsize=5.6, va="center", ha="right")
    wire(ax, (11.4, 3.9), (11.4, 3.55), (14.2, 3.55), (14.2, 1.95))
    ax.plot([14.2, 14.2], [3.9, 3.55], color=INK, lw=0.8)
    ax.text(14.32, 2.88, "5 scores, int32\nAXI GP0", fontsize=5.6, va="center", linespacing=1.1)
    arrow(ax, (15.1, 1.35), (16.4, 1.35), "UART\n115200", (15.87, 1.72))
    for x, y, n in ((6.4, 1.95, "1"), (9.0, 1.95, "2"), (10.6, 2.62, "3"), (9.1, 5.2, "4"), (12.4, 5.2, "4"), (15.75, 1.1, "5")):
        mark(ax, x, y, n)
    save(fig, "system")


def states():
    """State machine of hardware/imu/imu_reader.vhd (s_write and s_readback are drawn as one box)"""
    fig, ax = canvas(8.6, 4.5)
    box(ax, 0.1, 3.4, 1.9, 1.0, "Wait", "20 ms at start,\n100 ms after error")
    box(ax, 3.35, 3.4, 1.9, 1.0, "Check identity", "read WHO_AM_I")
    box(ax, 6.6, 3.4, 1.9, 1.0, "Configure", "write settings,\nread them back")
    box(ax, 6.6, 0.5, 1.9, 1.1, "Poll status", "every 250 µs")
    box(ax, 3.35, 0.5, 1.9, 1.1, "Read sample", "timestamp, then all\naxes in one transfer")
    box(ax, 0.1, 0.5, 1.9, 1.1, "Store in BRAM", "8 words, then\nsample count")
    arrow(ax, (2.0, 3.9), (3.35, 3.9), "time over")
    arrow(ax, (5.25, 3.9), (6.6, 3.9), "0x6C")
    ax.plot([7.1, 7.1, 4.3], [3.4, 2.95, 2.95], color=INK, lw=0.8)
    ax.plot([4.3, 4.3], [3.4, 2.95], color=INK, lw=0.8)
    wire(ax, (4.3, 2.95), (1.5, 2.95), (1.5, 3.4))
    ax.text(2.9, 3.1, "wrong value", ha="center", va="center", fontsize=5.6)
    arrow(ax, (8.1, 3.4), (8.1, 1.6), "settings\ncorrect", (8.0, 2.65), "right")
    wire(ax, (7.0, 1.6), (7.0, 2.2), (0.6, 2.2), (0.6, 3.4))
    ax.text(3.8, 2.36, "no sample for 100 ms", ha="center", va="center", fontsize=5.6)
    arrow(ax, (6.6, 1.05), (5.25, 1.05), "new data")
    arrow(ax, (3.35, 1.05), (2.0, 1.05), "done")
    wire(ax, (1.05, 0.5), (1.05, 0.2), (7.55, 0.2), (7.55, 0.5))
    save(fig, "states")


def flow():
    fig, ax = canvas(8.6, 4.5)
    box(ax, 0.1, 3.4, 1.8, 1.0, "Self test", "10 windows per\nconfiguration")
    box(ax, 3.1, 3.4, 1.8, 1.0, "Idle", "wait for command")
    box(ax, 6.6, 3.4, 1.9, 1.0, "Countdown", "3, 2, 1")
    box(ax, 6.6, 1.75, 1.9, 1.0, "Capture", "filter each new\nsample, 340 in all")
    box(ax, 6.6, 0.1, 1.9, 1.0, "Classify", "normalize, CNN,\nthen SNN")
    box(ax, 0.1, 0.9, 1.8, 1.3, "Replay", "1 recording,\n5 windows, all 6\nconfigurations")
    arrow(ax, (1.9, 3.9), (3.1, 3.9), "done")
    arrow(ax, (4.9, 3.9), (6.6, 3.9), "Enter or BTN0")
    arrow(ax, (7.55, 3.4), (7.55, 2.75), "GO", (7.75, 3.08), "left")
    arrow(ax, (7.55, 1.75), (7.55, 1.1), "complete", (7.7, 1.42), "left")
    wire(ax, (6.6, 2.25), (4.6, 2.25), (4.6, 3.4))
    ax.text(5.65, 2.5, "sample lost or late:\nerror, no result", ha="center", va="center", fontsize=5.6, linespacing=1.1)
    wire(ax, (6.6, 0.6), (4.2, 0.6), (4.2, 3.4))
    ax.text(5.4, 0.77, "two result lines", ha="center", va="center", fontsize=5.6)
    wire(ax, (3.4, 3.4), (3.4, 1.9), (1.9, 1.9))
    ax.text(2.62, 2.07, "data from PC", ha="center", va="center", fontsize=5.6)
    wire(ax, (1.9, 1.2), (3.8, 1.2), (3.8, 3.4))
    ax.text(2.85, 0.92, "30 results, or\nrefused if damaged", ha="center", va="center", fontsize=5.6, linespacing=1.1)
    save(fig, "flow")


def gestures():
    fig, ax = canvas(8.6, 2.0)
    s = np.linspace(0, 1, 60)
    t = np.linspace(-np.pi / 2, 1.5 * np.pi, 60)
    shapes = (("circle", np.cos(t) * 0.55, np.sin(t) * 0.55),
              ("square", np.array([-.5, .5, .5, -.5, -.5]), np.array([-.5, -.5, .5, .5, -.5])),
              ("triangle", np.array([-.6, .6, 0, -.6]), np.array([-.5, -.5, .55, -.5])),
              ("line", s * 1.3 - 0.65, s * 0))
    for i, (name, x, y) in enumerate(shapes):
        cx, cy = 1.0 + 1.75 * i, 1.2
        ax.plot(cx + x, cy + y, color="#2a78d6", lw=1.4, solid_joinstyle="round")
        ax.plot(cx + x[0], cy + y[0], "o", color="#b3261e", ms=4)
        k = {"circle": 8, "line": 30}.get(name, 0)
        mid = (x[k] * .4 + x[k + 1] * .6, y[k] * .4 + y[k + 1] * .6)
        ax.annotate("", (cx + mid[0], cy + mid[1]), (cx + x[k], cy + y[k]),
                    arrowprops=dict(arrowstyle="-|>", color="#2a78d6", lw=1.2, shrinkA=0, shrinkB=0))
        ax.text(cx, 0.25, name, ha="center", fontsize=7)
    ax.text(7.95, 1.2, "no\ngesture", ha="center", va="center", fontsize=7, color="#555555")
    ax.text(7.95, 0.25, "idle", ha="center", fontsize=7)
    save(fig, "gestures")


if __name__ == "__main__":
    filters()
    system()
    states()
    flow()
    gestures()
