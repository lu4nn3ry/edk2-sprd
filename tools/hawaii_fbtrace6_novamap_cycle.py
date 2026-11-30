#!/usr/bin/env python3
"""Controlled Ubuntu boot_a cycle for the RAM-ESP EFI-stub diagnostic image.

Same proven path as hawaii_wdtfix_cycle.py: one rooted Android invocation
(`su -c`, not mali_kroot), `fastboot set_active a` (successful_boot=1), SSH
probe, and restore slot B. Additionally captures uboot_log after recovery and
classifies it with the generation-first classifier from restart-hawaii.

The image under test carries Image + hawaii.dtb + startup.nsh inside the
16 MiB RAM ESP, so firmware no longer needs SDHCI/UFS DXE to load Linux.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, '/home/luan/unixnu/artifacts/sd-ubuntu')
import direct_adb as d

BASE = pathlib.Path('/home/luan/unixnu/artifacts/sd-ubuntu')
IMAGE = pathlib.Path(
    '/home/luan/unixnu/artifacts/cycles/20261130-fbtrace6-novamap-production/'
    'production/boot-hawaii-avb.img')
EXPECTED_IMAGE = 'fb2ea71735afc2af4e724040e659d97f6c049b49230911013a9da5b22f39108a'
EXPECTED_B = '9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce'
MISC_BOOTLOADER = BASE / 'misc.bootloader.bin'
BROM_RESTORE = pathlib.Path(
    '/home/luan/unixnu/hawaii-unixnu/.local/work/tools/brom_set_slot_b_proven.py')
KEY = pathlib.Path('/home/luan/.ssh/id_ed25519_hawaii')
SSH_OPTS = ['-i', str(KEY), '-o', 'StrictHostKeyChecking=no',
            '-o', 'UserKnownHostsFile=/dev/null', '-o', 'ConnectTimeout=5',
            '-o', 'BatchMode=yes', '-o', 'LogLevel=ERROR']
REMOTE = '/data/local/tmp/hawaii-ubuntu-cycle'


def sha(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def ssh(script: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(['ssh', *SSH_OPTS, 'root@192.168.7.2', script],
                          capture_output=True, text=True, timeout=timeout)


def restore_via_brom(log) -> bool:
    """Last-resort slot-B restore when the phone dropped into Spreadtrum BROM.

    The proven FDL2 helper only rewrites the 32-byte `misc` slot selector and
    sends `reset`; it never touches boot_a/boot_b.
    """
    usb = subprocess.run(['lsusb', '-d', '1782:'], capture_output=True,
                         text=True).stdout
    if '1782:4d00' not in usb:
        return False
    log('BROM 1782:4d00 detectado; restaurando slot_b via FDL2')
    try:
        proc = subprocess.run([sys.executable, str(BROM_RESTORE)],
                              capture_output=True, text=True, timeout=900)
    except subprocess.SubprocessError as exc:
        log('restauração BROM falhou: ' + str(exc))
        return False
    out = (proc.stdout + proc.stderr).strip()
    log('BROM: ' + out[-1500:])
    return 'SUCESSO' in out and 'slot b ativo' in out


def configure_host_net() -> str:
    links = subprocess.run(['ip', '-o', 'link', 'show'], capture_output=True,
                           text=True).stdout.splitlines()
    for line in links:
        parts = line.split(': ', 1)
        if len(parts) != 2:
            continue
        name = parts[1].split(':', 1)[0]
        if name == 'lo' or name == 'enp4s0' or name.startswith('wlan'):
            continue
        addrs = subprocess.run(['ip', '-o', 'addr', 'show', 'dev', name],
                               capture_output=True, text=True).stdout
        if '192.168.7.1/24' not in addrs:
            subprocess.run(['ip', 'link', 'set', name, 'up'], capture_output=True)
            subprocess.run(['ip', 'addr', 'add', '192.168.7.1/24', 'dev', name],
                           capture_output=True)
        return name
    return ''


def main() -> int:
    if sha(IMAGE) != EXPECTED_IMAGE:
        print('imagem local com hash diferente do esperado', file=sys.stderr)
        return 3

    boot_id = dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '-RAMESP-FBTRACE6-NOVAMAP'
    evidence = pathlib.Path('/home/luan/unixnu/artifacts/cycles') / boot_id
    evidence.mkdir(parents=True, exist_ok=True)
    fh = (evidence / 'transcript.txt').open('w')

    def log(msg: str) -> None:
        print(msg, flush=True)
        fh.write(msg + '\n')
        fh.flush()

    cycle = {
        'id': boot_id,
        'image': str(IMAGE),
        'image_sha256': EXPECTED_IMAGE,
        'slot_selection': 'fastboot set_active a',
        'fallback_sha256': EXPECTED_B,
        'ubuntu_ssh': False,
        'restored_to_b': False,
        'fallback_ok': False,
        'ok': False,
    }

    try:
        log('== esperando Android estável ==')
        d.wait_online(180)
        props = d.adb('shell', 'getprop ro.boot.slot_suffix').stdout.strip()
        completed = d.adb('shell', 'getprop sys.boot_completed').stdout.strip()
        cycle['slot_before'] = props
        cycle['boot_completed_before'] = completed
        log(f'slot={props} boot_completed={completed}')

        log('== preparando imagem e script ==')
        d.adb('shell', f'mkdir -p {REMOTE}')

        log('== precheck + backup + dd em UMA chamada root via su ==')
        out = ''
        markers = {}
        # Same image and same boot_b invariant on every attempt, so a retry is
        # safe even if the phone drops after the write but before HC:READY.
        for attempt in range(1, 4):
            try:
                d.wait_online(120)
                remote_sha = d.adb(
                    'shell', f'sha256sum {REMOTE}/ubuntu.img 2>/dev/null',
                    timeout=30, check=False).stdout.strip().split()
                if not remote_sha or remote_sha[0] != EXPECTED_IMAGE:
                    log(f'imagem remota ausente/diferente; reenviando (tentativa {attempt})')
                    d.adb('push', str(IMAGE), f'{REMOTE}/ubuntu.img', timeout=180)
                d.adb('push', str(BASE / 'android_cycle.sh'),
                      f'{REMOTE}/cycle.sh', timeout=30)
                p = d.adb(
                    'shell',
                    f"su -c 'sh {REMOTE}/cycle.sh {EXPECTED_B} {EXPECTED_IMAGE}'",
                    timeout=300, check=False)
                out = (p.stdout + p.stderr).strip()
                rc = p.returncode
            except (subprocess.SubprocessError, RuntimeError) as exc:
                out = str(exc)
                rc = 'exception'
            fh.write(f'--- attempt {attempt} rc={rc} ---\n{out}\n')
            fh.flush()
            markers = {}
            for line in out.splitlines():
                if line.startswith('HC:'):
                    if line == 'HC:READY':
                        markers['READY'] = True
                    elif '=' in line:
                        k, v = line[3:].split('=', 1)
                        markers[k] = v.strip()
                    else:
                        markers['FAIL'] = line
            if 'READY' in markers:
                break
            log(f'tentativa {attempt} falhou (rc={rc}): {out[-400:]!r}')
        # The write itself completes, but adb often drops the connection
        # (rc=255, empty output) right after the dd/fsync.  Verify from a fresh
        # root shell before declaring failure.
        if 'READY' not in markers:
            try:
                d.wait_online(120)
                verify = d.adb(
                    'shell',
                    "su -c 'dd if=/dev/block/by-name/boot_a bs=4096 count=16384 "
                    "status=none | sha256sum; sha256sum /dev/block/by-name/boot_b'",
                    timeout=120)
                lines = verify.stdout.strip().splitlines()
                a_now = lines[0].split()[0] if lines else ''
                b_now = lines[1].split()[0] if len(lines) > 1 else ''
                log(f'verificação pós-queda: boot_a={a_now} boot_b={b_now}')
                if a_now == EXPECTED_IMAGE and b_now == EXPECTED_B:
                    markers['READY'] = True
                    markers['boot_a_after'] = a_now
                    markers['boot_b_after'] = b_now
                    markers['post_drop_verify'] = True
            except (subprocess.SubprocessError, RuntimeError) as exc:
                log('verificação pós-queda falhou: ' + str(exc))
        cycle['android_markers'] = markers
        if 'READY' not in markers:
            raise RuntimeError('Android precheck/write falhou: ' + out[-2000:])
        log(f"boot_a gravado: {markers.get('boot_a_after')}")
        log(f"boot_b intacto: {markers.get('boot_b_after')}")

        # The previous boot_a image is already backed up on the host:
        # artifacts/cycles/20261129-gate8a-esp-ram/boot-hawaii-avb.img
        # (sha 95df70400904d08c954f127b0e964fd5f31fc2619a0545b246a4d61b2a5695ac).

        log('== reboot bootloader / set_active a / reboot ==')
        d.adb('shell', 'reboot bootloader', check=False)
        if not d.fastboot_wait(90):
            raise RuntimeError('fastboot não apareceu')
        cycle['set_active_a'] = d.fb('set_active', 'a', timeout=20)
        log(cycle['set_active_a'])
        d.fb('reboot', timeout=20, check=False)

        log('== aguardando Ubuntu por SSH ==')
        iface = configure_host_net()
        log(f'interface USB={iface or "nenhuma"}')
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if not iface:
                iface = configure_host_net()
            try:
                p = ssh('echo UBI-OK', timeout=8)
                if p.returncode == 0 and 'UBI-OK' in p.stdout:
                    cycle['ubuntu_ssh'] = True
                    log('SSH UP')
                    break
            except subprocess.SubprocessError:
                pass
            time.sleep(3)
        if not cycle['ubuntu_ssh']:
            log('Ubuntu não respondeu por SSH em 300s')

        if cycle['ubuntu_ssh']:
            for name, script in (
                ('uname', 'uname -a'),
                ('os', '. /etc/os-release; echo "$PRETTY_NAME"'),
                ('partitions', 'cat /proc/partitions'),
                ('systemd', 'systemctl is-system-running 2>&1'),
                ('usb', 'ls -l /sys/class/udc /sys/class/net/usb0 2>&1'),
                ('storage', 'dmesg | grep -iE "mmc|sdhci|ext4|ufs|usb" | tail -50'),
            ):
                try:
                    p = ssh(script, timeout=40)
                    cycle[name] = (p.stdout + p.stderr).strip()[:6000]
                    log(f'[{name}] {cycle[name][:1200]}')
                except subprocess.SubprocessError as exc:
                    cycle[name] = f'erro: {exc}'

        log('== recuperação para slot B ==')
        if cycle['ubuntu_ssh']:
            subprocess.run(['scp', *SSH_OPTS, str(MISC_BOOTLOADER),
                            'root@192.168.7.2:/tmp/misc.bootloader.bin'],
                           check=True, capture_output=True, text=True, timeout=60)
            script = (
                'for dev in /dev/sda4 /dev/mmcblk0p4 /dev/block/by-name/misc; do '
                '[ -e "$dev" ] && T="$dev" && break; done; '
                'echo misc_target=$T; '
                '[ -n "$T" ] || exit 20; '
                'dd if=/tmp/misc.bootloader.bin of="$T" bs=4096 conv=notrunc,fsync; '
                'sync; reboot -f'
            )
            try:
                p = ssh(script, timeout=60)
                log('reboot por SSH: ' + (p.stdout + p.stderr).strip()[:500])
            except subprocess.SubprocessError as exc:
                log('reboot por SSH falhou: ' + str(exc))
        else:
            d.adb('shell', 'reboot bootloader', check=False)

        if d.fastboot_wait(120):
            cycle['set_active_b'] = d.fb('set_active', 'b')
            d.fb('reboot', check=False)
            cycle['restored_to_b'] = True
            log(cycle['set_active_b'])
        else:
            log('fastboot indisponível para restauração')
            cycle['restored_to_b'] = restore_via_brom(log)
    except Exception as exc:  # noqa: BLE001
        cycle['error'] = str(exc)
        log('ERRO: ' + str(exc))
    finally:
        log('== verificação final ==')
        try:
            d.wait_online(180)
            # The Ubuntu kernel now records printk into the ramoops region
            # declared in the production DTB.  Pull whatever the Android
            # fallback exposes before doing anything else.
            try:
                pstore = d.adb(
                    'shell',
                    "su -c 'ls -l /sys/fs/pstore; for f in /sys/fs/pstore/*; do "
                    "[ -f \"$f\" ] && echo === $f === && cat \"$f\"; done'",
                    timeout=120)
                cycle['pstore_output'] = (pstore.stdout + pstore.stderr)[:200000]
                (evidence / 'pstore.txt').write_text(cycle['pstore_output'])
                log(f"pstore bytes={len(cycle['pstore_output'])}")
            except Exception as exc:  # noqa: BLE001
                cycle['pstore_error'] = str(exc)
                log('pstore falhou: ' + str(exc))
            uid = d.adb(
                'shell',
                "su -c 'sha256sum /dev/block/by-name/boot_b'", timeout=120)
            cycle['boot_b_final'] = uid.stdout.strip().split()[0]
            cycle['slot_final'] = d.adb('shell', 'getprop ro.boot.slot_suffix').stdout.strip()
            cycle['boot_completed_final'] = d.adb('shell', 'getprop sys.boot_completed').stdout.strip()
            cycle['boot_a_final'] = d.adb(
                'shell',
                "su -c 'sha256sum /dev/block/by-name/boot_a'", timeout=120
            ).stdout.strip().split()[0]
            cycle['fallback_ok'] = (
                cycle['boot_b_final'] == EXPECTED_B and
                cycle['slot_final'] == '_b' and
                cycle['boot_completed_final'] == '1')
            log(f"slot={cycle['slot_final']} boot_completed={cycle['boot_completed_final']} "
                f"boot_a={cycle['boot_a_final']} boot_b={cycle['boot_b_final']} "
                f"fallback_ok={cycle['fallback_ok']}")

            # Pull the cboot ring only after Android is back, then classify the
            # newest generation with the corrected (generation-first) helper.
            try:
                d.adb('shell',
                      "su -c 'dd if=/dev/block/by-name/uboot_log "
                      "of=/data/local/tmp/uboot_log.cycle.bin bs=4096 "
                      "conv=notrunc,fsync 2>/dev/null'", timeout=120)
                d.adb('pull', '/data/local/tmp/uboot_log.cycle.bin',
                      str(evidence / 'uboot_log.bin'), timeout=120)
                import importlib.util
                hc_path = ('/home/luan/unixnu/hawaii-unixnu/.local/work/'
                           'restart-hawaii/scripts/hawaii-cycle.py')
                spec = importlib.util.spec_from_file_location('hc', hc_path)
                hc = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(hc)
                raw = (evidence / 'uboot_log.bin').read_bytes()
                session, index, generation, tried_a = hc.session_lines(raw)
                classified = hc.classify(session, fallback_seen=True)
                joined = '\n'.join(session)
                cycle['session'] = {
                    'slot': index, 'generation': generation,
                    'slot_a': tried_a, 'stage': classified['stage'],
                    'markers': classified['markers'],
                    'action': classified['next_action'],
                }
                cycle['watchdog_raw'] = sorted(set(
                    line.strip() for line in session
                    if 'hw watchdog int raw status' in line.lower()))
                cycle['reset_modes'] = sorted(set(
                    line.strip() for line in session if 'reset_mode' in line.lower()))
                cycle['wdgreboot'] = [line.strip() for line in session
                                      if 'enter mode wdgreboot' in line.lower()]
                cycle['unixnu_marker'] = 'UNIXNU:' in joined
                cycle['darwinboot_marker'] = 'DARWINBOOT:' in joined
                log(f"classificação: slot={index} gen={generation} "
                    f"a={tried_a} stage={classified['stage']} "
                    f"wdgreboot={len(cycle['wdgreboot'])}")
                log(f"watchdog raw={cycle['watchdog_raw']} "
                    f"reset={cycle['reset_modes']}")
            except Exception as exc:  # noqa: BLE001
                cycle['classification_error'] = str(exc)
                log('classificação falhou: ' + str(exc))
        except Exception as exc:  # noqa: BLE001
            cycle['final_error'] = str(exc)
            log('verificação final falhou: ' + str(exc))
        cycle['ok'] = bool(cycle['fallback_ok'] and cycle['restored_to_b'])
        (evidence / 'cycle.json').write_text(
            json.dumps(cycle, indent=2, ensure_ascii=False) + '\n')
        fh.close()
    return 0 if cycle['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
