from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text

from app.db.session import session_scope
from app.jobs import store
from app.settings import PRIVACY_NOTICE_VERSION


def status() -> dict[str, Any]:
    with session_scope() as session:
        summary = session.execute(
            text(
                "SELECT"
                " (SELECT extract(epoch FROM now() - seen_at)::int FROM worker_heartbeat) AS worker_seen_seconds_ago,"
                " count(*) FILTER (WHERE j.status = 'queued') AS queued,"
                " count(*) FILTER (WHERE j.status = 'running') AS running,"
                " count(*) FILTER (WHERE j.status = 'done') AS done,"
                " count(*) FILTER (WHERE j.status = 'dead') AS dead,"
                " count(*) FILTER (WHERE j.status = 'queued' AND u.id IS NULL) AS waiting_for_notice,"
                " max(extract(epoch FROM now() - j.run_at)::int)"
                "  FILTER (WHERE j.status = 'queued' AND u.id IS NOT NULL AND j.run_at <= now()) AS longest_wait_seconds"
                " FROM jobs j JOIN persons p ON p.id = j.person_id"
                " LEFT JOIN users u ON u.id = p.user_id AND u.privacy_notice_version >= :notice"
            ),
            {"notice": PRIVACY_NOTICE_VERSION},
        ).one()
        dead = session.execute(
            text(
                "SELECT id, kind, attempt, ai_calls, last_error, finished_at"
                " FROM jobs WHERE status = 'dead' ORDER BY finished_at, id"
            )
        ).all()
        turns = session.execute(
            text(
                "SELECT"
                " count(*) FILTER (WHERE t.status = 'queued') AS queued,"
                " count(*) FILTER (WHERE t.status = 'running') AS running,"
                " count(*) FILTER (WHERE t.lease_until < now()) AS past_lease,"
                " max(extract(epoch FROM now() - t.queued_at)::int)"
                "  FILTER (WHERE u.privacy_notice_version >= :notice) AS longest_wait_seconds"
                " FROM turns t JOIN users u ON u.id = t.user_id WHERE t.status IN ('queued', 'running')"
            ),
            {"notice": PRIVACY_NOTICE_VERSION},
        ).one()
        failed = session.execute(
            text(
                "SELECT error_code, count(*) FROM turns"
                " WHERE status = 'failed' AND finished_at > now() - interval '1 day' GROUP BY error_code"
            )
        ).all()
    return {
        "worker_seen_seconds_ago": summary.worker_seen_seconds_ago,
        "jobs": {name: getattr(summary, name) for name in ("queued", "running", "done", "dead")},
        "waiting_for_notice": summary.waiting_for_notice,
        "longest_wait_seconds": summary.longest_wait_seconds,
        "dead": [{**row._mapping, "finished_at": row.finished_at.isoformat()} for row in dead],
        "turns": {**turns._mapping, "failed_last_day": {error: count for error, count in failed}},
    }


def requeue(job_ids: Sequence[int]) -> dict[str, list[int]]:
    if not job_ids:
        with session_scope() as session:
            job_ids = list(session.execute(text("SELECT id FROM jobs WHERE status = 'dead' ORDER BY id")).scalars())
    result: dict[str, list[int]] = {"requeued": [], "not_dead": []}
    for job_id in job_ids:
        try:
            with session_scope() as session:
                requeued = store.requeue_dead(session, job_id)
        except store.JobLost:
            requeued = False
        result["requeued" if requeued else "not_dead"].append(job_id)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.jobs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="작업자가 살아 있는지, 밀린 일과 멈춘 일, 답하지 못한 말이 몇 개인지 보여 준다")
    again = commands.add_parser("requeue", help="멈춘(dead) 일을 처음부터 다시 줄 세운다")
    again.add_argument("job_ids", nargs="*", type=int, metavar="ID", help="생략하면 멈춘 일 전부")
    args = parser.parse_args(argv)
    shown: dict[str, Any] = status() if args.command == "status" else requeue(args.job_ids)
    print(json.dumps(shown, ensure_ascii=False, indent=2))
    return 1 if shown.get("not_dead") else 0


if __name__ == "__main__":
    sys.exit(main())
