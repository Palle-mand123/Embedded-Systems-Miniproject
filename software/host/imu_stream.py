"""Reads the sample stream that software/board/imu_stream sends over USB.

Used by check_imu.py and record_gestures.py. Needs pyserial.
"""
import threading
import time
from collections import deque, namedtuple

import serial

BAUD = 115200
CHANNELS = ("ax", "ay", "az", "gx", "gy", "gz")
WHO_AM_I = 0x6C

Sample = namedtuple("Sample", ("seq", "t_us") + CHANNELS + ("temp",))
Status = namedtuple("Status", "who running ctrl restarts head lost")

# LSM6DSO32 datasheet, tables 3, 45 and 47
ACCEL_RANGE_G = {0: 4, 1: 32, 2: 8, 3: 16}
ACCEL_MG_PER_LSB = {4: 0.122, 8: 0.244, 16: 0.488, 32: 0.976}
GYRO_RANGE_DPS = {0: 250, 1: 500, 2: 1000, 3: 2000}
GYRO_MDPS_PER_LSB = {250: 8.75, 500: 17.5, 1000: 35.0, 2000: 70.0}


def parse_line(line):
    """Returns a Sample or a Status, or None if the line is damaged or is text."""
    body, star, checksum = line.strip().rpartition("*")
    if not star:
        return None
    x = 0
    for c in body.encode("ascii", "replace"):
        x ^= c
    try:
        if int(checksum, 16) != x:
            return None
        f = body.split(",")
        if f[0] == "D" and len(f) == 10:
            return Sample(*map(int, f[1:]))
        if f[0] == "S" and len(f) == 7:
            return Status(int(f[1], 16), f[2] == "1", int(f[3], 16), *map(int, f[4:]))
    except ValueError:
        pass
    return None


def ranges(ctrl):
    """(accelerometer range in g, gyroscope range in dps) from the control registers."""
    return ACCEL_RANGE_G[(ctrl >> 26) & 3], GYRO_RANGE_DPS[(ctrl >> 18) & 3]


def scales(ctrl):
    """(g per count, dps per count) from the control registers."""
    accel, gyro = ranges(ctrl)
    return ACCEL_MG_PER_LSB[accel] / 1000, GYRO_MDPS_PER_LSB[gyro] / 1000


def count_missing(samples):
    """Number of sequence numbers missing between the first and the last sample."""
    if not samples:
        return 0
    return samples[-1].seq - samples[0].seq + 1 - len(samples)


def count_late(samples):
    """Number of steps in time that are too long, so the sensor made samples that
    the FPGA never read (for example while a wire was loose)."""
    steps = [(b.t_us - a.t_us) % 2**32 for a, b in zip(samples, samples[1:])]
    if not steps:
        return 0
    typical = sorted(steps)[len(steps) // 2]
    return sum(s > 1.5 * typical for s in steps)


class ImuStream:
    """Reads the port in the background and keeps the newest samples."""

    def __init__(self, port, baud=BAUD, keep=5000):
        self._serial = serial.Serial(port, baud, timeout=0.2)
        self._samples = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._stop = False
        self.status = None
        self.damaged = 0        # lines with a wrong checksum
        self.error = None       # set if the port disappears
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        self._serial.reset_input_buffer()
        self._serial.readline()                     # probably half a line
        buffer = b""
        while not self._stop:
            try:
                buffer += self._serial.read(max(1, self._serial.in_waiting))
            except (serial.SerialException, OSError) as e:
                self.error = e
                return
            *lines, buffer = buffer.split(b"\n")
            for raw in lines:
                line = raw.decode("ascii", "replace")
                item = parse_line(line)
                with self._lock:
                    if isinstance(item, Sample):
                        # sequence numbers start again when the FPGA is reset
                        if self._samples and item.seq <= self._samples[-1].seq:
                            self._samples.clear()
                        self._samples.append(item)
                    elif isinstance(item, Status):
                        self.status = item
                    elif "*" in line:
                        self.damaged += 1

    def latest(self):
        with self._lock:
            return self._samples[-1] if self._samples else None

    def since(self, seq):
        """All kept samples with a sequence number of at least seq."""
        with self._lock:
            return [s for s in self._samples if s.seq >= seq]

    def wait_ready(self, timeout=5.0):
        """Waits for a status line and a sample. Returns None, or what is wrong."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.error:
                return f"the serial port failed: {self.error}"
            if self.status and self.status.running and self.latest():
                return None
            time.sleep(0.05)
        if self.status is None:
            return ("no data from the board. Is the program running, is this the right port, "
                    "and is every other serial monitor closed?")
        if self.status.who != WHO_AM_I:
            return (f"the sensor does not answer (WHO_AM_I is 0x{self.status.who:02X}, "
                    "expected 0x6C). Check the wires.")
        return "the sensor answers but sends no samples. Check the wires."

    def collect(self, count, timeout):
        """Returns the next count samples, or fewer if the timeout passes."""
        last = self.latest()
        first = last.seq + 1 if last else 0
        end = time.monotonic() + timeout
        while time.monotonic() < end and not self.error:
            samples = self.since(first)
            if len(samples) >= count:
                return samples[:count]
            time.sleep(0.01)
        return self.since(first)[:count]

    def close(self):
        self._stop = True
        self._thread.join(timeout=1)
        self._serial.close()
