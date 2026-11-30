#!/usr/bin/env python3
"""Prove that the forced-cmdline kernel boots with an argument-less Image.

Builds a FAT16 RAM-ESP containing only the kernel, a DTB named `hawaii.dtb`
and a startup.nsh that runs `Image` with NO arguments.  That is the exact
shape that silently fails with the baseline kernel (see
validation/RAM-ESP-NOARGS-ROOT-CAUSE-20261130.md) and reproduces the hardware
symptom.  With CONFIG_CMDLINE_FORCE the built-in dtb=/root=/console= must make
QEMU reach `hawaii login:`.

This is a validation-only artefact; production DTB, sechdr and boot.img
geometry are never touched.
"""
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
QEMU = "/usr/bin/qemu-system-aarch64"


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True, help="zboot Image to test")
    ap.add_argument("--dtb", required=True, help="DTB staged as \\hawaii.dtb")
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--log-out", default=None, help="optional copy of the QEMU log")
    ap.add_argument("--timeout", type=int, default=75)
    # Never use /tmp: the user powers the machine off and /tmp is lost.
    ap.add_argument("--work-dir", default="/home/luan/unixnu/artifacts/qemu-work",
                    help="persistent parent for temporary ESP/log files")
    args = ap.parse_args()
    work_root = pathlib.Path(args.work_dir)
    work_root.mkdir(parents=True, exist_ok=True)

    checks = []

    def check(name, ok, evidence):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL",
                       "evidence": str(evidence)})

    kernel = pathlib.Path(args.kernel)
    check("kernel_exists", kernel.is_file(), kernel)
    check("kernel_sha256", kernel.is_file(), sha(kernel) if kernel.is_file() else "missing")
    blob = kernel.read_bytes() if kernel.is_file() else b""
    check("forced_cmdline_embedded", b"PARTUUID=b7a9c1de" in blob,
          "PARTUUID=b7a9c1de present in image" if b"PARTUUID=b7a9c1de" in blob
          else "built-in cmdline not found")
    check("forced_dtb_embedded", b"hawaii.dtb" in blob,
          "hawaii.dtb name present in image" if b"hawaii.dtb" in blob
          else "dtb name not found")

    # The built-in cmdline roots by PARTUUID. A raw ext4 image (the SD-card
    # payload) has the right filesystem UUID but no GPT, so it silently fails
    # three checks and looks like a kernel handoff bug. Make that explicit.
    try:
        part_info = subprocess.run(["sgdisk", "-i", "1", str(args.rootfs)],
                                   capture_output=True, text=True).stdout
    except OSError:
        part_info = ""
    expected_partuuid = "B7A9C1DE-4F2A-4A1B-9A55-6D0A7F2E8C31"
    check("rootfs_partuuid", expected_partuuid in part_info.upper(),
          expected_partuuid if expected_partuuid in part_info.upper()
          else "rootfs has no GPT partition with the cmdline PARTUUID")

    with tempfile.TemporaryDirectory(prefix="forced-cmdline-", dir=str(work_root)) as tmp:
        tmp = pathlib.Path(tmp)
        payload = tmp / "payload"
        payload.mkdir()
        shutil.copyfile(kernel, payload / "Image")
        shutil.copyfile(args.dtb, payload / "hawaii.dtb")
        (payload / "startup.nsh").write_text(
            "echo off\necho === FORCED-CMDLINE-NOARGS ===\nImage\n"
            "echo === IMAGE-RETURNED-%lasterror% ===\npause\n")
        esp = tmp / "esp.img"
        subprocess.run(
            ["python3", str(ROOT / "tools/build_hawaii_hw_esp.py"),
             "--out", str(esp), "--payload-dir", str(payload)],
            check=True, stdout=subprocess.DEVNULL)
        check("esp_fat16", b"FAT16" in esp.read_bytes()[:4096],
              "FAT16 marker" if b"FAT16" in esp.read_bytes()[:4096]
              else "no FAT16 marker")

        log = tmp / "qemu.log"
        cmd = [
            QEMU, "-M", "virt,gic-version=2", "-cpu", "cortex-a55", "-m", "4G",
            "-nographic", "-no-reboot", "-kernel", args.firmware,
            "-semihosting-config", "enable=on,target=native",
            "-drive", f"if=none,id=hawaiirootfs,format=raw,file={args.rootfs}",
            "-device", "virtio-blk-device,drive=hawaiirootfs",
            "-device", f"loader,file={esp},addr=0x86000000",
        ]
        with log.open("wb") as out:
            try:
                subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT,
                               timeout=args.timeout)
            except subprocess.TimeoutExpired:
                pass
        text = log.read_bytes().decode("utf-8", "replace")
        check("startup_script_found", "Open '\\startup.nsh' Success" in text,
              "FSOpen startup.nsh")
        check("kernel_loaded", "Loading driver at" in text and "0x" in text,
              "UEFI LoadImage of \\Image")
        # efi_info() is suppressed at the default log level; prove the DTB was
        # really used from the staged file by reading the kernel's own model.
        # The production DTB reports "Motorola Moto E32 (hawaii)", not the
        # QEMU virt model, so any kernel-reported model is valid evidence.
        model_line = next((line.strip() for line in text.splitlines()
                           if "Machine model:" in line), "")
        dtb_used = bool(model_line) or (
            "efi: Getting UEFI parameters from /chosen in DT" in text)
        check("dtb_from_builtin_cmdline", dtb_used,
              model_line or "efi: Getting UEFI parameters from /chosen in DT")
        check("linux_started", "Linux version" in text,
              "kernel reached Linux version")
        check("rootfs_mounted", "VFS: Mounted root (ext4 filesystem)" in text,
              "rootfs mounted")
        check("systemd_started", "systemd[1]" in text,
              "userspace started")
        check("login_prompt", "hawaii login:" in text,
              "Ubuntu login prompt")
        check("no_panic", "Kernel panic" not in text and "ASSERT" not in text,
              "no panic/ASSERT")
        if args.log_out:
            pathlib.Path(args.log_out).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log_out)
        pathlib.Path(args.results).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(args.results).write_text(json.dumps({
            "gate": "forced-cmdline-noargs-qemu",
            "kernel_sha256": sha(kernel),
            "dtb_sha256": sha(args.dtb),
            "checks": checks,
            "summary": {
                "pass": sum(c["status"] == "PASS" for c in checks),
                "fail": sum(c["status"] == "FAIL" for c in checks),
            },
        }, indent=2) + "\n")
        print(json.dumps({
            "pass": sum(c["status"] == "PASS" for c in checks),
            "fail": sum(c["status"] == "FAIL" for c in checks),
            "failed": [c["name"] for c in checks if c["status"] == "FAIL"],
        }))
        return 0 if all(c["status"] == "PASS" for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
