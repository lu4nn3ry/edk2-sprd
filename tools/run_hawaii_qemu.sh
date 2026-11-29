#!/usr/bin/env bash
# Run the QEMU-only semihosting build of the hawaii firmware and capture a log.
# This is a local validation helper. It never touches the device and never
# produces a flashable artifact.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-/tmp/opencode/hawaii-qemu-out}
TIMEOUT=${TIMEOUT:-60}
QEMU=${QEMU:-qemu-system-aarch64}
# QEMU virt with GICv2: the EDK2 ArmGicArchLib in this tree falls back to the
# memory-mapped CPU interface, which lives at 0x08010000 in the virt machine.
MACHINE=${MACHINE:-virt,gic-version=2}
CPU=${CPU:-cortex-a55}
MEM=${MEM:-4G}

mkdir -p "$OUT"
"$REPO/build.sh" --device hawaii --release DEBUG --qemu-semihost --outputdir "$OUT"

timeout "$TIMEOUT"s "$QEMU" \
  -M "$MACHINE" -cpu "$CPU" -m "$MEM" -nographic -no-reboot \
  -kernel "$OUT/uefi-hawaii-kernel" \
  -semihosting-config enable=on,target=native \
  > "$OUT/qemu-run.log" 2>&1 || true

echo "log: $OUT/qemu-run.log"
echo "lines: $(wc -l < "$OUT/qemu-run.log")"
grep -nE 'Unisoc Woa|Configure MMU|PlatformPeim|DecompressFirstFv|LoadDxeCore|Bds|BDS|Shell|SimpleInit|Synchronous Exception|ASSERT' \
  "$OUT/qemu-run.log" | tail -80 || true
