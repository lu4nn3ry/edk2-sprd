#!/usr/bin/env bash
# Build the QEMU-only FAT ESP used to prove UEFI -> Linux kernel handoff.
# Never used for a flashable boot.img and never written to the device.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
KERNEL_OUT=${KERNEL_OUT:-/tmp/opencode/hawaii-kernel-out}
OUT=${OUT:-/tmp/opencode/hawaii-qemu-out}
IMG="$OUT/qemu-esp.img"
BUSYBOX=${BUSYBOX:-/home/luan/unixnu/hawaii-unixnu/.local/work/halium/initrd-linux/bin/busybox}
QEMU=${QEMU:-qemu-system-aarch64}

command -v mkfs.vfat >/dev/null || { echo "mkfs.vfat missing" >&2; exit 1; }
command -v mcopy >/dev/null || { echo "mcopy missing" >&2; exit 1; }
[ -f "$KERNEL_OUT/Image" ] || { echo "kernel Image missing in $KERNEL_OUT" >&2; exit 1; }
[ -f "$KERNEL_OUT/ums9230-moto-hawaii.dtb" ] || { echo "board DTB missing" >&2; exit 1; }
[ -x "$BUSYBOX" ] || { echo "aarch64 busybox missing: $BUSYBOX" >&2; exit 1; }

WORK=$(mktemp -d /tmp/opencode/hawaii-qemu-esp.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/esp" "$WORK/initrd/bin" "$WORK/initrd/proc" "$WORK/initrd/sys" "$WORK/initrd/dev"

# QEMU's virt DTB is validation-only. The production artifact stays the
# hawaii DTB from the Android boot image.
"$QEMU" -M virt,gic-version=2 -cpu cortex-a55 -m 4G \
  -machine "dumpdtb=$WORK/esp/qemu-virt.dtb"

cp "$KERNEL_OUT/Image" "$WORK/esp/Image"
cp "$KERNEL_OUT/ums9230-moto-hawaii.dtb" "$WORK/esp/hawaii.dtb"

# Minimal initramfs: a static aarch64 busybox and an /init that prints an
# unambiguous handoff marker once the kernel has mounted rootfs.
cp "$BUSYBOX" "$WORK/initrd/bin/busybox"
for applet in sh echo cat mount sleep poweroff; do
  ln -sf busybox "$WORK/initrd/bin/$applet"
done
cat > "$WORK/initrd/init" <<'EOF'
#!/bin/sh
/bin/busybox mount -t proc proc /proc
/bin/busybox echo "HAWAII-QEMU-HANDOFF-OK userspace"
/bin/busybox cat /proc/version
# Stay alive as PID 1: an exiting init produces a kernel panic and obscures
# the otherwise clean UEFI -> kernel -> userspace handoff evidence.
exec /bin/busybox sleep 3600
EOF
chmod +x "$WORK/initrd/init"
(cd "$WORK/initrd" && find . | cpio -o -H newc | gzip -9 > "$WORK/esp/initrd.cpio.gz")

# The Linux EFI stub resolves dtb= and initrd= relative to the volume of the
# loaded Image (handle_cmdline_files()), not through Shell fs0: mappings.
cat > "$WORK/esp/startup.nsh" <<'EOF'
echo off
Image dtb=\qemu-virt.dtb initrd=\initrd.cpio.gz console=ttyAMA0 earlycon=pl011,0x9000000 root=/dev/ram0 rdinit=/init loglevel=8 efi=debug
EOF

rm -f "$IMG"
truncate -s 128M "$IMG"
mkfs.vfat -F 32 -n HAWAIIQEMU "$IMG" >/dev/null
for f in Image hawaii.dtb qemu-virt.dtb initrd.cpio.gz startup.nsh; do
  mcopy -i "$IMG" "$WORK/esp/$f" "::$f"
done

echo "ESP: $IMG"
sha256sum "$IMG" \
  "$KERNEL_OUT/Image" \
  "$KERNEL_OUT/ums9230-moto-hawaii.dtb" \
  "$WORK/esp/initrd.cpio.gz" 2>/dev/null || true
