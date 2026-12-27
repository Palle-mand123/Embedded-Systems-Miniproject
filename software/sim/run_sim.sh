#!/bin/sh
# Compiles the board program for this PC and starts it. See board.cpp for the options.
set -e
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$root/build/sim
mkdir -p "$out"
# The accelerators take 32-bit addresses, so the data must lie in the low 4 GB: no PIE
g++ -O2 -g -Wall -Wextra -Wno-unknown-pragmas -no-pie -fno-pie -Dmain=board_main \
    -I"$root/software/sim" -I"$root/hardware" -I"$root/filters/coefficients" -I"$root/software/board/gesture" \
    -c "$root/software/board/gesture/main.cpp" -o "$out/main.o"
g++ -O2 -g -Wall -Wextra -Wno-unknown-pragmas -no-pie -fno-pie -I"$root/software/sim" -I"$root/hardware" \
    "$root/software/sim/board.cpp" "$root/hardware/cnn/cnn.cpp" "$root/hardware/snn/snn.cpp" "$out/main.o" -o "$out/board"
exec "$out/board" "$@"
