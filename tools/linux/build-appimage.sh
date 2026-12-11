#!/usr/bin/env bash
# Build from pinned release assets and binary wheels, without a system Qt or Python SDK.
set -euo pipefail
umask 022
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo"
cache="$repo/.appimage-cache"
downloads="$cache/downloads"
mkdir -p "$downloads" dist
work="$(mktemp -d "$cache/build.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
app="$work/AppDir"
site="$app/opt/python3.12/lib/python3.12/site-packages"

fetch() {
    local name="$1" digest="$2" url="$3" path="$downloads/$1"
    if ! echo "$digest  $path" | sha256sum --check --status; then
        echo "Downloading $name"
        curl --fail --location --silent --show-error --retry 3 \
            -H 'Accept: application/octet-stream' "$url" -o "$work/$name"
        echo "$digest  $work/$name" | sha256sum --check
        mv -f "$work/$name" "$path"
    fi
}

echo "Checking Python 3.12.15, appimagetool and the Type 2 runtime"
assets=https://api.github.com/repos
fetch python a6a9bf619a3e21c5623be144d8ac4e458e1a5b5c133b1cc99b142d6e71b82c76 "$assets/niess/python-appimage/releases/assets/609500626"
fetch appimagetool e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03 "$assets/AppImage/appimagetool/releases/assets/715388534"
fetch runtime 617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46 "$assets/AppImage/type2-runtime/releases/assets/657374641"
chmod +x "$downloads"/{python,appimagetool}
(cd "$work" && "$downloads/python" --appimage-extract >/dev/null)
mkdir -p "$app"/{usr,opt}
cp -a "$work/squashfs-root/opt/python3.12" "$app/opt/"
cp -a "$work/squashfs-root/usr/lib" "$app/usr/"
rm -rf "$site" "$app/opt/python3.12/bin/pip3.12"
mkdir -p "$site"

echo "Installing pinned runtime wheels"
while read -r digest url; do
    name="${url##*/}"
    fetch "$name" "$digest" "$url"
    python3 -I -m zipfile -e "$downloads/$name" "$site"
done < tools/linux/appimage-wheels.lock

echo "Keeping Qt Widgets, OpenGL, SVG and desktop platform plugins"
shopt -s extglob
qt="$site/PySide6"
# Use subshells so each allowlist applies to exactly one wheel directory.
(cd "$qt" && rm -rf -- !(Qt|support|__init__.py|_config.py|_git_pyside_version.py|libpyside6.abi3.so.*|Qt@(Core|Gui|Widgets|OpenGL|OpenGLWidgets).abi3.so))
(cd "$qt/Qt" && rm -rf -- !(lib|plugins))
(cd "$qt/Qt/lib" && rm -f -- !(libicu*.so.*|libQt6@(Core|Gui|Widgets|DBus|OpenGL|OpenGLWidgets|Svg|XcbQpa|WaylandClient|WaylandEglClientHwIntegration|WlShellIntegration).so.6))
(cd "$qt/Qt/plugins" && rm -rf -- !(platforms|xcbglintegrations|wayland-*-client|wayland-shell-integration|imageformats|iconengines))
(cd "$qt/Qt/plugins/platforms" && rm -f -- !(libqxcb.so|libqwayland-*.so|libqoffscreen.so))
rm -f "$qt/Qt/plugins/imageformats/libqpdf.so"

cp -a editor/hbeditor tools/hbtools "$site/"
install -m755 tools/linux/AppRun "$app/AppRun"
install -m644 tools/linux/game-root.sh assets/icon.svg "$app/"
cat > "$app/hyperbowl-editor.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=HyperBowl Editor
Comment=Level editor for HyperBowl Arcade Edition
Categories=Development;
Exec=AppRun %f
Icon=icon
Terminal=false
DESKTOP
install -m644 assets/icon-256.png "$app/icon.png"
ln -s icon.png "$app/.DirIcon"
find "$app" -type d -name __pycache__ -prune -exec rm -rf {} +
chmod -R a+rX "$app"
export SOURCE_DATE_EPOCH=1704067200
find "$app" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
echo "Compressing AppImage"
ARCH=x86_64 "$downloads/appimagetool" --appimage-extract-and-run \
    --runtime-file "$downloads/runtime" --no-appstream "$app" "$work/editor.AppImage"
mv -f "$work/editor.AppImage" dist/HyperBowl_Editor-x86_64.AppImage
du -h dist/HyperBowl_Editor-x86_64.AppImage
