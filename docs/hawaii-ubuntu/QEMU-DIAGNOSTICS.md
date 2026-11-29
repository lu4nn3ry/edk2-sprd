# QEMU-only diagnostics (hawaii UEFI)

Read-only validation notes. None of these changes affect `hawaii.dsc` or the
flashable `boot.img`; they live in `hawaii-qemu.dsc`, `hawaii-qemu.fdf.inc`,
the QEMU-only memory map library and the QEMU-only virtio driver.

## 1. GIC CPU interface

`ArmGicDxe` first faulted with `FAR 0x0`, then with `FAR 0x08060008`. Dumping
the QEMU `virt` DTB (`-machine dumpdtb=...`) showed that with
`gic-version=2` the distributor is at `0x08000000` but the CPU interface is at
`0x08010000`, not `0x08060000`. The QEMU DSC now sets:

- `PcdGicDistributorBase = 0x08000000`
- `PcdGicRedistributorsBase = 0x080A0000`
- `PcdGicInterruptInterfaceBase = 0x08010000`

and the QEMU memory map declares `GICC` at `0x08010000`. With that fix the DXE
core dispatches all drivers through `BdsDxe`, `ConSplitterDxe`, `Fat.efi`,
`TerminalDxe`, `DtPlatformDxe`, `SmbiosDxe`, `SetupBrowser` and `LogoDxe`.

## 2. Saved DTB pointer

`PrePi` stores the QEMU-provided DTB pointer (`x0`) at
`PcdDeviceTreeStore`. The board value is `0x82000000`, which in the QEMU build
lies inside the 64 MiB DXE heap starting at `0x81000000`. By the time
`KernelFdtDxe` dereferences it, the slot has been overwritten: the fault had
`FAR 0x17FFFFE093407E60` at `KernelFdtDxe.dll+0x112c`.

QEMU-only fix:

- reserve `DTB Store` at `0x807C0000` (4 KiB, `BsData`) in
  `PlatformMemoryMapLibQemu.c`;
- set `PcdDeviceTreeStore = 0x807C0000` in `hawaii-qemu.dsc`.

## 3. SimpleInit `free(NULL)`

BDS reaches `[Bds]Booting Simple Init` and loads `SimpleInitMain.efi`; the GUI
then faults at `SimpleInitMain.dll+0x000B86A8` with `FAR 0xFFFFFFFFFFFFFFF0`.
Disassembly shows:

```asm
b86a4: bl DebugPrint
b86a8: ldur w3, [x19, #-16]   ; x19 == 0
```

The call is `free(NULL)` inside `libs/compatible/malloc.c`: `CPOOL_HEAD` was
computed with `BASE_CR(Ptr, ...)` **before** the `Ptr != NULL` guard, so a
no-op `free(NULL)` instead dereferences `NULL - 32`. The build now applies
`patches/simpleinit-free-null.patch` idempotently (same pattern as the
BaseTools GCC 15 patch). This is a genuine C bug in the vendored SimpleInit,
not a hawaii-specific workaround.

## 4. Deterministic Shell boot

`-D QEMU_SEMIHOST=1` in the DSC is an EDK II macro, not a C preprocessor
define. The first attempt to guard the Simple Init option in `PlatformBm.c`
therefore had no effect and BDS kept booting `Boot0001: Simple Init`.
`hawaii-qemu.dsc` now has a `[BuildOptions.common]` section that passes the
same value to the compiler; the QEMU build registers Simple Init with
`LOAD_OPTION_CATEGORY_APP` so BDS skips it and boots `Boot0004: UEFI Shell`.

## 5. Storage for the kernel handoff

The QEMU `virt` machine has no USB controller and the firmware carries the
hawaii DTB (no virtio nodes), so the ordinary `VirtioFdtDxe` cannot discover
devices. A QEMU-only `QemuVirtioMmioDxe` probes the 32 MMIO slots at
`0x0A000000 + i*0x200` for the `virt` magic and calls
`VirtioMmioInstallDevice()`; `OvmfPkg/VirtioBlkDxe` then produces Block I/O.
Both are added only through `hawaii-qemu.fdf.inc`, referenced by
`DEVICE_DXE_FV_COMPONENTS` in `hawaii-qemu.dsc`.

`tools/build_hawaii_qemu_esp.sh` assembles a 128 MiB FAT32 ESP with the locally
built `Image`, the hawaii DTB, a QEMU `virt` DTB, a static busybox initramfs and
a `startup.nsh`. `tools/run_hawaii_qemu.sh` attaches it as the first
virtio-blk device when the image exists. Nothing here is flashable or touches
the device.

## 6. Logging and checks

`tools/run_hawaii_qemu.sh` rebuilds the semihosting variant and captures
`/tmp/opencode/hawaii-qemu-out/qemu-run.log`.
`tools/check_hawaii_qemu.py` turns that log plus static DSC/memory-map checks
into JSON suitable for `validation/results/stepN.json`.

A gate is only complete when the log shows the BDS stage with no
`Synchronous Exception` and no `ASSERT`.

## 7. Linux EFI stub handoff

The first kernel load ended with `Error: Image ... start failed: Load Error`.
GDB breakpoints in the PE/COFF entry showed the stub reaching
`efi_boot_kernel()` → `allocate_new_fdt_and_exit_boot()` and returning
`EFI_LOAD_ERROR` while constructing the new FDT. The cause was the command
line: `dtb=` and `initrd=` are opened by `handle_cmdline_files()` **relative
to the volume of the loaded Image**, so `fs0:\qemu-virt.dtb` was read as a
literal filename. `startup.nsh` now invokes bare `Image` (this Shell does not
accept `fs0:\Image` as a command) with `dtb=\qemu-virt.dtb` and
`initrd=\initrd.cpio.gz`.

The validation `/init` originally printed its marker and exited, which caused
`Kernel panic - not syncing: Attempted to kill init!`. It now remains PID 1
with `exec /bin/busybox sleep 3600`, leaving the handoff log clean until the
QEMU capture timeout.

Gate 5 evidence: `validation/REGRESSION-20261129-173345.md` and
`validation/results/step5.json` (29/29 PASS: virtio transport, block I/O, DTB
and initramfs load, `Linux version`, userspace marker, no panic). The use of a
QEMU `virt` DTB is strictly validation-only; the production hawaii DTB and
boot-image geometry are unchanged.

## 8. Ubuntu Base rootfs on a virtio disk

`tools/build_hawaii_ubuntu_rootfs.sh` extracts the pinned Ubuntu Base 24.04.5
arm64 tarball plus pinned `systemd` debs into an ext4 partition in a 1 GiB GPT
image (`PARTUUID=b7a9c1de-...`). The kernel selects it with `root=PARTUUID=...`
because QEMU discovers the rootfs before the ESP (`vda`), reversing the order
in which the disks are passed on the command line.

Four issues were needed to reach a login prompt:

- `mkfs.ext4 -E offset=1MiB` sized the filesystem to the end of the image and
  overran the GPT partition; the block count is now passed explicitly.
- `systemd-sysv` creates `/sbin/init -> ../lib/systemd/systemd`, but Ubuntu
  Base keeps `/lib` real and the binary is in `/usr/lib/systemd/systemd`.
- The binary's ELF interpreter `/lib/ld-linux-aarch64.so.1` is absent from the
  base tarball; a symlink to the multiarch loader is now created.
- Ubuntu Base has no `udev`, so `serial-getty@ttyAMA0.service` waits for a
  `dev-ttyAMA0.device` that is never synthesised. A device-independent
  `hawaii-serial-getty.service` starts `agetty` directly on `/dev/ttyAMA0`.

Gate 6 evidence: `validation/REGRESSION-20261129-180240.md` and
`validation/results/step6.json`: ext4 root mount, `systemd[1]`,
`Ubuntu 24.04.5 LTS hawaii ttyAMA0`, `hawaii login:` and the
`HAWAII-UBUNTU-HANDOFF-OK` unit marker, with no panic or ASSERT.

## 9. Watchdog disarm stays out of the QEMU build

The hawaii BootShim now clears the AP watchdog at `0x644e0000` before copying
the FD (`docs/hawaii-ubuntu/WATCHDOG.md`). The define is emitted only by the
hawaii build hook when `QEMU_SEMIHOST=false`; `tools/check_hawaii_qemu.py
--gate wdt` disassembles both variants and requires the sequence in the
production one and its absence in the QEMU one. `virt` has no watchdog at that
address, so compiling it into the validation payload would prove nothing.

Gate 7 re-runs both `linux` (busybox) and `ubuntu` profiles after the change.
The production DTB stock hash and `boot.img` geometry are unchanged.
