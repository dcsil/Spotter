#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""One command for the Demo 1 eval (#12): run the worker on every labelled clip, score, write results.

  uv run eval/run_eval.py                      # run + score + write eval/results-demo1.md
  uv run eval/run_eval.py --score-only DIR     # re-score an earlier run directory

Required environment (or the repo .env): CORE_API_URL (public https URL of the deployed API),
WORKER_API_KEY, DATABASE_URL (the deployed Supabase database). Local endpoints are refused.
The eval event must be seeded once: see eval/README.md.
"""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import Alert, Result, load_alerts, load_labels, score, summarize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "eval" / "footage" / "clips_manifest.csv"
LABELS = ROOT / "eval" / "labels.csv"
RUNS = ROOT / "eval" / "runs"
RESULTS = ROOT / "eval" / "results-demo1.md"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "host.docker.internal"}  # noqa: S104


def load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def require_remote(name: str, schemes: tuple[str, ...]) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set. The eval only runs against the deployed stack.")
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in schemes:
        sys.exit(f"{name} must start with {' or '.join(s + '://' for s in schemes)}")
    if not host or host in LOCAL_HOSTS or host.startswith("127.") or host.endswith(".local"):
        sys.exit(f"{name} points at a local host ({host or 'none'}); use the deployed endpoint.")
    return value


def preflight() -> tuple[str, str]:
    api = require_remote("CORE_API_URL", ("https",))
    if not os.environ.get("WORKER_API_KEY"):
        sys.exit("WORKER_API_KEY is not set.")
    db = require_remote("DATABASE_URL", ("postgres", "postgresql", "postgresql+psycopg"))
    return api, db


def clean_db_url(url: str) -> str:
    parsed = urlparse(url)
    scheme = "postgresql" if parsed.scheme.startswith("postgres") else parsed.scheme
    query = urlencode([(k, v) for k, v in parse_qsl(parsed.query) if k != "pgbouncer"])
    return urlunparse(parsed._replace(scheme=scheme, query=query))


def manifest_clips() -> list[tuple[str, Path]]:
    with MANIFEST.open() as f:
        return [(r["filename"], ROOT / r["local_path"]) for r in csv.DictReader(f)]


def duration_s(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    )
    return float(out.strip())


def run_worker(clip: str, path: Path, out_dir: Path) -> Path:
    stem = Path(clip).stem
    log_path = out_dir / f"{stem}.jsonl"
    log_path.write_text("")
    env = os.environ | {
        "VIDEO_SOURCE_URL": str(path),
        "VIDEO_SESSION_ID": f"eval-{stem}",
        "ZONES_FILE": str(ROOT / "worker" / "zones" / f"{stem}.json"),
        "ALERT_LOG": str(log_path),
    }
    print(f"== {clip}", flush=True)
    subprocess.run(
        ["uv", "run", "--project", str(ROOT / "ml-workers"), "python", "-m", "worker.main"],
        cwd=ROOT / "ml-workers",
        env=env,
        check=True,
    )
    return log_path


def display_latency(db_url: str, event_id: str) -> list[float]:
    import psycopg

    sql = """
        select extract(epoch from (i.first_seen_at - i.first_captured_at))
        from incident i join eventzone z on z.id = i.zone_id
        where z.event_id = %s and i.first_seen_at is not null
    """
    with psycopg.connect(clean_db_url(db_url)) as conn, conn.cursor() as cur:
        cur.execute(sql, (event_id,))
        return [float(r[0]) for r in cur.fetchall()]


def fmt(v: float) -> str:
    return f"{v:.2f}"


def stats_row(name: str, s: dict[str, float] | None) -> str:
    if s is None:
        return f"| {name} | n/a | n/a | n/a | 0 |"
    return f"| {name} | {fmt(s['median'])} s | {fmt(s['p95'])} s | {fmt(s['max'])} s | {int(s['n'])} |"


def commit_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def write_report(result: Result, per_clip: dict[str, Result], display: list[float], cuj_event: str, run_dir: Path) -> None:
    det = summarize([a.latency_s for a in result.alerts])
    lines = [
        "# Demo 1 eval results",
        "",
        f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} at commit `{commit_sha()}` from run `{run_dir.name}`.",
        "Match rule: an alert matches a label when clip and zone agree and `media_time_s` is within the label window ± 2 s.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Recall | {result.recall:.1%} ({len(result.matched)}/{result.labels}) |",
        f"| False alerts per 10 min of footage | {fmt(result.false_per_10min)} ({len(result.false_alerts)} alerts over {result.footage_s:.0f} s) |",
        f"| Alerts total / not delivered to API | {len(result.alerts)} / {result.unsent} |",
        "",
        "| Latency | Median | p95 | Max | n |",
        "|---|---|---|---|---|",
        stats_row("Detection (`inferred_at - captured_at`)", det),
        stats_row(f"Display (`first_seen_at - first_captured_at`, event `{cuj_event}`)", summarize(display)),
        "",
        "## Per clip",
        "",
        "| Clip | Labels | Recall | False alerts | Footage |",
        "|---|---|---|---|---|",
    ]
    for clip, r in per_clip.items():
        lines.append(f"| {clip} | {r.labels} | {r.recall:.1%} | {len(r.false_alerts)} | {r.footage_s:.1f} s |")
    lines += ["", "## Missed labels", ""]
    lines += [f"- {m.event_id} ({m.clip}, {m.zone_id}, {m.start_s}-{m.end_s} s)" for m in result.missed] or ["None."]
    lines += ["", "## False alerts", ""]
    lines += [f"- {a.clip} {a.zone_id} at {a.media_time_s:.2f} s" for a in result.false_alerts] or ["None."]
    RESULTS.write_text("\n".join(lines) + "\n")
    print(f"wrote {RESULTS.relative_to(ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--score-only", type=Path, metavar="RUN_DIR", help="re-score an existing eval/runs/<dir>")
    parser.add_argument("--cuj-event", default="evt_demo1", help="event whose incidents give display latency")
    args = parser.parse_args()

    load_dotenv()
    _, db_url = preflight()

    clips = manifest_clips()
    missing = [str(p.relative_to(ROOT)) for _, p in clips if not p.is_file()]
    if missing:
        sys.exit(f"missing clips (see eval/footage/README.md): {', '.join(missing)}")

    if args.score_only:
        run_dir = args.score_only if args.score_only.is_absolute() else ROOT / args.score_only
    else:
        run_dir = RUNS / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_dir.mkdir(parents=True)
        for clip, path in clips:
            run_worker(clip, path, run_dir)

    labels = load_labels(LABELS)
    result = Result(labels=0)
    per_clip: dict[str, Result] = {}
    all_alerts: list[Alert] = []
    total_s = 0.0
    for clip, path in clips:
        alerts = load_alerts(run_dir / f"{Path(clip).stem}.jsonl", clip)
        dur = duration_s(path)
        per_clip[clip] = score([lb for lb in labels if lb.clip == clip], alerts, dur)
        all_alerts += alerts
        total_s += dur
    result = score(labels, all_alerts, total_s)
    write_report(result, per_clip, display_latency(db_url, args.cuj_event), args.cuj_event, run_dir)


if __name__ == "__main__":
    main()
