# RAM-root local proof (2026-11-30)

**Status: PASS** — 26 PASS, 0 FAIL.

- Kernel, Alpine initramfs, DTB and startup.nsh all live in the 16 MiB RAM ESP; no UFS/SD root device.

## Checks

- **PASS** `base_sha256`: 4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de
- **PASS** `kernel_sha256`: 49ef3c82a6b85afa904a18015a20405d1538dfef27ffc0ef1ca928b7364af692
- **PASS** `initrd_sha256`: 888287b4bb8048d107bbe18974ccd61bf80e94ff8307389669f9d2403a94704b
- **PASS** `cmdline_CONFIG_CMDLINE_FORCE=y`: CONFIG_CMDLINE_FORCE=y
- **PASS** `cmdline_root=/dev/ram0`: root=/dev/ram0
- **PASS** `cmdline_rdinit=/init`: rdinit=/init
- **PASS** `cmdline_initrd_path`: initrd=cpio in forced cmdline
- **PASS** `image_64mib`: 67108864
- **PASS** `boot_magic`: b'ANDROID!'
- **PASS** `kernel_region_size`: 25360384
- **PASS** `avb_footer`: AVBf
- **PASS** `esp_boot_sector`: 0x8008d0
- **PASS** `esp_sha_matches_standalone`: 8e620fc4b1623e501100735e593c733b41d8c5728746654a7df4872d6732fa1e
- **PASS** `esp_fat16`: b'FAT16   '
- **PASS** `esp_mdir`:  Volume in drive : is HAWAIIESP  
 Volume Serial Number is 2026-1129
Directory for ::/

HAWAII~1 TXT        58 2026-11-30  12:06  HAWAII-ESP.TXT
IMAGE         1
- **PASS** `esp_file_IMAGE`: 49ef3c82a6b85afa904a18015a20405d1538dfef27ffc0ef1ca928b7364af692
- **PASS** `esp_file_HAWAII.DTB`: 0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c
- **PASS** `esp_file_INITRD~1.GZ`: 888287b4bb8048d107bbe18974ccd61bf80e94ff8307389669f9d2403a94704b
- **PASS** `esp_startup_boots_image`: echo off
echo === RAMROOT-RAMESP ===
Image
pause
- **PASS** `qemu_edk2`: Unisoc Woa Project edk2-sprd
- **PASS** `qemu_kernel`: Linux version
- **PASS** `qemu_initramfs`: Unpacking initramfs
- **PASS** `qemu_marker`: HAWAII-RAM-ROOT-OK
- **PASS** `qemu_fb_marker`: HAWAII-RAM-ROOT-OK-FB
- **PASS** `qemu_getty`: hawaii login:
- **PASS** `qemu_no_panic`: nenhum panic

Local proof only; the hardware gate needs the phone cycle.
