#!/usr/bin/env bash
# Build an Ubuntu Base 24.04 arm64 rootfs image for the QEMU-only hawaii
# validation flow. This is validation-only: it is never written to the phone
# and never becomes part of a flashable boot.img.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-/tmp/opencode/hawaii-qemu-out}
CACHE=${CACHE:-/tmp/opencode/hawaii-ubuntu-cache}
ROOTFS_IMG=${ROOTFS_IMG:-"$OUT/ubuntu-rootfs.img"}
ROOTFS_SIZE=${ROOTFS_SIZE:-1G}
# Stable GPT PARTUUID so the kernel cmdline does not depend on virtio disk
# enumeration order (the ESP/rootfs disks are discovered in reverse order).
ROOT_PTUUID=${ROOT_PTUUID:-b7a9c1de-4f2a-4a1b-9a55-6d0a7f2e8c31}
FS_UUID=${FS_UUID:-f4e8d6d6-4ac4-4e1f-8f78-fdd485e47283}
PART_OFFSET=1048576

BASE_URL=https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-arm64.tar.gz
BASE_FILE=ubuntu-base-24.04.5-base-arm64.tar.gz
BASE_SHA=a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2

# Pinned arm64 packages. Ubuntu Base does not ship the systemd init binary,
# only libsystemd0, so these are extracted into the same tree. The versions
# match the libsystemd0 in the pinned base tarball (255.4-1ubuntu8.17 → .19).
PACKAGE_SPECS=(
  libapparmor1=4.0.1really4.0.1-0ubuntu0.24.04.9
  libargon2-1=0~20190702+dfsg-4build1
  libcryptsetup12=2:2.7.0-1ubuntu4.2
  libdevmapper1.02.1=2:1.02.185-3ubuntu3.2
  libfdisk1=2.39.3-9ubuntu6.6
  libjson-c5=0.17-1build1
  libkmod2=31+20240202-2ubuntu7.2
  libsystemd-shared=255.4-1ubuntu8.19
  libsystemd0=255.4-1ubuntu8.19
  libudev1=255.4-1ubuntu8.19
  systemd-dev=255.4-1ubuntu8.19
  systemd-sysv=255.4-1ubuntu8.19
  systemd=255.4-1ubuntu8.19
)

MANIFEST=$(cat <<'EOF'
4af41833a547112a434bf5f9f83ca9607f8b1cd981197e5b2b14e5bf4c58b820  libapparmor1_4.0.1really4.0.1-0ubuntu0.24.04.9_arm64.deb
3914bb94008149aae3874d14185f9a2e0e3a87cdb284702a85818fd6c33b8685  libargon2-1_0~20190702+dfsg-4build1_arm64.deb
b54d9a76910dbe14699ec2b351e676437b9632fb801e11eea52ee8089b90fac2  libcryptsetup12_2%3a2.7.0-1ubuntu4.2_arm64.deb
fb2c1c7f78fac39eb3191cfd30093d57a8ce2ae6b0942972f117706877f17d92  libdevmapper1.02.1_2%3a1.02.185-3ubuntu3.2_arm64.deb
fd7049da4fd0eb7ca57cfa3562c2170a67d8bfcab01cbfd0a1855a124b419730  libfdisk1_2.39.3-9ubuntu6.6_arm64.deb
959fbcbc05817cdf9191b73d8d78ac0b8919559c4c3b4e9d0bbf157b39716652  libjson-c5_0.17-1build1_arm64.deb
c7d5bb0969bb3ddbdf7a169657378d13fb6fef91f2f17bc219f36ba63cef1bbd  libkmod2_31+20240202-2ubuntu7.2_arm64.deb
92cd24909f28d7351b43a6dc82cdb79f4aafa100f9f18a70dc6ec1a1cf242b3f  libsystemd-shared_255.4-1ubuntu8.19_arm64.deb
e31335e465b7663df4f50c1b639bfff01a704ab2a030a25169be9ba2f05f4780  libsystemd0_255.4-1ubuntu8.19_arm64.deb
538a9a233ac8b6355d9c4fa103e4dc5d00da08a96c61a5705f16e8ca4ac02410  libudev1_255.4-1ubuntu8.19_arm64.deb
f476e942684b1dc5a17ddfc5f375047bcdfe50f9ef57a43dcd74a18c93906622  systemd-dev_255.4-1ubuntu8.19_all.deb
7b0d3aa177273c482aa1f3fa7b04c46cd37e825265feb0b62df8eb130b9947b5  systemd-sysv_255.4-1ubuntu8.19_arm64.deb
b4ef745720b1612e20d9f9a80548605bca248383f33dc5a86a8a9326f4e33fdd  systemd_255.4-1ubuntu8.19_arm64.deb
EOF
)

command -v mkfs.ext4 >/dev/null || { echo "mkfs.ext4 missing" >&2; exit 1; }
command -v sgdisk >/dev/null || { echo "sgdisk missing" >&2; exit 1; }
command -v dpkg-deb >/dev/null || { echo "dpkg-deb missing" >&2; exit 1; }
mkdir -p "$OUT" "$CACHE" "$CACHE/archives" "$CACHE/apt/lists/partial"
: > "$CACHE/apt/status"

BASE="$CACHE/$BASE_FILE"
if [ ! -f "$BASE" ] || ! echo "$BASE_SHA  $BASE" | (cd "$CACHE" && sha256sum -c --status); then
  echo "downloading $BASE_FILE"
  curl -fsSL --max-time 300 -o "$BASE" "$BASE_URL"
fi
echo "$BASE_SHA  $BASE" | (cd "$CACHE" && sha256sum -c -)

if ! (cd "$CACHE/archives" && printf '%s\n' "$MANIFEST" | sha256sum -c --status 2>/dev/null); then
  echo "downloading pinned arm64 systemd packages"
  cat > "$CACHE/apt/sources.list" <<'EOF'
deb [arch=arm64 trusted=yes] http://ports.ubuntu.com/ubuntu-ports noble main universe
deb [arch=arm64 trusted=yes] http://ports.ubuntu.com/ubuntu-ports noble-updates main universe
deb [arch=arm64 trusted=yes] http://ports.ubuntu.com/ubuntu-ports noble-security main universe
EOF
  : > "$CACHE/apt/status"
  APT_OPTS=(
    -o Dir::Etc::sourcelist="$CACHE/apt/sources.list"
    -o Dir::Etc::sourceparts=/dev/null
    -o Dir::State::lists="$CACHE/apt/lists"
    -o Dir::State::status="$CACHE/apt/status"
    -o APT::Architecture=arm64
    -o APT::Architectures=arm64
  )
  apt-get "${APT_OPTS[@]}" update >/dev/null
  (cd "$CACHE/archives" && apt-get "${APT_OPTS[@]}" download "${PACKAGE_SPECS[@]}" >/dev/null)
fi
(cd "$CACHE/archives" && printf '%s\n' "$MANIFEST" | sha256sum -c -) >/dev/null

WORK=$(mktemp -d /tmp/opencode/hawaii-ubuntu-rootfs.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/root"
tar -xzf "$BASE" -C "$WORK/root"
while read -r _sha file; do
  dpkg-deb -x "$CACHE/archives/$file" "$WORK/root"
done <<< "$MANIFEST"

R="$WORK/root"
mkdir -p "$R/etc/systemd/system/getty.target.wants" \
         "$R/etc/systemd/system/multi-user.target.wants" \
         "$R/lib/systemd" "$R/proc" "$R/sys" "$R/dev" "$R/run" "$R/tmp"

# Ubuntu Base keeps /lib as a real directory, while systemd-sysv installs
# /sbin/init -> ../lib/systemd/systemd. Point both at the real binary so the
# kernel's init= path resolves (otherwise: Requested init failed, error -2).
ln -sfn /usr/lib/systemd/systemd "$R/lib/systemd/systemd"
ln -sfn /usr/lib/systemd/systemd "$R/usr/sbin/init"
# systemd's ELF interpreter is /lib/ld-linux-aarch64.so.1, but Ubuntu Base
# keeps the loader only in /usr/lib/aarch64-linux-gnu. Without this link,
# execve("/sbin/init") fails with ENOENT even when the binary is present.
ln -sfn /usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1 \
  "$R/lib/ld-linux-aarch64.so.1"
printf 'hawaii\n' > "$R/etc/hostname"
cat > "$R/etc/hosts" <<'EOF'
127.0.0.1 localhost
127.0.1.1 hawaii
EOF
cat > "$R/etc/fstab" <<EOF
PARTUUID=$ROOT_PTUUID / ext4 defaults 0 1
EOF
printf 'ttyAMA0\n' >> "$R/etc/securetty"
ln -sfn /usr/lib/systemd/system/multi-user.target "$R/etc/systemd/system/default.target"

# Ubuntu Base has no udev, so dev-ttyAMA0.device is never synthesised and the
# stock serial-getty@.service waits 90 s and fails. Use a device-independent
# getty for this validation rootfs.
cat > "$R/etc/systemd/system/hawaii-serial-getty.service" <<'EOF'
[Unit]
Description=Serial Getty on ttyAMA0 (no udev)
After=systemd-user-sessions.service getty-pre.target
Before=getty.target
IgnoreOnIsolate=yes

[Service]
ExecStart=-/sbin/agetty -o '-p -- \\u' --keep-baud 115200,57600,38400,9600 - $TERM
Type=idle
Restart=always
UtmpIdentifier=ttyAMA0
StandardInput=tty
StandardOutput=tty
TTYPath=/dev/ttyAMA0
TTYReset=yes
TTYVHangup=yes
SendSIGHUP=yes

[Install]
WantedBy=getty.target
EOF
ln -sfn /etc/systemd/system/hawaii-serial-getty.service \
  "$R/etc/systemd/system/getty.target.wants/hawaii-serial-getty.service"

cat > "$R/etc/systemd/system/hawaii-handoff.service" <<'EOF'
[Unit]
Description=HAWAII Ubuntu handoff marker
After=basic.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'echo HAWAII-UBUNTU-HANDOFF-OK > /dev/console; echo HAWAII-UBUNTU-HANDOFF-OK'

[Install]
WantedBy=multi-user.target
EOF
ln -sfn /etc/systemd/system/hawaii-handoff.service \
  "$R/etc/systemd/system/multi-user.target.wants/hawaii-handoff.service"

python3 - "$R" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
shadow = root / 'etc/shadow'
lines = shadow.read_text().splitlines()
hash6 = '$6$hawaiiroot$9xGo2IM5hvUBIHdaDg488O1kkxf.rwennO0bpv3pbbFs3Ku0Tb542UgkmZl54O6Qt/qeUDUKhbHOop4P3u8bh1'
for i, line in enumerate(lines):
    if line.startswith('root:'):
        fields = line.split(':')
        fields[1] = hash6
        lines[i] = ':'.join(fields)
shadow.write_text('\n'.join(lines) + '\n')
PY
chmod 000 "$R/etc/shadow"

# ext4 and GPT are built into the validation kernel; no initramfs is needed
# for this gate. Put the filesystem in a GPT partition with a fixed PARTUUID
# because virtio disk enumeration is not stable across QEMU device ordering.
rm -f "$ROOTFS_IMG"
truncate -s "$ROOTFS_SIZE" "$ROOTFS_IMG"
TOTAL_SECTORS=$(( $(stat -c %s "$ROOTFS_IMG") / 512 ))
# Leave 1 MiB before and 1 MiB after the partition. Pass the partition size
# explicitly to mkfs.ext4: -E offset alone sizes the filesystem to the end of
# the image and overruns the GPT partition.
END_SECTOR=$(( TOTAL_SECTORS - 2049 ))
PART_BLOCKS=$(( (END_SECTOR - 2048 + 1) / 8 ))   # 512 B sectors / 4096 B blocks
sgdisk --zap-all "$ROOTFS_IMG" >/dev/null
sgdisk -n "1:2048:$END_SECTOR" -t 1:8300 -u "1:$ROOT_PTUUID" -c 1:hawaii-ubuntu \
  "$ROOTFS_IMG" >/dev/null
mkfs.ext4 -q -F -L hawaii-ubuntu -U "$FS_UUID" -b 4096 -E "offset=$PART_OFFSET" \
  -d "$R" "$ROOTFS_IMG" "$PART_BLOCKS"

echo "rootfs: $ROOTFS_IMG (PARTUUID=$ROOT_PTUUID)"
sha256sum "$ROOTFS_IMG" "$BASE"
