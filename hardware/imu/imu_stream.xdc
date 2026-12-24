# IMU stream on the PYNQ-Z2. The IMU pins are the same as in Assignment 1 (PMOD B).
set_property -dict {PACKAGE_PIN W14 IOSTANDARD LVCMOS33} [get_ports CS]
set_property -dict {PACKAGE_PIN Y14 IOSTANDARD LVCMOS33 PULLDOWN TRUE} [get_ports MISO]
set_property -dict {PACKAGE_PIN T11 IOSTANDARD LVCMOS33} [get_ports MOSI]
set_property -dict {PACKAGE_PIN T10 IOSTANDARD LVCMOS33} [get_ports SCLK]

# LD0: sensor running. LD1: changes every 32 samples.
set_property -dict {PACKAGE_PIN R14 IOSTANDARD LVCMOS33} [get_ports {led[0]}]
set_property -dict {PACKAGE_PIN P14 IOSTANDARD LVCMOS33} [get_ports {led[1]}]

# Slow signals (1 MHz SPI, LEDs); MISO is synchronized in imu_reader.
set_false_path -from [get_ports MISO]
set_false_path -to [get_ports {CS MOSI SCLK led[*]}]
