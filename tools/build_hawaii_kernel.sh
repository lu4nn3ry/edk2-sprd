#!/usr/bin/env bash
# Reproducible local build of the UMS9230 kernel + hawaii board DTB.
# The kernel worktree is restored on exit; only OUT_DIR keeps artifacts.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
KERNEL_DIR=${KERNEL_DIR:-/home/luan/unixnu/reference/linux-ums9230}
OUT_DIR=${OUT_DIR:-/tmp/opencode/hawaii-kernel-out}
CROSS_COMPILE=${CROSS_COMPILE:-aarch64-linux-gnu-}
JOBS=${JOBS:-$(nproc)}
EXPECTED_COMMIT=${EXPECTED_COMMIT:-4a5b97b821b846f9a25a99a4fdcb3040fd910965}

DTS_REL=arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dts
MAKEFILE_REL=arch/arm64/boot/dts/sprd/Makefile

command -v make >/dev/null
command -v dtc >/dev/null
command -v "${CROSS_COMPILE}gcc" >/dev/null

ACTUAL_COMMIT=$(git -C "$KERNEL_DIR" rev-parse HEAD)
if [[ "$ACTUAL_COMMIT" != "$EXPECTED_COMMIT" ]]; then
  echo "unexpected kernel commit: $ACTUAL_COMMIT (expected $EXPECTED_COMMIT)" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
cp "$REPO/configs/hawaii-kernel.config" "$OUT_DIR/hawaii-kernel.config"
cp "$KERNEL_DIR/$MAKEFILE_REL" "$OUT_DIR/Makefile.orig"

restore() {
  cp "$OUT_DIR/Makefile.orig" "$KERNEL_DIR/$MAKEFILE_REL"
  rm -f "$KERNEL_DIR/$DTS_REL"
}
trap restore EXIT

cp "$REPO/configs/hawaii-board.dts" "$KERNEL_DIR/$DTS_REL"
python3 - "$KERNEL_DIR/$MAKEFILE_REL" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
needle = '\t\t\tums9230-reeder-s19mps.dtb\t\\\n'
if 'ums9230-moto-hawaii.dtb' not in s:
    assert needle in s, 'unexpected sprd Makefile layout'
    s = s.replace(needle, needle + '\t\t\tums9230-moto-hawaii.dtb\t\\\n')
    p.write_text(s)
PY

cd "$KERNEL_DIR"
make ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" defconfig > "$OUT_DIR/config.log" 2>&1
scripts/kconfig/merge_config.sh -m .config "$OUT_DIR/hawaii-kernel.config" >> "$OUT_DIR/config.log" 2>&1
make ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" olddefconfig >> "$OUT_DIR/config.log" 2>&1
make -j"$JOBS" ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" Image dtbs > "$OUT_DIR/build.log" 2>&1

cp arch/arm64/boot/Image "$OUT_DIR/Image"
cp "arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dtb" "$OUT_DIR/ums9230-moto-hawaii.dtb"
cp .config "$OUT_DIR/hawaii-kernel.final.config"
sha256sum "$OUT_DIR/Image" "$OUT_DIR/ums9230-moto-hawaii.dtb" "$OUT_DIR/hawaii-kernel.final.config" \
  > "$OUT_DIR/SHA256SUMS"
echo "kernel build complete: $OUT_DIR"
