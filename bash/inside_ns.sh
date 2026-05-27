#!/usr/bin/env bash

set -euo pipefail

CONTAINER_DIR="${CONTAINER_DIR:-/opt/container}"
ROOTFS_DIR="${ROOTFS_DIR:-${CONTAINER_DIR}/rootfs}"


[ -d "$ROOTFS_DIR" ]    || echo "ROOTFS_DIR no existe: $ROOTFS_DIR (¿ejecutaste setup.sh?)"
[ -d "$CONTAINER_DIR" ] || echo "CONTAINER_DIR no existe: $CONTAINER_DIR"

command -v mount >/dev/null 2>&1 || echo "el comando 'mount' no está disponible"
command -v mknod >/dev/null 2>&1 || echo "el comando 'mknod' no está disponible"


is_mounted() {
  local target
  target="$(readlink -f -- "$1" 2>/dev/null || printf '%s' "$1")"
  grep -q " $target " /proc/self/mountinfo
}

mount_once() {
  local target="$1"; shift
  if is_mounted "$target"; then
    echo "ya montado, se omite: $target"
    return 0
  fi
  echo "montando: $target"
  mount "$@"
}

make_node() {
  local path="$1" mode="$2" type="$3" major="$4" minor="$5"
  if [ -e "$path" ]; then
    return 0
  fi
  command mknod -m "$mode" "$path" "$type" "$major" "$minor"
}



safe_chroot(){
     cd "$ROOTFS_DIR"
     mkdir -p .oldroot
     pivot_root . .oldroot
     cd /
}


mount --make-rslave /

if is_mounted "$ROOTFS_DIR"; then
  echo "rootfs ya está bind-montado, se omite"
else
  echo "bind del rootfs: $ROOTFS_DIR"
  mount --rbind "$ROOTFS_DIR" "$ROOTFS_DIR"
fi

mount --make-private "$ROOTFS_DIR"

mkdir -p "$ROOTFS_DIR/proc"
mount_once "$ROOTFS_DIR/proc" -t proc proc "$ROOTFS_DIR/proc"

mount_once "$ROOTFS_DIR/dev" \
  -t tmpfs -o nosuid,strictatime,mode=0755,size=65536k tmpfs "$ROOTFS_DIR/dev"

make_node "$ROOTFS_DIR/dev/null"    666 c 1 3
make_node "$ROOTFS_DIR/dev/zero"    666 c 1 5
make_node "$ROOTFS_DIR/dev/full"    666 c 1 7
make_node "$ROOTFS_DIR/dev/random"  666 c 1 8
make_node "$ROOTFS_DIR/dev/urandom" 666 c 1 9
make_node "$ROOTFS_DIR/dev/tty"     666 c 5 0

chown root:root "$ROOTFS_DIR/dev/"{null,zero,full,random,urandom,tty}

ln -sf /proc/self/fd   "$ROOTFS_DIR/dev/fd"
ln -sf /proc/self/fd/0 "$ROOTFS_DIR/dev/stdin"
ln -sf /proc/self/fd/1 "$ROOTFS_DIR/dev/stdout"
ln -sf /proc/self/fd/2 "$ROOTFS_DIR/dev/stderr"
ln -sf /proc/kcore     "$ROOTFS_DIR/dev/core"


mkdir -p "$ROOTFS_DIR/dev/pts"
mount_once "$ROOTFS_DIR/dev/pts" \
  -t devpts -o newinstance,ptmxmode=0666,mode=0620 devpts "$ROOTFS_DIR/dev/pts"

ln -sf /dev/pts/ptmx "$ROOTFS_DIR/dev/ptmx"

mkdir -p "$ROOTFS_DIR/dev/mqueue"
mount_once "$ROOTFS_DIR/dev/mqueue" \
  -t mqueue -o nosuid,nodev,noexec mqueue "$ROOTFS_DIR/dev/mqueue"

mkdir -p "$ROOTFS_DIR/dev/shm"
mount_once "$ROOTFS_DIR/dev/shm" \
  -t tmpfs -o nosuid,nodev,noexec,mode=1777,size=67108864 tmpfs "$ROOTFS_DIR/dev/shm"


mkdir -p "$ROOTFS_DIR/sys"
mount_once "$ROOTFS_DIR/sys" \
  -t sysfs -o ro,nosuid,nodev,noexec sysfs "$ROOTFS_DIR/sys"

mkdir -p "$ROOTFS_DIR/sys/fs/cgroup"
mount_once "$ROOTFS_DIR/sys/fs/cgroup" \
  -t cgroup2 -o ro,nosuid,nodev,noexec cgroup2 "$ROOTFS_DIR/sys/fs/cgroup"

safe_chroot

#/.oldroot/usr/bin/mount --make-rslave /
#/.oldroot/usr/bin/umount -l /.oldroot
#rmdir /.oldroot

hostname "$(cat /etc/hostname)"
echo "configuración del namespace completada"

exec /bin/sh -c "mount --make-rslave / && umount -l .oldroot && rmdir .oldroot &&
exec env -i \
  HOME=/root \
  TERM="${TERM:-xterm}" \
  PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  /bin/sh
"
