# Builds the gesture recognizer for the PYNQ-Z2 with Vivado 2026.1: the IMU reader from
# build_imu_stream.tcl plus the CNN accelerator, the SNN accelerator, two buttons and two LEDs.
#
#   ./build.sh vivado          (after ./build.sh hls)
#
# Results in build/gesture/: gesture.xsa for Vitis, utilization.rpt, timing.rpt, power.rpt
# and the Vivado project (vivado/gesture.xpr). Running it again starts over.

set root    [file normalize [file join [file dirname [info script]] .. ..]]
set out_dir [file join $root build gesture]
file mkdir $out_dir

foreach m {cnn snn} {
    set ip($m) [file join $root build hls $m ${m}_top hls impl ip]
    if {![file exists [file join $ip($m) component.xml]]} { error "No $m accelerator in $ip($m). Run ./build.sh hls first." }
}

# Board files installed from the Vivado Store are in the home directory
set stores [glob -nocomplain -directory $::env(HOME) .Xilinx/Vivado/*/xhub/board_store/xilinx_board_store]
if {[llength $stores] > 0} { set_param board.repoPaths $stores }

set board [lindex [get_board_parts -quiet -latest_file_version *:pynq-z2:*] 0]
if {$board eq ""} {
    error "PYNQ-Z2 board files not found. Install them in Vivado: Tools > Vivado Store > Boards > PYNQ-Z2."
}

create_project -force gesture [file join $out_dir vivado] -part xc7z020clg400-1
set_property board_part $board [current_project]
set_property target_language VHDL [current_project]
set_property ip_repo_paths [list $ip(cnn) $ip(snn)] [current_project]
update_ip_catalog -rebuild

add_files -norecurse [file join $root hardware imu imu_reader.vhd]
add_files -fileset constrs_1 -norecurse [list [file join $root hardware imu imu_stream.xdc] [file join $root hardware vivado gesture.xdc]]
update_compile_order -fileset sources_1

# ---- block design ------------------------------------------------------------
create_bd_design design_1

set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7 ps7]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 \
    -config {make_external "FIXED_IO, DDR" apply_board_preset "1" Master "Disable" Slave "Disable"} $ps
set_property -dict [list \
    CONFIG.PCW_USE_M_AXI_GP0 1 \
    CONFIG.PCW_USE_S_AXI_HP0 1 \
    CONFIG.PCW_EN_CLK0_PORT 1 \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100 \
    CONFIG.PCW_UART0_PERIPHERAL_ENABLE 1 \
    CONFIG.PCW_UART0_UART0_IO {MIO 14 .. 15}] $ps

create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset rst_100M

# IMU reader and its BRAM, as in build_imu_stream.tcl
create_bd_cell -type module -reference imu_reader imu_reader_0
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl bram_ctrl
set_property CONFIG.SINGLE_PORT_BRAM 1 [get_bd_cells bram_ctrl]
create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen bram
set_property CONFIG.Memory_Type True_Dual_Port_RAM [get_bd_cells bram]

# The two accelerators have the same ports: s_axi_control and m_axi_gmem
create_bd_cell -type ip -vlnv xilinx.com:hls:cnn_top cnn
create_bd_cell -type ip -vlnv xilinx.com:hls:snn_top snn

# Channel 1: buttons, channel 2: LEDs
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio gpio
set_property -dict [list CONFIG.C_GPIO_WIDTH 2 CONFIG.C_ALL_INPUTS 1 CONFIG.C_IS_DUAL 1 \
    CONFIG.C_GPIO2_WIDTH 2 CONFIG.C_ALL_OUTPUTS_2 1] [get_bd_cells gpio]

# Registers: PS -> four peripherals. Memory: two accelerators -> DDR.
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect axi_smc
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 4] [get_bd_cells axi_smc]
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect mem_smc
set_property -dict [list CONFIG.NUM_SI 2 CONFIG.NUM_MI 1] [get_bd_cells mem_smc]

connect_bd_net [get_bd_pins ps7/FCLK_CLK0] \
    [get_bd_pins ps7/M_AXI_GP0_ACLK] [get_bd_pins ps7/S_AXI_HP0_ACLK] [get_bd_pins rst_100M/slowest_sync_clk] \
    [get_bd_pins axi_smc/aclk] [get_bd_pins mem_smc/aclk] [get_bd_pins bram_ctrl/s_axi_aclk] \
    [get_bd_pins gpio/s_axi_aclk] [get_bd_pins cnn/ap_clk] [get_bd_pins snn/ap_clk] [get_bd_pins imu_reader_0/clk]
connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins rst_100M/ext_reset_in]
connect_bd_net [get_bd_pins rst_100M/peripheral_aresetn] \
    [get_bd_pins axi_smc/aresetn] [get_bd_pins mem_smc/aresetn] [get_bd_pins bram_ctrl/s_axi_aresetn] \
    [get_bd_pins gpio/s_axi_aresetn] [get_bd_pins cnn/ap_rst_n] [get_bd_pins snn/ap_rst_n] [get_bd_pins imu_reader_0/resetn]

connect_bd_intf_net [get_bd_intf_pins ps7/M_AXI_GP0]        [get_bd_intf_pins axi_smc/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_smc/M00_AXI]      [get_bd_intf_pins bram_ctrl/S_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_smc/M01_AXI]      [get_bd_intf_pins cnn/s_axi_control]
connect_bd_intf_net [get_bd_intf_pins axi_smc/M02_AXI]      [get_bd_intf_pins snn/s_axi_control]
connect_bd_intf_net [get_bd_intf_pins axi_smc/M03_AXI]      [get_bd_intf_pins gpio/S_AXI]
connect_bd_intf_net [get_bd_intf_pins cnn/m_axi_gmem]       [get_bd_intf_pins mem_smc/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins snn/m_axi_gmem]       [get_bd_intf_pins mem_smc/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins mem_smc/M00_AXI]      [get_bd_intf_pins ps7/S_AXI_HP0]
connect_bd_intf_net [get_bd_intf_pins bram_ctrl/BRAM_PORTA] [get_bd_intf_pins bram/BRAM_PORTA]
connect_bd_intf_net [get_bd_intf_pins imu_reader_0/BRAM_PORT] [get_bd_intf_pins bram/BRAM_PORTB]

foreach {port dir} {CS O SCLK O MOSI O MISO I} {
    create_bd_port -dir $dir $port
    connect_bd_net [get_bd_ports $port] [get_bd_pins imu_reader_0/$port]
}
create_bd_port -dir O -from 1 -to 0 led
connect_bd_net [get_bd_ports led] [get_bd_pins imu_reader_0/led]
create_bd_port -dir I -from 1 -to 0 btn
connect_bd_net [get_bd_ports btn] [get_bd_pins gpio/gpio_io_i]
create_bd_port -dir O -from 1 -to 0 go_led
connect_bd_net [get_bd_ports go_led] [get_bd_pins gpio/gpio2_io_o]

# Must match the addresses in software/board/gesture/main.cpp
set data [get_bd_addr_spaces ps7/Data]
assign_bd_address -offset 0x40000000 -range 8K  -target_address_space $data [get_bd_addr_segs bram_ctrl/S_AXI/Mem0]
assign_bd_address -offset 0x43C00000 -range 64K -target_address_space $data [get_bd_addr_segs cnn/s_axi_control/Reg]
assign_bd_address -offset 0x43C10000 -range 64K -target_address_space $data [get_bd_addr_segs snn/s_axi_control/Reg]
assign_bd_address -offset 0x41200000 -range 64K -target_address_space $data [get_bd_addr_segs gpio/S_AXI/Reg]
assign_bd_address                                # DDR for the two accelerators

validate_bd_design
save_bd_design
set bd_file [get_files design_1.bd]
add_files -norecurse [make_wrapper -files $bd_file -top]
set_property top design_1_wrapper [get_filesets sources_1]
update_compile_order -fileset sources_1

# ---- synthesis, implementation, bitstream --------------------------------------
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "The build failed. Open [file join $out_dir vivado gesture.xpr] in Vivado and look at the messages."
}

open_run impl_1
report_utilization -hierarchical -file [file join $out_dir utilization.rpt]
report_timing_summary -file [file join $out_dir timing.rpt]
report_power -file [file join $out_dir power.rpt]
set wns [get_property SLACK [get_timing_paths -max_paths 1 -setup]]
if {$wns < 0} { error "Timing is not met (WNS $wns ns). See timing.rpt." }

write_hw_platform -fixed -include_bit -force -file [file join $out_dir gesture.xsa]
puts "DONE. WNS $wns ns. Next: ./build.sh app"
