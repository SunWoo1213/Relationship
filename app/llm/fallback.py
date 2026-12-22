from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from app.er.types import JudgeUnavailable
from app.llm.call import elapsed_ms_since

if TYPE_CHECKING:
    from app.agent.types import Proposal
    from app.agent.respond import QueryAnswer
    from app.api.schemas import PersonCardOut
    from app.briefing.types import BriefingInput, ComposedBriefing
    from app.memory.extract import ExistingFact, ExtractEvent
    from app.memory.types import Extraction

TRANSIENT_RATE_LIMIT_CODES = frozenset({"rate_limit_exceeded", "slow_down"})


def should_fall_back(exc: JudgeUnavailable) -> bool:
    import openai

    cause = exc.__cause__
    if isinstance(cause, openai.APIConnectionError):
        return True
    if isinstance(cause, openai.RateLimitError):
        return cause.code in TRANSIENT_RATE_LIMIT_CODES
    return isinstance(cause, openai.APIStatusError) and cause.status_code >= 500


@dataclass(frozen=True)
class FallbackStep:
    primary: Any
    fallback: Any

    def propose(self, utterance: str, now: datetime) -> Proposal:
        return self._run(lambda step: step.propose(utterance, now))

    def extract(
        self, person: str, existing_facts: Sequence[ExistingFact], events: Sequence[ExtractEvent]
    ) -> Extraction:
        return self._run(lambda step: step.extract(person, existing_facts, events))

    def answer(self, question: str, evidence: PersonCardOut, now: datetime) -> QueryAnswer:
        return self._run(lambda step: step.answer(question, evidence, now))

    def compose(self, briefing_input: BriefingInput) -> ComposedBriefing:
        return self._run(lambda step: step.compose(briefing_input))

    def _run(self, call: Callable[[Any], Any]) -> Any:
        started = time.monotonic()
        try:
            return call(self.primary)
        except JudgeUnavailable as primary_exc:
            if not should_fall_back(primary_exc):
                raise
            primary_error = str(primary_exc)
        try:
            result = call(self.fallback)
        except JudgeUnavailable as fallback_exc:
            raise JudgeUnavailable(
                f"{primary_error}+fallback:{fallback_exc}@{elapsed_ms_since(started)}ms"
            ) from fallback_exc
        llm_call = replace(
            result.llm_call,
            requested_model=self.primary.model,
            primary_error=primary_error,
            elapsed_ms=elapsed_ms_since(started),
        )
        return replace(result, llm_call=llm_call)
