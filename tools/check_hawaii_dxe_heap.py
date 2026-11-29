#!/usr/bin/env python3
"""Offline proof for the hawaii production DXE heap fix.

The DEBUG_CLANG38 FVMAIN is ~28.7 MiB and is decompressed into the DXE heap
before BDS.  The stock 15.8 MiB pool at 0x81000000 makes DecompressFirstFv()
return EFI_OUT_OF_RESOURCES on hardware.  This check reads the board configs,
the production memory map, the generated PCD values and the FV size report;
it never touches the device and never writes a flashable artifact.

Pass/fail is emitted as JSON so it can be archived in validation/results/.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_BUILD = Path('/tmp/opencode/hawaii-prod-out/workspace/Build/hawaii/DEBUG_CLANG38')
STOCK_DTB_SHA = '3db8098fbe2b609c9f663d3fbfc7bcf2cadd146fd21f6c47da9364c7f1437fd8'


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def pcd(text, namespace, name):
    match = re.search(r'g' + namespace + r'TokenSpaceGuid\.' + name + r'\|(0x[0-9A-Fa-f]+)', text)
    return int(match.group(1), 16) if match else None


def regions(text):
    result = []
    pattern = r'\{"([^"]+)",\s*(0x[0-9A-Fa-f]+),\s*(0x[0-9A-Fa-f]+)'
    for match in re.finditer(pattern, text):
        result.append((match.group(1), int(match.group(2), 16), int(match.group(3), 16)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, default=DEFAULT_BUILD)
    parser.add_argument('--fv-txt', type=Path, default=None)
    parser.add_argument('--stock-dts', type=Path,
                        default=Path('/tmp/opencode/dontpad/hawaii-dt/hawaii-stock.dts'))
    parser.add_argument('--results', type=Path, default=None)
    args = parser.parse_args()

    prod_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii.dsc').read_text()
    qemu_dsc = (REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc').read_text()
    soc_dsc = (REPO / 'Platform/Spreadtrum/ums9230/ums9230.dsc').read_text()
    prod_map = (REPO / 'Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLib/PlatformMemoryMapLib.c').read_text()
    qemu_map = (REPO / 'Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLibQemu/PlatformMemoryMapLibQemu.c').read_text()
    device_cfg = (REPO / 'configs/devices/hawaii.conf').read_text()

    base = pcd(prod_dsc, 'Sprd', 'PcdUefiMemPoolBase')
    size = pcd(prod_dsc, 'Sprd', 'PcdUefiMemPoolSize')
    qemu_base = pcd(qemu_dsc, 'Sprd', 'PcdUefiMemPoolBase')
    qemu_size = pcd(qemu_dsc, 'Sprd', 'PcdUefiMemPoolSize')
    sys_base = pcd(soc_dsc, 'Arm', 'PcdSystemMemoryBase')
    sys_size = pcd(soc_dsc, 'Arm', 'PcdSystemMemorySize')
    prod_regions = regions(prod_map)
    qemu_regions = regions(qemu_map)

    checks = []

    def check(name, ok, evidence=''):
        checks.append({'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': evidence})

    check('production_pool_size_64mib', base == 0x94400000 and size == 0x04000000,
          'base=%s size=%s' % (hex(base) if base is not None else None,
                               hex(size) if size is not None else None))
    check('qemu_pool_kept_original_base', qemu_base == 0x81000000 and qemu_size == 0x04000000,
          'QEMU validation map still describes 0x81000000')

    heaps = [r for r in prod_regions if r[0] == 'DXE Heap']
    check('production_map_heap_matches_pcd',
          len(heaps) == 1 and heaps[0][1] == base and heaps[0][2] == size,
          repr(heaps))
    check('stock_pool_window_released',
          any(r[0] == 'Free RAM 2' and r[1] == 0x81000000 and r[2] == 0x00FD0000
              for r in prod_regions) and
          not any(r[0] == 'DXE Heap' and r[1] == 0x81000000 for r in prod_regions),
          '0x81000000-0x81FCFFFF no longer claimed as DXE Heap')
    check('qemu_map_unchanged',
          any(r[0] == 'DXE Heap' and r[1] == 0x81000000 and r[2] == 0x04000000
              for r in qemu_regions),
          'PlatformMemoryMapLibQemu keeps the old base')

    overlaps = []
    for name, addr, length in prod_regions:
        if name in ('DXE Heap', 'Terminator'):
            continue
        if addr < base + size and base < addr + length:
            overlaps.append('%s@%x+%x' % (name, addr, length))
    check('heap_does_not_overlap_map', not overlaps, ', '.join(overlaps))
    check('heap_inside_system_memory',
          base >= sys_base and base + size <= sys_base + sys_size,
          '0x%x-0x%x inside 0x%x-0x%x' % (base, base + size, sys_base, sys_base + sys_size - 1))

    if args.stock_dts.exists():
        carveouts = []
        for match in re.finditer(r'reg\s*=\s*<0x00\s+(0x[0-9A-Fa-f]+)\s+0x00\s+(0x[0-9A-Fa-f]+)>',
                                 args.stock_dts.read_text(errors='replace')):
            addr = int(match.group(1), 16)
            length = int(match.group(2), 16)
            if addr < base + size and base < addr + length:
                carveouts.append('0x%x+0x%x' % (addr, length))
        check('heap_outside_stock_carveouts', not carveouts,
              'stock FDT reserved-memory blocks, e.g. audio-mem@0x94100000 ends at 0x94400000')
    else:
        checks.append({'name': 'heap_outside_stock_carveouts', 'status': 'INFO',
                       'evidence': 'stock DTS not available at %s' % args.stock_dts})

    fv_txt = args.fv_txt or args.build_dir / 'FV/FVMAIN.Fv.txt'
    fv_size = None
    if fv_txt.exists():
        match = re.search(r'EFI_FV_TOTAL_SIZE\s*=\s*(0x[0-9A-Fa-f]+)', fv_txt.read_text())
        if match:
            fv_size = int(match.group(1), 16)
    check('fvmain_size_reported', fv_size is not None, str(fv_txt))
    check('fvmain_fits_new_pool', fv_size is not None and fv_size < size,
          'FVMAIN=0x%x, pool=0x%x' % (fv_size if fv_size is not None else 0, size or 0))
    fv_bin = args.build_dir / 'FV/FVMAIN.Fv'
    check('fvmain_report_matches_binary',
          fv_size is not None and fv_bin.exists() and fv_bin.stat().st_size == fv_size,
          '%s bytes' % (fv_bin.stat().st_size if fv_bin.exists() else 'missing'))

    autogen = (args.build_dir /
               'AARCH64/Silicon/Spreadtrum/SprdPkg/PrePi/PrePi/DEBUG/AutoGen.h')
    check('built_pcd_values_present', autogen.exists() and
          re.search(r'#define\s+_PCD_VALUE_PcdUefiMemPoolBase\s+0x%08XULL' % base,
                    autogen.read_text()) is not None and
          re.search(r'#define\s+_PCD_VALUE_PcdUefiMemPoolSize\s+0x%08XU' % size,
                    autogen.read_text()) is not None,
          str(autogen))

    check('no_semihosting_in_production', 'QEMU_SEMIHOST' not in prod_dsc,
          'hawaii.dsc must not include the QEMU-only configuration')
    check('stock_dtb_unchanged',
          digest(REPO / 'Platform/Motorola/ums9230/hawaii/hawaii-stock-dtb.img') == STOCK_DTB_SHA,
          'stock hawaii DTB hash preserved')
    check('bootimg_geometry_unchanged',
          all(token in device_cfg for token in
              ('BOOTIMG_KERNEL_OFFSET=0x00008000', 'BOOTIMG_RAMDISK_OFFSET=0x05400000',
               'BOOTIMG_DTB_FILE_OFFSET=0x2125800', 'BOOTIMG_PARTITION_SIZE=67108864')),
          'production boot.img offsets/partition size preserved')

    result = {
        'gate': 'hawaii-uefi-dxe-heap-fix',
        'production_pool': {'base': hex(base) if base else None, 'size': hex(size) if size else None},
        'fvmain_size': hex(fv_size) if fv_size else None,
        'checks': checks,
        'passed': not any(item['status'] == 'FAIL' for item in checks),
        'total': len(checks),
    }
    output = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    print(output, end='')
    if args.results:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(output)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
