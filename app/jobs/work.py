from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.er.types import JudgeUnavailable
from app.jobs import store
from app.memory.extract import ExistingFact, ExtractEvent, build_extract_prompt, extractor_from_env
from app.memory.promote import promote_person
from app.memory.types import Extraction
from app.observability import job_scope, note_user
from app.outside import Answers, Sessions, ask, replay
from app.tools.context import ToolContext

logger = logging.getLogger(__name__)


def _milliseconds_since(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _reason(error: Exception) -> dict[str, str | None]:
    code = str(error) if isinstance(error, JudgeUnavailable) else None
    return {"error_type": type(error).__name__, "code": code}


class _OutsideExtractor:
    def __init__(self, answers: Answers) -> None:
        self._answers = answers

    def extract(
        self, person: str, existing_facts: Sequence[ExistingFact], events: Sequence[ExtractEvent]
    ) -> Extraction:
        def call() -> Extraction:
            started = time.monotonic()
            outcome: dict[str, object] = {}
            try:
                extraction = extractor_from_env().extract(person, existing_facts, events)
                outcome = {"tokens_in": extraction.tokens_in, "tokens_out": extraction.tokens_out}
                return extraction
            except Exception as error:
                outcome = {**_reason(error)}
                raise
            finally:
                fields = {"step": "memory_extract", "ms": _milliseconds_since(started), **outcome}
                logger.info("ai_call", extra={"fields": fields})

        return ask(self._answers, build_extract_prompt(person, existing_facts, events), call)


def _promote(job: store.ClaimedJob, sessions: Sessions) -> None:
    def body(session: Session, answers: Answers) -> None:
        user_id = store.lock_owner(session, job.person_id)
        note_user(user_id)
        ctx = ToolContext(session=session, session_id=f"job:{job.id}", user_id=user_id)
        promote_person(ctx, job.person_id, _OutsideExtractor(answers))
        store.finish(session, job)
        store.add_promotion(session, job.person_id)

    replay(sessions, body, lambda session: store.count_ai_call(session, job))


def _attempt(job: store.ClaimedJob, sessions: Sessions) -> str:
    try:
        _promote(job, sessions)
        return "done"
    except store.JobLost:
        return "lost"
    except Exception as error:
        reason = _reason(error)
        logger.warning("step_failed", exc_info=error, extra={"fields": {"step": f"job_{job.kind}", **reason}})
        try:
            with sessions() as session:
                return store.give_back(session, job, ": ".join(part for part in reason.values() if part))
        except store.JobLost:
            return "lost"


def run(job: store.ClaimedJob, sessions: Sessions) -> None:
    with job_scope(f"{job.id}.{job.attempt}"):
        started = time.monotonic()
        outcome = _attempt(job, sessions)
        fields = {"kind": job.kind, "attempt": job.attempt, "outcome": outcome, "ms": _milliseconds_since(started)}
        logger.info("job_finished", extra={"fields": fields})
