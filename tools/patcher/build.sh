#!/usr/bin/env bash
# Build the patchers (32-bit Windows, no C runtime) with clang + lld-link, reproducibly, into a folder
# (default dist/): HyperBowl-Seamless-Camera-Patcher.exe, HyperBowl-Controller-Patcher.exe and
# HyperBowl-All-Patches-Patcher.exe (both at once).
# Regenerate patch_data.h first if hbtools/exe_patch.py changed: python tools/patcher/make_header.py
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dest=${1:-$here/../../dist}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$dest"
declare -A dlls=(
  [kernel32]="CreateFileW@28 ReadFile@20 WriteFile@20 FlushFileBuffers@4 CloseHandle@4 GetFileSize@8
              GetFileAttributesW@4 GetModuleFileNameW@12 MoveFileExW@12 DeleteFileW@4 VirtualAlloc@16
              GetCommandLineW@0 ExitProcess@4"
  [user32]="MessageBoxW@16"
  [shell32]="CommandLineToArgvW@8"
)
for dll in "${!dlls[@]}"; do
  { echo "LIBRARY $dll.dll"; echo "EXPORTS"; for f in ${dlls[$dll]}; do echo "  $f"; done; } > "$work/$dll.def"
  llvm-dlltool -m i386 -k -d "$work/$dll.def" -l "$work/$dll.lib"
done
for pair in "PATCH_SEAMLESS_CAMERA:HyperBowl-Seamless-Camera-Patcher" "PATCH_XINPUT:HyperBowl-Controller-Patcher" \
            "PATCH_ALL:HyperBowl-All-Patches-Patcher"; do
  patch=${pair%%:*} name=${pair#*:}
  clang --target=i686-pc-windows-msvc -Os -ffreestanding -fno-builtin -fno-stack-protector \
    -fno-asynchronous-unwind-tables -Wall -Wextra -Werror -DPATCH="$patch" -c "$here/patcher.c" -o "$work/$name.obj"
  lld-link /nologo /brepro /nodefaultlib /entry:start /subsystem:windows /machine:x86 /safeseh:no /opt:ref \
    /dynamicbase /nxcompat "$work/$name.obj" "$work/kernel32.lib" "$work/user32.lib" "$work/shell32.lib" \
    /out:"$dest/$name.exe"
  echo "$dest/$name.exe"
done
