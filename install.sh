#!/usr/bin/env bash
# Installs the Full PC MCP desktop app on a Mac with Apple Silicon or on Linux (x64 or arm64), from the latest release.
# Paste into a terminal:
#
#     curl -fsSL https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.sh | bash
#     wget -qO- https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.sh | bash     (no curl)
#
# Options (after "bash -s --" when piped):  --no-launch   don't start Full PC MCP at the end
#                                            --version v1.1.0   install that release instead of the latest
# The app's setup wizard then installs everything else (Python packages, models, Ollama, Claude Code).
set -euo pipefail

REPO=kffod/jarvis-mcp-full-pc
TMP=""
MOUNT=""

step() { printf '\n==> %s\n' "$*"; }
die() { printf '\nError: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

cleanup() {
  if [ -n "$MOUNT" ]; then hdiutil detach "$MOUNT" -quiet >/dev/null 2>&1 || true; fi
  if [ -n "$TMP" ]; then rm -rf "$TMP"; fi
}

# fetch URL FILE ("-" = standard output)
fetch() {
  if have curl; then curl -fsSL --retry 3 -o "$2" "$1"
  elif have wget; then wget -q --tries=3 -O "$2" "$1"
  else die "This needs curl or wget. Install one of them (e.g. sudo apt install curl) and run the command again."
  fi
}

sha256() {
  if have sha256sum; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

# download NAME from the release into $TMP and check it against the release's SHA256SUMS.txt
download() {
  local name=$1 expected actual
  step "Downloading $name"
  fetch "$BASE/$name" "$TMP/$name" ||
    die "Could not download $name from release $TAG. Check your internet connection. Installers exist from v1.1.0 on."
  if [ ! -f "$TMP/SHA256SUMS.txt" ]; then
    fetch "$BASE/SHA256SUMS.txt" "$TMP/SHA256SUMS.txt" || die "Could not download SHA256SUMS.txt from release $TAG."
  fi
  expected=$(awk -v n="$name" '$2 == n || $2 == "*" n { print $1 }' "$TMP/SHA256SUMS.txt")
  [ -n "$expected" ] || die "$name is not listed in SHA256SUMS.txt of release $TAG."
  actual=$(sha256 "$TMP/$name")
  [ "$actual" = "$expected" ] || die "$name is damaged (checksum mismatch). Run the command again."
  echo "Checksum OK"
}

# The release's name for a file: "Full-PC-MCP-..." from v1.4.0 on, "Jarvis-..." / "jarvis_..." before (for --version)
asset() {
  [ -f "$TMP/SHA256SUMS.txt" ] || fetch "$BASE/SHA256SUMS.txt" "$TMP/SHA256SUMS.txt" 2>/dev/null || true
  if [ -f "$TMP/SHA256SUMS.txt" ] && awk -v n="$1" '$2 == n || $2 == "*" n { f = 1 } END { exit !f }' "$TMP/SHA256SUMS.txt"; then
    printf '%s' "$1"
  else
    printf '%s' "$2"
  fi
}

latest_tag() {
  local json tag
  json=$(fetch "https://api.github.com/repos/$REPO/releases/latest" -) ||
    die "Could not reach GitHub to find the latest release. Check your internet connection, or pass --version v1.1.0."
  tag=$(printf '%s' "$json" | grep -o '"tag_name": *"[^"]*"' | sed -n '1s/.*"\([^"]*\)"$/\1/p' || true)
  [ -n "$tag" ] || die "Could not read the latest release from GitHub (rate limit?). Try again later, or pass --version v1.1.0."
  printf '%s' "$tag"
}

start_detached() {
  nohup "$@" >/dev/null 2>&1 &
}

install_mac() {
  # uname says x86_64 under Rosetta even on Apple Silicon
  if [ "$(uname -m)" != arm64 ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" != 1 ]; then
    die "Jarvis needs a Mac with Apple Silicon (M1 or newer). Intel Macs are not supported: PyTorch no longer makes builds for them."
  fi
  local name dest=/Applications
  name=$(asset "Full-PC-MCP-$VER-mac-arm64.dmg" "Jarvis-$VER-mac-arm64.dmg")
  download "$name"
  [ -w "$dest" ] || { dest="$HOME/Applications"; mkdir -p "$dest"; }

  if pgrep -x Jarvis >/dev/null 2>&1; then
    step "Closing the running Jarvis"
    osascript -e 'tell application "Jarvis" to quit' >/dev/null 2>&1 || true
    sleep 3
  fi
  step "Installing Jarvis.app to $dest"
  MOUNT="$TMP/mnt"
  mkdir -p "$MOUNT"
  hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$MOUNT" "$TMP/$name" >/dev/null ||
    die "Could not open $name."
  [ -d "$MOUNT/Jarvis.app" ] || die "Jarvis.app is not in $name."
  rm -rf "$dest/Jarvis.app"
  ditto "$MOUNT/Jarvis.app" "$dest/Jarvis.app" || die "Could not copy Jarvis.app to $dest."
  hdiutil detach "$MOUNT" -quiet || true
  MOUNT=""
  # the app is not notarized: without this, a browser-downloaded copy would be blocked by Gatekeeper
  xattr -dr com.apple.quarantine "$dest/Jarvis.app" 2>/dev/null || true
  APP="$dest/Jarvis.app"
}

can_sudo() {
  [ "$(id -u)" = 0 ] && return 0
  have sudo || return 1
  sudo -n true 2>/dev/null && return 0
  echo "Installing the .deb package needs your password (sudo)."
  sudo -v
}

install_deb() {
  local name sudo=""
  name=$(asset "full-pc-mcp_${VER}_$1.deb" "jarvis_${VER}_$1.deb")
  [ "$(id -u)" = 0 ] || sudo=sudo
  download "$name"
  chmod 755 "$TMP"; chmod 644 "$TMP/$name"  # apt reads the file as its own user
  step "Installing $name (this also installs libportaudio2 and the other packages it needs)"
  $sudo apt-get update </dev/null || echo "apt-get update had problems; trying the install anyway"
  $sudo apt-get install -y "$TMP/$name" </dev/null || die "apt-get could not install $name. See the messages above."
  APP=/usr/bin/jarvis
  [ -x "$APP" ] || APP=/opt/Jarvis/jarvis
}

install_appimage() {
  local name dir="$HOME/Applications" icon="$HOME/.local/share/icons/jarvis.png"
  name=$(asset "Full-PC-MCP-$VER-linux-$1.AppImage" "Jarvis-$VER-linux-$1.AppImage")
  download "$name"
  mkdir -p "$dir" "$HOME/.local/share/applications" "$(dirname "$icon")"
  # copy next to the target, then rename: replaces the file even while an older Full PC MCP is running from it
  cp "$TMP/$name" "$dir/.Jarvis.AppImage.new"
  chmod +x "$dir/.Jarvis.AppImage.new"
  mv -f "$dir/.Jarvis.AppImage.new" "$dir/Jarvis.AppImage"
  APP="$dir/Jarvis.AppImage"
  if fetch "https://raw.githubusercontent.com/$REPO/$TAG/full-pc-mcp-app/icon.png" "$TMP/icon.png" 2>/dev/null ||
     fetch "https://raw.githubusercontent.com/$REPO/$TAG/jarvis-app/icon.png" "$TMP/icon.png" 2>/dev/null; then  # releases up to 1.2.0
    mv -f "$TMP/icon.png" "$icon"
  fi
  cat > "$HOME/.local/share/applications/jarvis.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Jarvis
Comment=Voice assistant that controls your computer
Exec="$APP"
Icon=$icon
Terminal=false
Categories=Utility;
StartupWMClass=Jarvis
EOF
  if have update-desktop-database; then update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true; fi
  echo "Installed to $APP, with a menu entry"
  local libs
  libs=$(PATH="$PATH:/sbin:/usr/sbin" ldconfig -p 2>/dev/null || true)
  if [[ $libs != *libportaudio.so.2* ]]; then
    printf '\nNote: the microphone needs PortAudio, which is not installed. Install it with one of these:\n'
    echo "  sudo apt install libportaudio2     (Ubuntu, Debian)"
    echo "  sudo dnf install portaudio         (Fedora)"
    echo "  sudo pacman -S portaudio           (Arch)"
    echo "The setup wizard can also install it for you."
  fi
}

install_linux() {
  local deb_arch ai_arch
  case "$(uname -m)" in
    x86_64 | amd64) deb_arch=amd64; ai_arch=x86_64 ;;
    aarch64 | arm64) deb_arch=arm64; ai_arch=arm64 ;;
    *) die "Jarvis runs on x86_64 and arm64 (aarch64) computers, not on $(uname -m)." ;;
  esac
  if have apt-get && have dpkg && can_sudo; then
    install_deb "$deb_arch"
  else
    echo "Can't install with apt and sudo here: installing the AppImage for your user instead."
    install_appimage "$ai_arch"
  fi
}

# mac_tag TAG: that release, or v1.5.0 if it has no Mac installer (1.6.0 to 1.9.0 have none)
mac_tag() {
  local sums="$TMP/latest-sums.txt" tag=$1
  if fetch "https://github.com/$REPO/releases/download/$tag/SHA256SUMS.txt" "$sums" 2>/dev/null && ! grep -q 'mac-arm64\.dmg' "$sums"; then tag=v1.5.0; fi
  rm -f "$sums"
  printf '%s' "$tag"
}

main() {
  local launch=1
  TAG=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --no-launch) launch=0 ;;
      --version) [ $# -ge 2 ] || die "--version needs a release tag, e.g. --version v1.1.0"; TAG=$2; shift ;;
      --version=*) TAG=${1#*=} ;;
      -h | --help) echo "Usage: install.sh [--no-launch] [--version v1.1.0]"; exit 0 ;;
      *) die "Unknown option: $1 (use --no-launch or --version <tag>)" ;;
    esac
    shift
  done

  TMP=$(mktemp -d)
  trap cleanup EXIT
  if [ -z "$TAG" ]; then
    TAG=$(latest_tag)
    if [ "$(uname -s)" = Darwin ]; then TAG=$(mac_tag "$TAG"); fi
  fi
  case "$TAG" in v*) ;; *) TAG="v$TAG" ;; esac
  VER=${TAG#v}
  BASE="https://github.com/$REPO/releases/download/$TAG"
  APP=""
  step "Installing Jarvis $TAG"

  case "$(uname -s)" in
    Darwin) install_mac ;;
    Linux) install_linux ;;
    *) die "This installer is for macOS and Linux. On Windows, download Full-PC-MCP-Setup-$VER.exe from https://github.com/$REPO/releases" ;;
  esac

  step "Jarvis $VER is installed"
  echo "The setup wizard opens on first start and installs the rest (Python packages, speech models, and Ollama or Claude Code if you choose them)."
  if [ "$launch" = 0 ]; then
    echo "Start it from your applications menu when you're ready."
  elif [ "$(uname -s)" = Darwin ]; then
    open "$APP" || echo "Start Jarvis from Applications."
  elif [ "$(id -u)" = 0 ]; then
    echo "Start Jarvis as your normal user (not root) from the applications menu."
  elif [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    echo "No desktop session found. Start Jarvis from your applications menu after you log in to the desktop."
  else
    start_detached "$APP"
    echo "Starting Jarvis..."
  fi
}

main "$@"
