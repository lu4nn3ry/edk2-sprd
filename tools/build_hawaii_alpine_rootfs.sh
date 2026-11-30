#!/usr/bin/env bash
# Alpine 3.24 aarch64 minirootfs for the QEMU-only hawaii validation flow.
# This is an Alpine-only artifact. It is validation-only: it is never written
# to the phone and never becomes part of a flashable boot.img.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-/home/luan/unixnu/artifacts/sd-ubuntu/alpine-3244}
CACHE=${CACHE:-"$OUT/cache"}
ROOTFS_IMG=${ROOTFS_IMG:-"$OUT/alpine-rootfs.img"}
ROOTFS_SIZE=${ROOTFS_SIZE:-256M}
# Same PARTUUID as the Ubuntu validation rootfs so the forced kernel cmdline
# does not need to change between the two profiles.
ROOT_PTUUID=${ROOT_PTUUID:-b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31}
FS_UUID=${FS_UUID:-2c4d63bd-0c6a-4fa5-9f21-7b8de9a4c125}
PART_OFFSET=1048576

BASE_URL=https://dl-cdn.alpinelinux.org/alpine/v3.24/releases/aarch64/alpine-minirootfs-3.24.4-aarch64.tar.gz
BASE_FILE=alpine-minirootfs-3.24.4-aarch64.tar.gz
BASE_SHA=4b14c18f7e90a063b61462ea1462a5732c154bf6adad594974fe6487cd98a8de

command -v mkfs.ext4 >/dev/null || { echo "mkfs.ext4 missing" >&2; exit 1; }
command -v sgdisk >/dev/null || { echo "sgdisk missing" >&2; exit 1; }
mkdir -p "$OUT" "$CACHE"

BASE="$CACHE/$BASE_FILE"
if [ ! -f "$BASE" ] || ! echo "$BASE_SHA  $BASE" | sha256sum -c --status 2>/dev/null; then
  echo "downloading $BASE_FILE"
  curl -fsSL --max-time 300 -o "$BASE" "$BASE_URL"
fi
echo "$BASE_SHA  $BASE" | sha256sum -c -

WORK=$(mktemp -d "$CACHE/rootfs.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/root"
tar -xzf "$BASE" -C "$WORK/root"
R="$WORK/root"

mkdir -p "$R/etc/init.d" "$R/proc" "$R/sys" "$R/dev" "$R/run" "$R/tmp" "$R/media"

# BusyBox init: run the small rcS once, then keep a serial getty alive. This
# avoids Alpine's openrc network/service stack entirely; the only goal here is
# to prove that UEFI -> kernel -> a real Alpine userspace is reachable.
cat > "$R/etc/inittab" <<'EOF'
::sysinit:/etc/init.d/rcS
ttyAMA0::respawn:/sbin/getty -L 115200 ttyAMA0 vt100
::shutdown:/bin/umount -a -r
EOF

cat > "$R/etc/init.d/rcS" <<'EOF'
#!/bin/sh
/bin/mount -t proc proc /proc
/bin/mount -t sysfs sysfs /sys
/bin/mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
/bin/mkdir -p /dev/pts /dev/shm
/bin/mount -t devpts devpts /dev/pts 2>/dev/null || true
/bin/hostname hawaii
/bin/echo HAWAII-ALPINE-HANDOFF-OK > /dev/console
/bin/echo HAWAII-ALPINE-HANDOFF-OK
/bin/cat /etc/alpine-release
EOF
chmod +x "$R/etc/init.d/rcS"

printf 'hawaii\n' > "$R/etc/hostname"
cat > "$R/etc/hosts" <<'EOF'
127.0.0.1 localhost
127.0.1.1 hawaii
EOF
cat > "$R/etc/fstab" <<EOF
PARTUUID=$ROOT_PTUUID / ext4 defaults 0 1
EOF
printf 'ttyAMA0\n' > "$R/etc/securetty"

# Alpine's stock shadow locks root with '*'. A validation-only empty password
# is enough to let the serial getty reach "hawaii login:" without delaying the
# harness on a password prompt that nobody will answer.
python3 - "$R" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
shadow = root / 'etc/shadow'
lines = shadow.read_text().splitlines()
for i, line in enumerate(lines):
    if line.startswith('root:'):
        fields = line.split(':')
        fields[1] = ''
        lines[i] = ':'.join(fields)
shadow.write_text('\n'.join(lines) + '\n')
PY

rm -f "$ROOTFS_IMG"
truncate -s "$ROOTFS_SIZE" "$ROOTFS_IMG"
TOTAL_SECTORS=$(( $(stat -c %s "$ROOTFS_IMG") / 512 ))
END_SECTOR=$(( TOTAL_SECTORS - 2049 ))
PART_BLOCKS=$(( (END_SECTOR - 2048 + 1) / 8 ))
sgdisk --zap-all "$ROOTFS_IMG" >/dev/null
sgdisk -n "1:2048:$END_SECTOR" -t 1:8300 -u "1:$ROOT_PTUUID" -c 1:hawaii-alpine \
  "$ROOTFS_IMG" >/dev/null
mkfs.ext4 -q -F -L hawaii-alpine -U "$FS_UUID" -b 4096 -E "offset=$PART_OFFSET" \
  -d "$R" "$ROOTFS_IMG" "$PART_BLOCKS"

echo "alpine rootfs: $ROOTFS_IMG (PARTUUID=$ROOT_PTUUID)"
sha256sum "$ROOTFS_IMG" "$BASE"
