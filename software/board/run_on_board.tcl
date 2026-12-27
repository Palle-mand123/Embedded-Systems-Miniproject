# Loads the bitstream and the program over USB. Started by ./build.sh run.
# The board must be on, with the boot jumper on JTAG.
set ws [file normalize [file join [file dirname [info script]] .. .. build vitis]]

proc find_one {what args} {
    foreach pattern $args {
        set f [lindex [glob -nocomplain $pattern] 0]
        if {$f ne ""} { puts "$what: $f"; return $f }
    }
    error "No $what found. Run ./build.sh app first."
}
set bit  [find_one bitstream $ws/gesture_platform/hw/sdt/*.bit $ws/gesture_platform/hw/*.bit]
set init [find_one ps7_init $ws/gesture_platform/hw/sdt/ps7_init.tcl $ws/gesture_platform/hw/ps7_init.tcl]
set elf  [find_one program $ws/gesture_app/build/gesture_app.elf]

connect
targets -set -nocase -filter {name =~ "APU*"}
rst -system
after 1000
fpga -file $bit
targets -set -nocase -filter {name =~ "APU*"}
source $init
ps7_init
ps7_post_config
targets -set -nocase -filter {name =~ "*A9*#0"}
dow $elf
con
puts "\nDONE: the gesture program is running."
exit
