#!/usr/bin/env bash
# Start the HyperBowl Editor. The first run creates a Python environment in .venv (needs internet once).
#   ./run-editor.sh               start the editor
#   ./run-editor.sh --setup-only  just prepare the environment
set -euo pipefail
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd -- "$repo"

stamp=".venv/.requirements.sha256"
want="$(sha256sum requirements.txt | cut -d' ' -f1)"
if [[ ! -x .venv/bin/python || ! -f "$stamp" || "$(cat "$stamp")" != "$want" ]]; then
    printf 'Preparing the editor (first run, or requirements changed)...\n'
    command -v python3 >/dev/null 2>&1 || { printf 'Python 3 is required. Run ./install.sh for help.\n' >&2; exit 1; }
    [[ -x .venv/bin/python ]] || python3 -m venv .venv
    .venv/bin/python -m pip install --quiet --upgrade pip
    .venv/bin/python -m pip install --quiet -r requirements.txt
    printf '%s\n' "$want" > "$stamp"
fi
[[ "${1:-}" == "--setup-only" ]] && exit 0

config="${XDG_CONFIG_HOME:-$HOME/.config}/hyperbowl-editor/game-root"
if [[ -z "${HB_GAME_ROOT:-}" && -f "$config" ]]; then
    HB_GAME_ROOT="$(cat "$config")"
    export HB_GAME_ROOT
fi
PYTHONPATH="$repo/editor:$repo/tools" exec .venv/bin/python -m hbeditor "$@"
