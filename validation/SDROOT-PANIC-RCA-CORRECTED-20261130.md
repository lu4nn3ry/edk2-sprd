# SD-root panic — corrected root cause (pstore `Call trace`, 2026-11-30)

**This supersedes the USB-gadget hypothesis in `SDROOT-PANIC-RCA-20261130.md`
(commit `40a8704`).** That report was written from the `misc` breadcrumb alone
and guessed that systemd's `modprobe@configfs.service` tore down an initrd RNDIS
gadget. The pstore dump proves that guess wrong. The gadget fix is still useful
hygiene, but it is **not** the cause of the panic.

## Decisive new evidence: `dmesg-ramoops-1` pulled from the phone

Recovered after the failed cycle (host timestamp 13:57 UTC) with `mali_kroot`
plus `chmod 644` on the pstore files, then `adb pull`:

| file | sha256 |
|---|---|
| `dmesg-ramoops-1` | `850dc7a866c6b32f916bd092a638a7443cead3ab58d2e1a52aa58ede1143e850` |
| `dmesg-ramoops-0` | `d225641237a2f764f81fbb9f7463fd87cdc81f40121255a7fd13ea9c3243b09e` |
| `console-ramoops-0` | `9124559028237bbc1183b8f1b9378fa408b49cf20a3bc9e12298598b9e5a01f1` |

Saved under `/home/luan/unixnu/artifacts/halium-sdroot/pstore-20261130-1357/`.

Sequence (kernel `4.14.199+-ab612c2`, `Tainted: G S`, workqueue `events`):

```
[13.433935] Mounted sys-kernel-config.mount - Kernel Configuration File System
[13.470113] c2 ufshcd-sprd 20200000.ufs: ufshcd_ioctl: user buffer is NULL
[30.347280] c0 pwm mode time out!
[30.370576] c0 Unable to handle kernel NULL pointer dereference at virtual address 00000000
[30.371242] c0 Exception class = IABT (current EL), IL = 32 bits   <-- ESR 0x86000005
[30.371328] c0 Internal error: Oops: 86000005 [#1] PREEMPT SMP
[30.371903] c0 pc : 0x0
[30.371917] c0 lr : __wake_up_locked+0x60/0x90
[30.371869] c0 Workqueue: events ufshcd_ungate_work
[30.374548] c0 Call trace:
[30.374764] c0  complete+0x40/0x60
[30.374776] c0  ufs_sprd_hibern8_notify+0x114/0x290
[30.374792] c0  ufshcd_uic_hibern8_exit+0x19c/0x1e0
[30.374808] c0  ufshcd_ungate_work+0xe4/0x130
[30.374824] c0  process_one_work+0x228/0x420
[30.374839] c0  worker_thread+0x25c/0x490
[30.374853] c0  kthread+0x144/0x1a0
[30.374869] c0  ret_from_fork+0x10/0x18
[30.383938] c0 Kernel panic - not syncing: Fatal exception
```

Corrections to earlier readings:

- The photo OCR said `Oops: 96000005` (data abort). The pstore says
  **`86000005` / `IABT`** — an instruction-fetch abort, i.e. a branch to address
  zero. That is exactly what a NULL `wait_queue_entry.func` produces.
- `HYBRIS:switchroot-sd` in `misc` only says the initrd finished; it does not
  identify the failing driver. The panic is asynchronous (a workqueue, PID
  2456 `kworker/0:2`), 17 s after `switch_root`, not inside `/init`.

## Source-level mechanism (confirmed in the local kernel tree)

Tree:
`/home/luan/unixnu/hawaii-unixnu/.local/work/halium-kernel/motorola-moto-e32-kernel`
(HEAD `e3095bcef`).

`drivers/scsi/ufs/ufshcd.c`, `ufshcd_ioctl()`, lines 7305-7316:

```c
case UFS_IOCTL_ENTER_MODE:
        hba->ioctl_cmd = UFS_IOCTL_ENTER_MODE;
        init_completion(&pwm_async_done);
        hba->pwm_async_done = &pwm_async_done;   /* STACK local */
        if (!wait_for_completion_timeout(hba->pwm_async_done, 5000)) {
                pr_err("pwm mode time out!\n");
                return 1;                        /* BUG: pointer NOT cleared */
        }
        ufshcd_print_pwr_info(hba);
        err = sprd_ufs_ioctl_get_pwr_info(dev, buffer);
        hba->pwm_async_done = NULL;
        break;
```

`drivers/scsi/ufs/ufs-sprd_qogirl6.c`, `ufs_sprd_hibern8_notify()`, lines 800-806:

```c
if (hba->ioctl_cmd == UFS_IOCTL_ENTER_MODE) {
        ret = sprd_ufs_pwmmode_change(hba);
        if (ret)
                pr_err("change pwm mode failed!\n");
        else {
                if (hba->pwm_async_done != NULL)
                        complete(hba->pwm_async_done);   /* PC = 0 */
        }
}
```

Chain of events:

1. Userspace issues Unisoc's `UFS_IOCTL_ENTER_MODE` (`0x5395`) on the UFS SCSI
   device. Android's `vold` does not do this in a normal boot; the Ubuntu
   userspace does (the same window in which `modprobe@configfs.service` and the
   other early systemd units run).
2. The vendor ioctl stores a pointer to a **stack-local** `struct completion` in
   `hba->pwm_async_done` and waits for the hibern8 workqueue to complete it.
3. The wait times out (`pwm mode time out!`) and the function returns `1`
   **without clearing the pointer or `hba->ioctl_cmd`**.
4. Later, `ufshcd_ungate_work()` → `ufshcd_uic_hibern8_exit()` →
   `ufs_sprd_hibern8_notify()` sees `ioctl_cmd == UFS_IOCTL_ENTER_MODE`, calls
   `complete(hba->pwm_async_done)` on the dead stack frame. The wait queue has
   been reused/overwritten; `__wake_up_common()` calls a NULL `func` → IABT at
   PC 0 → panic.

`ufshcd_ioctl()` has the identical bug in the `UFS_IOCTL_AFC_EXIT` branch
(`hs_async_done`, line 7321-7325).

## Suggested fix — one change, in the kernel

In `ufshcd_ioctl()`, on **both** timeout paths:

```c
        if (!wait_for_completion_timeout(hba->pwm_async_done, 5000)) {
                pr_err("pwm mode time out!\n");
+               hba->pwm_async_done = NULL;
+               hba->ioctl_cmd = 0;
                return 1;
        }
```

(and the same for `hs_async_done`). This prevents both the dangling pointer and
the stale `ioctl_cmd` that selects the branch. It is 4 lines; no ABI, DTB,
cmdline, ramdisk or partition-layout change is needed. The alternative —
masking UFS block devices in udev so the ioctl is never issued — is brittle and
does not fix the vendor driver.

Because this changes the kernel, the earlier "kernel byte-identical to the
control" invariant no longer applies; the new invariant is "only these 4 lines
differ from the stock Halium 11 kernel source".

## Comparison with the ideas sent by the user (msgs 1976/1978/1979)

| Message | What it gets right | What it misses |
|---|---|---|
| 1976 | QEMU `-M virt` cannot reproduce a proprietary Unisoc driver bug; pstore/ramoops is the way to read the real `Call trace`. | It blames SELinux/AppArmor, super/dm-verity, WCN/audio/charger. The trace is UFS power-mode ioctl, none of those. |
| 1978 | Mainline, chroot/KVM, seL4/Zephyr and U-Boot chainloading are legitimate future projects. | All are new missions. None is needed to close this gate; the blocker is a 4-line vendor-driver bug. |
| 1979 | U-Boot chainload, CM4 SIPC heartbeat and GSI are real options for later. | The CM4 watchdog is not the failure here (`reset_mode` was not `cm4_watchdog_timeout`), and GSI would abandon the Ubuntu gate rather than finish it. |

Web search cross-check: the closest upstream hit was
`BACKPORT: USB: gadget: Fix use-after-free during usb config switch`
(Android common `89b2459…`, `gadget_dev_desc_UDC_store` → `rndis_deregister`),
which fits the *old* gadget hypothesis but **not** the measured call trace. No
upstream fix appears for the Unisoc `pwm_async_done` timeout bug — it is
vendor-only, so it must be patched locally.

## Recommendation

Do **not** pivot to mainline/GSI/Zephyr/CM4 now. Sequence:

1. Apply the 4-line `ufshcd.c` patch to the stock Halium 11 kernel tree.
2. Rebuild kernel + repack the same SD-root boot image; static validator must
   report the kernel delta as exactly those 4 lines, with DTB/cmdline/ramdisk
   untouched. (QEMU cannot reproduce the UFS path, but it must not regress.)
3. Report + `results/stepN.json` + commit/push **before** any device write.
4. `device_status`/`verify_fallback`; one controlled `set_active a` cycle with
   the patched image; require real SSH evidence from the phone.
5. Restore B, confirm `boot_b = 9af73f3d…` and `boot_completed=1`; close gate.

No further flash has been performed. The phone is back on Android B after the
last cycle and `boot_b` is unchanged.
