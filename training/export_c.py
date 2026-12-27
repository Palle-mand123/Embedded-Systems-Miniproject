"""Writes each trained network as a C header, with test vectors for the HLS testbench.

    python3 training/export_c.py

In every folder training/weights/<model>_<filter>/:
  weights.h   integer weights, normalization and, for the SNN, beta and threshold
  vectors.h   normalized windows from validation data and the exact expected scores

Both models take the same input, short x[STEPS][CHANNELS], and return five int
scores, so the two accelerators can have identical interfaces. The SNN encodes
its spikes from x itself. quantize.py describes the arithmetic.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import quantize  # noqa: E402
from evaluate import integer_scores, load_model  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402
from train import threshold_int  # noqa: E402

PER_CLASS = 4


def array(ctype, name, a):
    a = np.asarray(a)
    limit = {"short": 2**15, "int": 2**31}[ctype]
    if a.size and (a.max() >= limit or a.min() < -limit):
        raise OverflowError(f"{name} does not fit in {ctype}")

    def nest(x):
        return "{" + (", ".join(map(str, x.tolist())) if x.ndim == 1 else ",\n ".join(nest(v) for v in x)) + "}"
    return f"static const {ctype} {name}{''.join(f'[{d}]' for d in a.shape)} = {nest(a)};"


def weights_header(model, info):
    cfg, kind = info["config"], info["model"]
    guard = f"{kind.upper()}_WEIGHTS_H"
    out = [f"// {kind.upper()} trained on {info['filter']} data, seed {info['chosen_seed']}. Made by training/export_c.py, do not edit.",
           f"#ifndef {guard}", f"#define {guard}",
           f"#define STEPS {cfg['window'] // cfg['decimate']}", f"#define CHANNELS {len(ds.CHANNELS)}",
           f"#define CLASSES {len(ds.LABELS)}   // {' '.join(ds.LABELS)}",
           "// x = clip(((count - NORM_MEAN) * NORM_GAIN + 2^(NORM_FRAC - 1)) >> NORM_FRAC, -INPUT_MAX, INPUT_MAX)",
           f"#define NORM_FRAC {ds.GAIN_FRAC}", f"#define INPUT_FRAC {ds.INPUT_FRAC}", f"#define INPUT_MAX {ds.INPUT_MAX}",
           array("int", "NORM_MEAN", info["normalization"]["mean"]), array("int", "NORM_GAIN", info["normalization"]["gain"])]
    if kind == "cnn":
        q = quantize.quantize_cnn(model)
        layers = list(zip(("CONV1", "DW2", "PW2", "DW3", "PW3"), q["layers"])) + [("FC", q["fc"])]
    else:
        q = quantize.quantize_snn(model)
        layers = [(f"FC{i + 1}", l) for i, l in enumerate(q["layers"])]
        out += [f"#define SPIKE_THRESHOLD {threshold_int(cfg)}   // of the encoder, same scale as x", f"#define BETA_FRAC {quantize.BETA_FRAC}"]
    for name, l in layers:
        w = l["w"]
        if w.ndim == 3 and l["groups"] > 1:
            w = w[:, 0]
        elif w.ndim == 3 and w.shape[2] == 1:
            w = w[:, :, 0]
        out += [f"#define {name}_FRAC {l['frac']}", array("short", f"{name}_W", w), array("int", f"{name}_B", l["b"])]
        if "beta" in l:
            out.append(array("short", f"{name}_BETA", l["beta"]))
    return "\n".join(out + ["#endif", ""])


def vectors_header(model, info, recordings):
    w, y, rec = ds.Filtered(recordings, info["filter"], info["config"]).windows()
    first = np.flatnonzero(np.r_[True, rec[1:] != rec[:-1]])     # one window per recording
    keep = np.concatenate([[i for i in first if y[i] == c][:PER_CLASS] for c in range(len(ds.LABELS))]).astype(int)
    x = ds.normalize(w[keep], info["normalization"])
    scores, _, hidden = integer_scores(model, info, x)
    out = ["// Made by training/export_c.py, do not edit.", "#ifndef VECTORS_H", "#define VECTORS_H", f"#define VECTORS {len(keep)}",
           array("short", "VECTOR_LABEL", y[keep]), array("short", "VECTOR_X", x), array("int", "VECTOR_SCORE", scores)]
    if hidden is not None:
        out.append(array("int", "VECTOR_HIDDEN_SPIKES", hidden))
    return "\n".join(out + ["#endif", ""])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, default=ds.RAW_DIR)
    p.add_argument("--split", type=Path, default=ds.SPLIT)
    p.add_argument("--out", type=Path, default=ds.ROOT)
    a = p.parse_args()
    recordings = ds.load_split(a.raw, a.split, ("val",))["val"]
    folders = sorted(f.parent for f in (a.out / "training" / "weights").glob("*/info.json"))
    if not folders:
        sys.exit("FAIL: nothing trained yet")
    for folder in folders:
        model, info = load_model(folder)
        (folder / "weights.h").write_text(weights_header(model, info))
        (folder / "vectors.h").write_text(vectors_header(model, info, recordings))
        print(f"wrote {folder.name}/weights.h and vectors.h")


if __name__ == "__main__":
    main()
