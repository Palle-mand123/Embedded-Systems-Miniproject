# Added to imu_stream.xdc for the gesture recognizer.
# BTN0: recognize a gesture. BTN1: next filter.
set_property -dict {PACKAGE_PIN D19 IOSTANDARD LVCMOS33} [get_ports {btn[0]}]
set_property -dict {PACKAGE_PIN D20 IOSTANDARD LVCMOS33} [get_ports {btn[1]}]

# LD2 blinks during the countdown. LD2 and LD3 are on while the gesture is recorded.
set_property -dict {PACKAGE_PIN N16 IOSTANDARD LVCMOS33} [get_ports {go_led[0]}]
set_property -dict {PACKAGE_PIN M14 IOSTANDARD LVCMOS33} [get_ports {go_led[1]}]

set_false_path -from [get_ports {btn[*]}]
set_false_path -to [get_ports {go_led[*]}]
