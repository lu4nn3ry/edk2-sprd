#!/usr/bin/env python3
"""Local proof for the hawaii "everything in RAM" boot image.

Two independent checks, both offline:
  1. the signed boot.img really contains a FAT16 RAM ESP with the pinned
     zboot kernel, the Alpine initramfs, the hawaii DTB and a RAM-root cmdline;
  2. the same ESP concept boots in QEMU (with a virt DTB instead of the board
     DTB) to the Alpine userspace marker and getty.

No device access. Scratch stays under /home/luan/unixnu/artifacts/qemu-work.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORK = pathlib.Path('/home/luan/unixnu/artifacts/qemu-work')
WORK.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(WORK)

IMAGE = pathlib.Path(
    '/home/luan/unixnu/artifacts/cycles/20261130-ramroot-ram-esp/'
    'production/boot-hawaii-avb.img')
ESP = pathlib.Path(
    '/home/luan/unixnu/artifacts/cycles/20261130-ramroot-ram-esp/'
    'production/hawaii-esp.img')
QESP = pathlib.Path(
    '/home/luan/unixnu/artifacts/cycles/20261130-ramroot-ram-esp/'
    'qemu/hawaii-ramroot-esp.img')
KERNEL = pathlib.Path(
    '/home/luan/unixnu/artifacts/sd-ubuntu/kernel-ramroot-out/Image.zboot')
INITRD = pathlib.Path(
    '/home/luan/unixnu/artifacts/sd-ubuntu/alpine-3244/initrd.cpio.gz')
BASE = pathlib.Path(
    '/home/luan/unixnu/artifacts/sd-ubuntu/alpine-3244/cache/'
    'alpine-minirootfs-3.24.4-aarch64.tar.gz')
CONFIG = ROOT / 'configs/hawaii-kernel-ramroot.config'
FIRMWARE = pathlib.Path(
    '/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/qemu-out/uefi-hawaii-kernel')

KERNEL_SHA = '49ef3c82a6b85afa904a18015a20405d1538dfef27ffc0ef1ca928b7364af692'
INITRD_SHA = '888287b4bb8048d107bbe18974ccd61bf80e94ff8307389669f9d2403a94704b'
BASE_SHA = '4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de'
DTB_SHA = '0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c'
ESP_SIZE = 16 * 1024 * 1024
BOOT_MAGIC = b'ANDROID!'
AVB_FOOTER = b'AVBf'


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', type=pathlib.Path, default=IMAGE)
    ap.add_argument('--esp', type=pathlib.Path, default=ESP)
    ap.add_argument('--qemu-esp', type=pathlib.Path, default=QESP)
    ap.add_argument('--results', type=pathlib.Path,
                    default=ROOT / 'validation/results/step8ar.json')
    ap.add_argument('--report', type=pathlib.Path,
                    default=ROOT / 'validation/RAMROOT-LOCAL-20261130.md')
    ap.add_argument('--timeout', type=int, default=120)
    args = ap.parse_args()

    checks: list[dict] = []

    def check(name: str, ok: bool, evidence: str = '') -> None:
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL',
                       'evidence': evidence})

    check('base_sha256', BASE.is_file() and sha(BASE) == BASE_SHA,
          sha(BASE) if BASE.is_file() else 'ausente')
    check('kernel_sha256', KERNEL.is_file() and sha(KERNEL) == KERNEL_SHA,
          sha(KERNEL) if KERNEL.is_file() else 'ausente')
    check('initrd_sha256', INITRD.is_file() and sha(INITRD) == INITRD_SHA,
          sha(INITRD) if INITRD.is_file() else 'ausente')
    cmdline = CONFIG.read_text() if CONFIG.is_file() else ''
    for token in ('CONFIG_CMDLINE_FORCE=y', 'root=/dev/ram0',
                  'rdinit=/init'):
        check(f'cmdline_{token[:24]}', token in cmdline, token)
    check('cmdline_initrd_path',
          re.search(r'initrd=\\?\\?initrd\.cpio\.gz', cmdline) is not None,
          'initrd=cpio in forced cmdline')

    data = args.image.read_bytes() if args.image.is_file() else b''
    check('image_64mib', len(data) == 64 * 1024 * 1024, str(len(data)))
    check('boot_magic', data[:8] == BOOT_MAGIC, repr(data[:8]))
    kernel_size = struct.unpack_from('<I', data, 8)[0] if len(data) >= 12 else 0
    check('kernel_region_size', kernel_size == 25360384, str(kernel_size))
    check('avb_footer', AVB_FOOTER in data[-4096:], 'AVBf')
    bpb = b'\xeb\x3c\x90mkfs.fat'
    start = data.find(bpb, 2048, 2048 + kernel_size)
    check('esp_boot_sector', start > 0, hex(start))
    if start > 0:
        carved = data[start:start + ESP_SIZE]
        check('esp_sha_matches_standalone', sha_bytes(carved) == sha(args.esp),
              sha_bytes(carved))
        check('esp_fat16', carved[0x36:0x3e] == b'FAT16   ',
              repr(carved[0x36:0x3e]))

    with tempfile.TemporaryDirectory(prefix='ramroot-esp-', dir=str(WORK)) as tmp:
        p = pathlib.Path(tmp)
        esp_copy = p / 'esp.img'
        esp_copy.write_bytes(args.esp.read_bytes())
        listing = subprocess.run(['mdir', '-i', str(esp_copy), '::'],
                                 capture_output=True, text=True)
        check('esp_mdir', listing.returncode == 0, listing.stdout[:160])
        expected = {
            'IMAGE': KERNEL_SHA,
            'HAWAII.DTB': DTB_SHA,
            'INITRD~1.GZ': INITRD_SHA,
        }
        for name, want in expected.items():
            dest = p / name
            proc = subprocess.run(['mcopy', '-i', str(esp_copy), f'::/{name}',
                                   str(dest)], capture_output=True, text=True)
            got = sha(dest) if proc.returncode == 0 else 'missing'
            check(f'esp_file_{name}', got == want, got)
        startup = subprocess.run(['mtype', '-i', str(esp_copy), '::/startup.nsh'],
                                 capture_output=True, text=True)
        check('esp_startup_boots_image',
              startup.returncode == 0 and 'Image' in startup.stdout,
              startup.stdout.strip()[:120])

    log = WORK / 'ramroot-qemu-raw.log'
    cmd = [
        'qemu-system-aarch64', '-M', 'virt,gic-version=2', '-cpu', 'cortex-a55',
        '-m', '4G', '-nographic', '-no-reboot', '-kernel', str(FIRMWARE),
        '-semihosting-config', 'enable=on,target=native',
        '-device', f'loader,file={args.qemu_esp},addr=0x86000000',
    ]
    with log.open('wb') as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            text = log.read_bytes().decode('utf-8', 'replace')
            if 'hawaii login:' in text and 'HAWAII-RAM-ROOT-OK-FB' in text:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    text = log.read_bytes().decode('utf-8', 'replace')
    for name, needle in (
        ('qemu_edk2', 'Unisoc Woa Project edk2-sprd'),
        ('qemu_kernel', 'Linux version'),
        ('qemu_initramfs', 'Unpacking initramfs'),
        ('qemu_marker', 'HAWAII-RAM-ROOT-OK'),
        ('qemu_fb_marker', 'HAWAII-RAM-ROOT-OK-FB'),
        ('qemu_getty', 'hawaii login:'),
    ):
        check(name, needle in text, needle)
    check('qemu_no_panic', 'Kernel panic' not in text, 'nenhum panic')
    (WORK / 'ramroot-qemu.log').write_text(text)

    passed = sum(c['status'] == 'PASS' for c in checks)
    failed = len(checks) - passed
    result = {
        'gate': 'ramroot-local',
        'summary': {'pass': passed, 'fail': failed,
                    'status': 'PASS' if failed == 0 else 'FAIL'},
        'artifacts': {
            'boot_img_sha256': sha(args.image) if args.image.is_file() else None,
            'esp_sha256': sha(args.esp) if args.esp.is_file() else None,
            'kernel_sha256': sha(KERNEL) if KERNEL.is_file() else None,
            'initrd_sha256': sha(INITRD) if INITRD.is_file() else None,
        },
        'checks': checks,
    }
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(json.dumps(result, indent=2) + '\n')
    lines = ['# RAM-root local proof (2026-11-30)', '',
             f"**Status: {result['summary']['status']}** — {passed} PASS, "
             f'{failed} FAIL.', '',
             '- Kernel, Alpine initramfs, DTB and startup.nsh all live in the '
             '16 MiB RAM ESP; no UFS/SD root device.', '', '## Checks', '']
    lines += [f"- **{c['status']}** `{c['name']}`: {c['evidence']}"
              for c in checks]
    lines += ['', 'Local proof only; the hardware gate needs the phone cycle.',
              '']
    args.report.write_text('\n'.join(lines))
    print(json.dumps(result['summary']))
    return 0 if failed == 0 else 1


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


if __name__ == '__main__':
    raise SystemExit(main())
