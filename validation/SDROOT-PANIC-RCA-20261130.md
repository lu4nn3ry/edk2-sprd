# SD-root cycle 20261130-133152 — panic root cause and fix

> **CORRECTED 2026-11-30:** the USB-gadget/configfs theory below was superseded
> by the pstore `Call trace`, which points to the Unisoc UFS driver
> (`ufshcd_ungate_work` → `ufs_sprd_hibern8_notify` → `complete` on a dangling
> stack `struct completion`). See `SDROOT-PANIC-RCA-CORRECTED-20261130.md`.
> The gadget-to-systemd change remains valid hygiene but is not the panic fix.

## Symptom

Hardware cycle `20261130-133152-SDROOT-UBUNTU` wrote the SD-root image to
`boot_a`, selected A with `fastboot set_active a`, and released boot with
`fastboot continue`. The host briefly saw an RNDIS interface
(`enx0a6fa867360d`, configured at `192.168.2.2/24`) but SSH never answered.
The photo sent by the user (`file_44.jpg`, OCR cross-checked with the user's
own reading in message 1974) shows:

```
kernel: start_kernel / setup_arch / memory initialize / drivers initialize / starting /init
[30.367343] c0 Unable to handle kernel NULL pointer dereference at virtual address 00000000
[30.368091] c0 Internal error: Oops: 96000005 [#1] PREEMPT SMP
[30.371303] c0 Call trace:
[30.380755] c0 Kernel panic - not syncing: Fatal exception
```

The phone then dropped off USB (only BootROM `1782:4d00` remained) and was
recovered to Android B with the proven BROM `set_active b` helper
(`brom-recovery-20261130.log`): `slot_suffix '_b'`, CRC valid, boot order
`b, a`. `boot_b` is unchanged (`9af73f3d…`).

## What was actually tested

The boot image was byte-identical to the known-good Halium 11 control except
for the initrd:

| field | control `boot_halium11-switch-avb.img` | failed `boot_halium11-sdroot.img` |
|---|---|---|
| kernel sha256 | `5a1b0d82e20a9ecb…` | **same** |
| DTB sha256 | `3db8098fbe2b609c…` | **same** |
| cmdline | `console=ttyS1,115200n8 buildvariant=user console=tty0 androidboot.hardware=hawaii` | **same** |
| initrd | Halium stock | SD-root variant |

So the panic is caused by something the new initrd/userspace does, not by the
kernel image, DTB, cmdline or AVB layout.

## Decisive evidence: the `misc` breadcrumbs

The initrd writes `HYBRIS:<step>` to `misc+0x3000` at each stage. Read back
from Android after the failed cycle:

```
misc+0x3000: HYBRIS:switchroot-sd
misc+0x3100: DIAG:Dno Tno Byes Sno Ino Kyes Rno
```

`switchroot-sd` is written **after** `hawaii_usb_net()` returns and immediately
before `exec switch_root /target /init`. Therefore:

- the SD ext4 mount succeeded;
- the rootfs staging succeeded;
- the initrd RNDIS gadget was created (the host interface proves it);
- the panic happened **after** the handoff to systemd, not inside the initrd.

The most probable trigger is systemd's `modprobe@configfs.service` remounting
configfs and tearing down the gadget created by the initrd; the Unisoc
`musb-hdrc.0.auto` gadget driver then dereferences a stale pointer. This also
explains why the host RNDIS interface appeared and then disappeared at about
the time systemd started.

## Fix (one change per cycle)

1. `build_sdroot_initrd.py` gained `--no-initrd-usb-net`; the hardware and QEMU
   initrds are now built without the `hawaii_usb_net` call.
2. The gadget is created by `hawaii-usb-rndis.service` inside the booted
   Ubuntu, with `After=modprobe@configfs.service` and
   `Wants=modprobe@configfs.service`, so configfs is already in its final
   state when the gadget is bound to the UDC.
3. `hawaii-sshd.service` has `After=` / `Wants=` on the RNDIS unit.
4. `validate_sdroot_image.py` extended from 11 to 19 checks: it now rejects an
   initrd that still creates the gadget and asserts the systemd unit, the
   enabled symlink, the host key, `authorized_keys`, `libkeyutils.so.1`, the
   `sshd` user and the B-restore helper are staged.

New artifacts:

| artifact | sha256 |
|---|---|
| `boot_halium11-sdroot.img` | `541b183fff01cb5946e7ef78ceabf74fe55dd354118a28f11993659c3481f0ed` |
| production initrd | `47c609e8285c0c36490180ebfc76172af7b2cbccbd8d9b926b41c165bcf96f81` |
| QEMU initrd | `5d672c6fceacc407759ebcee999c4d63c5e325138af909e2e23fdfede9e81fd9` |

Static validation: **19/19 PASS**. The kernel, DTB, cmdline, geometry and AVB
footer remain identical to the control.

Local QEMU proof of this exact initrd (`-M virt`, validation kernel, validation
rootfs GPT ttyAMA0, `hostfwd=tcp::2262-:22`):

```
ssh -i .../ssh/client_ed25519 -p 2262 root@127.0.0.1 \
    'echo HAWAII-SSH-OK; hostname; grep -m1 PRETTY_NAME /etc/os-release; \
     systemctl is-active hawaii-usb-rndis.service; \
     systemctl is-active hawaii-sshd.service; cat /proc/cmdline'
```

Output:

```
HAWAII-SSH-OK
hawaii
PRETTY_NAME="Ubuntu 24.04.5 LTS"
active
active
console=ttyAMA0 earlycon=pl011,0x9000000 loglevel=8 init=/init
```

QEMU log: `Starting hawaii-usb-rndis.service`, `HAWAII-UBUNTU-HANDOFF-OK`,
no panic. Log sha256 `f0f54f8165998765f44f3e183899c066435fbc2a6c29b158ee4745131840e65d`.

## Scope

This is still a local prerequisite. The gate requires a hardware cycle with
real SSH evidence from the phone and an unchanged `boot_b`. No flash is
authorized until the local QEMU proof of this exact image passes.
