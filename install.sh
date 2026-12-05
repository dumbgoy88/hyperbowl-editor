#!/usr/bin/env bash
# HyperBowl for Linux, one command:  ./install.sh
#
# Downloads the original HyperBowl Arcade Edition CD image from the Internet Archive and Raymonf's
# DRM-free executable from GitHub (both checked against known SHA-256 hashes), installs the game into
# its own Wine folder, and adds "HyperBowl" and "HyperBowl Editor" to your app menu.
# Nothing from the game is stored in this repository.
#
# Options:
#   --dir DIR      where to install the game        (default: ~/Games/Hyperbowl)
#   --iso FILE     use a CD image you already have   (skips the 600 MB download)
#   --keep-iso     keep the downloaded image after extracting it
#   --no-editor    don't set up the editor
#   --yes          don't ask questions (accept defaults)
set -euo pipefail

ISO_URL="https://archive.org/download/hyperbowl-arcade-edition/Hyperbowl%20Arcade%20Edition%20CD-ROM.iso"
ISO_SHA256="e0f8cdc85e0634ec5af50c8d743ed93c8f7dfd2a0a9412e0f380226ef63973b7"
EXE_URL="https://raw.githubusercontent.com/Raymonf/HyperBowl-unpacked/master/Hyperbowl_unpacked.exe"
EXE_SHA256="7f431491233264250936897540e0b15ab15e9a209d03eb9e7a9758dfea8aa51a"

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
game_root="$HOME/Games/Hyperbowl"
iso=""
keep_iso=""
editor=1
assume_yes=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dir) game_root="$2"; shift 2 ;;
        --iso) iso="$(realpath -- "$2")"; shift 2 ;;
        --keep-iso) keep_iso=1; shift ;;
        --no-editor) editor=""; shift ;;
        --yes|-y) assume_yes=1; shift ;;
        -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) printf 'Unknown option: %s (try --help)\n' "$1" >&2; exit 2 ;;
    esac
done

bold=$'\e[1m'; green=$'\e[32m'; yellow=$'\e[33m'; red=$'\e[31m'; reset=$'\e[0m'
step() { printf '\n%s==> %s%s\n' "$bold" "$*" "$reset"; }
ok()   { printf '%s  ✓ %s%s\n' "$green" "$*" "$reset"; }
warn() { printf '%s  ! %s%s\n' "$yellow" "$*" "$reset"; }
die()  { printf '%s  ✗ %s%s\n' "$red" "$*" "$reset" >&2; exit 1; }
ask()  { [[ -n "$assume_yes" ]] && return 0; local reply; read -r -p "  $1 [Y/n] " reply; [[ -z "$reply" || "$reply" =~ ^[Yy] ]]; }

# ---------------------------------------------------------------------------------------------
step "Checking what's installed"
missing=()
command -v wine >/dev/null 2>&1 || missing+=(wine)
command -v curl >/dev/null 2>&1 || missing+=(curl)
command -v 7z >/dev/null 2>&1 || command -v bsdtar >/dev/null 2>&1 || missing+=(7zip)
if [[ -n "$editor" ]]; then
    command -v python3 >/dev/null 2>&1 || missing+=(python)
    command -v python3 >/dev/null 2>&1 && ! python3 -c 'import venv, ensurepip' >/dev/null 2>&1 && missing+=(python-venv)
fi

if [[ ${#missing[@]} -gt 0 ]]; then
    warn "Missing: ${missing[*]}"
    distro="$( (. /etc/os-release; printf '%s %s' "${ID:-}" "${ID_LIKE:-}") 2>/dev/null || true)"
    case " $distro " in
        *" arch "*|*" cachyos "*|*" manjaro "*|*" endeavouros "*)
            cmd="sudo pacman -S --needed wine curl 7zip python"
            note="(Wine needs the [multilib] repository enabled in /etc/pacman.conf; most Arch-based distros have it on.)" ;;
        *" ubuntu "*|*" debian "*|*" linuxmint "*|*" pop "*)
            cmd="sudo dpkg --add-architecture i386 && sudo apt update && sudo apt install -y wine wine32 curl p7zip-full python3 python3-venv"
            note="" ;;
        *" fedora "*|*" rhel "*|*" nobara "*)
            cmd="sudo dnf install -y wine curl p7zip p7zip-plugins python3"
            note="" ;;
        *" opensuse"*|*" suse "*)
            cmd="sudo zypper install -y wine curl 7zip python3"
            note="" ;;
        *) cmd=""; note="" ;;
    esac
    if [[ -z "$cmd" ]]; then
        die "Install these with your package manager, then run ./install.sh again: ${missing[*]}"
    fi
    printf '  This command installs them:\n\n    %s\n\n' "$cmd"
    [[ -n "$note" ]] && printf '  %s\n\n' "$note"
    if ask "Run it now? (it will ask for your password)"; then
        bash -c "$cmd" || die "Installing packages failed. Fix the error above and run ./install.sh again."
    else
        die "Run the command above, then run ./install.sh again."
    fi
fi
ok "wine $(wine --version 2>/dev/null | head -1)"

sha_of() { sha256sum -- "$1" | cut -d' ' -f1; }

# ---------------------------------------------------------------------------------------------
step "Installing the game into $game_root"
mkdir -p "$game_root" "$game_root/Textures"  # Textures: your pictures for the editor's texture picker
if [[ -f "$game_root/disc/HyperBowl Arcade Edition CD-ROM Version.msi" ]]; then
    ok "CD files already there"
else
    if [[ -z "$iso" ]]; then
        mkdir -p "$game_root/downloads"
        iso="$game_root/downloads/HyperBowl Arcade Edition CD-ROM.iso"
        if [[ -f "$iso" && "$(sha_of "$iso")" == "$ISO_SHA256" ]]; then
            ok "CD image already downloaded"
        else
            printf '  Downloading the CD image from the Internet Archive (about 600 MB)...\n'
            curl -L --fail -C - --progress-bar -o "$iso" "$ISO_URL" \
                || die "Download failed. Check your connection and run ./install.sh again (it resumes)."
        fi
    fi
    [[ "$(sha_of "$iso")" == "$ISO_SHA256" ]] || die "The CD image doesn't match the known-good copy (bad download?). Delete it and run again: $iso"
    ok "CD image verified"
    printf '  Extracting...\n'
    rm -rf "$game_root/disc.partial"
    mkdir -p "$game_root/disc.partial"
    if command -v 7z >/dev/null 2>&1; then
        7z x -y -bso0 -bsp0 -o"$game_root/disc.partial" "$iso"
    else
        bsdtar -xf "$iso" -C "$game_root/disc.partial"
    fi
    [[ -f "$game_root/disc.partial/HyperBowl Arcade Edition CD-ROM Version.msi" ]] || die "Extraction didn't produce the game installer."
    rm -rf "$game_root/disc"
    mv "$game_root/disc.partial" "$game_root/disc"
    ok "CD files extracted"
    if [[ -z "$keep_iso" && "$iso" == "$game_root/downloads/"* ]]; then
        rm -f -- "$iso"
        rmdir "$game_root/downloads" 2>/dev/null || true
    fi
fi

exe="$game_root/compat/HyperBowl-unpacked/Hyperbowl_unpacked.exe"
if [[ -f "$exe" && "$(sha_of "$exe")" == "$EXE_SHA256" ]]; then
    ok "DRM-free executable already there"
else
    mkdir -p "$(dirname -- "$exe")"
    curl -L --fail -sS -o "$exe" "$EXE_URL" || die "Couldn't download the DRM-free executable."
    [[ "$(sha_of "$exe")" == "$EXE_SHA256" ]] || die "The DRM-free executable doesn't match the known-good copy."
    ok "DRM-free executable (Raymonf/HyperBowl-unpacked) verified"
fi

install -m 755 "$repo/tools/linux/play-hyperbowl.sh" "$game_root/play-hyperbowl.sh"
"$game_root/play-hyperbowl.sh" --install-only
ok "HyperBowl installed"

# ---------------------------------------------------------------------------------------------
config="${XDG_CONFIG_HOME:-$HOME/.config}/hyperbowl-editor"
mkdir -p "$config"
printf '%s\n' "$game_root" > "$config/game-root"   # read by run-editor.sh

if [[ -n "$editor" ]]; then
    step "Setting up the editor (downloads Qt for Python, about 300 MB, first time only)"
    "$repo/run-editor.sh" --setup-only
    ok "Editor ready"
fi

step "Adding HyperBowl to your app menu"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
icon="$game_root/disc/HyperBAE.ico"
if [[ -x "$repo/.venv/bin/python" ]] && "$repo/.venv/bin/python" -c 'import PIL' 2>/dev/null; then
    "$repo/.venv/bin/python" - "$icon" "$game_root/hyperbowl.png" <<'PY' && icon="$game_root/hyperbowl.png"
import sys
from PIL import Image
Image.open(sys.argv[1]).save(sys.argv[2])
PY
fi
cat > "$apps/hyperbowl.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=HyperBowl
Comment=HyperBowl Arcade Edition (Wine)
Exec="$game_root/play-hyperbowl.sh"
Path=$game_root
Icon=$icon
Terminal=false
Categories=Game;ArcadeGame;
EOF
if [[ -n "$editor" ]]; then
    cat > "$apps/hyperbowl-editor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=HyperBowl Editor
Comment=Level editor for HyperBowl Arcade Edition
Exec="$repo/run-editor.sh"
Path=$repo
Icon=$repo/assets/icon.svg
Terminal=false
Categories=Development;
EOF
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps" >/dev/null 2>&1 || true
ok "Look for \"HyperBowl\"${editor:+ and \"HyperBowl Editor\"} in your app menu"

printf '\n%sDone!%s Play:  %s/play-hyperbowl.sh\n' "$bold$green" "$reset" "$game_root"
[[ -n "$editor" ]] && printf '       Edit:  %s/run-editor.sh\n' "$repo"
printf '\nTip: move the mouse forward to roll the ball, left/right to steer. ESC pauses.\n'
