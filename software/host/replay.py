"""Sends recordings to the board and compares it with the software reference.

    python3 software/host/replay.py --port /dev/ttyUSB1 --part val

The board runs every recording through all three filters and both networks, on the same five
windows as training/evaluate.py. Filtered samples, scores and spike counts must be exactly
those of the Python reference. Writes results/logs/board_<part>.csv with every window, and
results/board_<part>.md and .json with accuracy, agreement, confusion matrices and times.

Use --part test only once, at the end, like evaluate.py. --files takes any recordings.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

import board as b

STEPS = (("prepare_ns", "normalize and window (ARM)"), ("transfer_ns", "transfer (ARM to PL)"), ("inference_ns", "inference (PL)"))


def summarize(rows):
    out = []
    for m in b.MODELS:
        for f in b.ds.FILTERS:
            mine = [r for r in rows if r["model"] == m and r["filter"] == f]
            c = np.zeros((len(b.ds.LABELS),) * 2, int)
            for r in mine:
                c[b.ds.LABELS.index(r["label"]), b.ds.LABELS.index(r["gesture"])] += 1
            times = {}
            for key, _ in STEPS:
                v = np.array([r[key] for r in mine]) / 1000
                times[key[:-3] + "_us"] = {"runs": len(v), "mean": round(v.mean(), 2), "sd": round(v.std(ddof=1), 2) if len(v) > 1 else 0,
                                           "min": round(v.min(), 2), "max": round(v.max(), 2)}
            out.append({"model": m, "filter": f, "windows": len(mine), "accuracy": round(c.trace() / c.sum(), 4),
                        "same_prediction": round(np.mean([r["same_prediction"] for r in mine]), 4),
                        "same_scores": round(np.mean([r["same_scores"] for r in mine]), 4),
                        "precision": dict(zip(b.ds.LABELS, (c.diagonal() / np.maximum(c.sum(axis=0), 1)).round(4).tolist())),
                        "recall": dict(zip(b.ds.LABELS, (c.diagonal() / np.maximum(c.sum(axis=1), 1)).round(4).tolist())),
                        "confusion": c.tolist(), "spikes": [round(float(np.mean([r[k] for r in mine])), 1) for k in ("spikes_in", "spikes_1", "spikes_2")],
                        "times": times})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="/dev/ttyUSB1")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--part", choices=("train", "val", "test"))
    what.add_argument("--files", nargs="+", type=Path, help="recordings, or folders with recordings")
    p.add_argument("--raw", type=Path, default=b.ds.RAW_DIR)
    p.add_argument("--split", type=Path, default=b.ds.SPLIT)
    p.add_argument("--out", type=Path, default=b.ROOT / "results")
    a = p.parse_args()
    if a.part:
        if not a.split.exists():
            sys.exit(f"FAIL: {a.split} is missing. Make the split first, or use --files")
        recordings, name = b.ds.load_split(a.raw, a.split, (a.part,))[a.part], a.part
    else:
        paths = [q for f in a.files for q in (sorted(f.glob("**/*.csv")) if f.is_dir() else [f])]
        recordings, name = [b.ds.Recording(q) for q in paths], "files"
    short = [r.path.name for r in recordings if len(r.counts) < b.LENGTH]
    if short or not recordings:
        sys.exit(f"FAIL: {len(short)} recordings are shorter than {b.LENGTH} samples" if short else "FAIL: no recordings")

    reference = b.Reference()
    link = b.Board(a.port)
    print("Weights: " + link.version(reference))
    rows, wrong_filter = [], 0
    for n, r in enumerate(recordings, 1):
        counts = r.counts[:b.LENGTH]
        own = reference.filtered(counts)
        expect = reference.expect(own)
        for attempt in range(3):
            lines = link.replay(n, counts)
            errors = [",".join(f[1:]) for f in lines if f[0] == "E"]
            got = [b.result(f) for f in lines if f[0] == "R"]
            hashes = [list(map(int, f[2:])) for f in lines if f[0] == "H"]
            if not errors and len(got) == len(expect) and len(hashes) == 1:
                break
            print(f"  {r.path.name}: {errors[0] if errors else 'lines from the board were damaged'}, sending it again")
        else:
            sys.exit("FAIL: three attempts failed")
        wrong_filter += hashes[0] != [b.fnv(own["fir"]), b.fnv(own["iir"])]
        for g in got:
            e = expect[g["model"], g["filter"], g["start"]]
            g.update(recording=r.path.name, label=r.label, same_scores=b.numbers(g) == e,
                     same_prediction=g["gesture"] == b.ds.LABELS[int(np.argmax(e[:5]))])
            rows.append(g)
        print(f"\r{n} of {len(recordings)} recordings", end="", flush=True)
    print()

    out = summarize(rows)
    (a.out / "logs").mkdir(parents=True, exist_ok=True)
    keys = ["recording", "label", *b.RESULT[3:18], "same_scores", "same_prediction"]
    with open(a.out / "logs" / f"board_{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, keys, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (a.out / f"board_{name}.json").write_text(json.dumps(out, indent=1) + "\n")

    def time(r, key):
        t = r["times"][key]
        return f"{t['mean']:.1f} ± {t['sd']:.1f}"
    text = b.write_table(a.out / f"board_{name}.md", f"Board results on {len(recordings)} recordings ({name})",
                         ["Model", "Filter", "Windows", "Accuracy", "Same prediction as reference", "Exactly the same scores",
                          "Prepare window [µs]", "Transfer [µs]", "Inference [µs]"],
                         [[r["model"], r["filter"], r["windows"], f"{r['accuracy']:.1%}", f"{r['same_prediction']:.1%}", f"{r['same_scores']:.1%}",
                           time(r, "prepare_us"), time(r, "transfer_us"), time(r, "inference_us")] for r in out])
    with open(a.out / f"board_{name}.md", "a") as f:
        f.write(f"\nTimes: mean ± standard deviation. Recordings with wrong filter output: {wrong_filter} of {len(recordings)}.\n")
        for r in out:
            f.write(f"\n## {r['model']}, {r['filter']}\n\n| True \\ predicted | " + " | ".join(b.ds.LABELS) + " | Recall |\n" + "| --- " * 7 + "|\n")
            for l, c in zip(b.ds.LABELS, r["confusion"]):
                f.write(f"| {l} | " + " | ".join(map(str, c)) + f" | {r['recall'][l]:.1%} |\n")
            f.write("| Precision | " + " | ".join(f"{r['precision'][l]:.1%}" for l in b.ds.LABELS) + " | |\n")
    print(text)
    good = wrong_filter == 0 and all(r["same_scores"] for r in rows)
    print(f"\nFilters on the board: {len(recordings) - wrong_filter} of {len(recordings)} recordings exactly as the reference")
    print(("PASSED: the board gives exactly the reference results" if good else "FAILED: the board differs from the reference")
          + f". Details in {a.out / f'board_{name}.md'}")
    sys.exit(not good)


if __name__ == "__main__":
    try:
        main()
    except (b.BoardError, b.serial.SerialException) as e:
        sys.exit(f"FAIL: {e}")
