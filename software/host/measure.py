"""Self test, error handling and timing on the board, about one minute.

    python3 software/host/measure.py --port /dev/ttyUSB1

1. Known windows through both accelerators, and through the same code on the ARM.
2. Incomplete and damaged recordings: the board must refuse them and keep working.
3. Every step 100 times. Writes results/board_timing.md and .json.
"""
import argparse
import json
import sys
import time

import numpy as np

import board as b


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="/dev/ttyUSB1")
    p.add_argument("--out", type=b.Path, default=b.ROOT / "results")
    a = p.parse_args()
    reference = b.Reference()
    link = b.Board(a.port)
    print("Weights: " + link.version(reference))
    failed = []

    def check(ok, text):
        print(f"  {'ok  ' if ok else 'FAIL'}  {text}")
        if not ok:
            failed.append(text)

    print("Self test")
    for f in link.command("s"):
        if f[0] == "S" and len(f) == 6:
            check(f[3] == f[4] == f[5], f"{f[1]} {f[2]}: {f[3]} of {f[5]} windows right on the FPGA, {f[4]} on the ARM")
        elif f[0] == "E":
            check(False, ",".join(f[1:]))

    print("Error handling")
    x = np.random.default_rng(0).integers(-3000, 3000, (b.LENGTH, 6))
    data = np.concatenate([[1], x.reshape(-1)])
    h = b.fnv(data)
    good = (np.concatenate([data, [h & 0xFFFF, h >> 16]]) & 0xFFFF).astype("<u2").tobytes()
    changed = bytearray(good)
    changed[1000] ^= 4
    for text, sent, answer in (("recording that stops halfway", good[:2000], "incomplete"),
                               ("recording with one wrong bit", bytes(changed), "damaged"),
                               ("command without data", b"", "incomplete")):
        lines = link.command("p", sent)
        check(any(f[0] == "E" and answer in f[1] for f in lines) and not any(f[0] == "R" for f in lines), text + " is refused")
    link.serial.write(b"\x00\xffxyz\r\n")
    time.sleep(0.2)
    link.poll()
    expect = reference.expect(reference.filtered(x))
    rows = [b.result(f) for f in link.replay(1, x) if f[0] == "R"]
    check(len(rows) == len(expect) and all(b.numbers(r) == expect[r["model"], r["filter"], r["start"]] for r in rows),
          "a correct recording after that gives exactly the reference scores")

    print("Timing")
    runs = []
    for f in link.command("b", timeout=20):
        if f[0] == "B":
            runs.append(dict(zip(("step", "where", "filter", "runs", "mean_ns", "min_ns", "max_ns", "sd_ns"), [*f[1:4], *map(int, f[4:])])))
    check(len(runs) == 30, "all timing lines arrived")
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "board_timing.json").write_text(json.dumps(runs, indent=1) + "\n")
    print(b.write_table(a.out / "board_timing.md", "Time per step on the board", ["Step", "Runs on", "Filter", "Runs", "Mean [µs]", "SD [µs]", "Min [µs]", "Max [µs]"],
                        [[r["step"], r["where"], r["filter"], r["runs"], *(f"{r[k] / 1000:.2f}" for k in ("mean_ns", "sd_ns", "min_ns", "max_ns"))]
                         for r in sorted(runs, key=lambda r: r["step"])]))
    print(f"\n{'FAILED: ' + '; '.join(failed) if failed else 'PASSED'}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    try:
        main()
    except (b.BoardError, b.serial.SerialException) as e:
        sys.exit(f"FAIL: {e}")
