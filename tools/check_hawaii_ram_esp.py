#!/usr/bin/env python3
"""Offline proof for the QEMU RAM-disk ESP BlockIo chain (gate 8a).

The runner stages the same FAT32 image used by the production BootShim at
0x86000000 with QEMU's generic loader, omits the virtio ESP, and boots the
UEFI Shell.  A successful log therefore proves:

  HawaiiEspDxe installs BlockIo -> DiskIo/PartitionDxe create a partition ->
  EnhancedFatDxe mounts it -> Shell opens startup.nsh from that volume.

The check is read-only and never touches the device.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--log', type=Path, required=True)
    ap.add_argument('--results', type=Path)
    args = ap.parse_args()

    text = args.log.read_text(errors='replace') if args.log.is_file() else ''
    runner = (REPO / 'tools/run_hawaii_qemu.sh').read_text()
    dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc').read_text()
    drv = (REPO / 'Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.c').read_text()

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL',
                       'evidence': evidence})

    def has(pattern):
        return re.search(pattern, text, re.MULTILINE) is not None

    check('qemu_ram_esp_log_present', args.log.is_file(), str(args.log))
    check('firmware_reached_bds', has(r'\[Bds\] Entry\.\.\.') and has(r'^\[Bds\]Booting '),
          'SEC/PEI/DXE reached BDS')
    check('esp_driver_installed_blockio',
          has(r'HawaiiEspDxe: RAM ESP 0x86000000 \+ 0x800000 as BlockIo'),
          'HawaiiEspDxe published the loader-staged volume')
    check('partition_and_fat_mounted',
          has(r'Loading driver at .* Fat\.efi') or has(r'FatDiskIo'),
          'DiskIo/PartitionDxe/FatDxe dispatched against the volume')
    check('shell_opened_startup_from_esp',
          has(r"FSOpen: Open '\\startup\.nsh' Success"),
          'Shell read startup.nsh from the RAM ESP (fs0:)')
    check('shell_efi_loaded', has(r'Loading driver at .* Shell\.efi'),
          'Shell.efi dispatched from the FV')
    check('runner_omits_virtio_esp_when_requested',
          'if [ "$RAM_ESP_ONLY" = 1 ]; then' in runner and 'ESP=""' in runner,
          'RAM_ESP_ONLY=1 removes the virtio ESP disk arguments')
    check('no_synchronous_exception', not has(r'Synchronous Exception'),
          'no DXE exception')
    check('no_assert', not has(r'^ASSERT '), 'no ASSERT')

    check('qemu_dsc_overrides_esp_base',
          'gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase|0x86000000' in dsc,
          'QEMU PCD points to the loader address')
    check('runner_loads_fat_image',
          'RAM_ESP=1' in runner and 'loader,file=$RAM_ESP_IMG,addr=0x86000000' in runner and
          'RAM_ESP_ONLY=1' in runner,
          'runner stages the same FAT image and can omit the virtio ESP')
    check('driver_reads_pcd', 'FixedPcdGet64 (PcdHawaiiEspBase)' in drv,
          'driver uses the PCD, not a hardcoded QEMU address')

    passed = sum(c['status'] == 'PASS' for c in checks)
    result = {
        'gate': 'hawaii-ram-esp-qemu',
        'passed': passed == len(checks),
        'total': len(checks),
        'checks': checks,
        'log': {'path': str(args.log), 'sha256': digest(args.log) if args.log.is_file() else None},
    }
    text_out = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.results:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(text_out)
    print(text_out)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
