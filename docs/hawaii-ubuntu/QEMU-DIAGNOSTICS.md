# QEMU-only diagnostics (hawaii UEFI)

Read-only validation notes. None of these changes affect `hawaii.dsc` or the
flashable `boot.img`; they live in `hawaii-qemu.dsc` and the QEMU-only memory
map library.

## 1. GIC CPU interface

`ArmGicDxe` first faulted with `FAR 0x0`, then with `FAR 0x08060008`. Dumping
the QEMU `virt` DTB (`-machine dumpdtb=...`) showed that with
`gic-version=2` the distributor is at `0x08000000` but the CPU interface is at
`0x08010000`, not `0x08060000`. The QEMU DSC now sets:

- `PcdGicDistributorBase = 0x08000000`
- `PcdGicRedistributorsBase = 0x080A0000`
- `PcdGicInterruptInterfaceBase = 0x08010000`

and the QEMU memory map declares `GICC` at `0x08010000`. With that fix the DXE
core dispatches all drivers through `BdsDxe`, `ConSplitterDxe`, `Fat.efi`,
`TerminalDxe`, `DtPlatformDxe`, `SmbiosDxe`, `SetupBrowser` and `LogoDxe`.

## 2. Saved DTB pointer

`PrePi` stores the QEMU-provided DTB pointer (`x0`) at
`PcdDeviceTreeStore`. The board value is `0x82000000`, which in the QEMU build
lies inside the 64 MiB DXE heap starting at `0x81000000`. By the time
`KernelFdtDxe` dereferences it, the slot has been overwritten: the fault had
`FAR 0x17FFFFE093407E60` at `KernelFdtDxe.dll+0x112c`.

QEMU-only fix:

- reserve `DTB Store` at `0x807C0000` (4 KiB, `BsData`) in
  `PlatformMemoryMapLibQemu.c`;
- set `PcdDeviceTreeStore = 0x807C0000` in `hawaii-qemu.dsc`.

## 3. SimpleInit `free(NULL)`

BDS reaches `[Bds]Booting Simple Init` and loads `SimpleInitMain.efi`; the GUI
then faults at `SimpleInitMain.dll+0x000B86A8` with `FAR 0xFFFFFFFFFFFFFFF0`.
Disassembly shows:

```asm
b86a4: bl DebugPrint
b86a8: ldur w3, [x19, #-16]   ; x19 == 0
```

The call is `free(NULL)` inside `libs/compatible/malloc.c`: `CPOOL_HEAD` was
computed with `BASE_CR(Ptr, ...)` **before** the `Ptr != NULL` guard, so a
no-op `free(NULL)` instead dereferences `NULL - 32`. The build now applies
`patches/simpleinit-free-null.patch` idempotently (same pattern as the
BaseTools GCC 15 patch). This is a genuine C bug in the vendored SimpleInit,
not a hawaii-specific workaround.

## 4. Logging and checks

`tools/run_hawaii_qemu.sh` rebuilds the semihosting variant and captures
`/tmp/opencode/hawaii-qemu-out/qemu-run.log`.
`tools/check_hawaii_qemu.py` turns that log plus static DSC/memory-map checks
into JSON suitable for `validation/results/stepN.json`.

A gate is only complete when the log shows the BDS stage with no
`Synchronous Exception` and no `ASSERT`.
