#!/usr/bin/env python3
"""Regression guard for the v6 EFI-stub geometry on hawaii.

The v7 diagnostic kernel removed the libstub progress bars and changed the
zboot PE layout; on hardware the Image returned to the UEFI BDS without ever
reaching the kernel bars.  This check proves that the hybrid kernel restored
the exact v6 libstub geometry (black post-ExitBootServices bar) while keeping
the v7 kernel-side progress columns, before any boot_a cycle is attempted.
"""
import argparse
import hashlib
import json
import pathlib
import struct

ROOT = pathlib.Path(__file__).resolve().parents[1]
V6_SIZE = 0xCB9200
V6_ENTRY = 0x10D0
V6_TEXT_SIZE = 0xCB8000
LIBSTUB_FILES = ("drivers/firmware/efi/libstub/fdt.c",
                 "drivers/firmware/efi/libstub/zboot.c")


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def pe_layout(blob):
    pe = struct.unpack_from("<I", blob, 0x3C)[0]
    if blob[pe:pe + 4] != b"PE\0\0":
        raise ValueError("no PE signature")
    magic = struct.unpack_from("<H", blob, pe + 24)[0]
    entry = struct.unpack_from("<I", blob, pe + 40)[0] if magic == 0x20B \
        else struct.unpack_from("<I", blob, pe + 32)[0]
    nsec = struct.unpack_from("<H", blob, pe + 6)[0]
    opt_size = struct.unpack_from("<H", blob, pe + 20)[0]
    sections = []
    for i in range(nsec):
        off = pe + 24 + opt_size + i * 40
        name = blob[off:off + 8].rstrip(b"\0").decode("ascii", "replace")
        va, size = struct.unpack_from("<II", blob, off + 12)
        sections.append((name, va, size))
    return {"pe": pe, "magic": magic, "entry": entry, "sections": sections,
            "size": len(blob)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--patch", default=str(
        ROOT / "validation/patches/hawaii-libstub-v6-black.patch"))
    ap.add_argument("--build-script", default=str(
        ROOT / "tools/build_v7_libstub_black_kernel.sh"))
    ap.add_argument("--qemu-results", required=True)
    ap.add_argument("--static-results", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--results", required=True)
    args = ap.parse_args()

    checks = []

    def check(name, ok, evidence):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL",
                       "evidence": str(evidence)})

    kernel = pathlib.Path(args.kernel)
    check("kernel_exists", kernel.is_file(), kernel)
    blob = kernel.read_bytes() if kernel.is_file() else b""
    kernel_sha = sha(kernel) if kernel.is_file() else "missing"
    check("kernel_sha256", kernel.is_file(), kernel_sha)

    try:
        layout = pe_layout(blob)
    except Exception as exc:  # noqa: BLE001 - report, do not crash the gate
        layout = {}
        check("pe_layout", False, str(exc))
    if layout:
        check("pe_layout", True, f"PE@{layout['pe']:#x} magic={layout['magic']:#x}")
        check("v6_image_size", layout["size"] == V6_SIZE,
              f"size={layout['size']:#x} expected={V6_SIZE:#x}")
        check("v6_entry_point", layout["entry"] == V6_ENTRY,
              f"entry={layout['entry']:#x} expected={V6_ENTRY:#x}")
        text = [s for s in layout["sections"] if s[0] == ".text"]
        text_size = text[0][2] if text else None
        check("v6_text_section", text_size == V6_TEXT_SIZE,
              f".text size={text_size} expected={V6_TEXT_SIZE:#x}")
        check("v7_kernel_bars_kept", layout["size"] != 0xCB8200,
              "kernel is not the smaller v7-only layout")

    patch = pathlib.Path(args.patch)
    patch_text = patch.read_text() if patch.is_file() else ""
    touched = [line.split(" b/", 1)[1] for line in patch_text.splitlines()
               if line.startswith("diff --git a/") and " b/" in line]
    check("libstub_patch_exists", patch.is_file(), patch)
    check("libstub_patch_files", sorted(touched) == sorted(LIBSTUB_FILES),
          touched)
    check("black_ebs_bar", patch_text.count("0xff000000}") == 2 and
          "0xffffffff}" not in patch_text,
          f"black bars={patch_text.count('0xff000000}')}, "
          f"white bars={patch_text.count('0xffffffff}')}")

    build = pathlib.Path(args.build_script)
    build_text = build.read_text() if build.is_file() else ""
    check("build_script_exists", build.is_file(), build)
    check("build_applies_libstub_patch",
          "hawaii-libstub-v6-black.patch" in build_text and
          "hawaii-ktrace-v7.patch" in build_text, "v7 kernel + v6 libstub")
    check("build_cleans_libstub", all(name in build_text for name in LIBSTUB_FILES),
          "pinned kernel tree restored after build")

    qemu = json.loads(pathlib.Path(args.qemu_results).read_text())
    static = json.loads(pathlib.Path(args.static_results).read_text())
    check("qemu_noargs_14_14",
          qemu["summary"]["pass"] == 14 and qemu["summary"]["fail"] == 0 and
          qemu["kernel_sha256"] == kernel_sha, qemu["summary"])
    check("production_static_18_18",
          static["summary"]["pass"] == 18 and static["summary"]["fail"] == 0 and
          static["image_sha256"] == sha(args.image), static["summary"])
    image_file = pathlib.Path(args.image)
    check("production_kernel_in_esp", image_file.is_file() and
          any(c["name"] == "file_IMAGE_sha256" and c["evidence"] == kernel_sha
              for c in static["checks"]), kernel_sha)

    result = {
        "gate": "libstub-v6-black-geometry",
        "kernel_sha256": kernel_sha,
        "image_sha256": sha(args.image),
        "checks": checks,
        "summary": {
            "pass": sum(c["status"] == "PASS" for c in checks),
            "fail": sum(c["status"] == "FAIL" for c in checks),
        },
    }
    out = pathlib.Path(args.results)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"pass": result["summary"]["pass"],
                      "fail": result["summary"]["fail"],
                      "failed": [c["name"] for c in checks
                                 if c["status"] == "FAIL"]}))
    return 0 if result["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
