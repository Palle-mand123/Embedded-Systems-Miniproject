"""Talks to software/board/gesture/main.cpp, and calculates what the board should answer.

Used by live.py, replay.py and measure.py. Needs pyserial and numpy.
"""
import re
import sys
import time
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "training"), str(ROOT / "filters")]
import fixed_point  # noqa: E402
import params  # noqa: E402
from preprocessing import dataset as ds  # noqa: E402

HEADER = ROOT / "software" / "board" / "gesture" / "network_params.h"
MODELS = ("CNN", "SNN")
STARTS = range(0, 41, 10)
LIVE_START = 20
LENGTH = 360                # samples in one replayed recording
WINDOW, DECIMATE = 320, 2
RESULT = ("id", "seq", "t_us", "start", "model", "filter", "gesture", *(f"score_{g}" for g in ds.LABELS),
          "spikes_in", "spikes_1", "spikes_2", "prepare_ns", "transfer_ns", "inference_ns", "response_ns")
TEXT = ("model", "filter", "gesture")


def fields(line):
    """Checks one line from the board. Returns its fields, or None if it is damaged."""
    body, star, check = line.strip().rpartition("*")
    x = 0
    for c in body.encode("ascii", "replace"):
        x ^= c
    try:
        return body.split(",") if star and int(check, 16) == x else None
    except ValueError:
        return None


def result(f):
    return {k: v if k in TEXT else int(v) for k, v in zip(RESULT, f[1:])}


def fnv(values):
    """The same hash as in main.cpp, over 16-bit values"""
    h = 2166136261
    for v in np.asarray(values).reshape(-1).astype(np.int64) & 0xFFFF:
        h = ((h ^ int(v)) * 16777619) & 0xFFFFFFFF
    return h


class BoardError(Exception):
    pass


class Board:
    def __init__(self, port):
        self.serial = serial.Serial(port, 115200, timeout=0.05)
        self.buffer = b""
        self.damaged = 0
        time.sleep(0.1)
        self.serial.reset_input_buffer()

    def poll(self):
        """All complete lines that have arrived, as lists of fields"""
        self.buffer += self.serial.read(max(1, self.serial.in_waiting))
        *lines, self.buffer = self.buffer.split(b"\n")
        out = []
        for raw in lines:
            text = raw.decode("ascii", "replace")
            f = fields(text)
            if f:
                out.append(f)
            elif text.strip():
                self.damaged += 1
        return out

    def command(self, key, data=b"", timeout=5.0, on_line=None):
        """Sends a command and returns the lines up to 'Z'. timeout: longest silence in seconds."""
        self.serial.write(key.encode() + data)
        lines, end = [], time.monotonic() + timeout
        while time.monotonic() < end:
            for f in self.poll():
                end = time.monotonic() + timeout
                if f[0] == "Z" and f[1:] == [key]:
                    return lines
                if on_line:
                    on_line(f)
                lines.append(f)
        raise BoardError("the board does not answer. Is the gesture program running, is this the right "
                         "port, and is every other serial monitor closed?")

    def version(self, reference):
        """Stops if the board runs other weights than this folder has. Returns a description."""
        v = next((f for f in self.command("v") if f[0] == "V"), None)
        if v is None:
            raise BoardError("the board sent no version")
        if int(v[1]) != reference.checksum:
            raise BoardError("the board runs other weights than this folder. Build and start the program again")
        if v[3] != "1":
            print("WARNING: the board program was built without optimization, times on the ARM are too long")
        return ",".join(v[4:])

    def replay(self, number, counts):
        data = np.concatenate([[number], np.asarray(counts)[:LENGTH].reshape(-1)]).astype(np.int64)
        h = fnv(data)
        data = np.concatenate([data, [h & 0xFFFF, h >> 16]]) & 0xFFFF
        return self.command("p", data.astype("<u2").tobytes(), timeout=3)


class Reference:
    """The software reference, with the weights from the header that the board was built from"""

    def __init__(self, header=HEADER):
        text = Path(header).read_text()

        def array(name):
            m = re.search(rf"\b{name}\[[^=]*= \{{([^}}]*)\}}", text)
            return np.array([int(v) for v in m[1].split(",")], np.int64)
        self.net, self.checksum = {}, 0
        for m in MODELS:
            for f in ds.FILTERS:
                words = array(f"PARAMS_{m}_{f.upper()}")
                self.net[m, f] = params.unpack(words)
                self.checksum = (self.checksum * 31 + int(words[-1])) & 0xFFFFFFFF
        self.norm = {f: {"mean": array(f"NORM_MEAN_{f.upper()}"), "gain": array(f"NORM_GAIN_{f.upper()}")} for f in ds.FILTERS}

    def filtered(self, counts):
        return {f: fixed_point.apply(f, counts) for f in ds.FILTERS}

    def expect(self, filtered, starts=STARTS, filters=ds.FILTERS):
        """{(model, filter, start): 5 scores and 3 spike counts}"""
        out = {}
        for f in filters:
            x = ds.normalize(np.stack([filtered[f][s:s + WINDOW:DECIMATE] for s in starts]), self.norm[f])
            for m in MODELS:
                scores, spikes = params.scores(*self.net[m, f], x)
                for i, s in enumerate(starts):
                    out[m, f, s] = [*scores[i].tolist(), *spikes[i].tolist()]
        return out


def numbers(row):
    """The part of a result that must equal Reference.expect"""
    return [row[k] for k in RESULT[7:15]]


def write_table(path, title, head, rows):
    lines = [f"# {title}", "", "| " + " | ".join(head) + " |", "| --- " * len(head) + "|"]
    lines += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return "\n".join(lines[2:])
