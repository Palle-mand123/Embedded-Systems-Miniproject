# Builds the IMU stream hardware for the PYNQ-Z2 with Vivado 2026.1.
#
#   vivado -mode batch -source hardware/vivado/build_imu_stream.tcl
#
# Results in build/imu_stream/: imu_stream.xsa for Vitis, utilization.rpt, timing.rpt
# and the Vivado project (vivado/imu_stream.xpr). Running it again starts over.

set root    [file normalize [file join [file dirname [info script]] .. ..]]
set out_dir [file join $root build imu_stream]
file mkdir $out_dir

# Board files installed from the Vivado Store are in the home directory
set stores [glob -nocomplain -directory $::env(HOME) .Xilinx/Vivado/*/xhub/board_store/xilinx_board_store]
if {[llength $stores] > 0} { set_param board.repoPaths $stores }

set board [lindex [get_board_parts -quiet -latest_file_version *:pynq-z2:*] 0]
if {$board eq ""} {
    error "PYNQ-Z2 board files not found. Install them in Vivado: Tools > Vivado Store > Boards > PYNQ-Z2."
}

create_project -force imu_stream [file join $out_dir vivado] -part xc7z020clg400-1
set_property board_part $board [current_project]
set_property target_language VHDL [current_project]

add_files -norecurse [file join $root hardware imu imu_reader.vhd]
add_files -fileset constrs_1 -norecurse [file join $root hardware imu imu_stream.xdc]
add_files -fileset sim_1 -norecurse [file join $root hardware testbench tb_imu_reader.vhd]
set_property file_type {VHDL 2008} [get_files tb_imu_reader.vhd]
set_property top tb_imu_reader [get_filesets sim_1]
update_compile_order -fileset sources_1

# ---- block design ------------------------------------------------------------
create_bd_design design_1

set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7 ps7]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 \
    -config {make_external "FIXED_IO, DDR" apply_board_preset "1" Master "Disable" Slave "Disable"} $ps
set_property -dict [list \
    CONFIG.PCW_USE_M_AXI_GP0 1 \
    CONFIG.PCW_EN_CLK0_PORT 1 \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100 \
    CONFIG.PCW_UART0_PERIPHERAL_ENABLE 1 \
    CONFIG.PCW_UART0_UART0_IO {MIO 14 .. 15}] $ps

create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset rst_100M
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect axi_smc
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1] [get_bd_cells axi_smc]
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl bram_ctrl
set_property CONFIG.SINGLE_PORT_BRAM 1 [get_bd_cells bram_ctrl]
create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen bram
set_property CONFIG.Memory_Type True_Dual_Port_RAM [get_bd_cells bram]
create_bd_cell -type module -reference imu_reader imu_reader_0

connect_bd_net [get_bd_pins ps7/FCLK_CLK0] \
    [get_bd_pins ps7/M_AXI_GP0_ACLK] [get_bd_pins rst_100M/slowest_sync_clk] \
    [get_bd_pins axi_smc/aclk] [get_bd_pins bram_ctrl/s_axi_aclk] [get_bd_pins imu_reader_0/clk]
connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins rst_100M/ext_reset_in]
connect_bd_net [get_bd_pins rst_100M/peripheral_aresetn] \
    [get_bd_pins axi_smc/aresetn] [get_bd_pins bram_ctrl/s_axi_aresetn] [get_bd_pins imu_reader_0/resetn]

connect_bd_intf_net [get_bd_intf_pins ps7/M_AXI_GP0]        [get_bd_intf_pins axi_smc/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_smc/M00_AXI]      [get_bd_intf_pins bram_ctrl/S_AXI]
connect_bd_intf_net [get_bd_intf_pins bram_ctrl/BRAM_PORTA] [get_bd_intf_pins bram/BRAM_PORTA]
connect_bd_intf_net [get_bd_intf_pins imu_reader_0/BRAM_PORT] [get_bd_intf_pins bram/BRAM_PORTB]

foreach {port dir} {CS O SCLK O MOSI O MISO I} {
    create_bd_port -dir $dir $port
    connect_bd_net [get_bd_ports $port] [get_bd_pins imu_reader_0/$port]
}
create_bd_port -dir O -from 1 -to 0 led
connect_bd_net [get_bd_ports led] [get_bd_pins imu_reader_0/led]

# Must match BRAM_BASE in software/board/imu_stream/main.c
assign_bd_address -offset 0x40000000 -range 8K \
    -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs bram_ctrl/S_AXI/Mem0]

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
    error "The build failed. Open [file join $out_dir vivado imu_stream.xpr] in Vivado and look at the messages."
}

open_run impl_1
report_utilization -hierarchical -file [file join $out_dir utilization.rpt]
report_timing_summary -file [file join $out_dir timing.rpt]
set wns [get_property SLACK [get_timing_paths -max_paths 1 -setup]]
if {$wns < 0} { error "Timing is not met (WNS $wns ns). See timing.rpt." }

write_hw_platform -fixed -include_bit -force -file [file join $out_dir imu_stream.xsa]
puts "DONE. WNS $wns ns. Hardware for Vitis: [file join $out_dir imu_stream.xsa]"
