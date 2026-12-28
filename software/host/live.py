"""Live gesture recognition: shows what both networks on the board answer.

    python3 software/host/live.py --port /dev/ttyUSB1

Press Enter (or BTN0 on the board), wait for GO, draw the gesture once and hold still until
STOP, exactly as in the recordings. Type f, i or r and Enter to use FIR, IIR or raw data.

Every gesture is saved in results/logs/live/<time>/: results.csv with one line per network,
and gesture_<n>.csv with the raw, FIR and IIR samples. With --ask, it asks what you drew and
counts how often each network was right. The samples are also run through the software
reference, which must give the same scores as the board.
"""
import argparse
import csv
import select
import sys
from collections import Counter
from datetime import datetime

import numpy as np

import board as b

TRACE = ("seq", "t_us", *(f"{c}_{f}" for f in b.ds.FILTERS for c in b.ds.CHANNELS))


class Session:
    def __init__(self, link, reference, folder, ask):
        self.link, self.reference, self.folder, self.ask = link, reference, folder, ask
        self.results, self.info, self.right, self.total = [], None, Counter(), 0

    def line(self, f):
        """One line from the board"""
        if f[0] == "C":
            print({"GO": "  GO\a", "STOP": "  STOP\a"}.get(f[1], f"  {f[1]}"), flush=True)
            if f[1] == "3":
                self.results, self.info = [], None
        elif f[0] == "R":
            self.results.append(b.result(f))
        elif f[0] == "L":
            self.info = f
        elif f[0] == "F":
            print(f"Filter: {f[1]}")
        elif f[0] == "E":
            print(f"NO RESULT: {','.join(f[1:])}. Try again.")
        elif f == ["Z", "g"] and self.info:
            self.finish()

    def finish(self):
        for r in self.results:
            print(f"  {r['model']}: {r['gesture'].upper():9s} filter {r['filter']}, sample {r['seq']}, "
                  f"time {r['t_us'] / 1e6:.2f} s, answer {r['response_ns'] / 1e6:.2f} ms after the last sample")
        trace = np.array([list(map(int, f[1:])) for f in self.link.command("t") if f[0] == "T"], np.int64)
        number, filter_name, samples = self.results[0]["id"], self.info[2], int(self.info[4]) - int(self.info[3]) + 1
        if len(trace) != samples:
            print(f"  WARNING: only {len(trace)} of {samples} samples reached the PC, so this gesture is not checked")
            same = ""
        else:
            raw = trace[:, 2:8]
            own = self.reference.filtered(raw)
            same = all((trace[:, 2 + 6 * i:8 + 6 * i] == own[f]).all() for i, f in enumerate(b.ds.FILTERS))
            expect = self.reference.expect(own, [b.LIVE_START], [filter_name])
            same = same and all(b.numbers(r) == expect[r["model"], filter_name, b.LIVE_START] for r in self.results)
            print("  The software reference gives " + ("exactly the same scores." if same else "OTHER SCORES. Save this folder and look into it."))
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.folder / f"gesture_{number:03d}.csv", "w", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(TRACE)
                w.writerows(trace.tolist())
        truth = ""
        if self.ask:
            known = {l[0]: l for l in b.ds.LABELS} | {l: l for l in b.ds.LABELS}
            answer = input("  What did you draw? c, s, t, l, i, o = something else, Enter = do not count: ").strip().lower()
            truth = known.get(answer, "other" if answer == "o" else "")
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / "results.csv"
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            if new:
                w.writerow([*b.RESULT, "samples_lost", "window_us", "filter_ns_mean", "filter_ns_max", "uart_ns", "same_as_reference", "truth"])
            for r in self.results:
                w.writerow([*r.values(), *self.info[5:], same, truth])
        if truth and truth != "other":
            self.total += 1
            for r in self.results:
                self.right[r["model"]] += r["gesture"] == truth
            print("  Right so far: " + ", ".join(f"{m} {self.right[m]} of {self.total}" for m in b.MODELS))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="/dev/ttyUSB1")
    p.add_argument("--ask", action="store_true", help="ask what was drawn and count right answers")
    a = p.parse_args()
    reference = b.Reference()
    link = b.Board(a.port)
    print("Weights: " + link.version(reference))
    folder = b.ROOT / "results" / "logs" / "live" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    s = Session(link, reference, folder, a.ask)
    prompt = "\nEnter = gesture, f / i / r = filter, q = quit"
    print(prompt)
    while True:
        # the board can also start by itself, when BTN0 is pressed
        ready, _, _ = select.select([sys.stdin, link.serial], [], [])
        if sys.stdin in ready:
            line = sys.stdin.readline()
            key = line.strip().lower()
            if key == "q" or not line:
                break
            if key in ("", "f", "i", "r"):
                link.serial.write((key or "g").encode())
        if link.serial in ready:
            for f in link.poll():
                s.line(f)
                if f == ["Z", "g"]:
                    print(prompt)
    if folder.exists():
        print(f"Saved in {folder}")


if __name__ == "__main__":
    try:
        main()
    except (b.BoardError, b.serial.SerialException) as e:
        sys.exit(f"FAIL: {e}")
    except KeyboardInterrupt:
        print()
