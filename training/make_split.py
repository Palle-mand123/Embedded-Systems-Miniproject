"""Decides once which recording belongs to train, validation or test.

    python3 training/make_split.py --test-session s3

The test session is kept out completely. From the other sessions, 20 % of the
recordings of every label go to validation. Whole recordings are assigned, so
windows cut later can never end up in two parts.
"""
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocessing.dataset import LABELS, RAW_DIR, SPLIT, Recording  # noqa: E402


def make_split(raw_dir, test_session, val_fraction=0.2, seed=2026):
    groups = defaultdict(list)
    recordings = [Recording(p) for p in sorted(Path(raw_dir).glob("*/*.csv"))]
    for r in recordings:
        groups[r.session, r.label].append(str(r.path.relative_to(raw_dir)))
    split = {"train": [], "val": [], "test": []}
    rng = random.Random(seed)
    for (session, _), names in sorted(groups.items()):
        if session == test_session:
            split["test"] += names
            continue
        rng.shuffle(names)
        n = max(1, round(len(names) * val_fraction))
        split["val"] += sorted(names[:n])
        split["train"] += sorted(names[n:])
    for part, names in split.items():
        missing = set(LABELS) - {Path(n).name.split("_")[0] for n in names}
        if missing:
            raise SystemExit(f"FAIL: {part} has no recordings of {', '.join(sorted(missing))}")
    return split, recordings


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, default=RAW_DIR)
    p.add_argument("--out", type=Path, default=SPLIT)
    p.add_argument("--test-session", default="s3")
    p.add_argument("--force", action="store_true", help="replace an existing split")
    a = p.parse_args()
    if a.out.exists() and not a.force:
        sys.exit(f"{a.out} exists. Results are only comparable on one split; use --force to replace it.")
    split, recordings = make_split(a.raw, a.test_session)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"test_session": a.test_session, **split}, indent=1) + "\n")

    print(f"{'':10s}" + "".join(f"{l:>10s}" for l in LABELS))
    for part in ("train", "val", "test"):
        print(f"{part:10s}" + "".join(f"{sum(Path(n).name.startswith(l + '_') for n in split[part]):10d}" for l in LABELS))
    rates = [r.rate_hz for r in recordings]
    lengths = [len(r.counts) for r in recordings]
    print(f"sampling rate {np.mean(rates):.2f} Hz (from {min(rates):.2f} to {max(rates):.2f}), "
          f"{min(lengths)} to {max(lengths)} samples per recording")


if __name__ == "__main__":
    main()
