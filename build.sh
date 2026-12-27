#!/bin/bash
# Builds and starts the gesture recognizer. Run the steps in this order:
#
#   ./build.sh hls       C simulation, synthesis and export of both accelerators
#   ./build.sh vivado    block design, bitstream and reports
#   ./build.sh app       board program (repeat only this one after new weights)
#   ./build.sh run       load the bitstream and the program over USB
#
#   ./build.sh cosim     optional: simulate the generated hardware itself (C/RTL)
#   ./build.sh release   copy bitstream, program and reports to hardware/release
#
# Other install folder: TOOLS=/opt/amd/2026.1 ./build.sh hls
set -eo pipefail
cd "$(dirname "$0")"
root=$PWD
TOOLS=${TOOLS:-/tools/2026.1}

use() {
    [ -f "$TOOLS/$1/settings64.sh" ] || { echo "FAIL: $TOOLS/$1/settings64.sh not found. Set TOOLS to the install folder."; exit 1; }
    set +e; source "$TOOLS/$1/settings64.sh"; set -e
}

# All sources of one accelerator in one folder, with the same settings as in Assignment 2
hls_folder() {
    dir=$root/build/hls/$1
    mkdir -p "$dir"
    cp hardware/nn.h hardware/nn_load.h "hardware/$1/$1.cpp" "hardware/testbench/$1_tb.cpp" \
       hardware/testbench/nn_tb.h software/board/gesture/network_params.h "$dir"
    cat > "$dir/hls_config.cfg" <<EOF
part=xc7z020clg400-1

[hls]
package.output.format=ip_catalog
package.output.syn=false
syn.top=$1_top
syn.file=$1.cpp
syn.file=nn.h
syn.file=nn_load.h
tb.file=$1_tb.cpp
tb.file=nn_tb.h
tb.file=network_params.h
clock=10ns
clock_uncertainty=27%
EOF
}

hls() {
    use Vitis
    for m in cnn snn; do
        hls_folder $m
        cd "$dir"
        echo "=== $m: C simulation"
        vitis-run --mode hls --csim --config hls_config.cfg --work_dir ${m}_top | tee csim.log
        grep -q "ALL TESTS PASSED" csim.log || { echo "FAIL: the C simulation of $m failed, see $dir/csim.log"; exit 1; }
        echo "=== $m: synthesis"
        v++ -c --mode hls --config hls_config.cfg --work_dir ${m}_top
        echo "=== $m: export"
        vitis-run --mode hls --package --config hls_config.cfg --work_dir ${m}_top
        [ -f ${m}_top/hls/impl/ip/component.xml ] || { echo "FAIL: no IP was made for $m"; exit 1; }
        cd "$root"
    done
    for m in cnn snn; do
        echo; echo "=== $m, estimates"
        grep -m1 -E "^\|\+ ${m}_top" build/hls/$m/${m}_top/hls/syn/report/csynth.rpt || true
    done
    echo "DONE. Next: ./build.sh vivado"
}

cosim() {
    use Vitis
    for m in cnn snn; do
        cd "build/hls/$m"
        vitis-run --mode hls --cosim --config hls_config.cfg --work_dir ${m}_top | tee cosim.log
        grep -q "ALL TESTS PASSED" cosim.log || { echo "FAIL: the co-simulation of $m failed"; exit 1; }
        cd "$root"
    done
    echo "DONE. Both simulations of the generated hardware passed."
}

vivado_build() {
    use Vivado
    vivado -mode batch -nojournal -log build/vivado_gesture.log -source hardware/vivado/build_gesture.tcl
}

app() {
    [ -f build/gesture/gesture.xsa ] || { echo "FAIL: run ./build.sh vivado first"; exit 1; }
    use Vitis
    vitis -s software/board/build_app.py
}

run() {
    use Vitis
    xsdb software/board/run_on_board.tcl
}

release() {
    out=hardware/release
    mkdir -p $out
    cp build/gesture/gesture.xsa build/gesture/*.rpt $out/
    cp build/vitis/gesture_platform/hw/sdt/*.bit $out/gesture.bit
    cp build/vitis/gesture_app/build/gesture_app.elf $out/
    for m in cnn snn; do cp build/hls/$m/${m}_top/hls/syn/report/csynth.rpt $out/${m}_csynth.rpt; done
    ls -l $out
}

case "$1" in
    hls|cosim|app|run|release) "$1" ;;
    vivado) vivado_build ;;
    *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
