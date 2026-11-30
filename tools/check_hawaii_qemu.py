#!/usr/bin/env python3
"""Offline checks for the QEMU-only hawaii UEFI validation log.

The check is deliberately read-only: it never talks to the device and it
never inspects a flashable artifact. Pass/fail is emitted as JSON so it can
be stored in validation/results/stepN.json.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

# Never use /tmp: the user powers the machine off and /tmp is lost.
WORK = Path('/home/luan/unixnu/artifacts/qemu-work')
WORK.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(WORK)

REPO = Path(__file__).resolve().parent.parent
DEFAULT_LOG = Path('/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/qemu-out/qemu-run.log')


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def bootshim_disassembly(extra_flag=''):
    """Compile BootShim.S locally and return its disassembly.

    This is a local, read-only check of the two build variants. It never
    writes to the device and uses the same cross toolchain as build.sh.
    """
    source = REPO / 'tools/BootShim/BootShim.S'
    config = (REPO / 'configs/ums9230.conf').read_text()
    base = re.search(r'^FD_BASE=(\S+)', config, re.MULTILINE).group(1)
    size = re.search(r'^FD_SIZE=(\S+)', config, re.MULTILINE).group(1)
    with tempfile.TemporaryDirectory(prefix='hawaii-wdt-') as tmp:
        elf = Path(tmp) / 'BootShim.elf'
        cmd = ['aarch64-linux-gnu-gcc', '-c', str(source), '-o', str(elf),
               f'-DUEFI_BASE={base}', f'-DUEFI_SIZE={size}']
        if extra_flag:
            cmd.append(extra_flag)
        compile_run = subprocess.run(cmd, capture_output=True, text=True)
        if compile_run.returncode:
            return '', compile_run.stderr
        dis = subprocess.run(['aarch64-linux-gnu-objdump', '-d', str(elf)],
                             capture_output=True, text=True)
        return dis.stdout, dis.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', type=Path, default=DEFAULT_LOG)
    ap.add_argument('--build-log', type=Path,
                    help='production build.sh transcript; when given, gate wdt also '
                         'checks that HAWAII_WDT_DISARM reached the BootShim compiler')
    ap.add_argument('--results', type=Path)
    ap.add_argument('--gate', choices=('bds', 'full', 'shell', 'linux', 'ubuntu', 'wdt'), default='bds',
                    help='bds: SEC/PEI/DXE/BDS proof (default); '
                         'full: also require a clean SimpleInit/hand-off run; '
                         'shell: require a clean deterministic UEFI Shell boot; '
                         'linux: require a UEFI -> Linux initramfs/userspace handoff; '
                         'ubuntu: require Ubuntu Base/systemd on a virtio-blk rootfs; '
                         'wdt: static proof of production-only watchdog disarm')
    args = ap.parse_args()

    text = args.log.read_text(errors='replace') if args.log.exists() else ''
    dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc').read_text()
    qmap = (REPO / 'Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLibQemu/PlatformMemoryMapLibQemu.c').read_text()
    prod_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii.dsc').read_text()

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': evidence})

    def has(pattern):
        return re.search(pattern, text, re.MULTILINE) is not None

    check('qemu_log_present', args.log.exists(), str(args.log))
    check('sec_banner', has(r'Unisoc Woa Project edk2-sprd'), 'SEC firmware banner')
    check('mmu_configured', has(r'Configure MMU Out'), 'SEC MMU setup')
    check('pei_started', has(r'PlatformPeim In'), 'PEI entry')
    check('fv_decompressed', has(r'DecompressFirstFv In'), 'FV decompression')
    check('dxe_core_loaded', has(r'LoadDxeCoreFromFv In'), 'DXE Core load')
    check('dxe_core_running', has(r'DxeMain: MemoryBaseAddress='), 'DXE Core main')
    check('bds_driver_loaded', has(r'Loading driver at .* BdsDxe\.efi'), 'BdsDxe dispatched')
    check('bds_entry', has(r'^\[Bds\] Entry\.\.\.'), 'BDS entry point reached')
    check('bds_boot_option', has(r'^\[Bds\]Booting '), 'BDS selected a boot option')
    check('console_splitter_loaded', has(r'ConSplitterDxe\.efi'), 'console drivers dispatched')
    check('fat_driver_loaded', has(r'Fat\.efi'), 'FAT filesystem driver dispatched')
    if args.gate == 'full':
        check('no_synchronous_exception', not has(r'Synchronous Exception'), 'exception scan')
        check('no_assert', not has(r'^ASSERT '), 'ASSERT scan')
        check('simpleinit_started', has(r'Initialize SimpleInit GUI\.\.\.'), 'GUI entry')
        check('simpleinit_gui_driver', has(r'gui: driver init done'), 'GUI driver initialized')
        check('simpleinit_splash', has(r'splash: logo draw successful'), 'splash drawn')
        check('simpleinit_stable', has(r'SimpleInitMain\.efi') and not has(r'SimpleInitMain\.dll'),
              'SimpleInit GUI completed without fault')
    elif args.gate in ('shell', 'linux', 'ubuntu'):
        check('no_synchronous_exception', not has(r'Synchronous Exception'), 'exception scan')
        check('no_assert', not has(r'^ASSERT '), 'ASSERT scan')
        check('shell_boot_selected', has(r'^\[Bds\]Booting UEFI Shell'), 'BDS selected Shell')
        check('shell_efi_loaded', has(r'Loading driver at .* Shell\.efi'), 'Shell.efi dispatched')
        check('simpleinit_not_booted',
              not has(r'^\[Bds\]Booting Simple Init') and not has(r'SimpleInitMain\.efi'),
              'Simple Init demoted out of the boot category')
        platform_bm = (REPO / 'Platform/RenegadePkg/Library/PlatformBootManagerLib/PlatformBm.c').read_text()
        check('qemu_define_reaches_compiler', 'GCC:*_*_AARCH64_CC_FLAGS' in dsc and
              '-DQEMU_SEMIHOST=1' in dsc, 'DSC macro passed as a C preprocessor define')
        check('platform_bm_guard', 'defined(QEMU_SEMIHOST) && QEMU_SEMIHOST' in platform_bm and
              'LOAD_OPTION_CATEGORY_APP' in platform_bm,
              'QEMU-only demotion of Simple Init in PlatformBm.c')
    if args.gate in ('linux', 'ubuntu'):
        check('virtio_transport_installed', has(r'QemuVirtioMmioDxe: slot'),
              'QEMU-only virtio-mmio DXE found a device')
        check('virtio_blk_dispatched', has(r'Loading driver at .* VirtioBlkDxe\.efi'),
              'virtio-blk block I/O driver dispatched')
        check('kernel_started', has(r'Linux version'), 'Linux kernel console reached')
        check('no_kernel_panic', not has(r'Kernel panic'), 'userspace did not panic')
        qemu_fdf = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.fdf.inc').read_text()
        check('qemu_only_drivers', 'QemuVirtioMmioDxe.inf' in qemu_fdf and 'VirtioBlk.inf' in qemu_fdf,
              'storage drivers only in QEMU FV include')
    if args.gate == 'linux':
        check('dtb_and_initrd_loaded',
              has(r"FSOpen: Open 'qemu-virt\.dtb' Success") and
              has(r"FSOpen: Open 'initrd\.cpio\.gz' Success"),
              'EFI stub loaded the DTB and initramfs from the ESP')
        check('userspace_marker', has(r'HAWAII-QEMU-HANDOFF-OK userspace'),
              'initramfs /init printed the handoff marker')
    if args.gate == 'ubuntu':
        check('rootfs_mounted', has(r'Mounted root \(ext4 filesystem\)'),
              'kernel mounted the Ubuntu ext4 rootfs (not the FAT ESP)')
        check('stable_root_device', has(r'root=PARTUUID='),
              'root device selected by GPT PARTUUID, not discovery order')
        check('systemd_started',
              has(r'systemd\[1\]:') or has(r'Welcome to Ubuntu'),
              'systemd became PID 1 on the Ubuntu rootfs')
        check('serial_getty', has(r'ttyAMA0') and has(r'login:'),
              'serial getty reached the login prompt on ttyAMA0')
        check('ubuntu_handoff_marker', has(r'HAWAII-UBUNTU-HANDOFF-OK'),
              'systemd unit printed the Ubuntu handoff marker')
    if args.gate == 'wdt':
        asm = (REPO / 'tools/BootShim/BootShim.S').read_text()
        makefile = (REPO / 'tools/BootShim/Makefile').read_text()
        hook = (REPO / 'Platform/Motorola/ums9230/hawaii.sh.inc').read_text()
        build = (REPO / 'build.sh').read_text()
        device_cfg = (REPO / 'configs/devices/hawaii.conf').read_text()
        check('wdt_disarm_conditional',
              '#ifdef HAWAII_WDT_DISARM' in asm and '#endif' in asm,
              'BootShim disarm block is compile-time conditional')
        check('wdt_unlock_clear_lock',
              all(token in asm for token in ('0xe551', '[x9, #0x20]', '[x9, #0x08]', 'dsb\tsy')),
              'unlock WDT_LOCK, clear WDT_CTRL, lock, dsb sy')
        check('wdt_clear_sticky_int_raw',
              '[x9, #0x0c]' in asm and 'movz\tx10, #0x1' in asm,
              'acknowledge sticky WDT_INT_RAW bit 0 so the next boot does not wdgreboot')
        check('wdt_base_hawaii', '0x644e' in asm and '0x17980000' not in asm,
              'hawaii WDT base 0x644e0000, not stale UMS512 base')
        check('wdt_hook_production_only',
              '-DHAWAII_WDT_DISARM=1' in hook and 'QEMU_SEMIHOST' in hook and
              'return 0' in hook,
              'hawaii hook passes the define only outside QEMU_SEMIHOST')
        hook_path = REPO / 'Platform/Motorola/ums9230/hawaii.sh.inc'
        stray_hook = REPO / 'Platform/Motorola/ums9230/hawaii/hawaii.sh.inc'
        check('wdt_hook_autoloaded',
              hook_path.exists() and not stray_hook.exists() and
              '_load_platform_hooks "Platform/${VENDOR_NAME}/${SOC_PLATFORM_L}/${DEVICE}.sh.inc"' in build,
              'hook sits where build.sh sources it; no stray copy under hawaii/')
        check('wdt_flags_wired',
              'BOOTSHIM_FLAGS' in makefile and 'BOOTSHIM_FLAGS' in build and
              'platform_bootshim_flags' in build,
              'BootShim Makefile/build.sh forward device flags')
        check('cross_toolchain_available',
              shutil.which('aarch64-linux-gnu-gcc') is not None and
              shutil.which('aarch64-linux-gnu-objdump') is not None,
              'local cross toolchain for variant disassembly')
        prod_dis, prod_err = bootshim_disassembly('-DHAWAII_WDT_DISARM=1')
        qemu_dis, qemu_err = bootshim_disassembly('')
        check('production_bootshim_has_wdt',
              bool(prod_dis) and
              re.search(r'644e|e551|58705', prod_dis, re.IGNORECASE) is not None and
              re.search(r'dsb\s+sy', prod_dis) is not None and
              re.search(r'str\s+w\d+, \[x9, #(?:0xc|12)\]', prod_dis) is not None,
              'production BootShim disassembly contains WDT writes and INT_CLR ack')
        check('qemu_bootshim_has_no_wdt',
              bool(qemu_dis) and
              re.search(r'644e|e551|58705', qemu_dis, re.IGNORECASE) is None and
              re.search(r'dsb\s+sy', qemu_dis) is None,
              'QEMU BootShim disassembly has no WDT sequence')
        if args.build_log:
            build_log = args.build_log.read_text(errors='replace')
            check('wdt_flag_reached_compiler',
                  'BOOTSHIM_FLAGS=-DHAWAII_WDT_DISARM=1' in build_log and
                  re.search(r'gcc .*BootShim\.S.*-DHAWAII_WDT_DISARM=1', build_log) is not None,
                  'production build transcript passed the define to make and gcc')
            # build.sh removes tools/BootShim/BootShim.elf when it finishes,
            # so prove the sequence in the signed image it actually produced.
            outdir_match = re.search(r'--outdir\s+(\S+)', build_log)
            image = (Path(outdir_match.group(1)) / 'boot-hawaii-avb.img'
                     if outdir_match else None)
            image_bytes = image.read_bytes() if image and image.is_file() else b''
            wdt_words = bytes.fromhex(
                'c989acd2'  # movz x9,  #0x644e, lsl #16
                '2aaa9cd2'  # movz x10, #0xe551
                '2a2100b9'  # str w10, [x9, #0x20]  (unlock)
                '3f0900b9'  # str wzr, [x9, #0x08]  (CTRL = 0)
                '2a0080d2'  # movz x10, #0x1
                '2a0d00b9'  # str w10, [x9, #0x0c]  (INT_CLR ack)
                '3f2100b9'  # str wzr, [x9, #0x20]  (lock)
                '9f3f03d5'  # dsb sy
            )
            offset = image_bytes.find(wdt_words) if image_bytes else -1
            check('built_bootshim_has_wdt',
                  offset >= 0,
                  'signed production image contains the full WDT disarm + INT_CLR ack'
                  + (' at offset 0x%x' % offset if offset >= 0 else ''))
        check('stock_dtb_unchanged',
              digest(REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-stock-dtb.img') ==
              '3db8098fbe2b609c9f663d3fbfc7bcf2cadd146fd21f6c47da9364c7f1437fd8',
              'stock hawaii DTB hash preserved')
        check('bootimg_geometry_unchanged',
              all(token in device_cfg for token in
                  ('BOOTIMG_KERNEL_OFFSET=0x00008000', 'BOOTIMG_RAMDISK_OFFSET=0x05400000',
                   'BOOTIMG_DTB_FILE_OFFSET=0x2125800', 'BOOTIMG_PARTITION_SIZE=67108864')),
              'production boot.img offsets/partition size preserved')
    if args.gate == 'bds':
        checks.append({'name': 'post_bds_exception_observed',
                       'status': 'INFO',
                       'evidence': ('yes' if has(r'Synchronous Exception') else 'no') +
                                   ' (tracked as the next gate, not part of SEC→BDS)'})
    check('gic_interface_pcd', 'PcdGicInterruptInterfaceBase|0x08010000' in dsc,
          'QEMU GICv2 CPU interface')
    check('dtb_store_outside_dxe_heap', 'PcdDeviceTreeStore|0x807C0000' in dsc and 'DTB Store' in qmap,
          'saved DTB pointer outside 0x81000000 DXE heap')
    check('production_dsc_unchanged', 'QEMU_SEMIHOST' not in prod_dsc and 'PcdGicDistributorBase|0x08000000' not in prod_dsc,
          'board PCDs/sechdr left untouched')

    result = {
        'gate': f'hawaii-uefi-qemu-{args.gate}',
        'log': str(args.log),
        'log_sha256': digest(args.log) if args.log.exists() else None,
        'checks': checks,
        'passed': not any(c['status'] == 'FAIL' for c in checks),
        'total': len(checks),
    }
    out = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    print(out, end='')
    if args.results:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(out)

    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
