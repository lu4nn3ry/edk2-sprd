# Gate 8c — RAM ESP carries a bootable EFI kernel (2026-11-30)

Status: **PASS locally**. No device write. This closes the gap found in the
`8d1c0d20…` hardware cycle: the previous RAM ESP held only the marker text,
so BDS reached the UEFI Shell with no `Image` to load.

## What changed

`tools/build_hawaii_hw_esp.py` now selects FAT16 for volumes below 32 MiB.
With one sector per cluster, a 16 MiB volume has 32 768 clusters — below the
FAT32 minimum of 65 525. `mkfs.vfat -F32` wrote a non-compliant FAT32 that
`FatDxe` silently refused to mount; no `Installed Fat filesystem` line and no
`FSOpen` followed. The 8 MiB gate-8a ESP landed in FAT12 and worked. The
kernel-bearing ESP is 16 MiB, so FAT16 is the correct choice.

## Payload staged in the RAM ESP

```
HAWAII-ESP.TXT                 marker
Image                         13,324,800 bytes  (PE32+ zboot, sha b5b90d33…)
hawaii.dtb                    43,179 bytes
startup.nsh                   Image dtb=\hawaii.dtb init=/sbin/init
                              root=PARTUUID=b7a9c1de-… rootwait
                              console=ttyS1,115200
                              earlycon=uart8250,mmio32,0x200B0000,115200n8
```

The 44 MiB non-zboot kernel cannot fit the 16 MiB carveout; `Image.zboot`
does. Image: `/home/luan/unixnu/artifacts/cycles/20261130-ram-esp-kernel-payload/hawaii-ram-esp-kernel.img`.

## QEMU proof (RAM ESP only, no virtio ESP disk)

Command: `qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a55 -m 4G`
with `-device loader,file=qemu-ram-esp-kernel.img,addr=0x86000000`, the
production-style `uefi-hawaii-kernel`, the Ubuntu GPT rootfs on virtio-blk,
and **no** ESP on virtio. The `startup.nsh` used `dtb=\qemu-virt.dtb`
(validation-only DTB); the production version uses `hawaii.dtb`.

| marker | result |
|---|---|
| `HawaiiEspDxe: RAM ESP 0x86000000 + 0x1000000 as BlockIo` | PASS |
| `Installed Fat filesystem on …` | PASS |
| `FSOpen: Open '\startup.nsh' Success` | PASS |
| `FSOpen: Open '\Image' Success` | PASS |
| `FSOpen: Open 'qemu-virt.dtb' Success` | PASS |
| `Linux version 7.1.0-rc1-…` | PASS |
| `VFS: Mounted root (ext4 filesystem) readonly on device 254:1` | PASS |
| `systemd[1]: systemd 255.4… running in system mode` | PASS |
| `HAWAII-UBUNTU-HANDOFF-OK` / `hawaii login:` | PASS |
| `Synchronous Exception` / `ASSERT` | absent |

Log:
`/home/luan/unixnu/artifacts/cycles/20261130-ram-esp-kernel-payload/qemu/qemu-run-fat16.log`
(1 724 lines). This is the first local proof that the firmware can load Linux
from the RAM ESP without SDHCI/UFS DXE in firmware.

## Still open

- Hardware proof of SSH/ECM. The `8d1c0d20…` cycle also showed a recurring
  ~5 min `cm4_watchdog_timeout` reset; the `WDT_INT_CLR` fix did not stop it.
  The new payload boots in seconds, so the SSH gate can be attempted inside
  that window, but the watchdog is an independent open issue.
- Production image with the new ESP must be built, hashed and geometrically
  checked before any flash.
