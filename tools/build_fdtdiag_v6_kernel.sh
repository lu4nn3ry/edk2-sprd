#!/usr/bin/env bash
# Diagnostic kernel: FDT bars (slots 20-25) + libstub v6 black (ExitBootServices fix).
# Production hardware cmdline, no earlycon/initcall_debug. No /tmp.
set -euo pipefail

KERNEL_DIR=/home/luan/unixnu/reference/linux-ums9230
ART=/home/luan/unixnu/artifacts/sd-ubuntu
OUT=${OUT:-$ART/kernel-fdtdiag-v6-out}
CFG=${CFG:-$ART/hawaii-kernel-forced-pstore-novamap.config}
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
git apply /home/luan/unixnu/edk2-sprd/validation/patches/hawaii-fdtdiag-full.patch
git apply /home/luan/unixnu/edk2-sprd/validation/patches/hawaii-libstub-v6-black.patch
make ARCH=arm64 CROSS_COMPILE="$CROSS" defconfig > "$OUT/config.log" 2>&1
scripts/kconfig/merge_config.sh -m .config \
  /home/luan/unixnu/edk2-sprd/configs/hawaii-kernel.config \
  "$CFG" >> "$OUT/config.log" 2>&1
make ARCH=arm64 CROSS_COMPILE="$CROSS" olddefconfig >> "$OUT/config.log" 2>&1
grep -E '^CONFIG_(EFI_ZBOOT|KERNEL_ZSTD|KERNEL_GZIP|EFI_ARMSTUB_DTB_LOADER)=' .config || true
make -j"$(nproc)" ARCH=arm64 CROSS_COMPILE="$CROSS" Image dtbs vmlinuz.efi > "$OUT/build.log" 2>&1
cp arch/arm64/boot/vmlinuz.efi "$OUT/Image.zboot"
cp arch/arm64/boot/dts/sprd/ums9230-moto-hawaii.dtb "$OUT/hawaii-sd.dtb"
sha256sum "$OUT/Image.zboot" "$OUT/hawaii-sd.dtb" > "$OUT/SHA256SUMS"
echo "fdtdiag+v6 build complete: $OUT"
ls -lh "$OUT/Image.zboot" "$OUT/hawaii-sd.dtb"
