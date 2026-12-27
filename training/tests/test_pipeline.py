"""python3 -m pytest training/tests

Uses made-up recordings in a temporary folder, never the dataset.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "training"), str(ROOT / "training" / "tests")]
import quantize  # noqa: E402
import synthetic  # noqa: E402
from cnn.cnn_model import Cnn  # noqa: E402
from make_split import make_split  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402
from snn.snn_model import Snn  # noqa: E402


@pytest.fixture(scope="session")
def work(tmp_path_factory):
    folder = tmp_path_factory.mktemp("work")
    synthetic.make(folder / "raw", count=5)
    split, _ = make_split(folder / "raw", "s3")
    (folder / "split.json").write_text(json.dumps(split))
    return folder


def test_split_keeps_recordings_and_test_session_apart(work):
    split = json.loads((work / "split.json").read_text())
    names = split["train"] + split["val"] + split["test"]
    assert len(names) == len(set(names)) == 75
    assert all(n.startswith("s3/") for n in split["test"])
    assert not any(n.startswith("s3/") for n in split["train"] + split["val"])
    assert [len(split[p]) for p in ("train", "val", "test")] == [40, 10, 25]


def test_filters_are_causal_and_keep_no_state_between_recordings():
    x = np.random.default_rng(0).integers(-5000, 5000, (300, 6))
    changed = x.copy()
    changed[200:] = 0
    for name in ("fir", "iir"):
        a = ds.fixed_point.apply(name, x)
        assert (a[:200] == ds.fixed_point.apply(name, changed)[:200]).all()
        assert (a == ds.fixed_point.apply(name, x)).all()


def test_windows_and_augmentation(work):
    cfg = ds.load_config()
    parts = ds.load_split(work / "raw", work / "split.json")
    data = ds.Filtered(parts["train"], "raw", cfg)
    w, y, rec = data.windows()
    assert w.shape == (200, 160, 6)
    assert (w[1, 0] == parts["train"][0].counts[10]).all() and (y == data.y[rec]).all()
    cfg["augment"] = {"rotation_deg": 0, "scale": 0, "speed": 0}
    cfg["max_start"] = 0
    same = ds.Filtered(parts["train"], "raw", cfg)
    assert np.allclose(same.augmented(np.random.default_rng(0)), same.windows()[0])
    r = ds.random_rotations(50, 10, np.random.default_rng(0))
    assert np.allclose(r @ r.transpose(0, 2, 1), np.eye(3)) and np.allclose(np.linalg.det(r), 1)


def test_encoder_follows_the_signal():
    t = np.arange(160)
    x = np.round(300 * np.sin(t / 15))[None, :, None].repeat(6, axis=2).astype(int)
    spikes = ds.encode(x, 40).astype(int)
    rebuilt = x[:, :1] + 40 * np.cumsum(spikes[..., :6] - spikes[..., 6:], axis=1)
    assert np.abs(rebuilt - x).max() < 40
    assert not (spikes[..., :6] & spikes[..., 6:]).any()


@pytest.mark.parametrize("kind", ["cnn", "snn"])
def test_integer_network_follows_float(kind):
    torch.manual_seed(0)
    cfg = ds.load_config()
    x = np.random.default_rng(0).integers(-600, 600, (32, 160, 6)).cumsum(axis=1) // 8
    x = np.clip(x, -ds.INPUT_MAX, ds.INPUT_MAX)
    if kind == "cnn":
        model = Cnn(cfg)
        model(torch.from_numpy(x / 256.0).float())           # fills the batch normalization statistics
        model.eval()
        q = quantize.quantize_cnn(model)
        scale = 2.0 ** (q["fc"]["frac"] + quantize.ACT)
        a, b = quantize.run_cnn(q, x) / scale, model(torch.from_numpy(x / 256.0).float())[0].detach().numpy()
        assert np.abs(a - b).max() < 0.05
    else:
        model = Snn(cfg).eval()
        with torch.no_grad():
            model.fc[0].weight *= 4
            model.fc[1].weight *= 4
        spikes = ds.encode(x, 51)
        q = quantize.quantize_snn(model)
        a, hidden = quantize.run_snn(q, spikes)
        b, count = model(torch.from_numpy(spikes).float())
        a = a / 2.0 ** q["layers"][-1]["frac"] / 160
        assert hidden.sum() > 0 and np.abs(hidden - count.detach().numpy()).mean() < 0.02 * hidden.mean()
        assert np.corrcoef(a.ravel(), b.detach().numpy().ravel())[0, 1] > 0.99


def test_whole_chain(work):
    """Two epochs of everything, up to C code that reproduces the integer scores."""
    common = ["--raw", work / "raw", "--split", work / "split.json", "--out", work]
    run = lambda *c: subprocess.run([sys.executable, *map(str, c), *map(str, common)], check=True, cwd=ROOT)
    run("training/train.py", "--set", "epochs=2", "seeds=[0]")
    run("training/evaluate.py", "--part", "test")
    run("training/export_c.py")
    rows = json.loads((work / "results" / "test_results.json").read_text())
    assert len(rows) == 6 and all(r["windows"] == 125 for r in rows)
    if not shutil.which("gcc"):
        pytest.skip("no gcc")
    for folder in sorted((work / "training" / "weights").iterdir()):
        exe = work / folder.name
        define = ["-DSNN"] if folder.name.startswith("snn") else []
        subprocess.run(["gcc", "-O2", "-Wall", "-Werror", *define, "-I", folder, ROOT / "training/tests/reference.c", "-o", exe], check=True)
        subprocess.run([exe], check=True)
