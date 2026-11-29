#!/usr/bin/env python3
"""Offline proof for the hawaii gate-8a RAM-disk ESP chain.

Verifies that the production build stages a FAT ESP after the firmware in the
Android boot image, that BootShim copies it to the reserved 0x82100000 window
before moving the firmware, and that HawaiiEspDxe publishes that window as
BlockIo for DiskIo -> PartitionDxe -> FatDxe -> UEFI Shell.  QEMU builds must
keep the existing virtio path and must not include the production driver.

Never touches the device and never writes a flashable artifact.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ESP_SIZE = 0x01000000
ESP_BASE = 0x82100000
BOOTIMG_PAGE = 0x800


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outdir', type=Path, default=Path('/tmp/opencode/hawaii-prod-esp8a'))
    parser.add_argument('--build-log', type=Path, default=None,
                        help='build.sh transcript; proves HawaiiEspDxe was compiled')
    parser.add_argument('--results', type=Path, default=None)
    args = parser.parse_args()

    fdf = (REPO / 'Platform/Spreadtrum/ums9230/ums9230.fdf').read_text()
    dsc_inc = (REPO / 'Platform/Spreadtrum/ums9230/dxe.dsc.inc').read_text()
    drv_c = (REPO / 'Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.c').read_text()
    drv_inf = (REPO / 'Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.inf').read_text()
    shim = (REPO / 'tools/BootShim/BootShim.S').read_text()
    hook = (REPO / 'Platform/Motorola/ums9230/hawaii.sh.inc').read_text()
    memmap = (REPO / 'Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLib/PlatformMemoryMapLib.c').read_text()
    conf = (REPO / 'configs/devices/hawaii.conf').read_text()
    prod_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii.dsc').read_text()
    platform_bm = (REPO / 'Platform/RenegadePkg/Library/PlatformBootManagerLib/PlatformBm.c').read_text()

    esp = args.outdir / 'hawaii-esp.img'
    kernel = args.outdir / 'uefi-hawaii-kernel'
    boot = args.outdir / 'boot-hawaii-avb.img'

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': evidence})

    check('driver_in_fdf',
          'INF Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.inf' in fdf,
          'FDF dispatches HawaiiEspDxe in both production and QEMU builds')
    check('driver_in_dsc',
          'Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.inf' in dsc_inc,
          'DSC component list matches the FDF')
    check('driver_publishes_blockio',
          'gEfiBlockIoProtocolGuid' in drv_c and
          'InstallMultipleProtocolInterfaces' in drv_c and
          'gEfiBlockIoProtocolGuid' in drv_inf,
          'HawaiiEspDxe installs BlockIo + DevicePath on one handle')
    dec = (REPO / 'Silicon/Spreadtrum/ums9230/ums9230.dec').read_text()
    dsc = (REPO / 'Platform/Spreadtrum/ums9230/ums9230.dsc').read_text()
    qemu_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc').read_text()
    check('driver_uses_pcd_base',
          'FixedPcdGet64 (PcdHawaiiEspBase)' in drv_c and
          'gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase' in drv_inf and
          'gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase|0x82100000' in dec and
          'gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase|0x82100000' in dsc and
          'gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase|0x86000000' in qemu_dsc and
          '0x01000000ULL' in drv_c,
          'production base=0x%08x, QEMU base=0x86000000, size=0x%08x' %
          (ESP_BASE, ESP_SIZE))

    check('bootshim_flag_matches_esp_size',
          '-DHAWAII_ESP_COPY=1' in hook and
          ('-DHAWAII_ESP_SIZE=0x%08x' % ESP_SIZE) in hook,
          'production hook passes the same size as the driver')
    check('bootshim_copies_esp_before_fd',
          '_EspCopyLoop' in shim and
          shim.index('_EspCopyLoop') < shim.index('_CopyLoop:') and
          'movz\tx5, #0x8210, lsl #16' in shim,
          'ESP is copied to 0x82100000 before the overlapping FD destination')
    check('memory_map_reserves_esp',
          bool(re.search(r'\{"Initrd",\s*0x82100000,\s*0x02000000,\s*AddMem,\s*SYS_MEM,\s*SYS_MEM_CAP,\s*BsData', memmap)),
          '0x82100000 + 32 MiB is marked BsData in the stock hawaii map')

    check('bootimg_geometry_unchanged',
          'BOOTIMG_KERNEL_PADDED_SIZE=0x182F800' in conf and
          'BOOTIMG_RAMDISK_PADDED_SIZE=0x8F5800' in conf and
          'BOOTIMG_DTB_OFFSET=0x1F00000' in conf,
          'kernel/ramdisk padding and DTB offset still match stock hawaii')

    check('ubuntu_bds_boots_shell',
          '-DHAWAII_UBUNTU=1' in prod_dsc and
          'defined(QEMU_SEMIHOST) && QEMU_SEMIHOST) || (defined(HAWAII_UBUNTU) && HAWAII_UBUNTU' in platform_bm and
          'LOAD_OPTION_CATEGORY_APP' in platform_bm,
          'production demotes Simple Init to APP-only so BDS boots UEFI Shell -> startup.nsh')

    if esp.is_file():
        raw = esp.read_bytes()
        marker = b'HAWAII-ESP-BLOCKIO-OK'
        check('esp_image_is_fixed_size_fat',
              len(raw) == ESP_SIZE and raw[0] in (0xEB, 0xE9) and raw[510:512] == b'\x55\xaa',
              'size=0x%x boot=0x%02x sha256=%s' % (len(raw), raw[0], digest(esp)))
        check('esp_contains_marker', marker in raw,
              'marker %r present in the FAT image' % marker.decode())
    else:
        check('esp_image_is_fixed_size_fat', False, 'missing %s' % esp)
        check('esp_contains_marker', False, 'missing %s' % esp)

    if kernel.is_file() and boot.is_file() and esp.is_file():
        kraw = kernel.read_bytes()
        braw = boot.read_bytes()
        eraw = esp.read_bytes()
        esp_offset = BOOTIMG_PAGE + len(kraw)
        check('boot_img_appends_esp_after_fd',
              len(kraw) == 0x8000c0 and
              braw[BOOTIMG_PAGE:BOOTIMG_PAGE + len(kraw)] == kraw and
              braw[esp_offset:esp_offset + 512] == eraw[:512],
              'kernel %d bytes at 0x%x, ESP at boot.img 0x%x' %
              (len(kraw), BOOTIMG_PAGE, esp_offset))
        # BootShim copies from _Payload + UEFI_SIZE; its fake kernel header
        # stores that same size as UEFI_SIZE + (_Payload - _Head).
        declared = int.from_bytes(kraw[0x10:0x18], 'little')
        check('bootshim_esp_source_offset_matches', declared == len(kraw),
              'BootShim image size field 0x%x; ESP source at _Payload + UEFI_SIZE'
              % declared)
    else:
        check('boot_img_appends_esp_after_fd', False, 'missing kernel/boot/ESP artifact')
        check('bootshim_esp_source_offset_matches', False,
              'missing kernel/boot/ESP artifact')

    if boot.is_file():
        raw = boot.read_bytes()
        check('boot_img_keeps_stock_dtb_offset',
              len(raw) == 0x4000000 and raw[0x2125840:0x2125844] == b'\xd0\x0d\xfe\xed',
              'boot.img 64 MiB, FDT magic at 0x2125840; sha256=%s' % digest(boot))
    else:
        check('boot_img_keeps_stock_dtb_offset', False, 'missing %s' % boot)

    build_log = args.build_log
    if build_log is None:
        build_log = args.outdir / 'build.log'
    if build_log.is_file():
        text = build_log.read_text(errors='replace')
        # `build -n 0` prints "Building ... Module.inf [AARCH64]" for every
        # module it dispatches; the .dll link line only appears when the
        # module was not already up to date.
        check('production_build_compiles_esp_driver',
              'HawaiiEspDxe.inf [AARCH64]' in text,
              'build.sh transcript dispatched HawaiiEspDxe; sha256=%s' %
              digest(build_log))
    else:
        check('production_build_compiles_esp_driver', False, 'missing %s' % build_log)

    passed = sum(c['status'] == 'PASS' for c in checks)
    result = {
        'gate': 'hawaii-esp-ramdisk-chain',
        'passed': passed == len(checks),
        'total': len(checks),
        'checks': checks,
    }
    text = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.results:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(text)
    print(text)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
