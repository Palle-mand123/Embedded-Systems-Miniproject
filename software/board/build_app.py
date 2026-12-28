"""Builds the board program without the Vitis window. Started by ./build.sh app.

The first run also makes the platform from build/gesture/gesture.xsa, which takes a few
minutes. Later runs only copy the sources and compile. The workspace is build/vitis, and it
can be opened in Vitis too.
"""
import shutil
import sys
import time
from pathlib import Path

import vitis

ROOT = Path.cwd()                       # build.sh starts this in the repository folder
XSA = ROOT / "build" / "gesture" / "gesture.xsa"
WORKSPACE = ROOT / "build" / "vitis"
STAMP = WORKSPACE / "xsa_time"
DOMAIN = "standalone_ps7_cortexa9_0"
SOURCES = ["hardware/nn.h", "hardware/nn_load.h", "hardware/cnn/cnn.cpp", "hardware/snn/snn.cpp",
           "filters/coefficients/filter_coefficients.h", "software/board/gesture/filters.h",
           "software/board/gesture/main.cpp", "software/board/gesture/network_params.h"]

if not XSA.exists():
    sys.exit(f"FAIL: {XSA} not found, run ./build.sh vivado first")
stamp = str(XSA.stat().st_mtime_ns)
new = not STAMP.exists() or STAMP.read_text() != stamp
if new and WORKSPACE.exists():
    shutil.rmtree(WORKSPACE)            # the hardware changed: start over
WORKSPACE.mkdir(parents=True, exist_ok=True)

client = vitis.create_client()
client.set_workspace(path=str(WORKSPACE))
if new:
    platform = client.create_platform_component(name="gesture_platform", hw_design=str(XSA), os="standalone",
                                                cpu="ps7_cortexa9_0", domain_name=DOMAIN, compiler="gcc")
    platform = client.get_component(name="gesture_platform")
    platform.build()
    xpfm = WORKSPACE / "gesture_platform" / "export" / "gesture_platform" / "gesture_platform.xpfm"
    if not xpfm.exists():
        sys.exit("FAIL: the platform was not built, see the messages above")
    client.create_app_component(name="gesture_app", platform=str(xpfm), domain=DOMAIN)

src = WORKSPACE / "gesture_app" / "src"
for name in SOURCES:
    shutil.copy(ROOT / name, src)
# The template compiles with -O0, which would make the ARM look slower than it is
config = src / "UserConfig.cmake"
config.write_text(config.read_text().replace("OPTIMIZATION_LEVEL -O0", "OPTIMIZATION_LEVEL -O2"))

elf = WORKSPACE / "gesture_app" / "build" / "gesture_app.elf"
started = time.time()
client.get_component(name="gesture_app").build()
vitis.dispose()
if not elf.exists() or elf.stat().st_mtime < started - 2:
    sys.exit("FAIL: the program was not built, see the messages above")
STAMP.write_text(stamp)
print(f"DONE: {elf}. Next: ./build.sh run")
