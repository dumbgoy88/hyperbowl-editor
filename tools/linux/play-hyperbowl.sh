#!/usr/bin/env bash
# HyperBowl Arcade Edition launcher for Linux (Wine). Lives in the game folder next to disc/ and compat/.
#   ./play-hyperbowl.sh                 install on first run (into ./prefix), then play
#   ./play-hyperbowl.sh --install-only  just install
# HB_WINDOWED=1 forces an 800x600 window instead of gamescope fullscreen.
set -euo pipefail

game_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export WINEPREFIX="$game_root/prefix"
export WINEDEBUG="${WINEDEBUG:--all}"

if ! command -v wine >/dev/null 2>&1; then
    printf 'Wine is required to play HyperBowl. Run install.sh from the HyperBowl Editor folder for help.\n' >&2
    exit 1
fi

if [[ ! -f "$game_root/.msi-installed" ]]; then
    printf 'Setting up a private Wine folder for HyperBowl (first run only)...\n'
    # No Mono/Gecko pop-ups: the game needs neither.
    WINEDLLOVERRIDES="mscoree,mshtml=" wineboot -u
    mkdir -p "$WINEPREFIX/dosdevices"
    ln -sfn "$game_root/disc" "$WINEPREFIX/dosdevices/d:"

    printf 'Installing HyperBowl from the CD files...\n'
    if wine msiexec /i 'D:\HyperBowl Arcade Edition CD-ROM Version.msi' /qn /norestart \
        /L*v "$(winepath -w "$game_root/install.log")"; then
        touch "$game_root/.msi-installed"
    else
        printf 'The installer failed. See %s/install.log.\n' "$game_root" >&2
        exit 1
    fi
fi

game_dir="$WINEPREFIX/drive_c/Hyper Entertainment/HyperBowl Arcade Edition"
game_exe="$game_dir/Hyperbowl_unpacked.exe"
if [[ ! -f "$game_exe" ]]; then
    patch_exe="$game_root/compat/HyperBowl-unpacked/Hyperbowl_unpacked.exe"
    if [[ ! -f "$patch_exe" ]]; then
        printf 'The DRM-free executable is missing: %s\n' "$patch_exe" >&2
        exit 1
    fi
    cp -- "$patch_exe" "$game_exe"
fi

if [[ "${1:-}" == "--install-only" ]]; then
    printf 'HyperBowl is installed.\n'
    exit 0
fi

cd -- "$game_dir"
if [[ -z "${HB_WINDOWED:-}" ]] && command -v gamescope >/dev/null 2>&1; then
    # The game renders 800x600; gamescope scales it to the screen.
    exec gamescope -f -w 800 -h 600 -S fit -F linear -- wine "$game_exe"
fi

exec wine explorer /desktop=HyperBowl,800x600 "$game_exe"
