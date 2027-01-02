from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.outside import Sessions
from app.settings import PRIVACY_NOTICE_VERSION, promote_min_events

LEASE_SECONDS = 90
MAX_ATTEMPTS = 5
FIRST_RETRY_SECONDS = 30
KEEP_DONE_DAYS = 7
WORKER_SILENT_SECONDS = 60


class JobLost(Exception):
    pass


@dataclass(frozen=True)
class Health:
    worker_up: bool
    has_dead: bool


@dataclass(frozen=True)
class ClaimedJob:
    id: int
    attempt: int
    kind: str
    person_id: int


def lock_account(session: Session, user_id: str) -> None:
    session.execute(text("SELECT 1 FROM users WHERE id = :u FOR NO KEY UPDATE"), {"u": user_id})


def lock_owner(session: Session, person_id: int) -> str:
    user_id = session.execute(
        text("SELECT user_id FROM persons WHERE id = :p FOR KEY SHARE"), {"p": person_id}
    ).scalar_one_or_none()
    if user_id is None:
        raise JobLost
    lock_account(session, user_id)
    return user_id


def add_promotion(session: Session, person_id: int) -> None:
    session.execute(
        text(
            "INSERT INTO jobs (kind, person_id) SELECT 'promote', :p"
            " WHERE (SELECT count(*) FROM events WHERE person_id = :p AND promoted_at IS NULL) >= :n"
            " ON CONFLICT (person_id) WHERE kind = 'promote' AND status = 'queued' DO NOTHING"
        ),
        {"p": person_id, "n": promote_min_events()},
    )


def claim(session: Session) -> ClaimedJob | None:
    row = session.execute(
        text(
            "UPDATE jobs SET status = 'running', attempt = attempt + 1,"
            " lease_until = clock_timestamp() + make_interval(secs => :lease)"
            " WHERE id = ("
            "  SELECT j.id FROM jobs j"
            "  JOIN persons p ON p.id = j.person_id"
            "  JOIN users u ON u.id = p.user_id AND u.privacy_notice_version >= :notice"
            "  WHERE j.kind = 'promote' AND j.status = 'queued' AND j.run_at <= now()"
            "  AND NOT EXISTS (SELECT 1 FROM jobs r"
            "   WHERE r.kind = 'promote' AND r.person_id = j.person_id AND r.status = 'running')"
            "  ORDER BY j.run_at, j.id LIMIT 1 FOR UPDATE OF j SKIP LOCKED)"
            " RETURNING id, attempt, kind, person_id"
        ),
        {"lease": LEASE_SECONDS, "notice": PRIVACY_NOTICE_VERSION},
    ).one_or_none()
    return None if row is None else ClaimedJob(*row)


def _change_mine(session: Session, job: ClaimedJob, changes: str, **values: Any) -> None:
    mine = session.execute(
        text(f"UPDATE jobs SET {changes} WHERE id = :id AND attempt = :attempt AND status = 'running' RETURNING id"),
        {"id": job.id, "attempt": job.attempt, **values},
    ).one_or_none()
    if mine is None:
        raise JobLost


def count_ai_call(session: Session, job: ClaimedJob) -> None:
    _change_mine(
        session,
        job,
        "ai_calls = ai_calls + 1, lease_until = clock_timestamp() + make_interval(secs => :lease)",
        lease=LEASE_SECONDS,
    )


def finish(session: Session, job: ClaimedJob) -> None:
    _change_mine(session, job, "status = 'done', lease_until = NULL, finished_at = clock_timestamp()")
    session.execute(
        text("DELETE FROM jobs WHERE person_id = :p AND kind = :k AND status = 'dead'"),
        {"p": job.person_id, "k": job.kind},
    )


def give_back(session: Session, job: ClaimedJob, error: str) -> Literal["queued", "dead"]:
    lock_owner(session, job.person_id)
    if job.attempt >= MAX_ATTEMPTS:
        _change_mine(
            session,
            job,
            "status = 'dead', lease_until = NULL, finished_at = clock_timestamp(), last_error = :error",
            error=error,
        )
        return "dead"
    session.execute(
        text("DELETE FROM jobs WHERE person_id = :p AND kind = :k AND status = 'queued'"),
        {"p": job.person_id, "k": job.kind},
    )
    _change_mine(
        session,
        job,
        "status = 'queued', lease_until = NULL, last_error = :error,"
        " run_at = clock_timestamp() + make_interval(secs => :wait)",
        error=error,
        wait=FIRST_RETRY_SECONDS * 2 ** (job.attempt - 1),
    )
    return "queued"


def take_back_expired(sessions: Sessions) -> None:
    with sessions() as session:
        expired = session.execute(
            text(
                "SELECT id, attempt, kind, person_id FROM jobs"
                " WHERE status = 'running' AND lease_until < clock_timestamp()"
            )
        ).all()
    for row in expired:
        try:
            with sessions() as session:
                give_back(session, ClaimedJob(*row), "lease_expired")
        except JobLost:
            continue


def delete_old_done(session: Session) -> None:
    session.execute(
        text("DELETE FROM jobs WHERE status = 'done' AND finished_at < now() - make_interval(days => :d)"),
        {"d": KEEP_DONE_DAYS},
    )


def beat(session: Session) -> None:
    session.execute(
        text(
            "INSERT INTO worker_heartbeat (seen_at) VALUES (clock_timestamp())"
            " ON CONFLICT (id) DO UPDATE SET seen_at = excluded.seen_at"
        )
    )


def health(session: Session) -> Health:
    row = session.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM worker_heartbeat"
            "  WHERE seen_at > clock_timestamp() - make_interval(secs => :silent)),"
            " EXISTS (SELECT 1 FROM jobs WHERE status = 'dead')"
        ),
        {"silent": WORKER_SILENT_SECONDS},
    ).one()
    return Health(*row)


def requeue_dead(session: Session, job_id: int) -> bool:
    person_id = session.execute(
        text("SELECT person_id FROM jobs WHERE id = :j AND status = 'dead'"), {"j": job_id}
    ).scalar_one_or_none()
    if person_id is None:
        return False
    lock_owner(session, person_id)
    kind = session.execute(
        text("DELETE FROM jobs WHERE id = :j AND status = 'dead' RETURNING kind"), {"j": job_id}
    ).scalar_one_or_none()
    if kind is None:
        return False
    session.execute(
        text(
            "INSERT INTO jobs (kind, person_id) VALUES (:k, :p)"
            " ON CONFLICT (person_id) WHERE kind = 'promote' AND status = 'queued' DO NOTHING"
        ),
        {"k": kind, "p": person_id},
    )
    return True
