#!/usr/bin/env python3
"""Offline checks for the locally built hawaii Linux kernel/DTB artifacts.

Read-only: no device access, no flashing. Specify --kernel-dir to also check
that the temporary board DTS and Makefile entry were restored.
"""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = Path('/home/luan/unixnu/artifacts/sd-ubuntu/kernel-ktrace7-out')
EXPECTED_COMMIT = '4a5b97b821b846f9a25a99a4fdcb3040fd910965'
REQUIRED_CONFIG = (
    'CONFIG_ARCH_SPRD=y',
    'CONFIG_SERIAL_SPRD=y',
    'CONFIG_SERIAL_EARLYCON=y',
    'CONFIG_SCSI_UFSHCD=y',
    'CONFIG_SCSI_UFSHCD_PLATFORM=y',
    'CONFIG_SCSI_UFS_SPRD=y',
    'CONFIG_PINCTRL_SPRD_UMS9230=y',
    'CONFIG_SPRD_WATCHDOG=y',
    'CONFIG_DRM_SIMPLEDRM=y',
    'CONFIG_FRAMEBUFFER_CONSOLE=y',
)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=DEFAULT_OUT)
    ap.add_argument('--kernel-dir', type=Path)
    ap.add_argument('--results', type=Path)
    args = ap.parse_args()

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': str(evidence)})

    image = args.out / 'Image'
    dtb = args.out / 'ums9230-moto-hawaii.dtb'
    cfg = args.out / 'hawaii-kernel.final.config'
    sums = args.out / 'SHA256SUMS'

    check('image_present', image.exists(), image)
    if image.exists():
        raw = image.read_bytes()
        head = raw[:4]
        # With CONFIG_EFI=y the arm64 Image starts with an MZ/PE EFI stub;
        # the ARM64 header magic then lives at 0x38 instead of 0x00.
        arm64 = head in (b'\x4c\x00\x00\x10', b'\x02\x00\x00\x14') or \
            (head[:2] == b'MZ' and raw[0x38:0x3c] == b'ARMd')
        check('image_linux_arm64_magic', arm64, head.hex() + ' header=' + raw[0x38:0x3c].hex())

    check('dtb_present', dtb.exists(), dtb)
    if dtb.exists():
        raw = dtb.read_bytes()
        check('dtb_fdt_magic', raw[:4] == b'\xd0\x0d\xfe\xed', raw[:4].hex())
        # Strings are enough for a read-only structural check.
        for name, needle in (
            ('dtb_model', b'Motorola Moto E32 (hawaii)'),
            ('dtb_stdout_path', b'serial1:115200n8'),
            ('dtb_ufs', b'sprd,ums9230-ufs'),
            ('dtb_framebuffer', b'simple-framebuffer'),
            ('dtb_secure_world', b'tos-mem@b0040000'),
        ):
            check(name, needle in raw, needle.decode())

    check('final_config_present', cfg.exists(), cfg)
    if cfg.exists():
        text = cfg.read_text(errors='replace')
        for line in REQUIRED_CONFIG:
            check('config_' + line.split('=')[0], line in text, line)

    check('sha256sums_present', sums.exists(), sums)
    if sums.exists() and image.exists() and dtb.exists() and cfg.exists():
        recorded = {}
        for line in sums.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2:
                recorded[Path(parts[1]).name] = parts[0]
        for name, path in (('Image', image), ('ums9230-moto-hawaii.dtb', dtb),
                           ('hawaii-kernel.final.config', cfg)):
            check('sha256_' + name, recorded.get(name) == sha256(path), recorded.get(name, ''))

    if args.kernel_dir:
        head = subprocess.run(['git', '-C', str(args.kernel_dir), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True)
        check('kernel_commit_pinned', head.stdout.strip() == EXPECTED_COMMIT, head.stdout.strip())
        status = subprocess.run(['git', '-C', str(args.kernel_dir), 'status', '--short'],
                                capture_output=True, text=True)
        check('kernel_tree_clean', status.stdout.strip() == '', status.stdout.strip())

    result = {
        'gate': 'hawaii-kernel-local-build',
        'out': str(args.out),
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
