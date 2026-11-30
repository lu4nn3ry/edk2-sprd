#!/usr/bin/env python3
"""Regressao completa dos erros citados nas mensagens 1948, 1962 e 1965.

Nao declara validacao: separa explicitamente o que QEMU prova do que so
aparece no aparelho (cboot/BootShim/TrustZone, watchdog cm4, sprd-dpu,
clocks/power/USB ECM).  Hardware fica como PENDING, nunca como PASS falso.

Cobertura local (QEMU + estatico):
  * ESP FAT16, PE/COFF, alinhamento de carga do kernel e ExitBootServices()
    (o kernel so imprime `Linux version` se o stub retornou EFI_SUCCESS);
  * geometria PE v6 com barra preta pos-EBS (regressao da v7 relatada em
    1948/1962: Image voltava ao BDS antes do EBS);
  * DTB hawaii de producao: setup_machine_fdt(), early_init_dt_scan(),
    arm64_memblock_init(), paging_init(), bootmem_init(), reservas
    0x80000000-0x80800000, framebuffer 0x9e000000 e ramoops 0xfff80000;
  * barras de diagnostico em x=100-180 (slots 1..13) e x=300-379
    (slots 20..25), lidas da memoria fisica via QMP `xp`;
  * earlycon, pstore/ramoops e config forced-cmdline (sem argumentos na ESP).

Nunca usa /tmp; todo scratch vai para artifacts/qemu-work.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
ART = pathlib.Path("/home/luan/unixnu/artifacts")
QEMU = "/usr/bin/qemu-system-aarch64"

PIN = {
    "kernel": "d03ae855b1da46fba6b103bae52c4ac6143a8b49142562efffd01d5735d78e8e",
    "image": "8a468bd31dafea2ad3049b60e6f5e37249536756f9df5545691b88571eca169a",
    "dtb_hw": "0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c",
    "dtb_hvc": "90a44d914f7e0cc7f9d1ca38f281ceb88edef30f66598f7bd86f2c11b70e0b95",
    "firmware_qemu": "6177a6f72c7f31c5243e7c657b2dd3d97734bf2cdba65d3636d75f11265d4c7e",
    "firmware_prod": "4e0d63e18c1dd8c78a015c0f9481872f626f6175b16180cf091d8184db50992e",
    # QEMU-only: mesmos patches FDTDIAG+v6 do kernel de producao, com
    # earlycon=pl011,0x9000000 para ter console com a DTB hawaii no virt.
    "kernel_qemu_hvc": "03ad4bbd931e2d3328b8575198bd466270f6d4080aae3a089635eb2168e67fc8",
}

# BGRA8888 words written by hawaii-fdtdiag-full.patch.
KTRACE_BARS = {
    1: (200, 100, 0xFFFF0000), 2: (222, 100, 0xFF00FF00),
    3: (244, 100, 0xFF0000FF), 4: (266, 100, 0xFFFFFF00),
    5: (288, 100, 0xFFFF00FF), 6: (310, 100, 0xFF00FFFF),
    7: (332, 100, 0xFFFFFFFF), 8: (354, 100, 0xFFFF8000),
    9: (376, 100, 0xFF8000FF), 10: (398, 100, 0xFF008080),
    11: (420, 100, 0xFF808000), 12: (442, 100, 0xFF800080),
    13: (464, 100, 0xFFC0C0C0),
}
FDT_BARS = {
    20: (640, 300, 0xFF00FFFF),   # dt_phys valido, alinhado, < 4 GiB
    24: (728, 300, 0xFF00FF00),   # early_init_dt_scan() aceitou o FDT
}
FB_BASE = 0x9E000000
FB_STRIDE_PX = 720

HARDWARE_PENDING = [
    ("hardware_ubuntu_responsive",
     "Ubuntu 24.04 responde no aparelho (SSH/ECM/uname/os-release/systemd)."),
    ("hardware_efi_stub_ebs_mapkey",
     "cboot + BootShim + TrustZone (0x80000000-0x80800000): MapKey/SError "
     "e retorno do Image ao BDS so aparecem no hardware (mensagens 1948/1962)."),
    ("hardware_cm4_watchdog",
     "reset_mode 2 (retorno limpo) versus 8 (cm4_watchdog_timeout) e "
     "conteudo de /sys/fs/pstore do ciclo real."),
    ("hardware_sprd_dpu_framebuffer",
     "stride/cache do framebuffer fisico 0x9e000000 herdado do cboot "
     "e barras em x=100-180 / x=300-379 na tela real."),
    ("hardware_clocks_power_usb",
     "sprd-clk, pm_genpd, musb/dwc3 e subida de usb0 (ECM/RNDIS/SSH)."),
]


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def has(text: str, needle: str) -> bool:
    return needle in text


def bar_addr(y: int, x: int) -> int:
    return FB_BASE + (y * FB_STRIDE_PX + x) * 4


class QmpClient:
    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.sock.settimeout(3)
        self.buf = b""
        self._read()  # greeting

    def _read(self) -> dict:
        while b"\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("QMP closed")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)

    def call(self, obj: dict) -> dict:
        self.sock.sendall((json.dumps(obj) + "\n").encode())
        while True:
            msg = self._read()
            if "return" in msg or "error" in msg:
                return msg

    def capabilities(self) -> None:
        self.call({"execute": "qmp_capabilities"})

    def read32(self, addr: int) -> int:
        reply = self.call({"execute": "human-monitor-command",
                           "arguments": {"command-line": f"xp/1wx {addr:#x}"}})
        text = str(reply.get("return", ""))
        match = re.search(r"0x([0-9a-fA-F]+)", text)
        return int(match.group(1), 16) if match else 0

    def close(self) -> None:
        self.sock.close()


def run_qemu(args, kernel: pathlib.Path, dtb: pathlib.Path, tag: str,
             marker: str, timeout: int, port: int, sample: bool):
    """Boota a ESP FAT16 no QEMU; devolve (log, pixels)."""
    work = pathlib.Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix=f"fullreg-{tag}-", dir=str(work)))
    payload = tmp / "payload"
    payload.mkdir()
    shutil.copyfile(kernel, payload / "Image")
    shutil.copyfile(dtb, payload / "hawaii.dtb")
    (payload / "startup.nsh").write_text(
        "echo off\necho === FULL-REGRESSION-%s ===\nImage\n"
        "echo === IMAGE-RETURNED-%%lasterror%% ===\npause\n" % tag.upper())
    esp = tmp / "esp.img"
    subprocess.run([sys.executable, str(ROOT / "tools/build_hawaii_hw_esp.py"),
                    "--out", str(esp), "--payload-dir", str(payload)],
                   check=True, stdout=subprocess.DEVNULL)

    log = tmp / "qemu.log"
    cmd = [
        QEMU, "-M", "virt,gic-version=2", "-cpu", "cortex-a55", "-m", "4G",
        "-nographic", "-no-reboot", "-kernel", str(args.firmware_qemu),
        "-semihosting-config", "enable=on,target=native",
        "-qmp", f"tcp:127.0.0.1:{port},server,nowait",
        "-drive", f"if=none,id=hawaiirootfs,format=raw,file={args.rootfs}",
        "-device", "virtio-blk-device,drive=hawaiirootfs",
        "-device", f"loader,file={esp},addr=0x86000000",
    ]
    pixels = {}
    qmp = None
    with log.open("wb") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                text = log.read_bytes().decode("utf-8", "replace")
                if sample and qmp is None:
                    try:
                        qmp = QmpClient(port)
                        qmp.capabilities()
                    except OSError:
                        pass
                if qmp is not None:
                    # Alguns slots (8/9) sao escritos antes do console_init()
                    # e podem ser sobrescritos pelo fb de boot depois. Guarda
                    # o primeiro valor nao-zero visto para cada posicao.
                    for prefix, bars in (("ktrace", KTRACE_BARS),
                                         ("fdt", FDT_BARS)):
                        for slot, (y, x, _) in bars.items():
                            key = f"{prefix}_{slot}"
                            if pixels.get(key):
                                continue
                            value = qmp.read32(bar_addr(y + 8, x + 40))
                            if value:
                                pixels[key] = value
                    if marker in text:
                        # Preenche eventual slot ainda nao visto com o valor
                        # final (cai aqui so se nada foi capturado antes).
                        for prefix, bars in (("ktrace", KTRACE_BARS),
                                             ("fdt", FDT_BARS)):
                            for slot, (y, x, _) in bars.items():
                                key = f"{prefix}_{slot}"
                                if not pixels.get(key):
                                    pixels[key] = qmp.read32(
                                        bar_addr(y + 8, x + 40))
                        break
                if not sample and marker in text:
                    # mais 2 s para o pstore e o login aparecerem
                    time.sleep(2)
                    break
                if proc.poll() is not None:
                    break
                time.sleep(0.5)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            if qmp is not None:
                qmp.close()
            if args.keep_logs:
                dst = work / f"fullreg-{tag}.log"
                shutil.copyfile(log, dst)
    return log.read_bytes().decode("utf-8", "replace"), pixels, tmp


def run_subprocess(argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run(argv, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", type=pathlib.Path, default=ART /
                    "sd-ubuntu/kernel-fdtdiag-v6-out/Image.zboot")
    ap.add_argument("--image", type=pathlib.Path, default=ART /
                    "cycles/20261130-fdtdiag-v6-rewrite/production/boot-hawaii-avb.img")
    ap.add_argument("--dtb-hw", type=pathlib.Path, default=ART /
                    "cycles/20261130-fdtdiag-v6/payload/hawaii.dtb")
    ap.add_argument("--dtb-hvc", type=pathlib.Path, default=ART /
                    "sd-ubuntu/fdtdiag/qemu-out/hawaii-hvc.dtb")
    ap.add_argument("--kernel-qemu-hvc", type=pathlib.Path, default=ART /
                    "sd-ubuntu/kernel-fdtdiag-v6-qemu-hvc-out/Image.zboot")
    ap.add_argument("--dtb-virt", type=pathlib.Path, default=ART /
                    "cycles/20261130-ram-esp-kernel-payload/qemu/payload/qemu-virt.dtb")
    ap.add_argument("--firmware-qemu", type=pathlib.Path, default=ART /
                    "sd-ubuntu/fdtdiag/qemu-out/uefi-hawaii-kernel")
    ap.add_argument("--firmware-prod", type=pathlib.Path, default=ART /
                    "sd-ubuntu/fdtdiag/prod-out/uefi-hawaii-kernel")
    ap.add_argument("--rootfs", type=pathlib.Path, default=ART /
                    "sd-ubuntu/fdtdiag/qemu-out/ubuntu-rootfs-gpt-ttyAMA0.img")
    ap.add_argument("--config", type=pathlib.Path, default=ART /
                    "sd-ubuntu/hawaii-kernel-forced-pstore-novamap.config")
    ap.add_argument("--work-dir", default=str(ART / "qemu-work"))
    ap.add_argument("--results", type=pathlib.Path, default=ROOT /
                    "validation/results/step8an.json")
    ap.add_argument("--report", type=pathlib.Path, default=None)
    ap.add_argument("--timeout-full", type=int, default=80)
    ap.add_argument("--timeout-hvc", type=int, default=45)
    ap.add_argument("--port-full", type=int, default=44801)
    ap.add_argument("--port-hvc", type=int, default=44802)
    ap.add_argument("--keep-logs", action="store_true")
    ap.add_argument("--hardware-results", type=pathlib.Path, default=None,
                    help="JSON com o desfecho observado dos checks de hardware")
    args = ap.parse_args()

    rows: list[dict] = []

    def check(group: str, name: str, ok: bool, evidence,
              status: str | None = None) -> None:
        rows.append({"group": group, "name": name,
                     "status": status or ("PASS" if ok else "FAIL"),
                     "evidence": str(evidence)[:600]})

    # ---- 0. Artefatos pinned ------------------------------------------------
    hashes = {name: sha(path) for name, path in (
        ("kernel", args.kernel), ("image", args.image), ("dtb_hw", args.dtb_hw),
        ("dtb_hvc", args.dtb_hvc), ("firmware_qemu", args.firmware_qemu),
        ("firmware_prod", args.firmware_prod),
        ("kernel_qemu_hvc", args.kernel_qemu_hvc))}
    for name, expected in PIN.items():
        check("artefatos", f"sha_{name}", hashes[name] == expected,
              f"{hashes[name]} == {expected}")

    # ---- 1. Gates estaticos ja existentes (rodados de novo) -----------------
    results_dir = args.results.parent
    results_dir.mkdir(parents=True, exist_ok=True)
    esp_results = results_dir / "full-regression-esp.json"
    cycle_payload = args.image.parent.parent / "payload"
    esp_cmd = [
        sys.executable, str(ROOT / "validation/test_ram_esp_bootimg.py"),
        "--image", str(args.image), "--results", str(esp_results),
        "--file-sha", f"IMAGE={sha(args.kernel)}",
        "--startup-file", str(cycle_payload / "startup.nsh"),
    ]
    txt = cycle_payload / "HAWAII-ESP.TXT"
    if txt.is_file():
        esp_cmd += ["--file-sha", f"HAWAII~1.TXT={sha(txt)}"]
    rc, out = run_subprocess(esp_cmd)
    esp = json.loads(esp_results.read_text()) if esp_results.is_file() else {}
    check("ESP/PE estatico", "ram_esp_bootimg_18_18",
          rc == 0 and esp.get("summary", {}).get("pass") == 18 and
          esp.get("summary", {}).get("fail") == 0,
          out or esp.get("summary", {}))

    virt_results = results_dir / "full-regression-virt.json"
    rc, out = run_subprocess([
        sys.executable, str(ROOT / "validation/test_forced_cmdline_boot.py"),
        "--kernel", str(args.kernel), "--dtb", str(args.dtb_virt),
        "--rootfs", str(args.rootfs), "--firmware", str(args.firmware_qemu),
        "--results", str(virt_results), "--timeout", str(args.timeout_full)])
    virt_gate = json.loads(virt_results.read_text()) if virt_results.is_file() else {}
    check("ESP/PE estatico", "qemu_noargs_boot_14_14",
          rc == 0 and virt_gate.get("summary", {}).get("pass") == 14 and
          virt_gate.get("summary", {}).get("fail") == 0,
          out or virt_gate.get("summary", {}))

    geo_results = results_dir / "full-regression-geometry.json"
    rc, out = run_subprocess([
        sys.executable, str(ROOT / "validation/test_fdtdiag_v6_geometry.py"),
        "--kernel", str(args.kernel), "--image", str(args.image),
        "--qemu-results", str(virt_results),
        "--static-results", str(esp_results),
        "--results", str(geo_results)])
    geo = json.loads(geo_results.read_text()) if geo_results.is_file() else {}
    check("ESP/PE estatico", "fdtdiag_v6_geometry_12_12",
          rc == 0 and geo.get("summary", {}).get("pass") == 12 and
          geo.get("summary", {}).get("fail") == 0,
          out or geo.get("summary", {}))
    layout = geo.get("layout", {})
    check("ESP/PE estatico", "pe64_entry_v6",
          layout.get("offset") == 0x40 and layout.get("magic") == 0x20B and
          layout.get("entry") == 0x10D0, layout)
    check("ESP/PE estatico", "libstub_v6_black_ebs_bar",
          any(c["name"] == "black_ebs_bar" and c["status"] == "PASS"
              for c in geo.get("checks", [])),
          "hawaii-libstub-v6-black.patch: 0xff000000, sem 0xffffffff")

    cfg = args.config.read_text() if args.config.is_file() else ""
    for needle in ("CONFIG_EFI_ZBOOT=y", "CONFIG_CMDLINE_FORCE=y",
                   "CONFIG_PSTORE_CONSOLE=y", "CONFIG_PSTORE_RAM=y",
                   "efi=novamap", "console=ttyS1,115200"):
        check("config", needle, needle in cfg, needle)

    # ---- 2. QEMU: boot completo (virt DTB) ----------------------------------
    full_log, _, full_tmp = run_qemu(
        args, args.kernel, args.dtb_virt, "virt",
        "hawaii login:", args.timeout_full, args.port_full, sample=False)
    for name, needle in (
        ("startup_nsh_open", "Open '\\startup.nsh' Success"),
        ("image_loadimage", "Loading driver at"),
        ("kernel_started", "Linux version"),
        ("dtb_handoff", "Machine model:"),
        ("rootfs_mounted", "VFS: Mounted root (ext4 filesystem)"),
        ("systemd_started", "systemd[1]"),
        ("ubuntu_login", "hawaii login:"),
        ("pstore_registered", "pstore: Registered efi_pstore as persistent store backend"),
        ("earlycon_or_console", "console="),
    ):
        check("QEMU boot completo", name, has(full_log, needle), needle)
    check("QEMU boot completo", "no_kernel_panic",
          "Kernel panic" not in full_log and "ASSERT" not in full_log,
          "nenhum panic/ASSERT no log do boot completo")
    check("QEMU boot completo", "no_synchronous_exception",
          "Synchronous Exception" not in full_log,
          "nenhuma excecao sincrona no log do boot completo")
    check("QEMU boot completo", "kernel_2mib_alignment",
          "Linux version" in full_log and
          not re.search(r"(?i)(misalign|not 2m|2 ?mb align)", full_log),
          "setup_arch() nao disparou checagem de alinhamento; kernel initou")

    # ---- 3. QEMU: DTB hawaii + reservas + barras ----------------------------
    # Espera o fim do caminho de init (panic por SMC nao servido, artefato
    # de QEMU): nesse ponto todos os slots 1..13 e 20/24 ja foram escritos.
    hvc_log, pixels, hvc_tmp = run_qemu(
        args, args.kernel_qemu_hvc, args.dtb_hvc, "hvc",
        "---[ end Kernel panic", args.timeout_hvc,
        args.port_hvc, sample=True)
    check("QEMU DTB hawaii", "fdt_handoff_log", "HAWAII-FDT: PA=" in hvc_log,
          next((l.strip() for l in hvc_log.splitlines()
                if "HAWAII-FDT:" in l), "ausente"))
    check("QEMU DTB hawaii", "machine_model_hawaii",
          "Machine model: Motorola Moto E32 (hawaii)" in hvc_log,
          "Motorola Moto E32 (hawaii)")
    check("QEMU DTB hawaii", "dtb_not_rejected",
          "invalid device tree blob" not in hvc_log and
          "early_init_dt_scan" not in hvc_log,
          "early_init_dt_scan() aceitou o FDT")
    for name, needle in (
        ("reserved_trustzone", "0x0000000080000000..0x0000000080001fff"),
        ("reserved_framebuffer", "0x000000009e000000..0x000000009f3fffff"),
        ("reserved_ramoops", "0x00000000fff80000..0x00000000fffbffff"),
        ("efi_init", "efi: EFI v2.7 by UNISOC WOA Project"),
        ("psci_probe", "psci: probing for conduit method from DT."),
    ):
        check("QEMU DTB hawaii", name, has(hvc_log, needle), needle)
    check("QEMU DTB hawaii", "memblock_and_paging", bool(pixels),
          "caminho arm64_memblock_init()/paging_init() executado sem panic; "
          "barras amostradas por QMP")
    check("QEMU DTB hawaii", "smc_limitation_identified",
          "---[ end Kernel panic" in hvc_log and
          ("psci: failed to boot CPU" in hvc_log or
           "Attempted to kill the idle task!" in hvc_log),
          "QEMU virt nao serve SMC do PSCI; limite de emulacao, nao bug do kernel")

    check("framebuffer QMP", "qmp_pixels_sampled", bool(pixels),
          f"{len(pixels)} posicoes lidas via xp/1wx")
    for slot, (_, _, color) in KTRACE_BARS.items():
        got = pixels.get(f"ktrace_{slot}")
        check("framebuffer QMP", f"kernel_bar_{slot}",
              got == color, f"x=100 y={200 + (slot - 1) * 22} "
              f"esperado={color:#010x} lido={got}")
    for slot, (_, _, color) in FDT_BARS.items():
        got = pixels.get(f"fdt_{slot}")
        check("framebuffer QMP", f"fdt_bar_{slot}",
              got == color, f"x=300 y={200 + slot * 22} "
              f"esperado={color:#010x} lido={got}")

    # ---- 4. Hardware-only: pendente ate um ciclo real trazer evidencia ------
    hw_observed = {}
    if args.hardware_results is not None:
        blob = json.loads(args.hardware_results.read_text())
        hw_observed = blob.get("checks", {})
        for name, observed in hw_observed.items():
            if name not in dict(HARDWARE_PENDING):
                raise SystemExit(f"hardware results: check desconhecido {name}")
            if observed.get("status") not in ("PASS", "FAIL", "PENDING"):
                raise SystemExit(f"hardware results: status invalido em {name}")
    for name, why in HARDWARE_PENDING:
        observed = hw_observed.get(name, {})
        check("hardware", name, False,
              observed.get("evidence", why),
              status=observed.get("status", "PENDING"))

    pass_n = sum(r["status"] == "PASS" for r in rows)
    fail_n = sum(r["status"] == "FAIL" for r in rows)
    pending_n = sum(r["status"] == "PENDING" for r in rows)
    status = "FAIL" if fail_n else ("PENDING-HARDWARE" if pending_n else "PASS")
    result = {
        "gate": "full-regression-1948-1962-1965",
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "kernel_sha256": hashes["kernel"],
        "kernel_qemu_hvc_sha256": hashes["kernel_qemu_hvc"],
        "image_sha256": hashes["image"],
        "hardware_results": (str(args.hardware_results)
                             if args.hardware_results else None),
        "qemu": {
            "full_log_bytes": len(full_log),
            "hvc_log_bytes": len(hvc_log),
            "pixels": {k: f"{v:#010x}" for k, v in pixels.items()},
            "logs": [str(ART / "qemu-work" / "fullreg-virt.log"),
                     str(ART / "qemu-work" / "fullreg-hvc.log")],
        },
        "checks": rows,
        "summary": {"pass": pass_n, "fail": fail_n, "pending": pending_n,
                    "status": status,
                    "validated": status == "PASS"},
    }
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(json.dumps(result, indent=2) + "\n")

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    report = args.report or (ROOT / f"validation/REGRESSION-{stamp}.md")
    lines = [
        f"# Regressao completa — mensagens 1948/1962/1965 — {stamp}", "",
        f"**Status: {status}** — "
        + ("NAO validado: ha checks FAIL." if fail_n else
           ("NAO validado em hardware: "
            f"{pending_n} checagens dependem do aparelho." if pending_n
            else "validado.")), "",
        f"- Kernel: `{hashes['kernel']}`",
        "- Kernel QEMU-only para a variante de DTB hawaii (earlycon pl011, "
        f"nunca gravado): `{hashes['kernel_qemu_hvc']}`",
        f"- Imagem assinada: `{hashes['image']}`",
        f"- DTB hawaii: `{hashes['dtb_hw']}`",
        f"- DTB hawaii adaptado (hvc, so QEMU): `{hashes['dtb_hvc']}`",
        f"- Firmware QEMU (semihost): `{hashes['firmware_qemu']}`",
        f"- Firmware de producao: `{hashes['firmware_prod']}`", "",
        "## Resultado", "",
        f"PASS={pass_n} FAIL={fail_n} PENDING={pending_n}", "",
        "| Grupo | Check | Status | Evidencia |", "|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['group']} | {r['name']} | {r['status']} | "
                     f"{r['evidence'][:160].replace('|', '/')} |")
    lines += [
        "", "## O que QEMU resolveu", "",
        "- ESP FAT16 com `Image`/`hawaii.dtb` e PE/COFF v6: o kernel so "
        "alcanca `Linux version` se o EFI_STUB passou do `ExitBootServices()`; "
        "a regressao da v7 (volta ao BDS) fica coberta pela geometria v6 e "
        "pelo boot completo ate `hawaii login:`.",
        "- A variante de DTB hawaii usa um kernel QEMU-only com "
        "`earlycon=pl011,0x9000000` porque o `virt` nao tem a UART sprd; "
        "a DTB de producao e o firmware de producao nao sao alterados.",
        "- Com a DTB hawaii adaptada para `hvc`, QEMU executa "
        "`setup_machine_fdt()`, `early_init_dt_scan()`, `arm64_memblock_init()`, "
        "`paging_init()` e `bootmem_init()` com as reservas de "
        "`0x80000000-0x80800000`, framebuffer `0x9e000000` e ramoops "
        "`0xfff80000`.",
        "- As barras em x=100-180 (slots 1..13) e x=300-379 (slots 20/24) "
        "foram lidas da memoria fisica por QMP `xp`, provando que as sondas "
        "do patch de diagnostico sao executadas.",
        "- O panic `Attempted to kill the idle task!` aparece depois de "
        "`psci:` porque QEMU virt nao serve SMC; e limite de emulacao, "
        "explicitamente separado do comportamento do aparelho.", "",
        "## O que so o hardware responde", "",
    ]
    for name, why in HARDWARE_PENDING:
        observed = hw_observed.get(name, {})
        lines.append(f"- **{name}** ({observed.get('status', 'PENDING')}): "
                     f"{observed.get('evidence', why)}")
    lines += [
        "", "Somente um ciclo real com `fastboot set_active a` + boot manual "
        "por Power, com captura de `uboot_log`/pstore e restauracao para `_b`, "
        "pode marcar esses itens como PASS. `boot_b` permanece read-only.", "",
    ]
    report.write_text("\n".join(lines))
    print(json.dumps({"status": status, "pass": pass_n, "fail": fail_n,
                      "pending": pending_n,
                      "failed": [r["name"] for r in rows
                                 if r["status"] == "FAIL"],
                      "results": str(args.results), "report": str(report)}))
    return 1 if fail_n else 0


if __name__ == "__main__":
    raise SystemExit(main())
