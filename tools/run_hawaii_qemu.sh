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
# Optional QEMU-only FAT ESP. Built by tools/build_hawaii_qemu_esp.sh.
ESP=${ESP:-"$OUT/qemu-esp.img"}

mkdir -p "$OUT"
"$REPO/build.sh" --device hawaii --release DEBUG --qemu-semihost --outputdir "$OUT"

# The ESP is validation-only; build it on first use so the handoff gate is
# reproducible from a clean output directory.
if [ ! -f "$ESP" ]; then
  OUT="$OUT" "$REPO/tools/build_hawaii_qemu_esp.sh"
fi

DISK_ARGS=()
if [ -f "$ESP" ]; then
  DISK_ARGS=(-drive "if=none,id=hawaiiesp,file=$ESP" \
             -device virtio-blk-device,drive=hawaiiesp)
fi

timeout "$TIMEOUT"s "$QEMU" \
  -M "$MACHINE" -cpu "$CPU" -m "$MEM" -nographic -no-reboot \
  -kernel "$OUT/uefi-hawaii-kernel" \
  -semihosting-config enable=on,target=native \
  "${DISK_ARGS[@]}" \
  > "$OUT/qemu-run.log" 2>&1 || true

echo "log: $OUT/qemu-run.log"
echo "lines: $(wc -l < "$OUT/qemu-run.log")"
grep -nE 'Unisoc Woa|Configure MMU|PlatformPeim|DecompressFirstFv|LoadDxeCore|Bds|BDS|Shell|SimpleInit|Synchronous Exception|ASSERT' \
  "$OUT/qemu-run.log" | tail -80 || true
