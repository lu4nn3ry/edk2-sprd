# Ubuntu Base rootfs for hawaii QEMU validation

This rootfs exists only to prove the UEFI → kernel → Ubuntu userspace path in
QEMU. It is **not** a flashable artifact and is never written to the Moto E32.

## Build

```sh
OUT=/tmp/opencode/hawaii-qemu-out tools/build_hawaii_ubuntu_rootfs.sh
OUT=/tmp/opencode/hawaii-qemu-out PROFILE=ubuntu tools/build_hawaii_qemu_esp.sh
```

The builder:

- extracts the pinned `ubuntu-base-24.04.5-base-arm64.tar.gz`
  (`a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2`);
- adds pinned arm64 `systemd`, `systemd-sysv` and their libraries (Ubuntu Base
  ships `libsystemd0` but not the init binary);
- creates a 1 GiB GPT image with a single ext4 partition
  (`PARTUUID=b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31`, filesystem UUID
  `f4e8d6d6-4ac4-4e1f-8f78-fdd485e47283`);
- fixes `/sbin/init`, the ELF interpreter symlink and the serial getty that
  Ubuntu Base cannot provide without `udev`.

The ESP contains only `Image`, `hawaii.dtb`, the validation `qemu-virt.dtb`
and `startup.nsh`; it passes `root=PARTUUID=...` and `init=/sbin/init`.

## Boot and check

```sh
PROFILE=ubuntu OUT=/tmp/opencode/hawaii-qemu-out TIMEOUT=60 \
  tools/run_hawaii_qemu.sh
python3 tools/check_hawaii_qemu.py \
  --log /tmp/opencode/hawaii-qemu-out/qemu-run.log \
  --gate ubuntu --results validation/results/step6.json
```

Success looks like:

```
VFS: Mounted root (ext4 filesystem) readonly on device 254:1.
systemd[1]: Reached target multi-user.target - Multi-User System.
HAWAII-UBUNTU-HANDOFF-OK
Ubuntu 24.04.5 LTS hawaii ttyAMA0
hawaii login:
```

The validation root password is `hawaii`. Do not reuse it outside QEMU.

## Known validation-only gaps

- No `udev`, so device units are not synthesised; `hawaii-serial-getty.service`
  starts `agetty` directly.
- No UFS, DSI panel, touch or Wi-Fi: the kernel uses the QEMU `virt` DTB and
  virtio storage. The production hawaii DTB and boot image are untouched.
- The watchdog at `0x644e0000` is not disarmed here; that remains a hardware
  gate before any device cycle.
