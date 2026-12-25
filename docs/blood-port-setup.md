# Blood port: host setup on Debian trixie

Fresh-install command list for building and running the Blood port of
Juno on Debian 13 (trixie), x86-64. Run as the user who will build;
only the `apt` lines need `sudo`.

## 1. System packages

```sh
sudo apt update
sudo apt install -y \
  git curl ca-certificates pkg-config \
  clang-19 lld-19 \
  libwayland-dev libxkbcommon-dev libxcb1-dev libxcb-randr0-dev \
  libfreetype-dev libharfbuzz-dev libfontconfig-dev \
  mesa-vulkan-drivers vulkan-tools
```

Why: Blood needs Clang 16+ (`clang-19`), and `pkg/ui` on Linux needs
the Wayland, XCB, xkbcommon, FreeType, HarfBuzz and Fontconfig headers
plus a Vulkan driver. `vulkan-tools` provides `vulkaninfo` to verify.

Verify:

```sh
clang-19 --version
pkg-config --modversion wayland-client xcb xkbcommon freetype2 harfbuzz fontconfig
vulkaninfo --summary   # must list a physical device
```

## 2. Blood toolchain

```sh
curl -fsSL -o /tmp/install-blood.sh https://raw.githubusercontent.com/anomalyco/blood/HEAD/tools/install/install.sh
sh /tmp/install-blood.sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version        # expect blood 0.0.22 or newer
```

Optional pin, recommended for reproducible builds:

```sh
blood toolchain default 0.0.22
```

## 3. wgpu-native v29 (window rendering only)

`blood test` and `blood check` work headless without it. Opening a
`pkg/ui` window on Linux needs wgpu-native v29. Install the official
prebuilt release so headers and library land at the paths
`pkg/ui/package.blood` expects (`/usr/local/include/webgpu`,
`/usr/local/lib/libwgpu_native.so`):

```sh
# download the linux-x86_64 v29 archive from the wgpu-native releases,
# then extract its include/ and lib/ under /usr/local (sudo),
# for example:
sudo tar -xzf wgpu-linux-x86_64-release.tar.xz -C /usr/local --strip-components=1
ls /usr/local/include/webgpu/webgpu.h /usr/local/lib/libwgpu_native.so
```

Alternative, user-local prefix (avoids `sudo`): extract under
`$HOME/.local/wgpu-native`, then point Blood at a Clang wrapper:

```sh
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/wgpu-cc" <<'EOF'
#!/bin/sh
prefix="$HOME/.local/wgpu-native"
exec clang-19 -DUI_LINUX_HAS_WGPU=1 -I"$prefix/include" -L"$prefix/lib" -Wl,-rpath,"$prefix/lib" "$@"
EOF
chmod +x "$HOME/.local/bin/wgpu-cc"
export BLOOD_CC="$HOME/.local/bin/wgpu-cc"
```

Without wgpu-native, `ui.run` returns `2` (window open failed). With
the wrapper, `UI_LINUX_HAS_WGPU=1` turns a missing header into a build
error instead of a silent headless fallback.

## 4. Build and run Juno

```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC=clang-19    # or the wgpu-cc wrapper from step 3
cd Juno
blood load .
blood test juno/
blood check juno/
blood lint juno/
blood build juno.main -o ./juno-blood
./juno-blood
```

Expected on a generic VM or container without a GPU or display:
`blood test`/`check`/`lint` pass; the GUI either opens a window or
exits `2`. Record the cause in `blood-port-state.md` (missing
wgpu-native, missing Vulkan device, or no Wayland/X11 display).

Live data needs a running systemd host: `systemctl` and `journalctl`
on PATH. `systemd-report` is optional (systemd 260+); fields that need
it stay empty and are labelled unavailable when it is absent.

Debian trixie ships systemd 257, which has no `systemd-report`. Do not
try to fix that with Homebrew: `brew install systemd` installs a
keg-only 263 that is never linked into `~/.linuxbrew/bin` precisely so
it cannot shadow the system `systemctl`/`journalctl`, and mixing two
systemds breaks the live manager reads Juno depends on. The port
therefore treats `systemd-report` as unavailable on trixie and derives
identity, health, units, and logs from `systemctl`/`journalctl` only.
