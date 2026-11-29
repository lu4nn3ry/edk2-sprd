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

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "payloads" / "hawaii-esp"
ESP_SIZE = 0x00800000  # 8 MiB, matches the .quad in HawaiiEspDxe/BootShim
VOLUME_LABEL = "HAWAIIESP"
FILES = ("HAWAII-ESP.TXT", "startup.nsh")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--probe-efi", type=Path, default=None,
                        help="QEMU-only EFI application staged as PROBE.EFI")
    args = parser.parse_args()

    if args.probe_efi is not None and not args.probe_efi.is_file():
        print(f"missing probe EFI: {args.probe_efi}", file=sys.stderr)
        return 2

    for tool in ("mkfs.vfat", "mcopy"):
        if shutil.which(tool) is None:
            print(f"missing host tool: {tool}", file=sys.stderr)
            return 2
    for name in FILES:
        path = SOURCE / name
        if not path.is_file():
            print(f"missing ESP source file: {path}", file=sys.stderr)
            return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="opencode-hawaii-esp-") as tmp:
        work = Path(tmp)
        image = work / "esp.img"
        image.write_bytes(b"\0" * ESP_SIZE)
        # Let mkfs pick FAT12 for this 8 MiB volume; a fixed serial keeps the
        # artifact reproducible across builds.
        subprocess.run(
            ["mkfs.vfat", "-i", "0x20261129", "-n", VOLUME_LABEL, str(image)],
            check=True, stdout=subprocess.DEVNULL,
        )
        for name in FILES:
            subprocess.run(
                ["mcopy", "-i", str(image), str(SOURCE / name), f"::{name}"],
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
