"""Final comparison on the test session. Run it once, when all choices are made.

    python3 training/evaluate.py --part val     # rehearse on validation data
    python3 training/evaluate.py --part test    # the numbers for the report

Reports the integer networks (what the board computes) and how often they agree
with the floating-point ones. Every window counts, idle included. Writes
results/<part>_results.json and .md and results/figures/confusion_<part>.png.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402

import quantize  # noqa: E402
from cnn.cnn_model import Cnn  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402
from snn.snn_model import Snn  # noqa: E402
from train import network_input, predict, threshold_int, write  # noqa: E402


def load_model(folder, seed=None):
    info = json.loads((folder / "info.json").read_text())
    model = (Cnn if info["model"] == "cnn" else Snn)(info["config"])
    with np.load(folder / f"seed{info['chosen_seed'] if seed is None else seed}.npz") as f:
        model.load_state_dict({k: torch.from_numpy(f[k]) for k in f.files})
    return model.eval(), info


def integer_scores(model, info, x_int):
    if info["model"] == "cnn":
        return quantize.run_cnn(quantize.quantize_cnn(model), x_int), None, None
    spikes = ds.encode(x_int, threshold_int(info["config"]))
    scores, hidden = quantize.run_snn(quantize.quantize_snn(model), spikes)
    return scores, spikes, hidden


def confusion(y, pred):
    m = np.zeros((len(ds.LABELS),) * 2, int)
    np.add.at(m, (y, pred), 1)
    return m


def scores_from(m):
    recall = m.diagonal() / np.maximum(m.sum(axis=1), 1)
    precision = m.diagonal() / np.maximum(m.sum(axis=0), 1)
    return {"accuracy": float(m.trace() / m.sum()),
            "precision": dict(zip(ds.LABELS, precision.round(4).tolist())),
            "recall": dict(zip(ds.LABELS, recall.round(4).tolist())),
            "confusion": m.tolist()}


def recording_interval(correct, recording, rounds=2000):
    """95 % interval of the window accuracy. Whole recordings are redrawn, because
    windows from one recording are nearly copies of each other."""
    per = np.array([correct[recording == r].mean() for r in np.unique(recording)])
    rng = np.random.default_rng(0)
    draws = rng.choice(per, (rounds, len(per))).mean(axis=1)
    return [round(float(v), 4) for v in np.percentile(draws, (2.5, 97.5))]


def cnn_operations(model, info):
    """Multiplications per window."""
    length, total = info["config"]["window"] // info["config"]["decimate"], 0
    for i, layer in enumerate(model.layers):
        total += layer[0].weight.numel() * length
        length //= 4 if i in (0, 2) else 1
    return total + model.fc.weight.numel()


def evaluate(folder, recordings):
    model, info = load_model(folder)
    cfg, kind = info["config"], info["model"]
    w, y, rec = ds.Filtered(recordings, info["filter"], cfg).windows()
    x_int = ds.normalize(w, info["normalization"])
    scores, spikes, hidden = integer_scores(model, info, x_int)
    pred = scores.argmax(axis=1)
    float_scores = predict(model, network_input(kind, x_int, cfg))[0].numpy()
    per_recording = np.stack([scores[rec == r].sum(axis=0) for r in range(len(recordings))])
    y_rec = np.array([ds.LABELS.index(r.label) for r in recordings])
    not_idle = ds.LABELS.index("idle")
    out = {"model": kind, "filter": info["filter"], "windows": len(y), "recordings": len(recordings),
           **scores_from(confusion(y, pred)),
           "accuracy_interval_95": recording_interval(pred == y, rec),
           "recording_accuracy": float((per_recording.argmax(axis=1) == y_rec).mean()),
           "idle_false_detections": float((pred[y == not_idle] != not_idle).mean()),
           "float_accuracy": float((float_scores.argmax(axis=1) == y).mean()),
           "float_integer_agreement": float((float_scores.argmax(axis=1) == pred).mean()),
           "parameters": info["parameters"]}
    seeds = []
    for seed in info["seeds"]:
        m, _ = load_model(folder, seed)
        seeds.append(float((predict(m, network_input(kind, x_int, cfg))[0].numpy().argmax(axis=1) == y).mean()))
    out["float_accuracy_all_seeds"] = seeds
    if kind == "cnn":
        out["multiplications"] = cnn_operations(model, info)
    else:
        sizes = [len(l["b"]) for l in quantize.quantize_snn(model)["layers"]]
        fired = np.column_stack([spikes.reshape(len(spikes), -1).sum(axis=1), hidden]).mean(axis=0)
        steps = spikes.shape[1]
        out.update(threshold=cfg["snn"]["threshold"], time_steps=steps,
                   spikes_per_window=dict(zip(["input", "hidden1", "hidden2"], fired.round(1).tolist())),
                   firing_rate=dict(zip(["input", "hidden1", "hidden2"],
                                        (fired / steps / np.array([spikes.shape[2], *sizes[:-1]])).round(4).tolist())),
                   synaptic_additions=round(float(fired @ np.array(sizes))), neuron_updates=steps * sum(sizes))
    return out


def table(rows, part):
    lines = [f"# Results on the {part} recordings", "",
             "Integer networks, as computed on the board. Interval: 95 %, redrawing whole recordings.", "",
             "| Model | Filter | Window accuracy | Interval | Recording accuracy | Idle false detections | Agreement with float | Operations per window |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        low, high = r["accuracy_interval_95"]
        ops = (f"{r['multiplications']:,} multiplications" if r["model"] == "cnn" else
               f"{r['synaptic_additions']:,} additions + {r['neuron_updates']:,} neuron updates")
        lines.append(f"| {r['model'].upper()} | {r['filter']} | {r['accuracy']:.1%} | {low:.1%} to {high:.1%} | "
                     f"{r['recording_accuracy']:.1%} | {r['idle_false_detections']:.1%} | {r['float_integer_agreement']:.1%} | {ops} |")
    for name in ("precision", "recall"):
        lines += ["", f"## {name.capitalize()} per class", "", "| Model | Filter | " + " | ".join(ds.LABELS) + " |",
                  "| --- " * (2 + len(ds.LABELS)) + "|"]
        lines += [f"| {r['model'].upper()} | {r['filter']} | " + " | ".join(f"{r[name][l]:.1%}" for l in ds.LABELS) + " |"
                  for r in rows]
    return "\n".join(lines) + "\n"


def plot(rows, path):
    fig, axes = plt.subplots(2, 3, figsize=(9, 6.2), squeeze=False)
    for r in rows:
        ax = axes[("cnn", "snn").index(r["model"])][ds.FILTERS.index(r["filter"])]
        m = np.array(r["confusion"])
        share = m / np.maximum(m.sum(axis=1, keepdims=True), 1)
        ax.imshow(share, cmap="Blues", vmin=0, vmax=1)
        for i, j in np.ndindex(*m.shape):
            if m[i, j]:
                ax.text(j, i, m[i, j], ha="center", va="center", fontsize=8, color="white" if share[i, j] > 0.5 else "black")
        ax.set_xticks(range(len(ds.LABELS)), ds.LABELS, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(len(ds.LABELS)), ds.LABELS, fontsize=8)
        ax.set_title(f"{r['model'].upper()}, {r['filter']}: {r['accuracy']:.1%}", fontsize=9)
    fig.supxlabel("Predicted (number of windows)", fontsize=9)
    fig.supylabel("True", fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--part", choices=("val", "test"), required=True)
    p.add_argument("--raw", type=Path, default=ds.RAW_DIR)
    p.add_argument("--split", type=Path, default=ds.SPLIT)
    p.add_argument("--out", type=Path, default=ds.ROOT)
    a = p.parse_args()
    recordings = ds.load_split(a.raw, a.split, (a.part,))[a.part]
    folders = [a.out / "training" / "weights" / f"{k}_{f}" for k in ("cnn", "snn") for f in ds.FILTERS]
    missing = [f.name for f in folders if not (f / "info.json").exists()]
    if missing:
        sys.exit(f"FAIL: not trained yet: {', '.join(missing)}")
    rows = [evaluate(f, recordings) for f in folders]
    write(a.out / "results" / f"{a.part}_results.json", rows)
    text = table(rows, a.part)
    (a.out / "results" / f"{a.part}_results.md").write_text(text)
    plot(rows, a.out / "results" / "figures" / f"confusion_{a.part}.png")
    print(text)


if __name__ == "__main__":
    main()
