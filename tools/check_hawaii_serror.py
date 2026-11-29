#!/usr/bin/env python3
"""Offline proof for the hawaii early-SError fix.

The second controlled cycle died in ArmCpuDxe at PC +4 of
ArmEnableAsynchronousAbort(): the DEBUG-only EDK2 code unmasks SErrors and
cboot leaves one pending on UMS9230, producing a recursive exception dump
before BDS.  This check verifies that the build-time patch is present, that
the generated ArmCpuDxe no longer calls the unmask helper, and that the
GIC PCDs still describe the real hawaii map (0x10000000, not the UMS512
0x12000000 that was proposed in a third-party plan).

It never touches the device and never writes a flashable artifact.
"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DLL = Path('/tmp/opencode/hawaii-prod-out/workspace/Build/hawaii/DEBUG_CLANG38'
                   '/AARCH64/ArmPkg/Drivers/CpuDxe/CpuDxe/DEBUG/ArmCpuDxe.dll')


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def pcd(text, namespace, name):
    match = re.search(r'g' + namespace + r'TokenSpaceGuid\.' + name + r'\|(0x[0-9A-Fa-f]+)', text)
    return int(match.group(1), 16) if match else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, default=DEFAULT_DLL)
    parser.add_argument('--objdump', default='aarch64-linux-gnu-objdump')
    parser.add_argument('--results', type=Path, default=None)
    args = parser.parse_args()

    patch = REPO / 'patches/edk2/hawaii-no-early-serror.patch'
    build_sh = (REPO / 'build.sh').read_text()
    exception_c = (REPO / 'Common/edk2/ArmPkg/Drivers/CpuDxe/Exception.c').read_text()
    soc_dsc = (REPO / 'Platform/Spreadtrum/ums9230/ums9230.dsc').read_text()
    qemu_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc').read_text()
    prod_map = (REPO / 'Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLib/PlatformMemoryMapLib.c').read_text()

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': evidence})

    check('patch_file_present', patch.is_file(), str(patch))
    patch_text = patch.read_text() if patch.is_file() else ''
    check('patch_removes_debug_unmask',
          '-  DEBUG_CODE (' in patch_text and '-    ArmEnableAsynchronousAbort ();' in patch_text,
          'idempotent patch reverses the DEBUG_CODE unmask')
    check('build_applies_patch', 'hawaii-no-early-serror.patch' in build_sh,
          'build.sh applies the patch with the existing idempotent pattern')

    active_unmask = bool(re.search(r'^\s*DEBUG_CODE\s*\(\s*\n\s*ArmEnableAsynchronousAbort',
                                   exception_c, re.MULTILINE))
    check('source_unmask_disabled', not active_unmask,
          'Exception.c has no active DEBUG_CODE(ArmEnableAsynchronousAbort)')

    if args.dll.is_file():
        dis = subprocess.run([args.objdump, '-d', str(args.dll)],
                             capture_output=True, text=True)
        calls = re.findall(r'bl\s+[0-9a-f]+\s+<ArmEnableAsynchronousAbort>', dis.stdout)
        check('built_driver_does_not_unmask_serror', not calls,
              '%d call(s), dll sha256 %s' % (len(calls), digest(args.dll)))
    else:
        check('built_driver_does_not_unmask_serror', False,
              'missing built DLL: %s' % args.dll)

    gicd = pcd(soc_dsc, 'Arm', 'PcdGicDistributorBase')
    gicr = pcd(soc_dsc, 'Arm', 'PcdGicRedistributorsBase')
    check('production_gic_matches_stock_dtb',
          gicd == 0x10000000 and gicr == 0x10040000,
          'GICD=%s GICR=%s; stock DTB /soc/interrupt-controller@10000000'
          % (hex(gicd) if gicd is not None else None,
             hex(gicr) if gicr is not None else None))
    check('wrong_ums512_gic_not_applied',
          not re.search(r'0x12000000|0x12040000', soc_dsc + prod_map),
          'the UMS512 GIC window stays out of the production map')
    check('qemu_gic_override_intact',
          pcd(qemu_dsc, 'Arm', 'PcdGicDistributorBase') == 0x08000000,
          'QEMU virt keeps its own GIC base')

    passed = sum(c['status'] == 'PASS' for c in checks)
    result = {
        'gate': 'hawaii-early-serror',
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
