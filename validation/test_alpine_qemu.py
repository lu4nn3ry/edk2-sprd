#!/usr/bin/env python3
"""Alpine-only QEMU proof: EDK2 -> EFI stub -> Linux -> Alpine userspace.

This harness is deliberately separate from the Ubuntu gate. It uses the same
validation firmware/kernel/root-device convention but an Alpine 3.24 aarch64
minirootfs, so a lightweight userspace can be compared without touching the
Ubuntu artifacts, the production DTB/ESP or the device.

No flash, no fastboot, no phone access. All scratch stays under
/home/luan/unixnu/artifacts/qemu-work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
ART = pathlib.Path("/home/luan/unixnu/artifacts")
WORK = ART / "qemu-work"
WORK.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(WORK)

QEMU = "qemu-system-aarch64"
MARKER = "hawaii login:"


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firmware", type=pathlib.Path, default=ART /
                    "sd-ubuntu/fdtdiag/qemu-out/uefi-hawaii-kernel")
    ap.add_argument("--kernel", type=pathlib.Path, default=ART /
                    "sd-ubuntu/kernel-fdtdiag-v6-out/Image.zboot")
    ap.add_argument("--dtb", type=pathlib.Path, default=ART /
                    "cycles/20261130-ram-esp-kernel-payload/qemu/payload/qemu-virt.dtb")
    ap.add_argument("--rootfs", type=pathlib.Path, default=ART /
                    "sd-ubuntu/alpine-3244/alpine-rootfs.img")
    ap.add_argument("--base", type=pathlib.Path, default=ART /
                    "sd-ubuntu/alpine-3244/cache/alpine-minirootfs-3.24.4-aarch64.tar.gz")
    ap.add_argument("--results", type=pathlib.Path, default=ROOT /
                    "validation/results/step8ap.json")
    ap.add_argument("--report", type=pathlib.Path, default=ROOT /
                    "validation/ALPINE-QEMU-20261130.md")
    ap.add_argument("--timeout", type=int, default=150)
    ap.add_argument("--keep-logs", action="store_true")
    ap.add_argument("--port", type=int, default=44447)
    args = ap.parse_args()

    base_sha = ("4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de")
    checks: list[dict] = []

    def check(name: str, ok: bool, evidence: str = "") -> None:
        checks.append({"name": name, "status": "PASS" if ok else "FAIL",
                       "evidence": evidence})

    check("minirootfs_pinned", args.base.is_file() and sha(args.base) == base_sha,
          sha(args.base) if args.base.is_file() else "ausente")
    for name, path in (("firmware", args.firmware), ("kernel", args.kernel),
                       ("dtb", args.dtb), ("rootfs", args.rootfs)):
        check(f"{name}_present", path.is_file(), str(path))

    if any(c["status"] == "FAIL" for c in checks):
        return finish(args, checks, "")

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="alpine-qemu-", dir=str(WORK)))
    payload = tmp / "payload"
    payload.mkdir()
    shutil.copyfile(args.kernel, payload / "Image")
    shutil.copyfile(args.dtb, payload / "hawaii.dtb")
    (payload / "startup.nsh").write_text("echo off\nImage\n")

    esp = tmp / "esp.img"
    subprocess.run([sys.executable, str(ROOT / "tools/build_hawaii_hw_esp.py"),
                    "--out", str(esp), "--payload-dir", str(payload)],
                   check=True, stdout=subprocess.DEVNULL)
    check("ram_esp_built", esp.is_file() and esp.stat().st_size == 0x1000000,
          f"{esp} {esp.stat().st_size if esp.is_file() else 0}")

    log = tmp / "qemu.log"
    cmd = [
        QEMU, "-M", "virt,gic-version=2", "-cpu", "cortex-a55", "-m", "4G",
        "-nographic", "-no-reboot", "-kernel", str(args.firmware),
        "-semihosting-config", "enable=on,target=native",
        "-drive", f"if=none,id=hawaiirootfs,format=raw,file={args.rootfs}",
        "-device", "virtio-blk-device,drive=hawaiirootfs",
        "-device", f"loader,file={esp},addr=0x86000000",
    ]
    with log.open("wb") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            text = log.read_bytes().decode("utf-8", "replace")
            if MARKER in text:
                time.sleep(2)
                break
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    text = log.read_bytes().decode("utf-8", "replace")
    for name, needle in (
        ("edk2_banner", "Unisoc Woa Project edk2-sprd"),
        ("bds_booted_image", "[Bds]Booting"),
        ("kernel_started", "Linux version"),
        ("dtb_handoff", "Machine model:"),
        ("rootfs_mounted", "VFS: Mounted root (ext4 filesystem)"),
        ("alpine_release", "3.24.4"),
        ("alpine_handoff", "HAWAII-ALPINE-HANDOFF-OK"),
        ("serial_getty", MARKER),
    ):
        check(name, needle in text, needle)
    check("no_kernel_panic", "Kernel panic" not in text, "nenhum panic")
    check("no_synchronous_exception", "Synchronous Exception" not in text,
          "nenhuma excecao sincrona")

    if args.keep_logs:
        shutil.copyfile(log, WORK / "alpine-qemu.log")
    return finish(args, checks, text)


def finish(args: argparse.Namespace, checks: list[dict], text: str) -> int:
    passed = sum(c["status"] == "PASS" for c in checks)
    failed = sum(c["status"] == "FAIL" for c in checks)
    status = "PASS" if failed == 0 else "FAIL"
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": {"status": status, "pass": passed, "fail": failed},
        "artifacts": {
            "firmware_sha256": sha(args.firmware) if args.firmware.is_file() else None,
            "kernel_sha256": sha(args.kernel) if args.kernel.is_file() else None,
            "dtb_sha256": sha(args.dtb) if args.dtb.is_file() else None,
            "rootfs_sha256": sha(args.rootfs) if args.rootfs.is_file() else None,
            "base_sha256": sha(args.base) if args.base.is_file() else None,
        },
        "checks": checks,
    }
    args.results.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    lines = [
        "# Alpine 3.24.4 — prova local em QEMU", "",
        f"**Status: {status}** — {passed} PASS, {failed} FAIL.", "",
        "- Artefato: apenas Alpine; Ubuntu, DTB de producao e aparelho intocados.",
        "- Firmware: `UEFI hawaii` semihost, validacao local.",
        "- Kernel: o mesmo kernel de diagnostico usado no gate de regressao.",
        "- Rootfs: minirootfs Alpine 3.24.4 aarch64 + BusyBox init/getty.", "",
        "## Checks", "",
    ]
    for c in checks:
        lines.append(f"- **{c['status']}** `{c['name']}`: {c['evidence']}")
    if text:
        lines += ["", "## Marcadores no log", ""]
        for line in text.splitlines():
            if any(k in line for k in ("Linux version", "Machine model:",
                                       "Mounted root", "ALPINE", "login:",
                                       "Kernel panic", "Synchronous Exception")):
                lines.append(f"```{line.strip()}```")
    lines += ["", "Este teste nao fecha gate de hardware.", ""]
    args.report.write_text("\n".join(lines))
    print(json.dumps(payload["summary"], ensure_ascii=False))
    print(f"results: {args.results}")
    print(f"report: {args.report}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
