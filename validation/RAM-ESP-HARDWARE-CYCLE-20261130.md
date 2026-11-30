# Hardware cycle — RAM ESP with kernel payload (`d859089f…`)

Cycle id `20261130-002751-RAMESP-KERNEL-UBUNTU`.
Evidence: `/home/luan/unixnu/artifacts/cycles/20261130-002751-RAMESP-KERNEL-UBUNTU/cycle.json`.

## Result

**FAIL for the SSH/ECM gate**, but with a meaningful step forward: the Linux
kernel was loaded from the RAM ESP on real hardware.

| check | result |
|---|---|
| `boot_a` written by `dd` under `su -c` | `d859089f98bd4acea65d541449e6d392b4284eef27558a760382f0dc204038d0` |
| `boot_b` unchanged | `9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce` |
| `fastboot set_active a` | OKAY (one-try selector) |
| USB/ECM interface in 300 s | none |
| SSH on `192.168.7.2` in 300 s | no answer |
| fallback after the cycle | slot `_b`, `boot_completed=1`, `boot_b` intact |
| recovery | fastboot was gone; BROM `1782:4d00` restore succeeded (`slot b ativo`, CRC `VALID`) |
| newest cboot session | slot 6, generation 1833, slot A, `stage=watchdog`, `raw=0x9`, `wdgreboot` 5524 ms |

## What the screen shows (photo read by Gemini, msg 1848/1850/1852)

```
Loading driver at 0x000F9BD9000 ... Shell.efi
Loading driver at 0x000F7F69000 EntryPoint=0x000F7F691020
ProtectUefiImageCommon - 0x0000000F7F69000 - 0x0000000000C85400
...
[Bds]Booting UEFI Shell
```

The second image is ~13 MB — the Linux `Image` read from the FAT16 RAM ESP by
`startup.nsh`. So the FAT16 fix and `HawaiiEspDxe` BlockIo work in hardware;
this is the first hardware proof that BDS can reach the kernel payload. The
Shell then exits with an error and BDS falls back to `Boot0005: UEFI Shell`.

The top line read as “... images can be loaded after Exit[...]” is **not** the
kernel error. It is the EDK2 informational message from
`MdeModulePkg/Universal/SecurityStubDxe/Defer3rdPartyImageLoad.c:342`:

```
[Security] 3rd party image[%p] can be loaded after EndOfDxe: <DevicePath>.
```

`EndOfDxe` was OCR'd as `ExitBootServices`. The actual EFI-stub error was
scrolled off the screen before the photo.

## Open issues

1. The exact EFI-stub error is unknown. Likely candidates: allocation failure
   in `efi_relocate_kernel()` (`Failed to allocate usable memory for kernel.`),
   `Failed to load device tree!`, or a failed `ExitBootServices()` due to a
   changing memory map. All three return `EFI_LOAD_ERROR` to the Shell.
2. The recurring ~5 min `cm4_watchdog_timeout` reset is still present. It does
   not explain the missing kernel load (the stub returned first), but it must
   be fixed before any long-lived Ubuntu session.
3. No USB gadget/UDC and no SSH: not reached yet.

## Next mechanism (prepared, not yet flashed)

Diagnostic image
`/home/luan/unixnu/artifacts/cycles/20261130-ram-esp-diag/production/boot-hawaii-avb.img`
sha256 `476992498de6d0e8898e60a24ca5b5d6891c397c66982ab386b56a2d9b0126da`.
Only `startup.nsh` changes:

```
echo off
Image dtb=\hawaii.dtb init=/sbin/init root=PARTUUID=b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31 rootwait console=ttyS1,115200 console=tty0 earlycon=uart8250,mmio32,0x200B0000,115200n8 loglevel=8 efi=debug clk_ignore_unused pd_ignore_unused systemd.show_status=1
pause
```

- `efi=debug` makes the arm64 stub verbose.
- `console=tty0` puts any Linux output on the framebuffer as well.
- `pause` freezes the Shell on `Press any key to continue...` if `Image`
  returns an error, so the exact message can be photographed.
- `clk_ignore_unused pd_ignore_unused` keeps mainline clocks/regulators alive
  after handoff.

Static validation: `validation/results/step8e.json`, 18/18 PASS (same geometry,
DTB, BootShim, WDT hook and AVB footer; only the ESP/script hash differs).
Runner: `tools/hawaii_ram_esp_diag_cycle.py`.

No flash has been performed with the diagnostic image as of this report.

## Diagnostic run 1 — `47699249…` (`20261130-003749-RAMESP-EFIDIAG`)

Result: no SSH/ECM again, but two new facts:

- The EFI-stub diagnostic script (`efi=debug`, `pause`) produced **no visible
  `pause`** on the framebuffer. Either `startup.nsh` is not being executed,
  its ConOut is not the framebuffer, or `Image` is started by BDS before the
  Shell. Deciding between those needs a liveness marker, not another guess.
- The newest cboot session is generation 1834, slot A, `stage=kernel`,
  `hw watchdog int raw status 0x8`, `reset_mode: (2)-(normal)` and **zero**
  `wdgreboot` entries. Unlike the two earlier cycles, the AP watchdog did
  **not** fire during the 300 s wait. The `INT_CLR` fix may finally be
  effective; keep it, but do not call it closed until a longer Ubuntu session
  survives.

Recovery this time went through fastboot (`set_active b` OKAY); final state
slot `_b`, `boot_completed=1`, `boot_b=9af73f3d…` intact.

## Next diagnostic image — `0073c991…` (prepared, cycle in progress)

`startup.nsh` now puts the liveness marker and directory listing **before**
the kernel call and prints the Shell exit status **after** it:

```
echo === STARTUP-NSH-ALIVE-4769 ===
dir fs0:\
Image dtb=\hawaii.dtb ... efi=debug ...
echo === IMAGE-RETURNED-%lasterror% ===
pause
```

Interpretation of the photograph: banner/dir present ⇒ `startup.nsh` runs and
ConOut is visible; `IMAGE-RETURNED=<code>` present ⇒ exact EFI-stub status is
recovered; neither present ⇒ `Image` is being started by BDS before the Shell
and the payload path must be changed (no reliance on `startup.nsh`).
