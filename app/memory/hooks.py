from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.db.models import AgentTrace
from app.jobs.store import add_promotion
from app.memory.direct_facts import link_direct_facts
from app.memory.patterns import detect_patterns
from app.memory.types import MEMORY_TRACE_TOOL_NAME, STEP_MEMORY_ERROR
from app.observability import log_step_failed
from app.tools.context import ToolContext

logger = logging.getLogger(__name__)

_STAGE_PATTERN = "pattern"
_STAGE_PROMOTE = "promote"
_STAGE_DIRECT_FACT = "direct_fact"


def _record_memory_error(ctx: ToolContext, *, person_id: int, stage: str, error: Exception) -> None:
    payload: dict[str, Any] = {"person_id": person_id, "stage": stage, "error": type(error).__name__}
    log_step_failed(logger, f"memory_{stage}", error)
    ctx.session.add(
        AgentTrace(
            session_id=ctx.session_id,
            step=STEP_MEMORY_ERROR,
            tool_name=MEMORY_TRACE_TOOL_NAME,
            input={"person_id": person_id, "stage": stage},
            output=payload,
            tokens_in=0,
            tokens_out=0,
        )
    )
    ctx.session.flush()


def after_record(
    ctx: ToolContext,
    person_ids: Sequence[int],
    *,
    fact_keys_by_person: Mapping[int, Sequence[str]] | None = None,
    event_ids_by_person: Mapping[int, Sequence[int]] | None = None,
) -> None:
    fact_keys_by_person = fact_keys_by_person or {}
    event_ids_by_person = event_ids_by_person or {}

    all_person_ids: list[int] = list(person_ids)
    for pid in fact_keys_by_person:
        if pid not in all_person_ids:
            all_person_ids.append(pid)

    if not all_person_ids:
        return

    person_id = all_person_ids[0]
    stage = _STAGE_PATTERN
    failure: Exception | None = None
    try:
        with ctx.session.begin_nested():
            for person_id in person_ids:
                stage = _STAGE_PATTERN
                detect_patterns(ctx, person_id)
                stage = _STAGE_PROMOTE
                add_promotion(ctx.session, person_id)
            for person_id in all_person_ids:
                keys = list(fact_keys_by_person.get(person_id) or [])
                if not keys:
                    continue
                stage = _STAGE_DIRECT_FACT
                events_this_turn = list(event_ids_by_person.get(person_id) or [])
                link_direct_facts(ctx, person_id, keys, events_this_turn)
    except SQLAlchemyError:
        raise
    except Exception as exc:
        failure = exc

    if failure is not None:
        _record_memory_error(ctx, person_id=person_id, stage=stage, error=failure)
