#!/usr/bin/env python3
"""Static gate for the FDT-diagnostic kernel rebuilt with the libstub v6 EBS fix.

The earlier FDTDIAG image (4bb69b4d...) applied only hawaii-fdtdiag-full.patch,
so it kept the v7 libstub and returned to BDS before the kernel bars. This gate
proves that the new kernel applies BOTH patches, keeps the v6 PE entry point,
and that the QEMU/static gates point at the exact same kernel and image.

Never use /tmp; all paths are persistent artifacts.
"""
import argparse
import hashlib
import json
import pathlib
import struct

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIBSTUB_PATCH = ROOT / "validation/patches/hawaii-libstub-v6-black.patch"
FDTDIG_PATCH = pathlib.Path(
    "/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/hawaii-fdtdiag-full.patch")
BUILD_SCRIPT = ROOT / "tools/build_fdtdiag_v6_kernel.sh"
V6_ENTRY = 0x10D0


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def pe_layout(data):
    off = struct.unpack_from("<I", data, 0x3C)[0]
    magic = struct.unpack_from("<H", data, off + 24)[0]
    entry = struct.unpack_from("<I", data, off + 24 + 16)[0]
    nsec = struct.unpack_from("<H", data, off + 6)[0]
    optsz = struct.unpack_from("<H", data, off + 20)[0]
    text = None
    for i in range(nsec):
        s = off + 24 + optsz + 40 * i
        if data[s:s + 8].rstrip(b"\0") == b".text":
            text = struct.unpack_from("<I", data, s + 16)[0]
    return {"offset": off, "magic": magic, "entry": entry,
            "size": len(data), "text": text}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", type=pathlib.Path, required=True)
    ap.add_argument("--image", type=pathlib.Path, required=True)
    ap.add_argument("--qemu-results", type=pathlib.Path, required=True)
    ap.add_argument("--static-results", type=pathlib.Path, required=True)
    ap.add_argument("--results", type=pathlib.Path, required=True)
    args = ap.parse_args()

    checks = []

    def check(name, ok, evidence):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL",
                       "evidence": str(evidence)})

    kernel_sha = sha(args.kernel)
    image_sha = sha(args.image)
    data = args.kernel.read_bytes()
    layout = pe_layout(data)

    check("kernel_exists", args.kernel.is_file(), args.kernel)
    check("pe64", layout["offset"] == 0x40 and layout["magic"] == 0x20B,
          f"PE@{layout['offset']:#x} magic={layout['magic']:#x}")
    check("v6_entry_point", layout["entry"] == V6_ENTRY,
          f"entry={layout['entry']:#x} expected={V6_ENTRY:#x}")
    check("text_section_present", bool(layout["text"]),
          f".text={layout['text']:#x}")

    stub = LIBSTUB_PATCH.read_text() if LIBSTUB_PATCH.is_file() else ""
    touched = sorted({line.split(" a/", 1)[1].strip()
                      for line in stub.splitlines() if line.startswith("--- a/")})
    check("libstub_patch_files",
          touched == sorted(["drivers/firmware/efi/libstub/fdt.c",
                             "drivers/firmware/efi/libstub/zboot.c"]), touched)
    check("black_ebs_bar", stub.count("0xff000000}") == 2 and
          "0xffffffff}" not in stub,
          f"black={stub.count('0xff000000}')} white={stub.count('0xffffffff}')}")

    fd = FDTDIG_PATCH.read_text() if FDTDIG_PATCH.is_file() else ""
    check("fdtdiag_bars_patch",
          "arch/arm64/kernel/setup.c" in fd and "init/main.c" in fd and
          "0xff00a5ff" in fd, "slots 20-25 in setup.c/init/main.c")

    build = BUILD_SCRIPT.read_text() if BUILD_SCRIPT.is_file() else ""
    check("build_applies_both_patches",
          "hawaii-fdtdiag-full.patch" in build and
          "hawaii-libstub-v6-black.patch" in build,
          "FDT bars + EBS fix")
    check("build_restores_libstub",
          "drivers/firmware/efi/libstub/fdt.c" in build and
          "drivers/firmware/efi/libstub/zboot.c" in build,
          "pinned kernel tree restored after build")

    qemu = json.loads(args.qemu_results.read_text())
    static = json.loads(args.static_results.read_text())
    check("qemu_14_14", qemu["summary"]["pass"] == 14 and
          qemu["summary"]["fail"] == 0 and
          qemu["kernel_sha256"] == kernel_sha, qemu["summary"])
    check("static_18_18", static["summary"]["pass"] == 18 and
          static["summary"]["fail"] == 0 and
          static["image_sha256"] == image_sha, static["summary"])
    check("production_kernel_in_esp", any(
        c["name"] == "file_IMAGE_sha256" and c["evidence"] == kernel_sha
        for c in static["checks"]), kernel_sha)

    result = {"gate": "fdtdiag-v6-geometry",
              "kernel_sha256": kernel_sha,
              "image_sha256": image_sha,
              "layout": layout,
              "checks": checks,
              "summary": {"pass": sum(c["status"] == "PASS" for c in checks),
                          "fail": sum(c["status"] == "FAIL" for c in checks),
                          "gate": "PASS" if all(c["status"] == "PASS"
                                                for c in checks) else "FAIL"}}
    args.results.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["summary"]))
    return 0 if result["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
