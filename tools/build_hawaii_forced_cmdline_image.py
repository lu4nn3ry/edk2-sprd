#!/usr/bin/env python3
"""Stage and sign a hawaii boot.img with the forced-cmdline kernel.

The RAM ESP contains only the kernel (named `Image`), the hawaii DTB and a
minimal `startup.nsh` that calls `Image` *without* arguments.  The kernel has
the full command line baked in (CONFIG_CMDLINE_FORCE), so this also covers the
production BDS path that StartImage's the file directly.

Production DTB, sechdr and boot.img geometry come from the pinned device
config and are never modified.
"""
import argparse
import hashlib
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True, help="forced-cmdline Image.zboot")
    ap.add_argument("--dtb", required=True, help="production hawaii DTB")
    ap.add_argument("--uefi", default=(
        "/home/luan/unixnu/artifacts/cycles/20261129-wdt-intclr/"
        "uefi-hawaii-kernel"),
        help="production BootShim + UEFI firmware (no QEMU semihosting)")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    out = pathlib.Path(args.outdir)
    payload = out / "payload"
    production = out / "production"
    payload.mkdir(parents=True, exist_ok=True)
    production.mkdir(parents=True, exist_ok=True)

    (payload / "Image").write_bytes(pathlib.Path(args.kernel).read_bytes())
    (payload / "hawaii.dtb").write_bytes(pathlib.Path(args.dtb).read_bytes())
    (payload / "HAWAII-ESP.TXT").write_text(
        "HAWAII RAM ESP - forced-cmdline kernel, no-args Image\n")
    (payload / "startup.nsh").write_text(
        "echo off\necho === FORCED-CMDLINE-RAMESP ===\nImage\npause\n")

    subprocess.run(["python3", str(ROOT / "tools/build_hawaii_hw_esp.py"),
                    "--out", str(production / "hawaii-esp.img"),
                    "--payload-dir", str(payload)], check=True)
    subprocess.run([
        "python3", str(ROOT / "tools/pack_hawaii_bootimg.py"),
        "--device", "hawaii", "--outdir", str(production),
        "--kernel", args.uefi,
        "--esp", str(production / "hawaii-esp.img"),
    ], check=True)
    image = production / "boot-hawaii-avb.img"
    print(f"image={image}")
    print(f"image_sha256={sha(image)}")
    print(f"esp_sha256={sha(production / 'hawaii-esp.img')}")
    print(f"kernel_sha256={sha(payload / 'Image')}")
    print(f"dtb_sha256={sha(payload / 'hawaii.dtb')}")
    print(f"uefi_sha256={sha(args.uefi)}")


if __name__ == "__main__":
    main()
