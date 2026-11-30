# SD-root: kernel fix for the UFS `pwm_async_done` panic

## Change under test (one change)

The stock Halium 11 UFS ioctl stores a **stack-local** `struct completion` in
`hba->pwm_async_done` and, on timeout, returns `-EINVAL` without clearing the
pointer or `hba->ioctl_cmd`. The later hibern8 workqueue calls
`complete(hba->pwm_async_done)` on the dead stack frame → NULL `func` → IABT at
PC 0 (`Call trace`: `complete` → `ufs_sprd_hibern8_notify` →
`ufshcd_uic_hibern8_exit` → `ufshcd_ungate_work`).

Patch (7 inserted lines in `drivers/scsi/ufs/ufshcd.c`, both timeout paths):

```c
 hba->pwm_async_done = NULL;
 hba->ioctl_cmd = 0;
...
 hba->hs_async_done = NULL;
 hba->ioctl_cmd = 0;
```

Source: clean checkout of `e3095bcef` at
`/home/luan/unixnu/artifacts/halium-sdroot/kernel-src-ufs-fix`.

Build note: the original kernel working tree under `.local/work/halium-kernel/`
has thousands of tracked files replaced by binary garbage (including
`Makefile`); the build was therefore done from a fresh `git clone --shared`.
The system clang is 21.x, which rejects
`-enable-trivial-auto-var-init-zero-knowing-it-will-be-removed-from-clang`.
The scratch wrapper under `clang-wrap/` strips that flag and every
`-Werror`/`-Werror=...` flag (the 4.14 tree has `static foo(...)` implicit-int
declarations that clang 21 diagnoses as errors). No source file other than
`ufshcd.c` was changed.

Jolla/Reeder cross-check (read-only): the production Hawaii DTB `0208a667…`
and the mainline `ums9230.dtsi`/`sc2730.dtsi`/Reeder DTS have **185 identical
nodes** (same name, unit address and full `compatible`), including the UFS
controller at `0x20200000`, the three SDHCI controllers, GICv3, UARTs, DPU/DSI,
Mali, GPIO/EIC, pinctrl, watchdog and ramoops. Only board-level nodes differ
(panel/touch/charger/cameras vs Hawaii framebuffer and secure-memory
reservations). Report:
`/home/luan/unixnu/artifacts/jolla-shared/VERIFICATION-IDENTICAL.md`. This
supports treating the UFS fix as SoC-level work; no Jolla board data is copied.

## Artifacts

Built from the clean source tree above with the clang wrapper; build exit 0,
only `unknown-warning-option` diagnostics from clang 21 (no errors).

| Artifact | SHA-256 |
|---|---|
| `kernel-ufs-fix-out/Image` | `ed66fcd1f791dd2965e1bef7c84164ad48b408d391fca11913488cdb4244a1ca` |
| `kernel-ufs-fix-out/Module.symvers` | `3d3a58c8b12644bdc2cf2ad94aca1ba27d3a7d30eb7ea50ef29bd9f0780508ea` |
| patched `drivers/scsi/ufs/ufshcd.c` | `bcdc620755d97e93844480423b44870703f195ed7e33c2a111550a69c52affad` |
| `initrd-halium11-sdroot.cpio.gz` | `47c609e8285c0c36490180ebfc76172af7b2cbccbd8d9b926b41f165bcf96f81` |
| `boot_halium11-sdroot.img` (signed) | `2d454579d5df10c01509aca93ec4648d39c5c1fc2c9affbcfcb771a6c07f2dab` |

The boot image is 67,108,864 bytes, AVB-signed with `SHA256_RSA4096`,
rollback index 2 and the stock salt. The kernel payload (zero-padded to the
stock `ksz=25358352`) hashes to
`310389e83fce3f0b468a31f74e32a0266eed9beaa748cb10f919c7a511947c0a`.
Cmdline, DTB at `0x2125800` and the whole initrd are unchanged from the
pre-ufsfix SD-root image; only the kernel payload differs.

## Validation

`python3 validate_sdroot_image.py <kernel-payload-sha>` → **20/20 PASS**:

- image size, AVB footer, header geometry and cmdline identical;
- kernel is the new build and the source delta is exactly two hunks / seven
  inserted lines in `ufshcd.c`;
- ramdisk still mounts `/dev/block/mmcblk1p2`, switches root, stages the
  systemd RNDIS/sshd units, host key, authorized_keys, keyutils library,
  sshd user and the B-restore helper;
- no gadget is created in the initrd (the 40a8704 RCA stays fixed);
- stock DTB bytes unchanged at the stock offset.

Device pre-check at 2026-11-30 14:39 UTC: online, rooted, slot `_b`,
`boot_completed=1`, `boot_a=541b183fff01cb…`,
`boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`,
fallback verified. No device write has been made for this gate yet.

## Next step

One controlled hardware cycle with `run_sdroot_cycle.py --image
/home/luan/unixnu/artifacts/halium-sdroot/boot_halium11-sdroot.img`:
`boot_a` backup + hash, `dd`, verify, `set_active a` + `fastboot continue`,
RNDIS host `192.168.2.2/24`, SSH to `192.168.2.15`, pstore/uboot_log capture,
B restoration and final fallback check. The gate closes **only** on real SSH
from the device; pstore alone is diagnostic evidence, not a pass. The Jolla
U-Boot contingency repo stays inactive while this cycle is pending.
