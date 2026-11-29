ARCH              = arm64
TARGET            = aarch64-linux-gnu
CROSS_COMPILE     = $(TARGET)-
CC                = $(CROSS_COMPILE)gcc
OBJCOPY           = $(CROSS_COMPILE)objcopy
# BOOTSHIM_FLAGS is supplied by device-specific build hooks. hawaii uses it
# to compile the production-only watchdog disarm sequence.
CFLAGS            = -DUEFI_BASE=$(UEFI_BASE) -DUEFI_SIZE=$(UEFI_SIZE) $(BOOTSHIM_FLAGS)

all: BootShim.elf BootShim.bin BootShim.Dualboot.elf BootShim.Dualboot.bin

BootShim.bin: BootShim.elf
	$(OBJCOPY) -O binary $< $@

BootShim.elf: BootShim.S
	$(CC) -c $< -o $@ $(CFLAGS)

BootShim.Dualboot.bin: BootShim.Dualboot.elf
	$(OBJCOPY) -O binary $< $@

BootShim.Dualboot.elf: BootShim.Dualboot.S
	$(CC) -c $< -o $@ $(CFLAGS)

BootShim.S:

BootShim.Dualboot.S: