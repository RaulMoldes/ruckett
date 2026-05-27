#!/usr/bin/env bash

set -euo pipefail

CONTAINER_DIR=/opt/container
ROOTFS_DIR="${CONTAINER_DIR}/rootfs"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

crane version >/dev/null || {
  echo "crane no está instalado"
  exit 1
}


mkdir -p "$ROOTFS_DIR"

if [ -e "$ROOTFS_DIR/etc/os-release" ]; then
  echo "[=] Rootfs ya existe, omitiendo descarga"
else
  echo "[+] Descargando Alpine rootfs..."
  crane export alpine:3 - | sudo tar -xC "$ROOTFS_DIR"
fi

echo "[+] Configurando hostname..."
sudo tee "$ROOTFS_DIR/etc/hostname" >/dev/null <<EOF
container-2
EOF

echo "[+] Configurando hosts..."
sudo tee "$ROOTFS_DIR/etc/hosts" >/dev/null <<EOF
127.0.0.1 localhost container-2
::1 localhost ip6-localhost ip6-loopback
EOF

echo "[+] Configurando DNS..."
sudo cp /etc/resolv.conf "$ROOTFS_DIR/etc/resolv.conf"

echo "[+] Rootfs listo en $ROOTFS_DIR"


echo "[+] Creando namespace y aplicando configuración interna. Usa exit para salir"
export CONTAINER_DIR ROOTFS_DIR


sudo --preserve-env=CONTAINER_DIR,ROOTFS_DIR \
  unshare --mount --pid --fork --ipc --cgroup --uts --net --time \
  bash -c "'$SCRIPT_DIR/inside_ns.sh'"

