#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== Juno aarch64 flatpak build (qemu via binfmt_misc) ==="
echo "Host arch: $(uname -m)"
echo "qemu-aarch64: $(qemu-aarch64 --version 2>&1 | head -1)"
if [ -f /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
  echo "binfmt_misc qemu-aarch64: enabled"
else
  echo "binfmt_misc qemu-aarch64: NOT enabled"
  echo "Run: sudo mount -t binfmt_misc none /proc/sys/fs/binfmt_misc && sudo systemctl restart systemd-binfmt"
  exit 1
fi

MANIFEST="flatpak/io.github.kikaraage.Juno-aarch64.json"
BUILD_DIR="${1:-.flatpak-builder/aarch64-build}"
REPO_DIR="${2:-/tmp/juno-flatpak-aarch64/repo}"

echo "Manifest: $MANIFEST"
echo "Build dir: $BUILD_DIR"
echo "Repo dir: $REPO_DIR"

mkdir -p "$REPO_DIR"

echo "Checking aarch64 runtimes..."
if ! flatpak list --user --arch=aarch64 --runtime 2>/dev/null | grep -q "org.projectluma.Platform.*aarch64"; then
  echo "Installing aarch64 Platform + GL..."
  flatpak install -y --user --arch=aarch64 luma runtime/org.projectluma.Platform/aarch64/44 || \
  flatpak install -y --user --arch=aarch64 luma org.projectluma.Platform//44
fi
if ! flatpak list --user --arch=aarch64 --runtime 2>/dev/null | grep -q "org.projectluma.Sdk"; then
  echo "Installing aarch64 SDK..."
  flatpak install -y --user --arch=aarch64 luma runtime/org.projectluma.Sdk/aarch64/44
fi

echo "Building for aarch64 via qemu..."
rm -rf "$BUILD_DIR"
flatpak run --filesystem=home org.flatpak.Builder \
  --arch=aarch64 \
  --force-clean \
  --repo="$REPO_DIR" \
  "$BUILD_DIR" "$MANIFEST" 2>&1 | tee /tmp/juno-aarch64-build.log

echo "Build complete. Log: /tmp/juno-aarch64-build.log"
echo "To bundle:"
echo "  flatpak build-bundle $REPO_DIR juno-aarch64.flatpak io.github.kikaraage.Juno --arch=aarch64"
echo "To inspect: tmux capture-pane -p -t juno-aarch64 || cat /tmp/juno-aarch64-build.log"
