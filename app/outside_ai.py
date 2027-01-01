from __future__ import annotations

import logging
from collections.abc import Callable, Hashable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, TypeVar

from app.agent import LoopError, Proposal, Proposer, QueryAnswer, build_propose_prompt, build_query_answer_prompt
from app.agent import propose as propose_step
from app.agent import respond as respond_step
from app.ai_log import log_ai_call
from app.embedding import EmbedderCallable, EmbeddingProvider, as_provider
from app.er import Judge
from app.er import judge as judge_step
from app.er.types import Judgement, JudgeUnavailable, ScoredCandidate
from app.observability import log_step_failed
from app.outside import Answers, ask
from app.tools.types import ToolError

if TYPE_CHECKING:
    from app.api.schemas import PersonCardOut

logger = logging.getLogger(__name__)

TURN_FAILURES = (LoopError, JudgeUnavailable, ToolError)

T = TypeVar("T")


@dataclass(frozen=True)
class Failed:
    error: Exception


@dataclass(frozen=True)
class OutsideAi:
    answers: Answers
    proposer: Proposer | None
    judging: Judge | None
    embedder: EmbeddingProvider | EmbedderCallable | None

    def _ask(self, step: str, seen: Hashable, call: Callable[[], T]) -> T:
        def outcome() -> T | Failed:
            try:
                return log_ai_call(step, call)
            except TURN_FAILURES as error:
                if step == "judge" and isinstance(error, JudgeUnavailable):
                    log_step_failed(logger, step, error, str(error))
                return Failed(error)

        answer = ask(self.answers, (step, seen), outcome)
        if isinstance(answer, Failed):
            raise answer.error
        return answer

    def propose(self, utterance: str, now: datetime) -> Proposal:
        def call() -> Proposal:
            return (self.proposer or propose_step.proposer_from_env()).propose(utterance, now)

        return self._ask("propose", build_propose_prompt(utterance, now), call)

    def judge(self, mention: str, utterance: str, candidates: list[ScoredCandidate]) -> Judgement:
        def call() -> Judgement:
            return (self.judging or judge_step.judge_from_env()).judge(mention, utterance, candidates)

        who_they_are = [replace(candidate, aliases=[]) for candidate in candidates]
        return self._ask("judge", judge_step.build_prompt(mention, utterance, who_they_are), call)

    def answer(self, question: str, evidence: PersonCardOut, now: datetime) -> QueryAnswer:
        def call() -> QueryAnswer:
            return respond_step.answerer_from_env().answer(question, evidence, now)

        return self._ask("query_answer", build_query_answer_prompt(question, evidence, now), call)

    def embed(self, texts: list[str]) -> list[list[float]]:
        def call() -> list[list[float]]:
            provider = as_provider(self.embedder)
            assert provider is not None
            return provider.embed(texts)

        return self._ask("embed", tuple(texts), call)
