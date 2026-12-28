"""Puts all six trained networks into the board program.

    python3 training/pack_params.py

Run it after training/train.py. It writes software/board/gesture/network_params.h with, for
each network, the parameter block for the accelerator, the normalization, and two test
windows per gesture with the exact expected scores. The board checks those at start, and the
HLS testbench uses the same file.

New weights therefore need only a new build of the board program, not a new bitstream.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import params  # noqa: E402
import quantize  # noqa: E402
from evaluate import load_model  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402
from train import threshold_int  # noqa: E402

OUT = ds.ROOT / "software" / "board" / "gesture" / "network_params.h"
PER_CLASS = 2


def numbers(values, per_line=16):
    v = [str(int(x)) for x in np.asarray(values).reshape(-1)]
    return "{\n" + ",\n".join(", ".join(v[i:i + per_line]) for i in range(0, len(v), per_line)) + "}"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, default=ds.RAW_DIR)
    p.add_argument("--split", type=Path, default=ds.SPLIT)
    p.add_argument("--trained", type=Path, default=ds.ROOT, help="folder that holds training/weights/")
    p.add_argument("--note", default="final training", help="shown by the board at start")
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    if '"' in a.note or "\\" in a.note:
        sys.exit("FAIL: no quotes or backslashes in the note")

    recordings = ds.load_split(a.raw, a.split, ("val",))["val"]
    labels = np.array([ds.LABELS.index(r.label) for r in recordings])
    chosen = np.concatenate([np.flatnonzero(labels == c)[:PER_CLASS] for c in range(len(ds.LABELS))])
    if len(chosen) != PER_CLASS * len(ds.LABELS):
        sys.exit(f"FAIL: validation needs {PER_CLASS} recordings of every label")

    text = ["// Made by training/pack_params.py, do not edit.", "#ifndef NETWORK_PARAMS_H", "#define NETWORK_PARAMS_H",
            '#include "nn.h"', f'#define PARAMS_NOTE "{a.note}, packed {date.today()}"',
            f"#define TEST_WINDOWS {len(chosen)}",
            "static const unsigned char TEST_LABEL[TEST_WINDOWS] = " + numbers(labels[chosen]) + ";"]
    for f in ds.FILTERS:
        # both networks see the same normalized windows, so they share them
        infos = {}
        for kind in ("cnn", "snn"):
            folder = a.trained / "training" / "weights" / f"{kind}_{f}"
            if not (folder / "info.json").exists():
                sys.exit(f"FAIL: {folder} is missing, run training/train.py first")
            infos[kind] = load_model(folder)
        cfg = infos["cnn"][1]["config"]
        norm = infos["cnn"][1]["normalization"]
        if norm != infos["snn"][1]["normalization"]:
            sys.exit(f"FAIL: the CNN and SNN for {f} have different normalization")
        filtered = ds.Filtered([recordings[i] for i in chosen], f, cfg)
        start = cfg["max_start"] // 2
        x = ds.normalize(filtered.x[:, start:start + cfg["window"]:cfg["decimate"]], norm)
        text += [f"static const short TEST_X_{f.upper()}[TEST_WINDOWS][STEPS][CHANNELS] = " + numbers(x) + ";",
                 f"static const int NORM_MEAN_{f.upper()}[CHANNELS] = " + numbers(norm["mean"]) + ";",
                 f"static const int NORM_GAIN_{f.upper()}[CHANNELS] = " + numbers(norm["gain"]) + ";"]
        for kind, (model, info) in infos.items():
            q = (quantize.quantize_cnn if kind == "cnn" else quantize.quantize_snn)(model)
            threshold = threshold_int(info["config"]) if kind == "snn" else 0
            words = params.pack(q, threshold)
            score, spikes = params.scores(q, threshold, x)
            tag = f"{kind}_{f}".upper()
            text += [f"static const int PARAMS_{tag}[{kind.upper()}_WORDS] = " + numbers(words) + ";",
                     f"static const int EXPECT_{tag}[TEST_WINDOWS][CLASSES + 3] = " + numbers(np.column_stack([score, spikes])) + ";"]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(text + ["#endif", ""]))
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
