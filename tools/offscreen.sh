#!/usr/bin/env bash
# Run a command on an invisible Wayland display with a real GPU, so test windows never appear over someone's work.
#   PYTHONPATH=editor:tools tools/offscreen.sh .venv/bin/python tools/editor_shot.py out.png
# Needs KDE's kwin_wayland. Elsewhere, ask before running a tool that opens a window.
set -euo pipefail
command -v kwin_wayland >/dev/null || { echo "kwin_wayland not found" >&2; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
printf '#!/usr/bin/env bash\ncd %q\nexport QT_QPA_PLATFORM=wayland\n%s\necho $? > %q\n' "$PWD" "$(printf '%q ' "$@")" "$work/status" > "$work/run"
chmod +x "$work/run"
env -u DISPLAY -u WAYLAND_DISPLAY timeout "${OFFSCREEN_TIMEOUT:-90}" kwin_wayland --virtual --width 1920 --height 1200 \
    --socket "hb-offscreen-$$" --no-lockscreen --exit-with-session "$work/run" 2> "$work/log" || true
[[ -f "$work/status" ]] || { tail -20 "$work/log" >&2; exit 1; }
exit "$(cat "$work/status")"
