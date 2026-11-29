## @file
# QEMU-only validation variant of the hawaii firmware.
#
# It is identical to hawaii.dsc except that DebugLib/SerialPortLib are routed
# through ARM semihosting so SEC/PEI/DXE/BDS messages are visible under
# `qemu-system-aarch64 -semihosting-config enable=on,target=native`.
# This DSC is never used to produce a flashable boot.img.
#
# SPDX-License-Identifier: BSD-2-Clause-Patent
##

[Defines]
  DEFINE QEMU_SEMIHOST           = 1

!include Platform/Motorola/ums9230/hawaii/hawaii.dsc

[Defines]
  # Swap in the QEMU-only FV additions after hawaii.dsc has set the board
  # default. This keeps the production FDF include and boot.img untouched.
  DEVICE_DXE_FV_COMPONENTS = Platform/Motorola/ums9230/hawaii/hawaii-qemu.fdf.inc

[LibraryClasses.common]
  SemihostLib|ArmPkg/Library/SemihostLib/SemihostLib.inf
  PlatformMemoryMapLib|Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLibQemu/PlatformMemoryMapLibQemu.inf
  VirtioLib|OvmfPkg/Library/VirtioLib/VirtioLib.inf
  VirtioMmioDeviceLib|OvmfPkg/Library/VirtioMmioDeviceLib/VirtioMmioDeviceLib.inf

[Components.common]
  Silicon/Spreadtrum/ums9230/QemuVirtioMmioDxe/QemuVirtioMmioDxe.inf
  OvmfPkg/VirtioBlkDxe/VirtioBlk.inf

[BuildOptions.common]
  # `-D QEMU_SEMIHOST=1` is a DSC macro, not a C preprocessor define. Pass
  # the same flag to the compiler so PlatformBm.c can demote Simple Init to
  # an APP-only option and let BDS boot the UEFI Shell deterministically.
  # Keep the base hawaii flags because this section overrides them.
  GCC:*_*_AARCH64_CC_FLAGS = -DENABLE_SIMPLE_INIT -DLOW_RAM -DQEMU_SEMIHOST=1

[PcdsFixedAtBuild.common]
  # Validation-only RAM ESP. run_hawaii_qemu.sh loads the same FAT image at
  # this address with QEMU's -device loader when RAM_ESP=1; production keeps
  # 0x82100000 via the BootShim copy.
  gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase|0x86000000
  # 28.7 MiB FVMAIN is decompressed into the DXE heap; stock 16 MiB is too small.
  # Production moves the pool to 0x94400000; this validation build keeps the
  # original base because PlatformMemoryMapLibQemu describes the heap there.
  gSprdTokenSpaceGuid.PcdUefiMemPoolBase|0x81000000
  gSprdTokenSpaceGuid.PcdUefiMemPoolSize|0x04000000
  # QEMU virt places the GIC here; hawaii's 0x10000000 is not mapped in this
  # validation build. Keep the board values untouched in hawaii.dsc/ums9230.dsc.
  gArmTokenSpaceGuid.PcdGicDistributorBase|0x08000000
  gArmTokenSpaceGuid.PcdGicRedistributorsBase|0x080A0000
  gArmTokenSpaceGuid.PcdGicInterruptInterfaceBase|0x08010000
  # Keep the saved DTB pointer outside the QEMU DXE heap; 0x82000000 is
  # overwritten by the heap before KernelFdtDxe consumes it.
  gSimpleInitTokenSpaceGuid.PcdDeviceTreeStore|0x807C0000
