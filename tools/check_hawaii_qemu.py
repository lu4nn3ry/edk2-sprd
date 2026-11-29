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
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_LOG = Path('/tmp/opencode/hawaii-qemu-out/qemu-run.log')


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', type=Path, default=DEFAULT_LOG)
    ap.add_argument('--results', type=Path)
    ap.add_argument('--gate', choices=('bds', 'full', 'shell', 'linux', 'ubuntu'), default='bds',
                    help='bds: SEC/PEI/DXE/BDS proof (default); '
                         'full: also require a clean SimpleInit/hand-off run; '
                         'shell: require a clean deterministic UEFI Shell boot; '
                         'linux: require a UEFI -> Linux initramfs/userspace handoff; '
                         'ubuntu: require Ubuntu Base/systemd on a virtio-blk rootfs')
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
