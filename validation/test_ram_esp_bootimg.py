#!/usr/bin/env python3
"""Offline structural proof that a signed boot.img carries the RAM ESP payload.

Read-only: opens the image, parses the Android boot header, locates the FAT16
RAM ESP inside the kernel region and verifies its files against the expected
hashes. Never talks to the device.

Usage:
  python3 validation/test_ram_esp_bootimg.py --image <boot-hawaii-avb.img> \
      --results validation/results/step8d.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import struct
import subprocess
import tempfile

BOOT_MAGIC = b'ANDROID!'
# The local avbtool fork uses the Unisoc-compatible footer magic "AVBf".
AVB_FOOTER_MAGIC = b'AVBf'
ESP_SIZE = 16 * 1024 * 1024
EXPECTED_FILES = {
    'IMAGE': 'b5b90d337bcb97e8faecd29b878b23197385045bf1a983a0c50bb1ad469c7f89',
    'HAWAII~1.TXT': '0f68a43393d0c02c0777b9aa94d5b8c7515c4d04c07d0145c55713d9885488ab',
    'HAWAII.DTB': '0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c',
}
STARTUP = ('Image dtb=\\hawaii.dtb init=/sbin/init '
           'root=PARTUUID=b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31 rootwait '
           'console=ttyS1,115200 earlycon=uart8250,mmio32,0x200B0000,115200n8 '
           'loglevel=8 systemd.show_status=1')
WDT_SEQ = bytes.fromhex(
    'c989acd22aa a9cd22a2100b93f0900b92a0080d22a0d00b93f2100b99f3f03d5'
    .replace(' ', ''))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', type=pathlib.Path, required=True)
    ap.add_argument('--results', type=pathlib.Path)
    ap.add_argument('--startup-file', type=pathlib.Path, default=None,
                    help='expected startup.nsh (defaults to the production script)')
    ap.add_argument('--file-sha', action='append', default=[],
                    metavar='NAME=SHA256',
                    help='override the expected hash of one ESP file')
    # Never use /tmp: the user powers the machine off and /tmp is lost.
    ap.add_argument('--work-dir', type=pathlib.Path,
                    default=pathlib.Path('/home/luan/unixnu/artifacts/qemu-work'),
                    help='persistent parent for temporary ESP files')
    args = ap.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    expected_files = dict(EXPECTED_FILES)
    for item in args.file_sha:
        name, value = item.split('=', 1)
        if name not in expected_files:
            ap.error(f'unknown ESP file {name!r}')
        expected_files[name] = value
    data = args.image.read_bytes()
    expected_startup = (args.startup_file.read_text() if args.startup_file
                        else STARTUP)
    checks: list[dict] = []

    def check(name: str, ok: bool, evidence: str = '') -> None:
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL',
                       'evidence': evidence})

    check('image_64mib', len(data) == 64 * 1024 * 1024, str(len(data)))
    check('boot_magic', data[:8] == BOOT_MAGIC, repr(data[:8]))
    kernel_size = struct.unpack_from('<I', data, 8)[0]
    page_size = struct.unpack_from('<I', data, 36)[0]
    check('page_size_2048', page_size == 2048, str(page_size))
    check('kernel_region_size', kernel_size == 25360384, str(kernel_size))
    # Boot header v2 does not carry the DTB fields; the stock offset and the
    # wrapped DTB itself are the invariant checked by pack_hawaii_bootimg.py.
    dtb_offset = 34756608
    dtb = data[dtb_offset:dtb_offset + 175466]
    # The stock DTB is Unisoc-wrapped (magic d7b7ab1e), not a bare FDT.
    check('dtb_stock_location', dtb[:4] == b'\xd7\xb7\xab\x1e',
          f'offset={dtb_offset} size={len(dtb)} magic={dtb[:4].hex()}')
    check('dtb_stock_sha256',
          sha(dtb) == '3db8098fbe2b609c9f663d3fbfc7bcf2cadd146fd21f6c47da9364c7f1437fd8',
          sha(dtb))
    check('bootshim_arm64_magic', data[page_size + 0x38:page_size + 0x3c] == b'ARMd',
          repr(data[page_size + 0x38:page_size + 0x3c]))
    check('wdt_int_clr_sequence', WDT_SEQ in data,
          'full unlock/CTRL/INT_CLR/lock/dsb sequence present')

    # The FAT16 boot sector sits immediately after the firmware inside the
    # kernel region: page_size + firmware length. Find it, then confirm the
    # 16 MiB carveout and its exact contents.
    bpb = b'\xeb\x3c\x90mkfs.fat'
    esp_start = data.find(bpb, page_size, page_size + kernel_size)
    check('esp_boot_sector_found', esp_start > 0, hex(esp_start))
    if esp_start > 0:
        esp = data[esp_start:esp_start + ESP_SIZE]
        check('esp_carveout_16mib', len(esp) == ESP_SIZE, str(len(esp)))
        check('esp_fat16', esp[0x36:0x3e] == b'FAT16   ', repr(esp[0x36:0x3e]))
        check('esp_label', b'HAWAIIESP' in esp[:0x100], 'HAWAIIESP')
        with tempfile.TemporaryDirectory(prefix='ram-esp-check-', dir=str(args.work_dir)) as tmp:
            path = pathlib.Path(tmp) / 'esp.img'
            path.write_bytes(esp)
            listing = subprocess.run(['mdir', '-i', str(path), '::'],
                                     capture_output=True, text=True)
            check('mdir_readable', listing.returncode == 0, listing.stdout[:200])
            # mtype rewrites line endings on text files, so copy the bytes out
            # verbatim before hashing.
            for name, expected in expected_files.items():
                dest = pathlib.Path(tmp) / name
                proc = subprocess.run(['mcopy', '-i', str(path),
                                       f'::/{name}', str(dest)],
                                      capture_output=True, text=True)
                got = sha(dest.read_bytes()) if proc.returncode == 0 else 'missing'
                check(f'file_{name}_sha256', got == expected, got)
            startup = subprocess.run(['mtype', '-i', str(path), '::/startup.nsh'],
                                     capture_output=True, text=True)
            check('startup_script',
                  startup.returncode == 0 and
                  startup.stdout.strip() == expected_startup.strip(),
                  startup.stdout.strip()[:300])

    check('avb_footer', data[-len(AVB_FOOTER_MAGIC):] == AVB_FOOTER_MAGIC or
          AVB_FOOTER_MAGIC in data[-4096:], 'AVBf footer present')

    passed = sum(c['status'] == 'PASS' for c in checks)
    result = {
        'gate': 'ram-esp-bootimg-static',
        'image': str(args.image),
        'image_sha256': sha(data),
        'checks': checks,
        'summary': {'pass': passed, 'fail': len(checks) - passed,
                    'gate': 'PASS' if passed == len(checks) else 'FAIL'},
    }
    print(json.dumps(result, indent=2))
    if args.results:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(json.dumps(result, indent=2) + '\n')
    return 0 if passed == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(main())
