# Gate 8a — RAM-disk ESP/BlockIo local proof (2026-11-29)

Status: **PASS locally**. Nenhum flash, nenhum contato de escrita com o aparelho.

## What changed

- `tools/build_hawaii_hw_esp.py`: deterministic 8 MiB FAT32 image with the
  `HAWAII-ESP-BLOCKIO-OK` marker and `startup.nsh`; optional QEMU-only
  `PROBE.EFI` used while debugging the Shell path.
- `tools/pack_hawaii_bootimg.py --esp`: appends the ESP after the firmware in
  the kernel region, keeping stock padding and DTB offsets.
- `tools/BootShim/BootShim.S`: production-only copy of the ESP to
  `0x82100000` before the overlapping FD relocation.
- `Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe`: read-only BlockIo
  producer; base is `gums9230PkgTokenSpaceGuid.PcdHawaiiEspBase`
  (`0x82100000` production, `0x86000000` QEMU validation).
- `tools/run_hawaii_qemu.sh`: `RAM_ESP=1 RAM_ESP_ONLY=1` loads the same FAT
  image with QEMU's generic loader and omits the virtio ESP disk arguments.
- `docs/hawaii-ubuntu/STORAGE-GAP.md`: inventory of the real UFS gap and the
  limits of this RAM-disk approach.

## Evidence

| check | result | file |
|---|---|---|
| static production/staged-ESP geometry | 14/14 PASS | `validation/results/step8a.json` |
| QEMU RAM ESP → BlockIo → Fat → Shell | 12/12 PASS | `validation/results/step8a-ram-esp.json` |
| QEMU Linux handoff regression | 29/29 PASS | `validation/results/step8a-linux.json` |
| QEMU Ubuntu handoff regression | 32/32 PASS | `validation/results/step8a-ubuntu.json` |
| production BootShim watchdog invariants | 28/28 PASS | `validation/results/step8a-wdt.json` |

Total: **115/115 PASS**.

The RAM ESP QEMU log contains:

- `HawaiiEspDxe: RAM ESP 0x86000000 + 0x800000 as BlockIo`
- `FSOpen: Open '\startup.nsh' Success`
- `Loading driver at ... Shell.efi`
- no `Synchronous Exception`, no `ASSERT`

## Production artifacts (not flashed)

| artifact | SHA-256 |
|---|---|
| `uefi-hawaii-kernel` | `baa1771949f7432240de366bcd88cc156b2160f89f2a77de609eaee05a86c0fa` |
| `hawaii-esp.img` | `9c8d3264fefb2a171a9961a065abad4a1adf49a67ccba420f94e1077b70dc985` |
| `boot-hawaii-unsigned.img` | `2270552d2ab413298ed2daf65178bde6416cd0aad9991c07f406cf772a6f1fd8` |
| `boot-hawaii-avb.img` | `95df70400904d08c954f127b0e964fd5f31fc2619a0545b246a4d61b2a5695ac` |
| `UMS9230_UEFI.fd` | `cffec0d5325d8bbf6ae63ae9c67015ad867d04e972415c5442dcdc4aef618ff1` |

Stock boot.img geometry is preserved: kernel `0x182F800`, ramdisk `0x8F5800`,
FDT magic at file offset `0x2125840`, 64 MiB partition, AVB
SHA256_RSA4096/rollback 2/salt `f83b99…f0991`.

## Device state invariant

Read-only `device_status` + `verify_fallback` during this gate:

- serial `0080423209`, online/rooted, slot `_b`, `boot_completed=1`
- `boot_a=37c7c69efbf60cf56c77510e34d94dd822a57ad0b5d3b8c8640c31c593d512d2`
  (the already-used third-cycle image, untouched)
- `boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`
- `fallback_ok=true`

## Limits / next gate

This RAM disk is not persistent and does not replace a UFS host controller.
Gate 8a only proves that the firmware can expose a FAT volume to the Shell
without writing to the device. The real gate 8 still needs either a UFS/eMMC
DXE or a persistent rootfs scheme, and a fourth `boot_a` cycle only after
explicit approval.
