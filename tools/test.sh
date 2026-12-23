#!/usr/bin/env bash
# Run the tests in parallel under a memory cap. Everything:  tools/test.sh    Some:  tools/test.sh tests/test_x.py
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export QT_QPA_PLATFORM=offscreen
cap=()
if systemd-run --user --scope -q true 2>/dev/null; then
    cap=(systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0)
fi
cores="$(nproc)"
parallel=(-n "$((cores < 6 ? cores : 6))" --dist worksteal)
.venv/bin/python -c "import xdist" 2>/dev/null || { parallel=(); echo "For faster runs: .venv/bin/pip install pytest-xdist" >&2; }
exec "${cap[@]}" .venv/bin/python -m pytest -q "${parallel[@]}" "$@"
