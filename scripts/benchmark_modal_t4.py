"""Live Modal T4 latency & Starter-credit cost benchmark for BioMind.

Measures:
- Cloudflare Worker -> Modal CPU `/ready` cold/warm response time.
- Historical queue delay, execution duration, and status breakdown from Supabase
  `public.research_jobs` (no extra paid GPU run required unless --submit is added later).
- Estimated per-job Modal cost using verified Starter rates:
    T4 GPU: $0.000150/sec | CPU: $0.0000131/core/sec | RAM: $0.00000222/GiB/sec
    Scaledown window: 30s | Volume cache (~4 GiB): ~$0.36/month

Usage:
  .venv/bin/python scripts/benchmark_modal_t4.py --out docs/benchmarks/modal_t4_baseline.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

T4_PER_SEC = 0.000150
CPU_PER_CORE_SEC = 0.0000131
MEM_PER_GIB_SEC = 0.00000222
STARTER_MONTHLY_CREDIT_USD = 30.0
EST_VOLUME_MONTHLY_USD = 4.0 * 0.09  # ~4 GiB @ $0.09/GiB/mo


def estimate_job_cost_usd(
    runtime_seconds: float,
    *,
    scaledown_seconds: float = 30.0,
    cpu_cores: float = 1.0,
    memory_gib: float = 4.0,
) -> float:
    """Estimate Modal T4 + CPU + RAM cost for one job including scaledown window."""
    billed_seconds = max(0.0, runtime_seconds) + max(0.0, scaledown_seconds)
    per_sec = T4_PER_SEC + (CPU_PER_CORE_SEC * cpu_cores) + (MEM_PER_GIB_SEC * memory_gib)
    return round(billed_seconds * per_sec, 6)


def _measure_endpoint_ms(url: str, *, timeout: float = 45.0) -> dict[str, Any]:
    import requests

    started = time.perf_counter()
    resp = requests.get(url, timeout=timeout)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return {
        "url": url,
        "status_code": resp.status_code,
        "latency_ms": round(elapsed_ms, 2),
        "body": resp.json() if "json" in resp.headers.get("content-type", "") else None,
    }


def _query_job_timings(database_url: str, *, limit: int = 30) -> dict[str, Any]:
    import psycopg

    sql = """
        select j.job_id,
               j.job_type,
               j.status,
               j.attempt_count,
               j.created_at,
               (
                   select min(e.created_at)
                   from public.job_events e
                   where e.job_id = j.job_id
                     and e.event_type in ('claimed', 'running', 'started')
               ) as claimed_at,
               j.completed_at,
               j.last_error
        from public.research_jobs j
        order by j.created_at desc
        limit %s;
    """
    rows: list[dict[str, Any]] = []
    with psycopg.connect(database_url, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (limit,))
            for r in cur.fetchall():
                created_at, claimed_at, completed_at = r[4], r[5], r[6]
                queue_delay_s = (
                    (claimed_at - created_at).total_seconds()
                    if (created_at and claimed_at)
                    else None
                )
                exec_s = (
                    (completed_at - claimed_at).total_seconds()
                    if (claimed_at and completed_at)
                    else None
                )
                total_s = (
                    (completed_at - created_at).total_seconds()
                    if (created_at and completed_at)
                    else None
                )
                rows.append(
                    {
                        "job_id": r[0],
                        "job_type": r[1],
                        "status": r[2],
                        "attempts": int(r[3]),
                        "queue_delay_s": round(queue_delay_s, 2) if queue_delay_s is not None else None,
                        "exec_s": round(exec_s, 2) if exec_s is not None else None,
                        "total_s": round(total_s, 2) if total_s is not None else None,
                        "est_t4_cost_usd": estimate_job_cost_usd(exec_s) if (exec_s is not None and exec_s >= 0) else None,
                        "last_error": r[7],
                    }
                )

    completed_exec = [r["exec_s"] for r in rows if r["status"] == "completed" and r["exec_s"] is not None and r["exec_s"] >= 0]
    queue_delays = [r["queue_delay_s"] for r in rows if r["queue_delay_s"] is not None and r["queue_delay_s"] >= 0]
    failures = sum(1 for r in rows if r["status"] in {"failed", "dlq"})

    avg_exec = (sum(completed_exec) / len(completed_exec)) if completed_exec else None
    avg_cost = estimate_job_cost_usd(avg_exec) if avg_exec is not None else None
    remaining_credit = STARTER_MONTHLY_CREDIT_USD - EST_VOLUME_MONTHLY_USD
    est_runs_per_month = int(remaining_credit / avg_cost) if (avg_cost and avg_cost > 0) else None

    return {
        "total_jobs_sampled": len(rows),
        "completed_jobs": len(completed_exec),
        "failed_or_dlq_jobs": failures,
        "failure_rate": round(failures / len(rows), 4) if rows else 0.0,
        "avg_queue_delay_s": round(sum(queue_delays) / len(queue_delays), 2) if queue_delays else None,
        "avg_exec_s": round(avg_exec, 2) if avg_exec is not None else None,
        "max_exec_s": round(max(completed_exec), 2) if completed_exec else None,
        "est_avg_job_cost_usd_with_scaledown": avg_cost,
        "est_volume_monthly_usd": round(EST_VOLUME_MONTHLY_USD, 2),
        "est_jobs_within_30usd_credit": est_runs_per_month,
        "recent_jobs": rows[:15],
    }


def main() -> int:
    from biomind.env import load_dotenv

    parser = argparse.ArgumentParser(description="Benchmark live Modal T4 latency and credit cost.")
    parser.add_argument(
        "--worker-url",
        default="https://biomind-edge-gateway.mirzamudabbir04.workers.dev",
        help="Cloudflare Worker base URL.",
    )
    parser.add_argument("--limit", type=int, default=30, help="Recent jobs to inspect in Postgres.")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output file.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    base = args.worker_url.rstrip("/")

    health = _measure_endpoint_ms(f"{base}/health")
    ready_first = _measure_endpoint_ms(f"{base}/ready")
    ready_second = _measure_endpoint_ms(f"{base}/ready")

    db_url = os.environ.get("DATABASE_URL", "").strip()
    job_stats = _query_job_timings(db_url, limit=args.limit) if db_url else {"skipped": "DATABASE_URL missing"}

    summary = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "modal_pricing_assumptions": {
            "t4_usd_per_sec": T4_PER_SEC,
            "cpu_usd_per_core_sec": CPU_PER_CORE_SEC,
            "ram_usd_per_gib_sec": MEM_PER_GIB_SEC,
            "scaledown_window_s": 30,
            "starter_credit_usd": STARTER_MONTHLY_CREDIT_USD,
            "volume_storage_monthly_usd": round(EST_VOLUME_MONTHLY_USD, 2),
        },
        "endpoint_latency": {
            "worker_health": health,
            "modal_ready_first": ready_first,
            "modal_ready_warm": ready_second,
        },
        "job_timings": job_stats,
    }
    text = json.dumps(summary, indent=2)
    print(text)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
