# SD-root Ubuntu + SSH local proof (2026-11-30)

Gate: pre-hardware proof for the E32 SD-root Ubuntu responsiveness gate.
No device write has happened in this gate; `boot_b` remains read-only.

## Change under test

Two changes, staged together into one `boot_a` image:

1. Replace the Halium 11 initrd with the SD-root variant: mount
   `/dev/block/mmcblk1p2` (plain ext4 `hawaii-ubuntu`, UUID
   `f4e8d6d6-4ac4-4e1f-8f78-fdd485e47283`) directly on `/target` and
   `switch_root` into it.  Kernel, DTB, cmdline and AVB geometry are the
   stock Halium 11 control (`boot_halium11-switch-avb.img`).
2. Stage into the rootfs before `switch_root`: OpenSSH config, Ed25519 host
   key, `root` authorized_keys, a real systemd `wants` symlink, a B-slot
   `misc` restore helper, the `sshd` passwd/group entries and the missing
   `libkeyutils.so.1` arm64 library.

Boot on hardware: `fastboot set_active a` (not one-try `misc`) followed by
`fastboot continue`.  USB network is RNDIS (`CONFIG_USB_CONFIGFS_RNDIS=y`,
`CONFIG_USB_F_RNDIS=y`; ECM is not compiled in the stock kernel).

## Root cause fixed during this gate

The first staged `sshd` kept restarting with exit 127.  Serial login into the
QEMU rootfs showed:

```
/usr/sbin/sshd: error while loading shared libraries: libkeyutils.so.1:
cannot open shared object file: No such file or directory
```

A recursive `DT_NEEDED` walk over `sshd` and `ssh` found exactly one missing
library.  It was added from the Ubuntu noble arm64 package
`libkeyutils1_1.6.3-3build1_arm64.deb` (sha256
`a58e06275e8e2010be20f367b7f2263e56130c04cb83523f29ae94555705ea59` for
`libkeyutils.so.1.10`).  The `sshd` user/group entries were also staged,
because modern OpenSSH privilege separation needs them; the rootfs had only
`root:x:0:0`.

## Evidence

QEMU proof (`-M virt -cpu cortex-a57 -nographic -smp 2 -m 2048`, validation
kernel `2c5f629…`, validation rootfs GPT ttyAMA0, `-netdev
user,hostfwd=tcp::2260-:22`):

```
ssh -i /home/luan/unixnu/artifacts/halium-sdroot/ssh/client_ed25519 \
    -o StrictHostKeyChecking=no -o BatchMode=yes -p 2260 root@127.0.0.1 \
    'echo HAWAII-SSH-OK; hostname; grep -m1 PRETTY_NAME /etc/os-release; \
     systemctl is-active hawaii-sshd.service; cat /proc/cmdline; \
     ls -l /hawaii-misc-b.bin /usr/local/sbin/hawaii-restore-b.sh'
```

Output:

```
HAWAII-SSH-OK
hawaii
PRETTY_NAME="Ubuntu 24.04.5 LTS"
active
console=ttyAMA0 earlycon=pl011,0x9000000 loglevel=8 init=/init
-rw-r--r-- 1 root root 1048576 ... /hawaii-misc-b.bin
-rwxr-xr-x 1 root root 788 ... /usr/local/sbin/hawaii-restore-b.sh
```

QEMU log markers: `rootfs-staged`, `HAWAII-UBUNTU-HANDOFF-OK`,
`Started hawaii-sshd.service`.

Static validation: 11/11 PASS (geometry, cmdline, AVB footer, kernel and DTB
identical to control, init mounts SD ext4, writes misc markers, switches
root).

Hashes:

| artifact | sha256 |
|---|---|
| `boot_halium11-sdroot.img` | `e5a0fea50b4347212a5f611d700d1d5c753ab3356b63f0cc78355f11e8fddfc8` |
| production initrd `initrd-halium11-sdroot.cpio.gz` | `648706ec4077e69d73f058079143073d92d0451ba5f5ce1a9f941153b248b58b` |
| QEMU initrd `initrd-halium11-qemu-plain.cpio.gz` | `62eb690b27ae5e6951f2f3cf8b9656a35def18b7f5cd7ee2c27d2b4381190e03` |
| QEMU proof log | `ca9e99408984faf9bb68dcd367b50b2925015203e84de88a1fe77288435f5266` |
| client public key | `351e83ec21a2642dde0fc29749698f085803f6f3fd16f931d85a3aaf50fa0818` |

## Scope

This closes only the **local** prerequisite.  The gate itself still requires:

- one controlled hardware cycle with backup and `set_active a` + `continue`;
- real host-side RNDIS interface and SSH evidence from the phone;
- slot B restored and `boot_b` hash unchanged (`9af73f3d…`).

Artifacts live under `/home/luan/unixnu/artifacts/halium-sdroot/`, never
`/tmp`.  Do not repeat cycles with `boot_kernel_payload_avb.img`.
