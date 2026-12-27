"""Designs the FIR and the IIR low-pass filter and compares them.

    python3 filters/design/design_filters.py            # needs data/splits/split.json
    python3 filters/design/design_filters.py --no-data  # design only

Both filters meet the same specification (training/configs/config.json), so the
comparison is fair. Measurements use training and validation recordings only.
Writes filters/coefficients/ and results/figures/filter_*.png.
"""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy import signal  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "filters"), str(ROOT / "training")]
import fixed_point as fx  # noqa: E402
from preprocessing.dataset import CHANNELS, LABELS, load_config, load_split, RAW_DIR, SPLIT  # noqa: E402

SCALE = np.array([0.000244] * 3 + [0.035] * 3)      # counts to g and dps
COLORS = {"raw": "#888888", "fir": "#2a78d6", "iir": "#eb6834"}
GRID = 8192


def design_fir(spec, fs):
    """Shortest odd-length equiripple filter that still meets the spec in Q1.15."""
    fp, fst = spec["passband_hz"], spec["stopband_hz"]
    dp = 10 ** (spec["passband_ripple_db"] / 20) - 1
    ds = 10 ** (-spec["stopband_attenuation_db"] / 20)
    for taps in range(5, 201, 2):
        h = signal.remez(taps, [0, fp, fst, fs / 2], [1, 0], weight=[1 / dp, 1 / ds], fs=fs)
        h /= h.sum()
        q = np.round(h * (1 << fx.FIR_FRAC)).astype(int)
        q[taps // 2] += (1 << fx.FIR_FRAC) - q.sum()        # gravity must pass unchanged
        if meets(lambda w: signal.freqz(q / 2**fx.FIR_FRAC, 1, w, fs=fs)[1], spec, fs):
            return h, q
    raise SystemExit("FAIL: no FIR filter below 200 taps meets the specification")


def design_iir(spec, fs):
    """Lowest-order Butterworth filter that still meets the spec in Q2.14."""
    n, lowest = signal.buttord(spec["passband_hz"], spec["stopband_hz"], spec["passband_ripple_db"],
                               spec["stopband_attenuation_db"], fs=fs)
    for order in range(n, n + 4):
        for cutoff in np.linspace(lowest, spec["stopband_hz"], 40, endpoint=False):
            sos = signal.butter(order, cutoff, output="sos", fs=fs)
            for s in sos:                                   # unity gain at 0 Hz in every section
                s[:3] *= s[3:].sum() / s[:3].sum()
            q = np.round(np.delete(sos, 3, axis=1) * (1 << fx.IIR_FRAC)).astype(int)
            q[:, 1] += (1 << fx.IIR_FRAC) + q[:, 3] + q[:, 4] - q[:, :3].sum(axis=1)
            if meets(lambda w: signal.sosfreqz(to_sos(q), w, fs=fs)[1], spec, fs):
                return sos, q
    raise SystemExit("FAIL: no Butterworth filter meets the specification")


def to_sos(q):
    return np.insert(np.asarray(q, float) / 2**fx.IIR_FRAC, 3, 1.0, axis=1)


def meets(response, spec, fs):
    f = np.linspace(0, fs / 2, GRID)
    db = 20 * np.log10(np.maximum(np.abs(response(f)), 1e-9))
    return (np.all(np.abs(db[f <= spec["passband_hz"]]) <= spec["passband_ripple_db"])
            and np.all(db[f >= spec["stopband_hz"]] <= -spec["stopband_attenuation_db"]))


def responses(fir_q, iir_q, fs):
    """{name: (frequency, gain in dB, group delay in ms)} of the fixed-point filters"""
    f = np.linspace(0, fs / 2, GRID)
    out = {}
    for name, h in (("fir", signal.freqz(fir_q / 2**fx.FIR_FRAC, 1, f, fs=fs)[1]),
                    ("iir", signal.sosfreqz(to_sos(iir_q), f, fs=fs)[1])):
        delay = -np.gradient(np.unwrap(np.angle(h)), f) / (2 * np.pi) * 1000
        out[name] = f, 20 * np.log10(np.maximum(np.abs(h), 1e-6)), delay
    return out


def bandpower(x, fs, low, high):
    f, p = signal.welch(x, fs, nperseg=min(256, len(x)), axis=0, detrend="constant")
    return p[(f >= low) & (f <= high)].sum(axis=0) * (f[1] - f[0])


def measure(recordings, coefficients, spec, fs):
    """Noise, distortion and delay on real recordings. There is no noise-free reference:
    noise is measured above the stopband edge while idle, and distortion is the change of
    the content inside the passband after the best constant delay is removed."""
    moving = [r for r in recordings if r.label != "idle"]
    idle = [r for r in recordings if r.label == "idle"]
    edges = {}
    for label in LABELS[:-1]:
        total = 0
        for r in (r for r in moving if r.label == label):
            f, p = signal.welch(r.counts * SCALE, fs, nperseg=min(256, len(r.counts)), axis=0, detrend="constant")
            total = total + p / p.sum(axis=0)
        share = np.cumsum(total, axis=0) / np.sum(total, axis=0)
        edges[label] = {f"{q}%": [round(float(f[np.argmax(share[:, c] >= q / 100)]), 1) for c in range(6)] for q in (95, 99)}
    result = {"recordings": len(recordings), "energy_below_hz": edges, "filters": {}}
    low = signal.firwin(101, spec["passband_hz"], fs=fs)
    for name in ("fir", "iir"):
        noise, distortion, lags = [], [], []
        for r in idle:
            y = fx.apply(name, r.counts, coefficients)
            top = fs / 2
            noise.append(bandpower(y * SCALE, fs, spec["stopband_hz"], top)
                         / np.maximum(bandpower(r.counts * SCALE, fs, spec["stopband_hz"], top), 1e-12))
        for r in moving:
            y = fx.apply(name, r.counts, coefficients)
            a = signal.filtfilt(low, 1, r.counts * SCALE, axis=0, padlen=150)
            b = signal.filtfilt(low, 1, y * SCALE, axis=0, padlen=150)
            errors = [np.sqrt(np.mean((b[k:] - a[:len(a) - k]) ** 2, axis=0)) / a.std(axis=0) for k in range(40)]
            best = int(np.argmin([e.mean() for e in errors]))
            lags.append(best / fs * 1000)
            distortion.append(errors[best])
        result["filters"][name] = {
            "stopband_noise_change_db": [round(float(v), 1) for v in 10 * np.log10(np.maximum(np.mean(noise, axis=0), 1e-12))],
            "passband_distortion_percent": [round(float(v) * 100, 1) for v in np.mean(distortion, axis=0)],
            "delay_ms": round(float(np.mean(lags)), 1)}
    return result


def plot_response(resp, spec, fs, path):
    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 3.2))
    for name, (f, db, delay) in resp.items():
        a.plot(f, db, color=COLORS[name], label=name.upper())
        keep = f <= spec["stopband_hz"]
        b.plot(f[keep], delay[keep], color=COLORS[name], label=name.upper())
    a.axvspan(0, spec["passband_hz"], color="#000000", alpha=0.05)
    a.axhline(-spec["stopband_attenuation_db"], color="#555555", lw=0.8, ls="--")
    a.axvline(spec["stopband_hz"], color="#555555", lw=0.8, ls="--")
    a.set(xlabel="Frequency (Hz)", ylabel="Gain (dB)", ylim=(-80, 5), xlim=(0, fs / 2))
    b.axvspan(0, spec["passband_hz"], color="#000000", alpha=0.05)
    b.set(xlabel="Frequency (Hz)", ylabel="Group delay (ms)", xlim=(0, spec["stopband_hz"]))
    b.set_ylim(bottom=0)
    a.legend(frameon=False)
    finish(fig, path)


def plot_traces(recording, coefficients, fs, path):
    t = np.arange(len(recording.counts)) / fs
    fig, axes = plt.subplots(2, 1, figsize=(9, 4.6), sharex=True)
    for ax, channel, unit in zip(axes, (2, 4), ("g", "dps")):
        for name in ("raw", "fir", "iir"):
            y = fx.apply(name, recording.counts, coefficients)[:, channel] * SCALE[channel]
            ax.plot(t, y, color=COLORS[name], lw=1.2, label=name.upper() if name != "raw" else "Raw")
        ax.set_ylabel(f"{CHANNELS[channel]} ({unit})")
    axes[0].legend(frameon=False, ncol=3)
    axes[0].set_title(f"{recording.label}, {recording.path.name}", fontsize=9, loc="left")
    axes[1].set_xlabel("Time (s)")
    finish(fig, path)


def finish(fig, path):
    for ax in fig.axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(alpha=0.25, lw=0.6)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200)
    plt.close(fig)


def c_header(fir_q, iir_q):
    rows = ",\n    ".join("{" + ", ".join(map(str, r)) + "}" for r in iir_q.tolist())
    return f"""// Made by filters/design/design_filters.py, do not edit.
#ifndef FILTER_COEFFICIENTS_H
#define FILTER_COEFFICIENTS_H
#define FIR_TAPS {len(fir_q)}
#define FIR_FRAC {fx.FIR_FRAC}
#define IIR_SECTIONS {len(iir_q)}
#define IIR_FRAC {fx.IIR_FRAC}
#define IIR_STATE_FRAC {fx.STATE_FRAC}
static const short FIR_H[FIR_TAPS] = {{{", ".join(map(str, fir_q.tolist()))}}};
// b0, b1, b2, a1, a2 (a0 = 1)
static const short IIR_SOS[IIR_SECTIONS][5] = {{
    {rows}}};
#endif
"""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-data", action="store_true")
    p.add_argument("--raw", type=Path, default=RAW_DIR)
    p.add_argument("--split", type=Path, default=SPLIT)
    p.add_argument("--set", nargs="*", metavar="KEY=VALUE", help="for example filter.passband_hz=10")
    p.add_argument("--out", type=Path, default=ROOT, help="folder that holds filters/ and results/")
    a = p.parse_args()
    cfg = load_config(a.set)
    spec, fs = cfg["filter"], cfg["sample_rate_hz"]
    if spec["stopband_hz"] > fs / 2 / cfg["decimate"]:
        sys.exit("FAIL: the stopband must start below half the rate after decimation")

    h, fir_q = design_fir(spec, fs)
    sos, iir_q = design_iir(spec, fs)
    resp = responses(fir_q, iir_q, fs)
    passband = resp["fir"][0] <= spec["passband_hz"]
    info = {"sample_rate_hz": fs, "specification": spec,
            "fir": {"type": "equiripple, linear phase", "taps": len(fir_q), "format": "Q1.15",
                    "float": h.tolist(), "fixed": fir_q.tolist()},
            "iir": {"type": "Butterworth, second-order sections, direct form I",
                    "order": sum(1 + (row[4] != 0) for row in iir_q.tolist()),
                    "format": "Q2.14", "columns": "b0 b1 b2 a1 a2",
                    "float": np.delete(sos, 3, axis=1).tolist(), "fixed": iir_q.tolist()}}
    info["fir"]["multiplications_per_sample"] = len(fir_q)
    info["iir"]["multiplications_per_sample"] = int(np.count_nonzero(iir_q))
    for name in ("fir", "iir"):
        d = resp[name][2][passband]
        info[name]["group_delay_ms"] = [round(float(d.min()), 1), round(float(d.max()), 1)]
    folder = a.out / "filters" / "coefficients"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "filters.json").write_text(json.dumps(info, indent=1) + "\n")
    (folder / "filter_coefficients.h").write_text(c_header(fir_q, iir_q))
    figures = a.out / "results" / "figures"
    plot_response(resp, spec, fs, figures / "filter_response.png")
    for name in ("fir", "iir"):
        print(f"{name.upper()}: " + (f"{len(fir_q)} taps" if name == "fir" else f"order {info['iir']['order']}")
              + f", {info[name]['multiplications_per_sample']} multiplications per sample, "
              + "delay {} to {} ms in the passband".format(*info[name]["group_delay_ms"]))
    if a.no_data:
        return

    parts = load_split(a.raw, a.split)
    recordings = parts["train"] + parts["val"]
    result = measure(recordings, info, spec, fs)
    logs = a.out / "results" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "filter_measurements.json").write_text(json.dumps(result, indent=1) + "\n")
    print(f"\nMeasured on {len(recordings)} training and validation recordings, channels {' '.join(CHANNELS)}")
    print("Frequency below which 95 % and 99 % of the movement lies (Hz):")
    for label, e in result["energy_below_hz"].items():
        print(f"  {label:9s} 95 %: {e['95%']}   99 %: {e['99%']}")
    for name, m in result["filters"].items():
        print(f"{name.upper()}: noise above {spec['stopband_hz']:g} Hz changed by {m['stopband_noise_change_db']} dB, "
              f"distortion {m['passband_distortion_percent']} %, delay {m['delay_ms']} ms")
    for label in LABELS:
        plot_traces(next(r for r in parts["train"] if r.label == label), info, fs, figures / f"filter_traces_{label}.png")


if __name__ == "__main__":
    main()
