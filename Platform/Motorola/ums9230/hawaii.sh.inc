# hawaii-specific build hooks.
#
# The AP watchdog at 0x644e0000 survives the cboot -> BootShim handoff with
# its clock enabled. The production BootShim must clear it before copying the
# firmware. The QEMU validation build uses a virt machine where that address
# is ordinary DRAM, so the sequence must not be compiled into that variant.

function platform_bootshim_flags(){
	if "${QEMU_SEMIHOST}"
	then
		return 0
	fi
	echo "-DHAWAII_WDT_DISARM=1"
}
