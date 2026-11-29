# hawaii kernel/DTS bring-up

Status: **local build validation in progress**. Nothing here is flashed until
the kernel, DTB and userspace handoff are proven off-device.

## Inputs

- Kernel tree: `/home/luan/unixnu/reference/linux-ums9230`
- Pinned commit: `4a5b97b821b846f9a25a99a4fdcb3040fd910965`
- Config fragment: `configs/hawaii-kernel.config`
- Board DTS: `configs/hawaii-board.dts`

The fragment is merged on top of `make defconfig`; the board DTS is installed
as `arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dts` for the build only.

## Build

```sh
tools/build_hawaii_kernel.sh
```

Artifacts land in `/tmp/opencode/hawaii-kernel-out`:

- `Image`
- `ums9230-moto-hawaii.dtb`
- `hawaii-kernel.final.config`
- `config.log`, `build.log`, `SHA256SUMS`

The script checks the pinned kernel commit, restores the kernel Makefile and
removes the temporary DTS on exit.

## Design choices

- **UFS is the root device**: `CONFIG_SCSI_UFSHCD[_PLATFORM]` and
  `CONFIG_SCSI_UFS_SPRD` are built in. MMC/SD remains available but is not the
  root path.
- **Console**: `stdout-path = "serial1:115200n8"` and SPRD UART built in;
  `earlycon`/`SERIAL_EARLYCON` is enabled for the first serial lines.
- **No panel driver yet**: the BOE NT36525C panel has no mainline driver in
  this tree. The bootloader's linear framebuffer at `0x9e000000` is exposed
  via `simple-framebuffer` + `CONFIG_DRM_SIMPLEDRM`, so a framebuffer console
  can exist without DSI/NT36525C support.
- **Secure world**: `sml-mem@b0000000` and `tos-mem@b0040000` stay `no-map`.
- **Watchdog**: `CONFIG_SPRD_WATCHDOG=y`; the DT node at `0x644e0000` comes
  from `ums9230.dtsi`.
- **RAM/carveouts**: 4 GiB at `0x80000000`; ramoops at `0xfff80000`; 128 MiB
  CMA; framebuffer region at `0x9e000000`.

## Deliberately out of scope for this first build

- NT36525C DSI panel init sequence and backlight.
- Touch controller.
- Wi-Fi/BT, modem, camera, audio.
- Ubuntu Base userspace and initramfs composition.

Those are separate gates after a clean kernel build and a proven
UEFI → kernel handoff.
