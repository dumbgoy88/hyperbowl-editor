config="${XDG_CONFIG_HOME:-$HOME/.config}/hyperbowl-editor/game-root"
if [[ -z "${HB_GAME_ROOT:-}" && -f "$config" ]]; then
    HB_GAME_ROOT="$(cat "$config")"
    export HB_GAME_ROOT
fi
