#!/usr/bin/env python3
"""Wrap the raw SD-card ext4 payload in a GPT with the QEMU cmdline PARTUUID.

The validation kernel has CONFIG_CMDLINE_FORCE and roots by
PARTUUID=b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31.  The canonical rootfs payload
(`rootfs-hw.img`) is a bare ext4 filesystem for the SD card and therefore has
no GPT; passing it directly to QEMU silently loses three boot checks.  This
script reproduces the gate-6 disk layout without rebuilding Ubuntu.

Validation-only: it never touches the phone.
"""

import argparse
import hashlib
import pathlib
import subprocess

PARTUUID = "b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31"
DISK_GUID = "76A255AB-F12C-4FD5-8BB1-164505768045"
SIZE = 1073741824          # gate-6 rootfs image size
PART_OFFSET = 1048576      # 1 MiB, sector 2048
END_SECTOR = 2095103       # leave 1 MiB after the partition


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="raw ext4 rootfs payload")
    ap.add_argument("--out", required=True, help="GPT image to create")
    args = ap.parse_args()

    src = pathlib.Path(args.src).resolve()
    out = pathlib.Path(args.out).resolve()
    assert src.is_file(), src
    assert src.stat().st_size == END_SECTOR * 512 - PART_OFFSET + 512, (
        "unexpected ext4 payload size %d" % src.stat().st_size)

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        f.truncate(SIZE)
    subprocess.run(["sgdisk", "--zap-all", str(out)], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run([
        "sgdisk", "-U", DISK_GUID, "-n", "1:2048:%d" % END_SECTOR,
        "-t", "1:8300", "-u", "1:%s" % PARTUUID, "-c", "1:hawaii-ubuntu",
        str(out),
    ], check=True, stdout=subprocess.DEVNULL)
    with out.open("r+b") as f:
        f.seek(PART_OFFSET)
        with src.open("rb") as s:
            while chunk := s.read(1 << 20):
                f.write(chunk)
        f.flush()
        subprocess.run(["sync"], check=False)

    info = subprocess.run(["sgdisk", "-i", "1", str(out)], check=True,
                          capture_output=True, text=True).stdout
    assert PARTUUID.upper() in info.upper(), info
    print("src_sha256=%s" % sha(src))
    print("out=%s" % out)
    print("out_sha256=%s" % sha(out))
    print("partuuid=%s" % PARTUUID)


if __name__ == "__main__":
    main()
