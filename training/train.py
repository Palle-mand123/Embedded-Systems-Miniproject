"""Trains the six configurations: CNN and SNN, each on raw, FIR and IIR data.

    python3 training/train.py --sweep     # first choose the SNN spike threshold
    python3 training/train.py             # then train all six, three seeds each

Every configuration uses the same recordings, windows, augmentation, loss,
optimizer and number of epochs. The best epoch and seed are chosen by validation
loss. The test recordings are never opened here; see evaluate.py.
"""
import argparse
import copy
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import torch  # noqa: E402

from cnn.cnn_model import Cnn  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402
from snn.snn_model import Snn  # noqa: E402

SWEEP = (0.05, 0.1, 0.2, 0.3, 0.5, 0.8)


def threshold_int(cfg):
    return max(1, round(cfg["snn"]["threshold"] * (1 << ds.INPUT_FRAC)))


def network_input(kind, x_int, cfg):
    """Tensor for one network from the shared integer input."""
    if kind == "cnn":
        return torch.from_numpy(x_int / float(1 << ds.INPUT_FRAC)).float()
    return torch.from_numpy(ds.encode(x_int, threshold_int(cfg))).float()


def predict(model, x, batch=256):
    model.eval()
    with torch.no_grad():
        parts = [model(x[i:i + batch]) for i in range(0, len(x), batch)]
    spikes = None if parts[0][1] is None else torch.cat([p[1] for p in parts])
    return torch.cat([p[0] for p in parts]), spikes


def train_one(job):
    kind, filter_name, seed, cfg, raw_dir, split = job
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    started = time.time()
    parts = ds.load_split(raw_dir, split)
    train = ds.Filtered(parts["train"], filter_name, cfg)
    norm = ds.fit_normalization(train.windows()[0])
    val_w, val_y, _ = ds.Filtered(parts["val"], filter_name, cfg).windows()
    val_x, val_y = network_input(kind, ds.normalize(val_w, norm), cfg), torch.from_numpy(val_y)

    model = (Cnn if kind == "cnn" else Snn)(cfg)
    copies = cfg["max_start"] // cfg["stride"] + 1      # as many windows per epoch as without augmentation
    y = torch.from_numpy(np.tile(train.y, copies))
    steps = cfg["epochs"] * -(-len(y) // cfg["batch"])
    opt = torch.optim.AdamW(model.parameters(), lr=cfg[kind]["lr"], weight_decay=cfg["weight_decay"])
    schedule = torch.optim.lr_scheduler.OneCycleLR(opt, cfg[kind]["lr"], total_steps=steps)
    loss_fn = torch.nn.CrossEntropyLoss()
    best, history = None, []
    for epoch in range(cfg["epochs"]):
        x_int = np.concatenate([ds.normalize(np.round(train.augmented(rng)), norm) for _ in range(copies)])
        x = network_input(kind, x_int, cfg)
        model.train()
        total = 0.0
        for idx in torch.randperm(len(y)).split(cfg["batch"]):
            scores, spikes = model(x[idx])
            loss = loss_fn(scores, y[idx])
            total += loss.item() * len(idx)
            if spikes is not None:
                loss = loss + cfg["snn"]["spike_penalty"] * spikes.sum(1).mean()
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            schedule.step()
        scores, spikes = predict(model, val_x)
        row = {"epoch": epoch + 1, "train_loss": round(total / len(y), 4),
               "val_loss": round(loss_fn(scores, val_y).item(), 4),
               "val_accuracy": round((scores.argmax(1) == val_y).float().mean().item(), 4)}
        if spikes is not None:
            row["hidden_spikes"] = round(spikes.sum(1).mean().item(), 1)
        history.append(row)
        if best is None or row["val_loss"] < best["val_loss"]:
            best = dict(row, state=copy.deepcopy(model.state_dict()))
    state = best.pop("state")
    result = {"model": kind, "filter": filter_name, "seed": seed, "best": best, "normalization": norm,
              "parameters": sum(p.numel() for p in model.parameters()), "seconds": round(time.time() - started, 1),
              "config": cfg, "history": history}
    if kind == "snn":
        result["input_spikes"] = round(val_x.sum((1, 2)).mean().item(), 1)
    return result, {k: v.numpy() for k, v in state.items()}


def run(jobs, workers):
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        for done, (result, state) in enumerate(pool.map(train_one, jobs), 1):
            b = result["best"]
            spikes = f", {result['input_spikes']:.0f} input spikes" if "input_spikes" in result else ""
            print(f"[{done}/{len(jobs)}] {result['model'].upper()} {result['filter']:3s} seed {result['seed']}"
                  + (f" threshold {result['config']['snn']['threshold']:g}" if result["model"] == "snn" else "")
                  + f": validation {b['val_accuracy']:.1%}, loss {b['val_loss']:.3f} at epoch {b['epoch']}{spikes}"
                  + f" ({result['seconds']:.0f} s)", flush=True)
            yield result, state


def sweep(cfg, a):
    """Accuracy against number of spikes. Per filter, the largest threshold whose validation
    accuracy is within one point of the best is used: fewer spikes at practically equal accuracy."""
    jobs = []
    for f in a.filters:
        for threshold in SWEEP:
            c = copy.deepcopy(cfg)
            c["snn"]["threshold"] = threshold
            jobs.append(("snn", f, cfg["seeds"][0], c, a.raw, a.split))
    rows, chosen = [], {}
    for r, _ in run(jobs, a.workers):
        rows.append({"filter": r["filter"], "threshold": r["config"]["snn"]["threshold"], "input_spikes": r["input_spikes"], **r["best"]})
    for f in a.filters:
        mine = [r for r in rows if r["filter"] == f]
        top = max(r["val_accuracy"] for r in mine)
        chosen[f] = max(r["threshold"] for r in mine if r["val_accuracy"] >= top - 0.01)
    write(a.out / "results" / "logs" / "threshold_sweep.json", rows)
    write(a.out / "training" / "configs" / "thresholds.json", chosen)
    print("chosen thresholds:", chosen)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--models", nargs="+", choices=("cnn", "snn"), default=("cnn", "snn"))
    p.add_argument("--filters", nargs="+", choices=ds.FILTERS, default=ds.FILTERS)
    p.add_argument("--raw", type=Path, default=ds.RAW_DIR)
    p.add_argument("--split", type=Path, default=ds.SPLIT)
    p.add_argument("--out", type=Path, default=ds.ROOT, help="folder that holds training/ and results/")
    p.add_argument("--set", nargs="*", metavar="KEY=VALUE", help="for example epochs=5")
    p.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 1)))
    a = p.parse_args()
    cfg = ds.load_config(a.set)
    if a.sweep:
        return sweep(cfg, a)

    path = a.out / "training" / "configs" / "thresholds.json"
    thresholds = json.loads(path.read_text()) if path.exists() else {}
    if "snn" in a.models and not thresholds:
        print(f"No sweep yet: the SNN uses threshold {cfg['snn']['threshold']}")
    jobs = []
    for kind in a.models:
        for f in a.filters:
            c = copy.deepcopy(cfg)
            c["snn"]["threshold"] = thresholds.get(f, cfg["snn"]["threshold"])
            jobs += [(kind, f, seed, c, a.raw, a.split) for seed in cfg["seeds"]]
    runs = {}
    for result, state in run(jobs, a.workers):
        runs.setdefault((result["model"], result["filter"]), []).append((result, state))
    print()
    for (kind, f), group in runs.items():
        accuracy = [r["best"]["val_accuracy"] for r, _ in group]
        folder = a.out / "training" / "weights" / f"{kind}_{f}"
        best = min(range(len(group)), key=lambda i: group[i][0]["best"]["val_loss"])
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("seed*.npz"):
            old.unlink()
        for r, state in group:
            np.savez(folder / f"seed{r['seed']}.npz", **state)
        r = group[best][0]
        write(folder / "info.json", {
            "model": kind, "filter": f, "parameters": r["parameters"], "normalization": r["normalization"],
            "chosen_seed": r["seed"], "config": r["config"],
            "seeds": {g["seed"]: {**g["best"], "seconds": g["seconds"]} for g, _ in group}})
        write(a.out / "results" / "logs" / f"training_{kind}_{f}.json", {g["seed"]: g["history"] for g, _ in group})
        print(f"{kind.upper()} {f:3s}: validation {np.mean(accuracy):.1%} (from {min(accuracy):.1%} to {max(accuracy):.1%} "
              f"over {len(group)} seeds), using seed {r['seed']}")


if __name__ == "__main__":
    main()
