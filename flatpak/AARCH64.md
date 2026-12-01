# aarch64 Flatpak builds via qemu

This directory holds builds for x86_64 (default) and aarch64 (cross-compiled via qemu).

## Prerequisites

```sh
# qemu user-static with binfmt_misc
sudo apt install qemu-user-binfmt qemu-user-static  # or qemu-user on Debian 13
sudo mount -t binfmt_misc none /proc/sys/fs/binfmt_misc 2>/dev/null || true
sudo systemctl restart systemd-binfmt.service || sudo service binfmt-support restart
cat /proc/sys/fs/binfmt_misc/qemu-aarch64  # should exist
```

## Runtime installation

The luma remote name conflicts with flatpak's validation against other remotes.
If `flatpak install --arch=aarch64 luma ...` fails with "No remote refs found",
add luma to the user installation and copy its key:

```sh
flatpak remote-add --user --if-not-exists luma https://dl.simplyluma.com/repo/
sudo cp /var/lib/flatpak/repo/luma.trustedkeys.gpg ~/.local/share/flatpak/repo/luma.trustedkeys.gpg
flatpak --user remote-ls luma --arch=aarch64 --runtime | grep -E "Platform|Sdk"
```

Install aarch64 runtimes (use tmux so you can inspect):

```sh
tmux new-session -d -s aarch64-sdk "flatpak install -y --user --arch=aarch64 luma runtime/org.projectluma.Sdk/aarch64/44 2>&1 | tee /tmp/aarch64-sdk.log; exec bash"
tmux capture-pane -p -t aarch64-sdk | tail -30
# Also need Platform (usually already cached):
flatpak install -y --user --arch=aarch64 luma runtime/org.projectluma.Platform/aarch64/44
```

Verify:

```sh
flatpak list --all | grep aarch64
```

## Build

Juno is pure Python, no native deps. Spitch uses sherpa-onnx wheels which
have aarch64 variants (`manylinux2014_aarch64`).

Manifests:
- `io.github.kikaraage.Juno.json` / `.yaml` — x86_64 default
- `io.github.kikaraage.Juno-aarch64.json` / `.yaml` — aarch64, same sources
- `io.github.kikaraage.Spitch.json` — x86_64 wheels
- `io.github.kikaraage.Spitch-aarch64.json` — aarch64 wheels:
  - sherpa_onnx cp314 manylinux2014_aarch64 sha256 `5097d113...`
  - sherpa_onnx_core manylinux2014_aarch64 sha256 `6db4c9e7...`

Build with org.flatpak.Builder (x86_64 app but `--arch=aarch64` pulls aarch64 SDK):

```sh
# In tmux for inspectability:
tmux new-session -d -s juno-aarch64 "cd ~/repo/Juno && rm -rf .flatpak-builder/aarch64-build && flatpak run --filesystem=home org.flatpak.Builder --arch=aarch64 --force-clean --repo=/tmp/juno-aarch64-repo .flatpak-builder/aarch64-build flatpak/io.github.kikaraage.Juno-aarch64.json 2>&1 | tee /tmp/juno-aarch64.log; exec bash"
tmux capture-pane -p -t juno-aarch64 | tail -50
cat /tmp/juno-aarch64.log | tail -100

tmux new-session -d -s spitch-aarch64 "cd ~/repo/Spitch && rm -rf .flatpak-builder/aarch64-build && flatpak run --filesystem=home org.flatpak.Builder --arch=aarch64 --force-clean --repo=/tmp/spitch-aarch64-repo .flatpak-builder/aarch64-build flatpak/io.github.kikaraage.Spitch-aarch64.json 2>&1 | tee /tmp/spitch-aarch64.log; exec bash"
```

Or use the wrapper scripts:

```sh
./flatpak/build-aarch64.sh
```

## Bundle

```sh
flatpak build-bundle /tmp/juno-aarch64-repo juno-aarch64.flatpak io.github.kikaraage.Juno --arch=aarch64
flatpak build-bundle /tmp/spitch-aarch64-repo spitch-aarch64.flatpak io.github.kikaraage.Spitch --arch=aarch64
```

## Notes

- qemu aarch64 emulation is slow; builds take longer than native.
- binfmt_misc must stay mounted across reboots: enable `systemd-binfmt.service`.
- The Builder app downloads sources with network, but build commands run offline.
  Wheel hashes are pinned in the manifest.
