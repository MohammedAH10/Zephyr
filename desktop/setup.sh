#!/usr/bin/env bash
# Zephyr desktop setup — installs the Tauri toolchain for Linux.
# Run once:  bash setup.sh
set -euo pipefail

echo "==> Zephyr desktop setup"

if ! command -v cargo >/dev/null 2>&1; then
  echo "==> Installing Rust (rustup, stable toolchain)..."
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable --profile minimal
  # shellcheck disable=SC1091
  source "$HOME/.cargo/env"
fi

if command -v apt-get >/dev/null 2>&1; then
  echo "==> Installing Tauri Linux system dependencies (needs sudo)..."
  sudo apt-get update
  sudo apt-get install -y \
    libwebkit2gtk-4.1-dev \
    build-essential \
    curl wget file \
    libxdo-dev \
    libssl-dev \
    libayatana-appindicator3-dev \
    librsvg2-dev
elif command -v dnf >/dev/null 2>&1; then
  echo "==> Installing Tauri Linux system dependencies (needs sudo)..."
  sudo dnf install -y gcc gcc-c++ make webkit2gtk4.1-devel openssl-devel curl wget file \
    libappindicator-gtk3-devel librsvg2-devel
elif command -v pacman >/dev/null 2>&1; then
  echo "==> Installing Tauri Linux system dependencies (needs sudo)..."
  sudo pacman -S --needed webkit2gtk-4.1 base-devel curl wget file \
    openssl appmenu-gtk-module libappindicator-gtk3 librsvg
fi

echo "==> Installing Tauri CLI (npm)..."
npm install

echo "==> Verifying toolchain..."
if ! command -v cargo >/dev/null 2>&1; then
  echo "ERROR: cargo still not on PATH. Open a new terminal or run: source ~/.cargo/env" >&2
  exit 1
fi
if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
  echo "ERROR: no C compiler found. Run: sudo apt-get install -y build-essential" >&2
  exit 1
fi
echo "    cargo: $("$HOME/.cargo/bin/cargo" --version 2>/dev/null || cargo --version)"
echo "    cc:    OK"

echo "==> Regenerating app icons (optional; keeps icon set complete)..."
npx tauri icon tools/gen_icon.py 2>/dev/null || true
if [ ! -f src-tauri/icons/icon.icns ]; then
  # tauri icon needs a PNG source; generate one if the script output is missing
  python3 tools/gen_icon.py
  npx tauri icon src-tauri/icons/icon.png || true
fi

echo ""
echo "==> Done. Run the app with:"
echo "      npm run tauri dev"
echo ""
echo "    Make sure the Zephyr backend venv exists at ../.venv — it is"
echo "    spawned automatically by the app (port 8000)."
