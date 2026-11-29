#!/usr/bin/env python3
"""Pack the edk2-sprd hawaii payload into an Android boot.img and sign it.

The stock hawaii bootloader expects the DTB at a fixed place in the boot
partition.  This script therefore pads the kernel and ramdisk regions to the
stock page-aligned sizes before appending the stock Unisoc-wrapped DTB.

No device access is performed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: Path) -> dict[str, str]:
    cfg: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if not match:
            continue
        try:
            values = shlex.split(match.group(2), comments=True)
        except ValueError as exc:
            raise ValueError(f"bad config line: {line}") from exc
        cfg[match.group(1)] = values[0] if values else ""
    return cfg


def as_int(value: str) -> int:
    return int(value, 0)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def align(value: int, page: int) -> int:
    return ((value + page - 1) // page) * page


def pad_to(data: bytes, size: int, what: str) -> bytes:
    if len(data) > size:
        raise ValueError(f"{what} is {len(data)} bytes, larger than {size}")
    return data + b"\x00" * (size - len(data))


def parse_boot_header(data: bytes) -> dict[str, object]:
    if data[:8] != b"ANDROID!":
        raise ValueError("missing ANDROID! magic")
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
     second_size, second_addr, tags_addr, page_size,
     header_version, os_version) = struct.unpack_from("<10I", data, 8)
    recovery_dtbo_size, recovery_dtbo_offset = struct.unpack_from("<IQ", data, 1632)
    header_size = struct.unpack_from("<I", data, 1644)[0]
    dtb_size, dtb_addr = struct.unpack_from("<IQ", data, 1648)
    return {
        "kernel_size": kernel_size,
        "kernel_addr": kernel_addr,
        "ramdisk_size": ramdisk_size,
        "ramdisk_addr": ramdisk_addr,
        "second_size": second_size,
        "second_addr": second_addr,
        "tags_addr": tags_addr,
        "page_size": page_size,
        "header_version": header_version,
        "os_version": os_version,
        "recovery_dtbo_size": recovery_dtbo_size,
        "recovery_dtbo_offset": recovery_dtbo_offset,
        "header_size": header_size,
        "dtb_size": dtb_size,
        "dtb_addr": dtb_addr,
        "dtb_file_offset": (page_size + align(kernel_size, page_size)
                            + align(ramdisk_size, page_size)
                            + align(second_size, page_size)),
        "cmdline": data[64:576].split(b"\x00", 1)[0].decode("utf-8", "replace"),
        "board": data[48:64].split(b"\x00", 1)[0].decode("utf-8", "replace"),
    }


def verify_image(path: Path, cfg: dict[str, str], kernel: bytes,
                 wrapped_dtb: bytes, signed: bool) -> dict[str, object]:
    raw = path.read_bytes()
    header = parse_boot_header(raw)
    page = as_int(cfg["BOOTIMG_PAGE_SIZE"])
    base = as_int(cfg["BOOTIMG_BASE"])
    expected = {
        "page_size": page,
        "header_version": as_int(cfg["BOOTIMG_HEADER_VERSION"]),
        "kernel_addr": base + as_int(cfg["BOOTIMG_KERNEL_OFFSET"]),
        "ramdisk_addr": base + as_int(cfg["BOOTIMG_RAMDISK_OFFSET"]),
        "tags_addr": base + as_int(cfg["BOOTIMG_TAGS_OFFSET"]),
        "dtb_addr": base + as_int(cfg["BOOTIMG_DTB_OFFSET"]),
        "dtb_size": len(wrapped_dtb),
        "dtb_file_offset": as_int(cfg["BOOTIMG_DTB_FILE_OFFSET"]),
        "header_size": 1660,
    }
    checks: dict[str, bool] = {}
    for key, want in expected.items():
        checks[key] = header[key] == want

    kernel_start = page
    dtb_start = int(header["dtb_file_offset"])
    checks["kernel_prefix"] = raw[kernel_start:kernel_start + len(kernel)] == kernel
    checks["arm64_magic"] = raw[kernel_start + 0x38:kernel_start + 0x3c] == b"ARMd"
    checks["dtb_bytes"] = raw[dtb_start:dtb_start + len(wrapped_dtb)] == wrapped_dtb
    checks["no_vbmeta_in_unsigned"] = (not signed) or (
        raw.rfind(b"AVBf") == len(raw) - 64
    )
    if signed:
        partition_size = as_int(cfg["BOOTIMG_PARTITION_SIZE"])
        checks["partition_size"] = len(raw) == partition_size
        checks["footer_version"] = struct.unpack_from(">II", raw, len(raw) - 60) == (1, 0)
    else:
        checks["partition_size"] = True
        checks["footer_version"] = True

    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise ValueError(f"image verification failed: {', '.join(failed)}")

    return {"sha256": sha256(raw), "bytes": len(raw), "header": header,
            "checks": checks}


def avb_info(image: Path, avbtool: Path, cfg: dict[str, str]) -> dict[str, object]:
    proc = subprocess.run(
        [sys.executable, str(avbtool), "info_image", "--image", str(image)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr + proc.stdout).strip()[:1000])
    text = proc.stdout

    def one(pattern: str) -> str:
        match = re.search(pattern, text, re.MULTILINE)
        if not match:
            raise ValueError(f"avbtool info_image missing: {pattern}")
        return match.group(1).strip()

    got = {
        "footer_version": one(r"^\s*Footer version:\s+(\S+)"),
        "algorithm": one(r"^\s*Algorithm:\s+(\S+)"),
        "rollback_index": int(one(r"^\s*Rollback Index:\s+(\d+)")),
        "salt": one(r"^\s*Salt:\s+([0-9a-fA-F]+)").lower(),
    }
    expected = {
        "footer_version": "1.0",
        "algorithm": cfg["BOOTIMG_AVB_ALGORITHM"],
        "rollback_index": as_int(cfg["BOOTIMG_AVB_ROLLBACK_INDEX"]),
        "salt": cfg["BOOTIMG_AVB_SALT"].lower(),
    }
    if got != expected:
        raise ValueError(f"AVB metadata mismatch: {got} != {expected}")
    return got


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="hawaii")
    parser.add_argument("--outdir", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path)
    parser.add_argument("--kernel", type=Path)
    parser.add_argument("--esp", type=Path,
                        help="RAM-disk ESP appended after the firmware in the kernel region")
    parser.add_argument("--dtb", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--avbtool", type=Path, default=ROOT / "tools/avbtool.py")
    parser.add_argument("--no-sign", action="store_true")
    args = parser.parse_args()

    config_path = args.config or ROOT / "configs/devices" / f"{args.device}.conf"
    cfg = load_config(config_path)
    outdir = args.outdir.resolve()
    kernel_path = (args.kernel or outdir / f"uefi-{args.device}-kernel").resolve()
    dtb_path = (args.dtb or ROOT / cfg["BOOTIMG_DTB"]).resolve()
    output = (args.output or outdir / f"boot-{args.device}-avb.img").resolve()
    unsigned = output.with_name(output.stem.replace("-avb", "") + "-unsigned.img")
    key_path = (args.key or ROOT / "tools/avb-test-key.pem").resolve()

    kernel = kernel_path.read_bytes()
    wrapped_dtb = dtb_path.read_bytes()
    kernel_region = kernel
    esp_info: dict[str, object] | None = None
    if args.esp is not None:
        esp_path = args.esp.resolve()
        esp = esp_path.read_bytes()
        kernel_region = kernel + esp
        esp_info = {"path": str(esp_path), "bytes": len(esp),
                    "sha256": sha256(esp)}
    kernel_padded = pad_to(kernel_region, as_int(cfg["BOOTIMG_KERNEL_PADDED_SIZE"]),
                           "kernel")
    ramdisk_padded = pad_to(b"", as_int(cfg["BOOTIMG_RAMDISK_PADDED_SIZE"]), "ramdisk")

    outdir.mkdir(parents=True, exist_ok=True)
    tmp_kernel = outdir / f".{output.stem}.kernel.padded"
    tmp_ramdisk = outdir / f".{output.stem}.ramdisk.padded"
    tmp_kernel.write_bytes(kernel_padded)
    tmp_ramdisk.write_bytes(ramdisk_padded)

    cmd = [
        sys.executable, str(ROOT / "tools/mkbootimg.py"),
        "--kernel", str(tmp_kernel),
        "--ramdisk", str(tmp_ramdisk),
        "--dtb", str(dtb_path),
        "--cmdline", cfg["BOOTIMG_CMDLINE"],
        "--base", cfg["BOOTIMG_BASE"],
        "--kernel_offset", cfg["BOOTIMG_KERNEL_OFFSET"],
        "--ramdisk_offset", cfg["BOOTIMG_RAMDISK_OFFSET"],
        "--tags_offset", cfg["BOOTIMG_TAGS_OFFSET"],
        "--dtb_offset", cfg["BOOTIMG_DTB_OFFSET"],
        "--pagesize", cfg["BOOTIMG_PAGE_SIZE"],
        "--os_version", cfg["BOOTIMG_OS_VERSION"],
        "--os_patch_level", cfg["BOOTIMG_OS_PATCH_LEVEL"],
        "--header_version", cfg["BOOTIMG_HEADER_VERSION"],
        "--output", str(unsigned),
    ]
    subprocess.run(cmd, check=True)
    unsigned_result = verify_image(unsigned, cfg, kernel_padded, wrapped_dtb, signed=False)

    if args.no_sign:
        final = unsigned
        final_result = unsigned_result
        metadata: dict[str, object] = {"signed": False}
    else:
        final = output
        final.write_bytes(unsigned.read_bytes())
        subprocess.run([
            sys.executable, str(args.avbtool.resolve()), "add_hash_footer",
            "--image", str(final),
            "--partition_name", "boot",
            "--partition_size", cfg["BOOTIMG_PARTITION_SIZE"],
            "--key", str(key_path),
            "--algorithm", cfg["BOOTIMG_AVB_ALGORITHM"],
            "--rollback_index", cfg["BOOTIMG_AVB_ROLLBACK_INDEX"],
            "--salt", cfg["BOOTIMG_AVB_SALT"],
        ], check=True)
        final_result = verify_image(final, cfg, kernel_padded, wrapped_dtb, signed=True)
        metadata = {
            "signed": True,
            "avb": avb_info(final, args.avbtool.resolve(), cfg),
            "key_sha256": sha256_file(key_path),
        }

    tmp_kernel.unlink(missing_ok=True)
    tmp_ramdisk.unlink(missing_ok=True)

    print(json.dumps({
        "device": args.device,
        "kernel": {"path": str(kernel_path), "bytes": len(kernel),
                   "sha256": sha256(kernel)},
        "dtb": {"path": str(dtb_path), "bytes": len(wrapped_dtb),
                "sha256": sha256(wrapped_dtb)},
        "esp": esp_info,
        "unsigned": {"path": str(unsigned), **unsigned_result},
        "final": {"path": str(final), **final_result},
        **metadata,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
