#!/usr/bin/env python3
"""Gate: Ubuntu ARM64 responsivo em hardware com a ESP RAM forced-cmdline.

Lê o `cycle.json` produzido por `tools/hawaii_forced_cmdline_cycle.py` e
valida tanto a resposta do Ubuntu (SSH/uname/os-release/systemd/usb0) quanto
a invariante do fallback Android (boot_b intacto, slot _b, boot_completed=1).
"""
import argparse
import json
import pathlib

IMAGE = "bc3ac6b9b90a86bb633f28800a2aea05217a1eb9b8881d326b90afeb5074c742"
BOOT_B = "9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycle", required=True)
    ap.add_argument("--results", required=True)
    args = ap.parse_args()
    d = json.loads(pathlib.Path(args.cycle).read_text())
    checks = []

    def check(name, ok, evidence):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL",
                       "evidence": str(evidence)[:1000]})

    check("image_sha256", d.get("image_sha256") == IMAGE, d.get("image_sha256"))
    check("slot_selection_a", str(d.get("slot_selection", "")).lower() in
          ("a", "true", "1"), d.get("slot_selection"))
    check("ubuntu_ssh", d.get("ubuntu_ssh") is True, d.get("ubuntu_ssh"))
    uname = str(d.get("uname", ""))
    check("uname_linux_arm64", "Linux" in uname and "aarch64" in uname, uname)
    osrel = str(d.get("os", ""))
    check("ubuntu_24_04", "Ubuntu 24.04" in osrel, osrel)
    systemd = str(d.get("systemd", ""))
    check("systemd_running", "running" in systemd, systemd)
    usb = str(d.get("usb", ""))
    check("usb_gadget_or_interface", "usb0" in usb or "/sys/class/udc" in usb, usb)
    check("no_watchdog_reset", not d.get("wdgreboot"), d.get("wdgreboot"))
    check("fallback_ok", d.get("fallback_ok") is True, d.get("fallback_ok"))
    check("boot_b_intact", d.get("boot_b_final") == BOOT_B, d.get("boot_b_final"))
    check("restored_to_b", d.get("restored_to_b") is True,
          d.get("restored_to_b"))
    check("boot_completed", d.get("boot_completed_final") == "1",
          d.get("boot_completed_final"))

    out = {
        "gate": "forced-cmdline-hardware-ubuntu",
        "cycle": args.cycle,
        "checks": checks,
        "summary": {
            "pass": sum(c["status"] == "PASS" for c in checks),
            "fail": sum(c["status"] == "FAIL" for c in checks),
        },
    }
    pathlib.Path(args.results).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.results).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["summary"]))
    return 0 if out["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
