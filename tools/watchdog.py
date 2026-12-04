"""Memory watchdog for agent work on this machine.

Polls /proc every second. If available RAM drops below --min-available (GB), it kills the largest
process whose command line matches one of --match (default: this repo's venv python, pytest,
wine, gamescope), logs it, and exits with status 3 so the agent that started it is notified.

    python tools/watchdog.py [--min-available 4] [--log research/watchdog.log]
"""
import argparse
import os
from pathlib import Path
import signal
import sys
import time

DEFAULT_MATCH = (".venv/bin/python", "pytest", "Hyperbowl_unpacked.exe", "gamescope")


def meminfo() -> dict[str, int]:
    out = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        out[key] = int(value.split()[0])  # kB
    return out


def candidates(match, me):
    procs = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) == me:
            continue
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")
            rss = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError, IndexError):
            continue
        if "watchdog.py" not in cmd and any(token in cmd for token in match):
            procs.append((rss, int(pid), cmd))
    return sorted(procs, reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-available", type=float, default=4.0, help="GB")
    parser.add_argument("--log", type=Path, default=Path(__file__).resolve().parents[1] / "research/watchdog.log")
    parser.add_argument("--match", nargs="*", default=list(DEFAULT_MATCH))
    args = parser.parse_args()
    args.log.parent.mkdir(parents=True, exist_ok=True)
    floor_kb = args.min_available * 1024 * 1024
    me = os.getpid()
    while True:
        available = meminfo()["MemAvailable"]
        if available < floor_kb:
            procs = candidates(args.match, me)
            if procs:
                rss, pid, cmd = procs[0]
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    continue
                message = (f"{time.strftime('%F %T')} MemAvailable={available // 1024} MB < "
                           f"{args.min_available} GB: killed pid {pid} rss={rss >> 20} MB: {cmd[:200]}")
                with open(args.log, "a") as log:
                    log.write(message + "\n")
                print(message, flush=True)
                sys.exit(3)
        time.sleep(1)


if __name__ == "__main__":
    main()
