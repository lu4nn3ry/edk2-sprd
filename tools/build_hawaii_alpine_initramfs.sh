#!/usr/bin/env bash
# Alpine 3.24.4 aarch64 initramfs for the hawaii "everything in RAM" cycle.
# Alpine-only file: Ubuntu scripts/artifacts are not modified. The archive is
# validation-only until a hardware cycle proves the marker on the phone.
set -euo pipefail

ART=/home/luan/unixnu/artifacts/sd-ubuntu/alpine-3244
BASE=$ART/cache/alpine-minirootfs-3.24.4-aarch64.tar.gz
BASE_SHA=4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de
OUT=${OUT:-$ART/initrd.cpio.gz}
WORK=${WORK:-/home/luan/unixnu/artifacts/qemu-work}

command -v cpio >/dev/null || { echo "cpio missing" >&2; exit 1; }
echo "$BASE_SHA  $BASE" | sha256sum -c --status
mkdir -p "$WORK"
T=$(mktemp -d "$WORK/alpine-initramfs.XXXXXX")
trap 'rm -rf "$T"' EXIT
R=$T/root
mkdir -p "$R"
tar -xzf "$BASE" -C "$R"

# Keep the archive small enough to sit in the 16 MiB RAM ESP next to the
# 13 MiB zboot kernel: busybox + musl + a few config files only.
KEEP=$T/keep
mkdir -p "$KEEP/bin" "$KEEP/sbin" "$KEEP/lib" "$KEEP/etc" "$KEEP/dev" \
  "$KEEP/proc" "$KEEP/sys" "$KEEP/run" "$KEEP/tmp" "$KEEP/media"
cp "$R/bin/busybox" "$KEEP/bin/busybox"
cp "$R/lib/ld-musl-aarch64.so.1" "$KEEP/lib/ld-musl-aarch64.so.1"
cp "$R/etc/alpine-release" "$KEEP/etc/alpine-release" 2>/dev/null || \
  echo '3.24.4' > "$KEEP/etc/alpine-release"
for f in passwd group shadow hosts; do
  [ -f "$R/etc/$f" ] && cp "$R/etc/$f" "$KEEP/etc/$f"
done
chmod +s "$KEEP/bin/busybox"

for a in sh ash mount umount mkdir echo cat printf dd sleep hostname ls \
         head wc getty login devmem reboot poweroff ps kill env sed grep \
         mknod sync; do
  ln -sf ../bin/busybox "$KEEP/bin/$a"
done
for a in init getty login mount; do
  ln -sf ../bin/busybox "$KEEP/sbin/$a"
done

cat > "$KEEP/init" <<'EOF'
#!/bin/sh
# Marker order matters: console first (pstore console captures it), then the
# framebuffer bar so a photo alone proves userspace was reached.
M=HAWAII-RAM-ROOT-OK
echo "$M" > /dev/console
[ -e /dev/pmsg0 ] && echo "$M" > /dev/pmsg0
/bin/mount -t proc proc /proc 2>/dev/null
/bin/mount -t sysfs sysfs /sys 2>/dev/null
/bin/mkdir -p /dev/pts /dev/shm /run
/bin/mount -t devtmpfs devtmpfs /dev 2>/dev/null
/bin/mount -t devpts devpts /dev/pts 2>/dev/null
/bin/hostname hawaii
# 512x16 magenta BGRA bar at y=512..527. Rows are 2048-byte aligned because
# the hawaii framebuffer stride is 720 px * 4 B = 2880 B and 256 px = 360
# blocks of 2048 B. This does not collide with the EFI/kernel bars at y<=380.
if [ -c /dev/mem ]; then
  printf '\377\000\377\377' > /tmp/px
  : > /tmp/row
  i=0
  while [ "$i" -lt 512 ]; do
    cat /tmp/px >> /tmp/row
    i=$((i + 1))
  done
  y=512
  while [ "$y" -lt 528 ]; do
    /bin/dd if=/tmp/row of=/dev/mem bs=2048 \
      seek=$((0x7C000 + y * 360)) count=1 conv=notrunc 2>/dev/null
    y=$((y + 1))
  done
  echo "$M-FB" > /dev/console
fi
echo "$M" > /tmp/marker
exec /sbin/init
EOF
chmod +x "$KEEP/init"

cat > "$KEEP/etc/inittab" <<'EOF'
ttyS1::respawn:/sbin/getty -L 115200 ttyS1 vt100
ttyAMA0::respawn:/sbin/getty -L 115200 ttyAMA0 vt100
::shutdown:/bin/umount -a -r
EOF
printf 'hawaii\n' > "$KEEP/etc/hostname"
printf 'root::0:0:root:/root:/bin/sh\n' > "$KEEP/etc/passwd"
printf 'root:!::0:99999:7:::\n' > "$KEEP/etc/shadow"

mknod -m 600 "$KEEP/dev/console" c 5 1
mknod -m 666 "$KEEP/dev/null" c 1 3
mknod -m 666 "$KEEP/dev/zero" c 1 5
mknod -m 660 "$KEEP/dev/mem" c 1 1
mknod -m 666 "$KEEP/dev/tty" c 5 0

(cd "$KEEP" && find . -print0 | cpio -0 -o -H newc 2>/dev/null | gzip -9 > "$OUT")
echo "initramfs: $OUT"
sha256sum "$OUT" "$BASE"
ls -lh "$OUT"
