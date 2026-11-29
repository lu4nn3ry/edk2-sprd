#!/usr/bin/env python3
"""Single controlled boot_a cycle for the hawaii Ubuntu UEFI port.

Derived from the proven restart-hawaii `hawaii-setactive-cycle.py`: it uses
`fastboot set_active a` (successful_boot=1) instead of the dead `misc` one-try
marker, never writes boot_b, restores slot B in a finally block and pulls the
cboot ring plus pstore *after* the restore (a failed A usually has no ADB).

The only read of the device before the write is pre-check + backup; the image
hash is verified before and after the dd. No `fastboot flash`/`erase`/`boot`.

Usage:
  python3 tools/hawaii_hw_cycle.py \
    --image /tmp/opencode/hawaii-prod-out/boot-hawaii-avb.img \
    --expect-sha 726a55a7f831a62f7d9032fcfd991ab634cb0971ff4a575586eb6106a70ce090 \
    --change UEFI-WDT-DISARM
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
# The corrected classifier lives in the UniXNU restart worktree. Import it by
# path: do not duplicate the slot-selection logic.
CYCLE_LIB = pathlib.Path(
    "/home/luan/unixnu/hawaii-unixnu/.local/work/restart-hawaii/"
    "scripts/hawaii-cycle.py")
spec = importlib.util.spec_from_file_location("hc", CYCLE_LIB)
hc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hc)

DEFAULT_CONFIG = pathlib.Path(
    "/home/luan/unixnu/hawaii-unixnu/.local/work/xnu-prep/hawaii-cycle.json")

# Gate 7 production image; refuse to write anything else unless the caller
# explicitly overrides both --image and --expect-sha.
DEFAULT_SHA = ("726a55a7f831a62f7d9032fcfd991ab634cb0971ff4a575586eb6106a70ce090")

UEFI_MARKERS = (
    "Unisoc Woa Project edk2-sprd",
    "Configure MMU Out",
    "PlatformPeim In",
    "DecompressFirstFv In",
    "LoadDxeCoreFromFv In",
    "[Bds] Entry",
    "[Bds]Booting",
)
FAULT_MARKERS = ("Synchronous Exception", "ASSERT ", "Kernel panic",
                 "ELR:", "cm4_watchdog_timeout")


class Fastboot:
    def __init__(self, cfg: dict, log):
        self.bin = str(cfg["fastboot"])
        self.serial = str(cfg["device"])
        self.log = log

    def run(self, *args: str, check: bool = True, timeout: int = 30) -> str:
        cmd = [self.bin, "-s", self.serial, *args]
        self.log("$ " + " ".join(cmd))
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise hc.CycleError("fastboot timeout: " + " ".join(args)) from exc
        out = (proc.stdout + proc.stderr).strip()
        if out:
            self.log(out)
        if check and proc.returncode != 0:
            raise hc.CycleError(f"fastboot falhou ({proc.returncode}): {out}")
        return out

    def wait(self, timeout: int = 30) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            out = self.run("devices", check=False)
            if self.serial in out and "fastboot" in out:
                return True
            time.sleep(1)
        return False


def scan_text(path: pathlib.Path) -> list[str]:
    try:
        return path.read_text(errors="replace").splitlines()
    except OSError:
        return []


def capture_evidence(dev, cfg, remote, evidence, cycle, log) -> None:
    """Pull the cboot ring and pstore; classify the newest attempt of slot A."""
    log("== capturando uboot_log + pstore ==")
    dev.dd_from_remote(cfg["uboot_log_part"], f"{remote}/cycle.uboot.bin")
    dev.pull(f"{remote}/cycle.uboot.bin", evidence / "uboot_log.bin")
    dev.shell(f"mkdir -p {remote}/pstore; "
              f"cp /sys/fs/pstore/* {remote}/pstore/ 2>/dev/null; "
              f"ls -l {remote}/pstore")
    dev.pull(f"{remote}/pstore", evidence / "pstore")

    lines: list[str] = []
    ulog = evidence / "uboot_log.bin"
    if ulog.is_file():
        raw = ulog.read_bytes()
        session, index, generation, tried_a = hc.session_lines(raw)
        lines = session
        classified = hc.classify(session, fallback_seen=True)
        cycle["session"] = {
            "slot": index, "generation": generation, "slot_a": tried_a,
            "stage": classified["stage"], "markers": classified["markers"],
            "action": classified["action"],
        }
        log(f"classificacao: slot={index} gen={generation} "
            f"a={tried_a} stage={classified['stage']}")

    for path in sorted((evidence / "pstore").rglob("*")):
        if path.is_file():
            lines.extend(scan_text(path))
    joined = "\n".join(lines)
    cycle["uefi_markers"] = [m for m in UEFI_MARKERS if m in joined]
    cycle["fault_markers"] = [m for m in FAULT_MARKERS if m in joined]
    cycle["reset_modes"] = sorted({line.strip() for line in lines
                                   if "reset_mode" in line.lower()})
    cycle["watchdog_disarmed"] = (
        any("reset_mode: (2)" in line for line in cycle["reset_modes"])
        and not any("cm4_watchdog_timeout" in line
                    for line in cycle["reset_modes"]))
    cycle["uefi_reached_bds"] = any(
        marker in joined for marker in ("[Bds] Entry", "[Bds]Booting"))
    cycle["hardware_gate"] = (
        "PASS" if cycle["uefi_reached_bds"] and cycle["watchdog_disarmed"]
        and not cycle["fault_markers"] else "FAIL")
    log(f"UEFI markers: {cycle['uefi_markers']}")
    log(f"reset modes: {cycle['reset_modes']}")
    log(f"hardware gate: {cycle['hardware_gate']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=pathlib.Path, default=DEFAULT_CONFIG)
    parser.add_argument("--image", type=pathlib.Path, required=True)
    parser.add_argument("--expect-sha", default=DEFAULT_SHA)
    parser.add_argument("--change", default="UEFI-WDT-DISARM")
    parser.add_argument("--timeout", type=int, default=45,
                        help="ADB wait after boot A (default 45s)")
    args = parser.parse_args()

    if not (1 <= len(args.change) <= 24) or "/" in args.change:
        parser.error("--change must be 1..24 chars without '/'")
    image_sha = hc.sha256_file(args.image)
    if image_sha != args.expect_sha:
        print(f"image hash mismatch: {image_sha} != {args.expect_sha}",
              file=sys.stderr)
        return 3

    cfg = hc.load_config(args.config)
    cfg["timeout"] = args.timeout
    boot_id = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + args.change
    evidence = cfg["artifacts"] / "cycles" / boot_id
    evidence.mkdir(parents=True, exist_ok=True)
    transcript = evidence / "transcript.txt"
    log_fh = transcript.open("w", encoding="utf-8")

    def log(msg: str) -> None:
        print(msg)
        log_fh.write(msg + "\n")
        log_fh.flush()

    cycle: dict = {
        "id": boot_id,
        "method": "controlled-single-cycle",
        "project": "edk2-sprd hawaii Ubuntu",
        "change": args.change,
        "image": str(args.image),
        "image_sha256": image_sha,
        "slot_selection": "fastboot set_active a (successful_boot=1)",
        "artifacts": str(evidence),
        "steps": [],
        "ok": False,
        "hardware_gate": "FAIL",
    }
    dev = hc.Device(cfg, log)
    fb = Fastboot(cfg, log)
    remote = str(cfg["remote_dir"])
    restored = False

    try:
        log("== pre-check ==")
        dev.wait_online(30)
        uid = dev.root_check()
        cycle["root_uid"] = uid
        cycle["slot_before"] = dev.shell(
            "getprop ro.boot.slot_suffix", rooted=False).strip()
        cycle["boot_completed_before"] = dev.shell(
            "getprop sys.boot_completed", rooted=False).strip()
        fb_before = dev.sha_device(cfg["fallback_part"])
        a_before = dev.sha_device(cfg["boot_part"])
        misc_before = dev.sha_device(cfg["misc_part"])
        cycle.update({"boot_a_before": a_before, "boot_b_before": fb_before,
                      "misc_before": misc_before})
        log(f"boot_a={a_before}\nboot_b={fb_before}\nmisc={misc_before}")
        if fb_before != cfg["fallback_sha256"]:
            raise hc.CycleError("fallback nao bate com a referencia: "
                                + fb_before)
        if cycle["slot_before"] != "_b":
            raise hc.CycleError("slot antes do ciclo nao e _b: "
                                + cycle["slot_before"])
        if cycle["boot_completed_before"] != "1":
            raise hc.CycleError("Android nao fully booted antes do ciclo")

        dev.shell(f"mkdir -p {remote}")
        dev.dd_from_remote(cfg["boot_part"], f"{remote}/backup.boot_a.img")
        dev.pull(f"{remote}/backup.boot_a.img", evidence / "boot_a.before.img")
        dev.dd_from_remote(cfg["misc_part"], f"{remote}/backup.misc.bin")
        dev.pull(f"{remote}/backup.misc.bin", evidence / "misc.before.bin")
        cycle["backups"] = ["boot_a.before.img", "misc.before.bin"]

        log("== gravando boot_a ==")
        dev.push(args.image, f"{remote}/test.img")
        dev.dd_from_remote(f"{remote}/test.img", cfg["boot_part"])
        a_after = dev.sha_device(cfg["boot_part"])
        if a_after != image_sha:
            raise hc.CycleError("write verify falhou: " + a_after)
        cycle["boot_a_after_write"] = a_after
        log(f"boot_a regravado e verificado: {a_after}")

        log("== fastboot set_active a ==")
        dev.run("reboot-bootloader")
        if not fb.wait(30):
            raise hc.CycleError("fastboot nao apareceu")
        cycle["set_active_a"] = fb.run("set_active", "a")
        log("== fastboot reboot ==")
        fb.run("reboot", check=False)

        log("== aguardando Android ==")
        online = dev.wait_online(args.timeout)
        android = dev.wait_android(10) if online else False
        cycle.update({"adb_back": online, "android_back": android})
        if not online:
            log("ADB nao voltou; verificando se o fastboot reapareceu")
            cycle["fastboot_after_a"] = fb.wait(30)
            log(f"fastboot reapareceu: {cycle['fastboot_after_a']}")

        cycle["boot_a_after"] = dev.sha_device(cfg["boot_part"])
        cycle["boot_b_after_test"] = dev.sha_device(cfg["fallback_part"])
        cycle["ok"] = bool(android and
                           cycle["boot_b_after_test"] == cfg["fallback_sha256"])
    except (hc.CycleError, OSError, subprocess.SubprocessError) as exc:
        cycle["error"] = str(exc)
        log("ERRO: " + str(exc))
    finally:
        log("== restore B ==")
        try:
            dev.run("reboot-bootloader", check=False)
            if not fb.wait(45):
                log("fastboot indisponivel na recuperacao")
            if fb.wait(5):
                fb.run("set_active", "b")
                cycle["set_active_b"] = "OKAY"
                fb.run("reboot", check=False)
                restored = True
        except Exception as exc:  # noqa: BLE001 - recovery must not mask error
            log("restore B falhou: " + str(exc))
        try:
            dev.wait_online(60)
            cycle["slot_final"] = dev.shell(
                "getprop ro.boot.slot_suffix", rooted=False).strip()
            cycle["boot_completed_final"] = dev.shell(
                "getprop sys.boot_completed", rooted=False).strip()
            cycle["boot_b_final"] = dev.sha_device(cfg["fallback_part"])
            cycle["fallback_ok"] = (
                cycle["boot_b_final"] == cfg["fallback_sha256"])
            log(f"final: slot={cycle['slot_final']} "
                f"boot_completed={cycle['boot_completed_final']} "
                f"boot_b={cycle['boot_b_final']} "
                f"fallback_ok={cycle['fallback_ok']}")
            if cycle["fallback_ok"]:
                capture_evidence(dev, cfg, remote, evidence, cycle, log)
        except Exception as exc:  # noqa: BLE001
            cycle["final_error"] = str(exc)
            log("verificacao final falhou: " + str(exc))
        cycle["restored_to_b"] = restored
        (evidence / "cycle.json").write_text(
            json.dumps(cycle, indent=2, ensure_ascii=False) + "\n")
        log_fh.close()

    if not cycle.get("fallback_ok"):
        print("FALLBACK NAO CONFIRMADO", file=sys.stderr)
        return 2
    if not restored:
        print("RESTORE B NAO CONFIRMADO", file=sys.stderr)
        return 4
    return 0 if cycle.get("hardware_gate") == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
