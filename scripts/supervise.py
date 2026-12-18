#!/usr/bin/env python3
"""Keep the demo stack running: restart the worker and adapter seconds after a crash.

Runs each component as a child process, watches them, and restarts any that exits
unexpectedly — within 3 s, never more than 10 s even in a crash loop. Ctrl-C, SIGTERM
or SIGHUP stops everything together. Docker cannot reach the Mac GPU,
so the worker runs on the host and this script — not Docker — keeps it alive.

    uv run scripts/supervise.py                                  # worker + adapter
    uv run scripts/supervise.py --sim footage/walmart.json       # plus the footage simulator
    uv run scripts/supervise.py --sim footage/walmart.json --speedup 4 -- --publish rtsp

Anything after `--` is appended to the simulator command. Per-process output goes
to logs/<component>.log; restart events print to the console.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"

RESTART_DELAY_S = 3.0  # first restart, well under the 10 s requirement
MAX_DELAY_S = 10.0  # cap for a process that keeps crashing instantly; never past the 10 s requirement
BACKOFF_RESET_S = 60.0  # a crash after this much uptime counts as fresh
STOP_TIMEOUT_S = 5.0


@dataclass
class Component:
    name: str
    cwd: Path
    command: list[str]
    process: subprocess.Popen | None = field(default=None, repr=False)
    started_at: float = 0.0
    delay: float = RESTART_DELAY_S
    restart_at: float = 0.0  # monotonic deadline when down
    log_file: object = field(default=None, repr=False)


def build_components(args: argparse.Namespace, sim_extra: list[str]) -> list[Component]:
    components = []
    if args.sim:
        cmd = [
            "uv", "run", "python", "-m", "adapter.footage_sim", args.sim,
            "--speedup", str(args.speedup), *sim_extra,
        ]
        components.append(Component("sim", ROOT / "drone-adapter", cmd))
    components.append(Component("adapter", ROOT / "drone-adapter", ["uv", "run", "python", "-m", "adapter.main"]))
    components.append(Component("worker", ROOT / "ml-workers", ["uv", "run", "python", "-m", "worker.main"]))
    return components


def log(msg: str) -> None:
    print(f"[supervise {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def start(c: Component) -> None:
    if c.log_file is not None:
        c.log_file.close()
    c.log_file = open(LOGS / f"{c.name}.log", "ab")
    # Own process group: `uv` spawns python as its child, so terminating the
    # direct child alone would orphan the real process. Signal the group.
    c.process = subprocess.Popen(
        c.command, cwd=c.cwd, stdout=c.log_file, stderr=subprocess.STDOUT, start_new_session=True,
    )
    c.started_at = time.monotonic()
    log(f"{c.name} started (pid {c.process.pid}); output in logs/{c.name}.log")


def stop(c: Component) -> None:
    p = c.process
    if p is None or p.poll() is not None:
        return
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        p.wait(timeout=STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    log(f"{c.name} stopped")


def supervise(components: list[Component]) -> None:
    for c in components:
        start(c)
    while True:
        for c in components:
            if c.process is not None and c.process.poll() is not None:
                uptime = time.monotonic() - c.started_at
                # Decide this crash's wait from this run's uptime, before waiting: a process that ran
                # stably comes back in RESTART_DELAY_S; only a crash loop backs off, up to MAX_DELAY_S.
                c.delay = RESTART_DELAY_S if uptime > BACKOFF_RESET_S else c.delay
                log(f"{c.name} exited after {uptime:.0f}s (code {c.process.returncode}); restarting in {c.delay:.0f}s")
                c.process = None
                c.restart_at = time.monotonic() + c.delay
                c.delay = min(c.delay * 2, MAX_DELAY_S)
            if c.process is None and time.monotonic() >= c.restart_at:
                start(c)
        time.sleep(0.5)


def _terminate(signum: int, _frame: object) -> None:
    raise KeyboardInterrupt  # SIGINT/SIGTERM/SIGHUP all take the same teardown path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sim", metavar="SITE", help="also run the footage simulator with this site file")
    ap.add_argument("--speedup", type=float, default=4.0, help="simulator flight speedup (default 4)")
    args, sim_extra = ap.parse_known_args()
    if sim_extra[:1] == ["--"]:
        sim_extra = sim_extra[1:]  # argparse keeps the separator, and the simulator rejects it

    LOGS.mkdir(exist_ok=True)
    components = build_components(args, sim_extra)
    log(f"watching: {', '.join(c.name for c in components)}")
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _terminate)  # SIGINT too: a parent may have left it ignored
    try:
        supervise(components)
    except KeyboardInterrupt:
        pass
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)  # don't interrupt the teardown itself
        log("stopping everything")
        for c in components:
            stop(c)


if __name__ == "__main__":
    main()
