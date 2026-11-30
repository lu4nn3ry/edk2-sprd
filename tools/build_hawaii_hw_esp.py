#!/usr/bin/env python3
"""Build the production RAM-disk ESP staged by the hawaii BootShim.

The image is *not* a QEMU artifact and is never written to the device by this
script.  It is appended to the UEFI kernel payload by pack_hawaii_bootimg.py,
copied to 0x82100000 by the production BootShim and published as BlockIo by
HawaiiEspDxe.  The fixed size must match HAWAII_ESP_SIZE in
Platform/Motorola/ums9230/hawaii.sh.inc.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Never use /tmp: the user powers the machine off and /tmp is lost.
WORK = Path("/home/luan/unixnu/artifacts/qemu-work")
WORK.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(WORK)

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "payloads" / "hawaii-esp"
ESP_SIZE = 0x01000000  # 16 MiB, matches the .quad in HawaiiEspDxe/BootShim
VOLUME_LABEL = "HAWAIIESP"
FILES = ("HAWAII-ESP.TXT", "startup.nsh")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--probe-efi", type=Path, default=None,
                        help="QEMU-only EFI application staged as PROBE.EFI")
    parser.add_argument("--payload-dir", type=Path, default=None,
                        help="stage every regular file in this directory as the ESP payload")
    args = parser.parse_args()

    if args.payload_dir is not None and not args.payload_dir.is_dir():
        print(f"missing payload directory: {args.payload_dir}", file=sys.stderr)
        return 2
    if args.probe_efi is not None and not args.probe_efi.is_file():
        print(f"missing probe EFI: {args.probe_efi}", file=sys.stderr)
        return 2

    for tool in ("mkfs.vfat", "mcopy"):
        if shutil.which(tool) is None:
            print(f"missing host tool: {tool}", file=sys.stderr)
            return 2
    sources: dict[str, Path] = {}
    if args.payload_dir is not None:
        # Preserve subdirectories so a standard \EFI\BOOT\BOOTAA64.EFI
        # fallback can be staged for BDS auto-boot.
        for path in sorted(args.payload_dir.rglob('*')):
            if path.is_file():
                sources[path.relative_to(args.payload_dir).as_posix()] = path
        if not sources:
            print(f"empty payload directory: {args.payload_dir}", file=sys.stderr)
            return 2
    else:
        for name in FILES:
            path = SOURCE / name
            if not path.is_file():
                print(f"missing ESP source file: {path}", file=sys.stderr)
                return 2
            sources[name] = path

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="opencode-hawaii-esp-") as tmp:
        work = Path(tmp)
        image = work / "esp.img"
        image.write_bytes(b"\0" * ESP_SIZE)
        # One sector per cluster gives 32768 clusters on a 16 MiB volume.
        # That is below the FAT32 minimum (65525), so mkfs.vfat would create
        # a non-compliant FAT32 that FatDxe refuses to mount. Use FAT16 for
        # volumes below 32 MiB; a fixed serial keeps builds reproducible.
        fat_bits = 16 if ESP_SIZE < 32 * 1024 * 1024 else 32
        subprocess.run(
            ["mkfs.vfat", f"-F{fat_bits}", "-s", "1", "-i", "0x20261129",
             "-n", VOLUME_LABEL, str(image)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        dirs: set[str] = set()
        for name in sources:
            parent = name.rsplit('/', 1)[0] if '/' in name else ''
            parts = parent.split('/') if parent else []
            for i in range(len(parts)):
                dirs.add('/' + '/'.join(parts[:i + 1]))
        for directory in sorted(dirs, key=lambda d: (d.count('/'), d)):
            subprocess.run(
                ["mmd", "-i", str(image), f"::{directory}"],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        for name, path in sources.items():
            subprocess.run(
                ["mcopy", "-o", "-i", str(image), str(path), f"::{name}"],
                check=True, stdout=subprocess.DEVNULL,
            )
        if args.probe_efi is not None:
            # QEMU-only: an existing EDK2 application copied under a neutral
            # name. Its FSOpen and second HawaiiEspDxe debug line prove that
            # the FAT volume can deliver a loadable EFI image to the Shell.
            subprocess.run(
                ["mcopy", "-o", "-i", str(image), str(args.probe_efi.resolve()),
                 "::PROBE.EFI"],
                check=True, stdout=subprocess.DEVNULL,
            )
            startup = work / "startup.nsh"
            startup.write_text("Image PROBE.EFI\n")
            subprocess.run(
                ["mcopy", "-o", "-i", str(image), str(startup), "::startup.nsh"],
                check=True, stdout=subprocess.DEVNULL,
            )
        shutil.copyfile(image, args.out)

    print(f"ESP: {args.out}")
    print(f"esp_size=0x{ESP_SIZE:08x}")
    print(f"esp_sha256={sha256(args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
