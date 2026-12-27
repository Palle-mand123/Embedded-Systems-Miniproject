"""Runs the board program on the simulated board together with the PC programs.

    python3 -m pytest software/tests          (about 15 seconds; needs g++, numpy, pyserial)
"""
import csv
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "software" / "host"
RAW = ROOT / "data" / "raw" / "s1"
sys.path.insert(0, str(HOST))
import board as b  # noqa: E402

PLAYED = [RAW / f"{g}_s1_u1_001.csv" for g in ("circle", "square", "triangle", "line", "circle", "square")]


@pytest.fixture(scope="module")
def port():
    sim = subprocess.Popen([ROOT / "software" / "sim" / "run_sim.sh", "--speed", "50",
                            "--faults", "none,lost,gap,stop,restart,none", *PLAYED], stdout=subprocess.PIPE, text=True)
    name = sim.stdout.readline().strip()
    assert name, "the simulated board did not start"
    time.sleep(1)
    yield name
    sim.terminate()
    sim.wait()


def test_live_gestures_and_damaged_ones(port):
    """The first and last gesture are complete, the four between them must give no result"""
    reference, link = b.Reference(), b.Board(port)
    link.version(reference)
    for number, path in enumerate(PLAYED):
        lines = link.command("g")
        results = [b.result(f) for f in lines if f[0] == "R"]
        errors = [f[1] for f in lines if f[0] == "E"]
        if 0 < number < 5:
            assert not results and len(errors) == 1, errors
            continue
        assert not errors and [r["model"] for r in results] == ["CNN", "SNN"]
        trace = np.array([list(map(int, f[1:])) for f in link.command("t") if f[0] == "T"])
        assert len(trace) == 340 and (np.diff(trace[:, 0]) == 1).all()
        assert (trace[:, 2:8] == b.ds.Recording(path).counts[:340]).all()       # nothing lost or shifted
        own = reference.filtered(trace[:, 2:8])
        assert (trace[:, 8:14] == own["fir"]).all() and (trace[:, 14:20] == own["iir"]).all()
        expect = reference.expect(own, [b.LIVE_START], ["fir"])
        assert all(b.numbers(r) == expect[r["model"], "fir", b.LIVE_START] for r in results)
    link.serial.close()


def test_extreme_samples_do_not_overflow(port):
    reference, link = b.Reference(), b.Board(port)
    rng = np.random.default_rng(1)
    square = np.where(np.arange(360)[:, None] // 7 % 2, 32767, -32768) * np.ones((1, 6), int)
    for x in (square, rng.integers(-32768, 32768, (360, 6)), np.full((360, 6), 32767)):
        lines = link.replay(7, x)
        own = reference.filtered(x)
        assert [f[1:] for f in lines if f[0] == "H"] == [["7", str(b.fnv(own["fir"])), str(b.fnv(own["iir"]))]]
        expect = reference.expect(own)
        rows = [b.result(f) for f in lines if f[0] == "R"]
        assert len(rows) == 30 and all(b.numbers(r) == expect[r["model"], r["filter"], r["start"]] for r in rows)
    link.serial.close()


def test_measure_and_replay_programs(port, tmp_path):
    run = [sys.executable, HOST / "measure.py", "--port", port, "--out", tmp_path]
    done = subprocess.run(run, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "PASSED" in done.stdout, done.stdout + done.stderr
    run = [sys.executable, HOST / "replay.py", "--port", port, "--files", *PLAYED[:3], "--out", tmp_path]
    done = subprocess.run(run, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "PASSED" in done.stdout, done.stdout + done.stderr
    with open(tmp_path / "logs" / "board_files.csv") as f:
        assert len(list(csv.DictReader(f))) == 3 * 30


def test_live_program(port, tmp_path):
    """live.py, with the replies typed in advance. Its log goes to results/logs/live."""
    live = subprocess.Popen([sys.executable, HOST / "live.py", "--port", port], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    time.sleep(1.5)
    live.stdin.write("i\n")
    live.stdin.flush()
    time.sleep(0.5)
    live.stdin.write("\n")
    live.stdin.flush()
    time.sleep(3)
    out, _ = live.communicate("q\n", timeout=10)
    assert "Filter: iir" in out and "exactly the same scores" in out, out
    folder = Path(out.split("Saved in ")[1].strip())
    assert (folder / "results.csv").exists() and len(list(folder.glob("gesture_*.csv"))) == 1
    for f in folder.iterdir():
        f.unlink()
    folder.rmdir()
