# Alpine 3.24.4 — prova local em QEMU

**Status: PASS** — 16 PASS, 0 FAIL.

- Artefato: apenas Alpine; Ubuntu, DTB de producao e aparelho intocados.
- Firmware: `UEFI hawaii` semihost, validacao local.
- Kernel: o mesmo kernel de diagnostico usado no gate de regressao.
- Rootfs: minirootfs Alpine 3.24.4 aarch64 + BusyBox init/getty.

## Checks

- **PASS** `minirootfs_pinned`: 4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de
- **PASS** `firmware_present`: /home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/qemu-out/uefi-hawaii-kernel
- **PASS** `kernel_present`: /home/luan/unixnu/artifacts/sd-ubuntu/kernel-fdtdiag-v6-out/Image.zboot
- **PASS** `dtb_present`: /home/luan/unixnu/artifacts/cycles/20261130-ram-esp-kernel-payload/qemu/payload/qemu-virt.dtb
- **PASS** `rootfs_present`: /home/luan/unixnu/artifacts/sd-ubuntu/alpine-3244/alpine-rootfs.img
- **PASS** `ram_esp_built`: /home/luan/unixnu/artifacts/qemu-work/alpine-qemu-mx56l20a/esp.img 16777216
- **PASS** `edk2_banner`: Unisoc Woa Project edk2-sprd
- **PASS** `bds_booted_image`: [Bds]Booting
- **PASS** `kernel_started`: Linux version
- **PASS** `dtb_handoff`: Machine model:
- **PASS** `rootfs_mounted`: VFS: Mounted root (ext4 filesystem)
- **PASS** `alpine_release`: 3.24.4
- **PASS** `alpine_handoff`: HAWAII-ALPINE-HANDOFF-OK
- **PASS** `serial_getty`: hawaii login:
- **PASS** `no_kernel_panic`: nenhum panic
- **PASS** `no_synchronous_exception`: nenhuma excecao sincrona

## Marcadores no log

```[    0.000000] Linux version 7.1.0-rc1-g4a5b97b821b8-dirty (root@chronokairo) (aarch64-linux-gnu-gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0, GNU ld (GNU Binutils for Ubuntu) 2.46) #25 SMP PREEMPT Mon Nov 30 06:15:05 UTC 2026```
```[    0.000000] Machine model: linux,dummy-virt```
```[    1.214119] VFS: Mounted root (ext4 filesystem) readonly on device 254:1.```
```HAWAII-ALPINE-HANDOFF-OK```
```HAWAII-ALPINE-HANDOFF-OK```
```hawaii login: qemu-system-aarch64: terminating on signal 15 from pid 101851 (python3)```

Este teste nao fecha gate de hardware.
