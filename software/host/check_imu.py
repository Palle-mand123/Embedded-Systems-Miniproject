"""Checks that the board streams correct IMU data. Run this before recording.

    python3 check_imu.py --port /dev/ttyUSB1

First keep the sensor still for the test, then move it and watch the live values.
"""
import argparse
import math
import sys
import time

from imu_stream import CHANNELS, ImuStream, count_late, count_missing, ranges, scales


def still_test(samples, ctrl, seconds):
    """Returns a list of (ok, text) for samples taken while the sensor is still."""
    g, dps = scales(ctrl)
    n = len(samples)
    if n < 10:
        return [(False, f"only {n} samples in {seconds} s")]
    mean = {c: sum(getattr(s, c) for s in samples) / n for c in CHANNELS}
    accel = math.sqrt(sum((mean[c] * g) ** 2 for c in ("ax", "ay", "az")))
    gyro = max(abs(mean[c] * dps) for c in ("gx", "gy", "gz"))
    rate = 1e6 * (samples[-1].seq - samples[0].seq) / ((samples[-1].t_us - samples[0].t_us) % 2**32)
    missing = count_missing(samples)
    return [
        (94 <= rate <= 114, f"sample rate {rate:.1f} Hz (expected about 104)"),
        (missing == 0, f"{missing} missing samples"),
        (count_late(samples) == 0, f"{count_late(samples)} gaps in time"),
        (0.9 <= accel <= 1.1, f"total acceleration {accel:.3f} g (expected about 1)"),
        (gyro <= 10, f"largest rotation rate {gyro:.1f} dps (expected close to 0)"),
        (all(len({getattr(s, c) for s in samples}) > 1 for c in CHANNELS),
         "all six channels change from sample to sample"),
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="/dev/ttyUSB1")
    p.add_argument("--seconds", type=float, default=5, help="length of the test")
    p.add_argument("--no-live", action="store_true", help="stop after the test")
    a = p.parse_args()

    stream = ImuStream(a.port)
    problem = stream.wait_ready()
    if problem:
        sys.exit(f"FAIL: {problem}")
    accel, gyro = ranges(stream.status.ctrl)
    print(f"Sensor found. Ranges: +/-{accel} g and +/-{gyro} dps.")
    print(f"Keep the sensor still for {a.seconds:g} seconds...")
    time.sleep(1)
    samples = stream.collect(int(104 * a.seconds), a.seconds + 3)
    results = still_test(samples, stream.status.ctrl, a.seconds)
    results.append((stream.damaged == 0, f"{stream.damaged} damaged lines"))
    for ok, text in results:
        print(f"  {'ok  ' if ok else 'FAIL'}  {text}")
    passed = all(ok for ok, _ in results)
    print("PASSED" if passed else "FAILED")

    if passed and not a.no_live:
        print("\nLive values, stop with Ctrl+C. Turn each side of the sensor up in turn:")
        print("the axis that points up should read about +1 g.")
        g, dps = scales(stream.status.ctrl)
        try:
            while not stream.error:
                s = stream.latest()
                print(f"\r  accel [g] {s.ax * g:+6.2f} {s.ay * g:+6.2f} {s.az * g:+6.2f}"
                      f"   gyro [dps] {s.gx * dps:+7.1f} {s.gy * dps:+7.1f} {s.gz * dps:+7.1f}  ",
                      end="", flush=True)
                time.sleep(0.1)
        except KeyboardInterrupt:
            print()
    stream.close()
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
