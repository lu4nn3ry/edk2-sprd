## @file
# QEMU-only DXE additions for the hawaii firmware validation image.
#
# Included through DEVICE_DXE_FV_COMPONENTS only by hawaii-qemu.dsc. Never
# referenced by hawaii.dsc or by any flashable boot.img.
#
# SPDX-License-Identifier: BSD-2-Clause-Patent
##

!include Platform/Motorola/ums9230/hawaii/hawaii.fdf.inc

  # Expose a FAT ESP on QEMU's virtio-blk device so the shell can reach the
  # validation kernel, DTB and initramfs. Production boot images do not
  # contain either of these drivers.
  INF Silicon/Spreadtrum/ums9230/QemuVirtioMmioDxe/QemuVirtioMmioDxe.inf
  INF OvmfPkg/VirtioBlkDxe/VirtioBlk.inf
