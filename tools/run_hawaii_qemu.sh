#!/usr/bin/env bash
# Run the QEMU-only semihosting build of the hawaii firmware and capture a log.
# This is a local validation helper. It never touches the device and never
# produces a flashable artifact.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-/tmp/opencode/hawaii-qemu-out}
TIMEOUT=${TIMEOUT:-120}
QEMU=${QEMU:-qemu-system-aarch64}
# QEMU virt with GICv2: the EDK2 ArmGicArchLib in this tree falls back to the
# memory-mapped CPU interface, which lives at 0x08010000 in the virt machine.
MACHINE=${MACHINE:-virt,gic-version=2}
CPU=${CPU:-cortex-a55}
MEM=${MEM:-4G}
PROFILE=${PROFILE:-busybox}
# Optional QEMU-only FAT ESP. Built by tools/build_hawaii_qemu_esp.sh.
case "$PROFILE" in
  busybox) ESP=${ESP:-"$OUT/qemu-esp.img"} ;;
  ubuntu)  ESP=${ESP:-"$OUT/qemu-esp-ubuntu.img"} ;;
  *) echo "unknown profile: $PROFILE" >&2; exit 1 ;;
esac
ROOTFS=${ROOTFS:-"$OUT/ubuntu-rootfs.img"}
LOG=${LOG:-"$OUT/qemu-run.log"}

mkdir -p "$OUT"
"$REPO/build.sh" --device hawaii --release DEBUG --qemu-semihost --outputdir "$OUT"

# The ESP and Ubuntu rootfs are validation-only; build them on first use so
# the handoff gates are reproducible from a clean output directory.
if [ ! -f "$ESP" ]; then
  PROFILE="$PROFILE" OUT="$OUT" "$REPO/tools/build_hawaii_qemu_esp.sh"
fi
if [ "$PROFILE" = ubuntu ] && [ ! -f "$ROOTFS" ]; then
  OUT="$OUT" "$REPO/tools/build_hawaii_ubuntu_rootfs.sh"
fi

DISK_ARGS=()
if [ -f "$ESP" ]; then
  DISK_ARGS=(-drive "if=none,id=hawaiiesp,format=raw,file=$ESP" \
             -device virtio-blk-device,drive=hawaiiesp)
fi
if [ "$PROFILE" = ubuntu ] && [ -f "$ROOTFS" ]; then
  # Second virtio-mmio slot; root is selected by PARTUUID, not by this order.
  DISK_ARGS+=(-drive "if=none,id=hawaiirootfs,format=raw,file=$ROOTFS" \
              -device virtio-blk-device,drive=hawaiirootfs)
fi

timeout "$TIMEOUT"s "$QEMU" \
  -M "$MACHINE" -cpu "$CPU" -m "$MEM" -nographic -no-reboot \
  -kernel "$OUT/uefi-hawaii-kernel" \
  -semihosting-config enable=on,target=native \
  "${DISK_ARGS[@]}" \
  > "$LOG" 2>&1 || true

echo "log: $LOG"
