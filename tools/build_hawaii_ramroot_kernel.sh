#!/usr/bin/env bash
# Diagnostic kernel for the "everything in RAM" hawaii cycle.
# Same bars/patches as the fdtdiag-v6 kernel, but with an initramfs root baked
# into the forced command line. Never leaves changes in the pinned kernel tree.
set -euo pipefail

KERNEL_DIR=${KERNEL_DIR:-/home/luan/unixnu/reference/linux-ums9230}
ART=/home/luan/unixnu/artifacts/sd-ubuntu
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-$ART/kernel-ramroot-out}
CROSS=aarch64-linux-gnu-
DTS_REL=arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dts
MAKEFILE_REL=arch/arm64/boot/dts/sprd/Makefile
EXPECTED=4a5b97b821b846f9a25a99a4fdcb3040fd910965

[[ "$(git -C "$KERNEL_DIR" rev-parse HEAD)" == "$EXPECTED" ]] || {
  echo "unexpected kernel commit" >&2; exit 1; }
mkdir -p "$OUT"
cp "$KERNEL_DIR/$MAKEFILE_REL" "$OUT/Makefile.orig"
cp "$ART/hawaii-board-sd.dts" "$KERNEL_DIR/$DTS_REL"
python3 - "$KERNEL_DIR/$MAKEFILE_REL" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
needle = '\t\t\tums9230-reeder-s19mps.dtb\t\\\n'
if 'ums9230-moto-hawaii.dtb' not in s:
    assert needle in s, 'unexpected Makefile layout'
    s = s.replace(needle, needle + '\t\t\tums9230-moto-hawaii.dtb\t\\\n')
    p.write_text(s)
PY
cleanup() {
  cp "$OUT/Makefile.orig" "$KERNEL_DIR/$MAKEFILE_REL"
  rm -f "$KERNEL_DIR/$DTS_REL"
  git -C "$KERNEL_DIR" checkout -- init/main.c arch/arm64/kernel/setup.c \
    drivers/firmware/efi/libstub/fdt.c drivers/firmware/efi/libstub/zboot.c
}
trap cleanup EXIT

cd "$KERNEL_DIR"
git apply "$ART/hawaii-ktrace-v7.patch"
git apply "$ART/hawaii-libstub-v6-black.patch"
make ARCH=arm64 CROSS_COMPILE="$CROSS" defconfig > "$OUT/config.log" 2>&1
scripts/kconfig/merge_config.sh -m .config \
  "$REPO/configs/hawaii-kernel.config" \
  "$REPO/configs/hawaii-kernel-ramroot.config" >> "$OUT/config.log" 2>&1
make ARCH=arm64 CROSS_COMPILE="$CROSS" olddefconfig >> "$OUT/config.log" 2>&1
grep -E '^CONFIG_(EFI_ZBOOT|KERNEL_ZSTD|EFI_ARMSTUB_DTB_LOADER|BLK_DEV_INITRD|RD_GZIP|CMDLINE_FORCE)=' .config || true
make -j"$(nproc)" ARCH=arm64 CROSS_COMPILE="$CROSS" Image dtbs vmlinuz.efi > "$OUT/build.log" 2>&1
cp arch/arm64/boot/vmlinuz.efi "$OUT/Image.zboot"
cp arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dtb "$OUT/hawaii-sd.dtb"
sha256sum "$OUT/Image.zboot" "$OUT/hawaii-sd.dtb" > "$OUT/SHA256SUMS"
echo "ramroot zboot build complete: $OUT"
ls -lh "$OUT/Image.zboot" "$OUT/hawaii-sd.dtb"
