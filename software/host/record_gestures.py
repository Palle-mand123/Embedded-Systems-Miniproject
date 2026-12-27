"""Records gestures and saves each one as a CSV file in data/raw/<session>/.

    python3 record_gestures.py --port /dev/ttyUSB1 --session s1 --count 20

Asks for every label --count times, in random order. For each recording: press
Enter, wait for GO, make the gesture once and hold still until it says stop.
Files are never overwritten, so a session can be stopped and continued.
"""
import argparse
import csv
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from imu_stream import CHANNELS, ImuStream, count_late, count_missing, ranges, scales

LABELS = ("circle", "square", "triangle", "line", "idle")
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
RATE_HZ = 104
CLIP = 32700            # counts; full scale is 32767


def name(text):
    if not re.fullmatch(r"[A-Za-z0-9-]+", text):
        raise argparse.ArgumentTypeError("use letters, digits and - only")
    return text


def next_path(folder, label, session, user):
    """First free file name. Numbers continue after the highest one in use."""
    stem = f"{label}_{session}_{user}_"
    used = [int(p.stem[len(stem):]) for p in folder.glob(stem + "*.csv") if p.stem[len(stem):].isdigit()]
    return folder / f"{stem}{max(used, default=0) + 1:03d}.csv"


def problems(samples, expected):
    """(reasons to reject a recording, warnings)"""
    reject, warn = [], []
    if len(samples) < expected:
        reject.append(f"only {len(samples)} of {expected} samples arrived")
    if count_missing(samples):
        reject.append(f"{count_missing(samples)} samples are missing")
    if count_late(samples):
        reject.append(f"{count_late(samples)} gaps in time")
    clipped = [c for c in CHANNELS if any(abs(getattr(s, c)) >= CLIP for s in samples)]
    if clipped:
        warn.append(f"out of range on {', '.join(clipped)}: move a little slower")
    return reject, warn


def save(path, samples, label, session, user, ctrl):
    accel, gyro = ranges(ctrl)
    g, dps = scales(ctrl)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", newline="") as f:
        f.write(f"# label: {label}\n# session: {session}\n# user: {user}\n"
                f"# recorded: {datetime.now().isoformat(timespec='seconds')}\n"
                f"# sensor: LSM6DSO32, CTRL1..4 = 0x{ctrl:08X}, nominal rate {RATE_HZ} Hz\n"
                f"# accel: +/-{accel} g, {g:g} g per count\n"
                f"# gyro: +/-{gyro} dps, {dps:g} dps per count\n")
        w = csv.writer(f, lineterminator="\n")
        w.writerow(samples[0]._fields)
        w.writerows(samples)


def countdown():
    for n in (3, 2, 1):
        print(f"  {n}", end="", flush=True)
        time.sleep(0.6)
    print("  GO\a", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="/dev/ttyUSB1")
    p.add_argument("--session", type=name, required=True, help="for example s1; use a new one each time you sit down")
    p.add_argument("--user", type=name, default="u1", help="a code, not a name: the dataset is handed in")
    p.add_argument("--labels", nargs="+", choices=LABELS, default=LABELS)
    p.add_argument("--count", type=int, default=20, help="recordings per label")
    p.add_argument("--seconds", type=float, default=4.0, help="length of one recording; the same in every session")
    p.add_argument("--out", type=Path, default=RAW_DIR)
    a = p.parse_args()

    stream = ImuStream(a.port)
    problem = stream.wait_ready()
    if problem:
        sys.exit(f"FAIL: {problem}")

    folder = a.out / a.session
    expected = round(RATE_HZ * a.seconds)
    todo = [label for label in a.labels for _ in range(a.count)]
    random.shuffle(todo)
    saved = 0
    print(f"{len(todo)} recordings of {a.seconds:g} s, saved in {folder}")
    print("Enter = record, s = skip, q = stop\n")
    try:
        while todo:
            label = todo[0]
            answer = input(f"[{saved + 1}] {label.upper()}: ").strip().lower()
            if answer == "q":
                break
            if answer == "s":
                todo.pop(0)
                continue
            countdown()
            restarts = stream.status.restarts
            samples = stream.collect(expected, a.seconds + 2)
            print("  stop\a")
            if stream.error:
                sys.exit(f"FAIL: the serial port failed: {stream.error}")
            reject, warn = problems(samples, expected)
            if stream.status.restarts != restarts:
                reject.append("the sensor lost its connection")
            for text in reject:
                print(f"  NOT SAVED: {text}")
            if reject:
                continue
            for text in warn:
                print(f"  warning: {text}")
            if input("  Enter = keep, r = redo: ").strip().lower() == "r":
                continue
            path = next_path(folder, label, a.session, a.user)
            save(path, samples, label, a.session, a.user, stream.status.ctrl)
            print(f"  saved {path.name}")
            todo.pop(0)
            saved += 1
    except (KeyboardInterrupt, EOFError):
        print()
    stream.close()

    print(f"\n{saved} recordings saved. This session now has:")
    for label in LABELS:
        print(f"  {label:9s} {len(list(folder.glob(label + '_*.csv')))}")


if __name__ == "__main__":
    main()
