"""Refs: P5-loop FIX-005 D1 D2 D12 D13 S3.2 S3.3 S3.4 원칙1 원칙2 원칙4 원칙7 원칙9 --
U4 해석 단계(`resolve_mentions()`) + U5 기록·응답 단계(`run_turn()`).

## 이 단위(U5)가 채우는 자리, 채우지 않는 자리

U4 는 **해석 구간**(`resolve_mentions()`)만 채웠다. U5 는 그 위에
**기록 구간**(게이트를 통과하고 `person_id` 가 확정된 제안만 실행)과
**응답 구간**(`app/agent/respond.py` 호출)을 얹어 `run_turn()` 하나로
잇는다 -- 인식(U2 `propose`) -> 게이트(U3 `check`) -> 해석(U4
`resolve_mentions`) -> 기록(U5) -> 응답(U5)이 한 턴 안에서 전부 돈다.
U7 이 파일 끝에 `resume_turn()` 을 더한다 -- `POST /answers/{question_id}`
뒤 절반(답 처리 -> 해석 단계부터 재개 -> 기록 -> 응답)이며, `run_turn()`
의 기록/응답 구간(`_record`/`build_reply`)과 해석 구간(`resolve_mentions`)
을 그대로 재사용한다("resume_turn 만 추가한다" -- U7 절 참고).

## 이 모듈이 하지 않는 것 (원칙1·2·4, 판정 표 6·19·23행)

- 확신도·두 임계치를 읽지도 비교하지도 않는다 -- `app.er.resolve()` 가
  이미 내린 `band`(merge/identity/new_person) 만 본다. 이 파일 어디에도
  임계치·확신도를 가리키는 영어 어휘를 쓰지 않는다(설명이 필요하면
  한국어 "확신도"로 쓴다). `resolve()` 가 만든 판정 근거(`ask_payload
  ["context"]` 안의 값)는 **키 이름을 적지 않고** 통째로 옮겨 담는다
  (`{**payload["context"], ...}`) -- 어떤 값이 들어 있는지 이 파일이
  검사하지 않는다.
- `create_person`/`update_person` 을 직접 부르지 않는다 -- `merge` 경로의
  별칭 누적은 `apply_resolution()` 안에서 `update_person` 이 대신
  불린다. `create_person` 은 재개 경로(U7)에서, 답한 `new_person` 질문과
  함께만 실행된다(D1). 이 파일 소스에는 이 두 이름을 여는 괄호와 함께
  적은 호출문 표기가 없다(판정 표 5a·5b -- U4 는 이 두 툴을 부르지
  않는다).
- `pending_questions` 를 직접 쓰지 않는다 -- `context` 를 확장하는 유일한
  길은 `dataclasses.replace(resolution, ask_payload=...)` 뒤
  `apply_resolution()` -> `ask_user` 뿐이다(판정 표 23행). 이 파일은 대기
  질문 ORM 모델을 import 하지 않는다(그 이름 자체도 이 파일 어디에도
  쓰지 않는다, 판정 표 23행 grep 대상).

## R-25 (이 단위에서 정한다, 02-plan-verify 211행)

**(ㄱ) `create_person`(hint_only) 힌트가 어느 언급에 붙는가.** 게이트가
`hint_only` 로 통과시킨 `create_person` 제안의 `relation_tag`/`hierarchy`
는, 그 제안의 `args["display_name"]` 또는 `args["aliases"]` 안에 언급
문자열과 **글자 그대로 같은 값**이 있을 때만 그 언급의 힌트로 쓴다
(`_match_create_person_hints`). 부분 일치·유사도 매칭은 오귀속(다른
사람의 태그가 엉뚱한 언급에 붙는 것) 위험이 있어 쓰지 않는다. 이미
힌트가 붙은 언급에는 먼저 매칭된 제안만 쓰고, 어느 언급과도 매칭되지
않는 제안은 조용히 버려진다 -- `create_person` 자체가 `hint_only` 라
실행되지 않으므로(D1) 버려져도 데이터 손실이 없고, 힌트가 없으면
`resolve()` 가 스스로 사전 기반으로 힌트를 유도한다(`hints=None`).

**(ㄴ) `held_drafts` 와 `pending_calls` 의 구분.** `pending_calls` 는
재개(U7)가 그대로 재실행할 근거(제안 인덱스·이름·인자)이고, 절대
버리지 않는다. `held_drafts` 는 그것과 **다른** 정보다 -- 사람이 읽는
미리보기(`content`/`title` 앞 200자)뿐이고 재실행에는 쓰이지 않는다
(`_preview_drafts`). `LOOP_MAX_RESUME_BYTES` 를 넘으면 `held_drafts` 만
통째로 비우고 `dropped` 에 버린 개수를 남긴다 -- `pending_calls` 는
그대로 두므로 재개 자체는 깨지지 않는다(01-plan 83행 마지막 문장).

## 순차 처리와 첫 되묻기에서 턴 종료 (결정 C(i)·D(i))

언급을 처음 등장한 순서대로 하나씩 해석한다. `merge` 면 `person_id` 를
확정하고 다음 언급으로 넘어간다 -- 이미 확정된 언급에 딸린 제안은
기록 단계(U5)가 이 함수가 돌려준 `person_ids` 맵으로 바로 실행하므로
재개 재료(`pending_calls`)에 담지 않는다(결정 D(i) "확정분은 그대로
저장, 미확정분만 보류"). **예외 한 종류**(사용자 수정 요청 2026-09-24,
아래 "일정 시각 미확정" 절): 확정된 언급이라도 그 제안이 `scheduled_at`
미확정 `add_schedule` 이면 `_pending_calls_from` 이 이 예외를 담아
`pending_calls` 에 넣는다 -- 이 턴은 어차피 다른 언급 때문에 되묻기로
끝나므로 기록 단계가 그 제안을 실행할 수도, 두 번째 질문을 낼 수도
없기 때문이다. `identity`/`new_person` 이 나오면 그 언급과 그 뒤로
아직 손대지 않은 모든 언급의 제안을 `pending_calls` 로 묶어 그 자리에서
턴을 끝낸다(결정 C(i)) -- 이후 언급은 아예 `resolve()` 를 부르지도
않는다.

## U5 기록 구간 -- `run_turn()`

`run_turn(ctx, utterance, *, proposer=None, judge=None, config=None)` 은
인식(`app.agent.propose`) -> 게이트(`app.agent.gate.check`) ->
`resolve_mentions()`(위) -> 기록 -> 응답(`app.agent.respond.build_reply`)
을 잇는다. `proposer` 를 생략하면 `proposer_from_env()`(실 LLM, 운영
경로)를 쓴다 -- 테스트는 `FakeProposer` 를 주입해 네트워크 0 으로 돈다.
`judge`/`config` 는 그대로 `resolve_mentions()` 에 넘길 뿐 이 함수가
내용을 보지 않는다(원칙1·2·4, 위 절과 같은 이유).

**기록 대상**: 게이트가 `bucket="execute"` 로 통과시키고(`GateVerdict.
accepted`), 그 제안의 `args["person"]`(언급)이 해석 구간에서 `merge` 로
확정된(`outcome.person_ids` 안에 있는) 제안만 실행한다. `args["person"]`
자리는 실행 직전 **코드가** 그 `person_id` 로 치환한다(01-plan U5 "`args.
person` 을 코드가 `person_id` 로 치환") -- LLM 이 준 값은 언급 문자열
그대로 남아 있을 뿐 한 번도 `person_id` 로 취급되지 않는다. 언급이 아직
확정되지 않은 제안(해석 구간이 되묻기로 멈춰 아예 `resolve()` 를 타지
않은 것들)은 **저장하지 않는다** -- 이미 해석 구간이 그 제안들을
`context["resume"]["pending_calls"]` 에 실어 두었으므로(위 "순차 처리"
절) 여기서 다시 담지 않는다(이중 기록 금지).

`update_person` 실행은 판정 표 5b 허용 목록의 (ㄱ) 자리다 -- 게이트가
`display_name` 있는 제안을 이미 `needs_confirmation` 으로 거부했으므로
(U3), 여기 닿는 제안은 항상 `facts`/`new_alias` 뿐이다. `create_person`
은 `bucket="hint_only"` 라 애초에 이 기록 대상 집합에 없다(D1 -- 재개
경로에서만, U7).

**R-24(02-plan-verify 210행, 이 단위에서 정한다) -- `failed[]` 와 U6
예외 범위의 관계**: 기록 단계는 제안 **하나마다** `app.tools.types.
ToolError` 를 잡아 `loop_record.output.failed[]` 에 담고 다음 제안으로
넘어간다(확정분을 그대로 저장하는 결정 D(i)와 같은 방향 -- 제안 하나의
실패가 같은 턴의 다른 제안 실행을 막지 않는다). `run_turn` 밖으로 나가는
것은 `ToolError` 가 아닌 예외(공급자 오류·`LoopError`·`SQLAlchemyError`
등)뿐이고, 그것을 잡을지/어떻게 응답으로 내릴지는 **U6 의 라우트**가
정한다(01-plan 93행 "삼키는 것은 `LoopError` 계층·공급자 오류·`ToolError`
계층뿐" 은 라우트 단의 규약이지, 기록 단계가 `ToolError` 를 라우트까지
올려 보낸다는 뜻이 아니다) -- `loop_record` 가 "정확히 1행"(U1 81행)이
되려면 기록 단계 자신이 먼저 `ToolError` 를 소비해야 하기 때문이다.

**일정 시각 미확정(결정 K(i)·M-2(i))**: `add_schedule` 제안의
`scheduled_at` 이 `None`(게이트 R-23 이 통과시킨 "미확정")이면, **해석
구간이 아직 되묻기로 멈추지 않은 턴에 한해** `add_schedule` 을 부르지
않고 `ask_user(kind="schedule")` 를 직접 부른다(`_ask_schedule`). 그
시점 이후의(자기 자신 포함) 모든 실행 대상 제안은 `pending_calls` 로
옮겨 담고 턴을 끝낸다 -- 결정 C(i) "첫 되묻기에서 턴 종료"를 해석
구간뿐 아니라 기록 구간에도 같은 규칙으로 적용한 것이다(이 단위에서
정한다).

**해석 구간이 이미 되묻기로 멈춰 있던 턴**(identity/new_person 질문이
이미 나갔다, 사용자 수정 요청 2026-09-24)이라면 한 턴에 질문은 하나만
나간다는 규칙을 지키기 위해 **두 번째 질문을 만들지 않는다** -- 그렇다고
`add_schedule(ctx, person_id, title, None)` 을 강행해 `InvalidValue` 로
잃어버리지도 않는다(이전 구현은 그렇게 했으나, 방금 merge 로 확정한
인물 연결에 딸린 제안을 실패로 버리는 것이었다). 대신 해석 구간
(`_pending_calls_from`)이 이 제안을 **예외로** 그 되묻기 질문의
`context["resume"]["pending_calls"]` 에 이미 실어 두었으므로(위 "순차
처리" 절 D(i) 의 "merge 된 언급은 바로 실행" 원칙에 대한 유일한 예외),
기록 단계는 이 제안을 건너뛰기만 한다(`_needs_schedule_question()` 로
판정, 이중 기록 금지). 재개(U7)가 그 질문에 답한 뒤 이 제안을 다시
실행하려다 시각이 여전히 없다는 것을 보고 **그 자리에서 새 `schedule`
질문**을 띄운다 -- 01-plan U7 "재개 중 남은 언급의 `resolve()` 가 다시
되묻거나 `schedule` 질문이 나오면 그 자리에서 재개 턴을 끝내고"
흐름(R-14 "identity 답 뒤 schedule 질문"과 같은 모양)을 그대로 따른다.

**판정 함수 단일 출처**: "`add_schedule` 인데 `scheduled_at` 이 없다"는
조건은 `_needs_schedule_question()` 하나로 고정한다 -- 해석 구간의 예외
(`_pending_calls_from`)와 기록 구간의 두 분기(질문을 새로 낼지, 건너뛸지)
가 전부 이 함수를 부른다(R-12 "같은 검사를 두 자리에서 하지 않는다").

**후보 시각 생성 규칙(M-2(i), 이 단위에서 정한다)**: `ctx.now()` 기준
내일·모레 저녁 7시(같은 tzinfo) 두 후보 + "모르겠어요"(`SCHEDULE_
UNKNOWN_OPTION`). 발화 속 상대 날짜("다음 주 금요일" 등)를 다시 파싱하지
않는다 -- `scheduled_at` 이 확정되지 않았다는 것은 이미 인식 단계(U2)가
"언제"를 절대 시각으로 바꾸지 못했다는 뜻이므로, 발화를 다시 해석하려
들지 않고 `now` 이후 가장 가까운 이틀을 후보로 제시해 사용자가 직접
고르게 한다(`_schedule_candidates`).

## 사용자 시간대 (FIX-005)

`_record_impl` 이 읽는 `now`(→ `_ask_schedule`/`_schedule_candidates`의
기준 시각과 `_execute_call` 의 `occurred_at` 대체값으로 쓰인다)와
`run_turn` 이 인식 프롬프트에 넘기는 `now` 는 모두 `ctx.now().astimezone(
user_timezone())` 로 사용자 시간대(`APP_TIMEZONE`, 기본 `Asia/Seoul`)를
붙인 뒤 쓴다. `ctx.now()` 자체(UTC)와 DB 저장(`timestamptz`)은 그대로다
-- `astimezone()` 은 같은 절대 시각의 **표현**만 바꾸므로, `occurred_at`
대체값으로 그대로 써도 저장되는 순간은 이전과 같다. 실제 값이 바뀌는
자리는 (a) 인식 프롬프트의 `now` 문자열(칩·LLM 판단의 기준 벽시계 시각)과
(b) `_schedule_candidates` 가 내일·모레를 계산하는 달력 연산 두 곳뿐이다
(FIX-005 증상 -- 이 두 자리가 UTC 로 계산되면 칩 문구와 저장값의 "저녁
7시"가 실제로는 다른 현지 시각을 가리켰다).

## 이 모듈이 하지 않는 것 (U5 추가분)

- 응답 문장을 스스로 조립하지 않는다 -- `app/agent/respond.py::
  build_reply()` 하나가 유일한 조립 지점이다(결정 B(i), 원칙7 -- 상담성
  문장이 생길 자리를 코드 구조로 없앤다).
- 게이트·인식 결과를 다시 검증하지 않는다 -- `GateVerdict.accepted` 를
  그대로 신뢰하고, 인자 스키마·화이트리스트를 다시 확인하지 않는다
  (R-12 "같은 검사를 두 자리에서 하지 않는다").

## 조회 분기 (P5b-query-turn U4, CR-004·D16)

인식 제안의 `intent` 가 `"query"` 이면 게이트 직후 `_run_query_turn()` 하나로
빠진다 -- 기록 단계(`resolve_mentions`·`_record`·`after_record`)와 기록 툴
4종은 이 경로에서 부르지 않고, 저장되는 행이 0 이다(`TurnResult.stored` 전부 0).
언급은 제안의 `search_person.query`/그 밖 툴의 `person` 에서 읽고(게이트 판정과
무관), 언급마다 `resolve()` 만 부른다. merge 는 `apply_resolution()` 없이 그
인물로 확정하고 남은 언급은 해석하지 않으며, new_person 은 질문 없이 "기록
없음" 목록에 넣고, identity 만 `apply_resolution()`(되묻기)으로 턴을 끝낸다.
확정된 인물의 카드(`get_person_card`)를 근거로 답을 만들고 -- 검증 실패·공급자
오류·근거 0건이면 LLM 없이 템플릿 -- `loop_query` trace 1행을 남긴다. 루프는
이번에도 확신도 값을 읽지 않는다(`band` 만). 조회 턴이 낸 identity 되묻기의
답은 `resume_turn()` 이 `_resume_query_turn()` 으로 받아 같은 꼬리
(`_query_finish`)로 답한다 -- 재개도 별칭 누적 없이 저장 0 이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from app import tools as app_tools
from app.agent.gate import REASON_BAD_ARGS
from app.agent.gate import check as gate_check
from app.agent.propose import Proposer, proposer_from_env
from app.agent.respond import (
    QUERY_MORE_HINT,
    QUERY_ONE_AT_A_TIME_HINT,
    QueryAnswerer,
    build_reply,
    has_evidence,
    no_mention_reply,
    no_record_reply,
    template_query_answer,
    validate_query_answer,
)
from app.agent.types import (
    BUCKET_EXECUTE,
    BUCKET_HINT_ONLY,
    INTENT_QUERY,
    INTENT_RECORD,
    STEP_LOOP_QUERY,
    NEW_PERSON_TAG_OPTIONS,
    SCHEDULE_UNKNOWN_OPTION,
    STEP_LOOP_EXTRACT,
    STEP_LOOP_GATE,
    STEP_LOOP_RECORD,
    STEP_LOOP_RESOLVE_DONE,
    STEP_LOOP_RESUME,
    STEP_LOOP_TURN,
    LOOP_TRACE_TOOL_NAME,
    AcceptedProposal,
    GateLimits,
    GateVerdict,
    PendingCall,
    PendingResume,
    Proposal,
    ResumeInput,
    ScheduleResumeRef,
    StoredSummary,
    ToolCallProposal,
    TurnResult,
)
from app.db.models import HIERARCHIES, RELATION_TAGS
from app.er import (
    NEW_PERSON_CONFIRM_OPTION,
    NEW_PERSON_REJECT_OPTION,
    ERConfig,
    Judge,
    JudgeUnavailable,
    Resolution,
    apply_resolution,
    resolve,
)
from app.llm.call import LlmCall, llm_trace
from app.memory import FactExtractor, after_record
from app.settings import (
    LOOP_MAX_MENTIONS,
    LOOP_MAX_RESUME_BYTES,
    PATTERN_KEY_PREFIX,
    QUERY_TIMELINE_LIMIT,
    user_timezone,
)
from app.tools.context import ToolContext, amend_trace_output, to_jsonable, traced
from app.tools.types import AFFIRMATIVE_KEY, PendingQuestionOut, PersonNotFound, ToolError

# ---------------------------------------------------------------------------
# 해석 구간 산출물 -- `run_turn`(U5)이 기록 단계를 이어가는 재료
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MentionDecision:
    """언급 하나의 해석 결과 요약(`loop_resolve_done.output.decisions[]`).

    `resolution` 은 이 파일 밖(향후 U5·테스트)이 같은 `Resolution` 으로
    `app.er.apply_resolution()` 을 다시 부를 수 있게 남겨 두는 참조용
    필드다 -- `to_dict()` 에는 담지 않는다(그 전체 내용은 이미 `er_resolve`
    trace 행에 있다, 이중 출처 금지). `trace_id` 로 그 행을 가리킨다."""

    mention: str
    index: int
    band: str
    person_id: int | None = None
    pending_question_id: int | None = None
    trace_id: int | None = None
    resolution: Resolution | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mention": self.mention,
            "index": self.index,
            "band": self.band,
            "person_id": self.person_id,
            "pending_question_id": self.pending_question_id,
            "trace_id": self.trace_id,
        }


@dataclass(frozen=True)
class ResolveOutcome:
    """`resolve_mentions()` 반환값 -- `loop_resolve_done.output` 스키마.

    `person_ids`: `merge` 로 확정된 언급 -> `person_id`(기록 단계가
    `args["person"]` 자리를 이 값으로 치환한다). `stopped=True` 면
    되묻기로 이 턴이 끝났다는 뜻(결정 C(i)) -- `pending_question_id` 가
    채워지고, 아직 손대지 않은 언급은 아예 `resolve()` 를 타지 않았다.
    """

    person_ids: dict[str, int] = field(default_factory=dict)
    decisions: list[MentionDecision] = field(default_factory=list)
    stopped: bool = False
    pending_question_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "person_ids": dict(self.person_ids),
            "decisions": [d.to_dict() for d in self.decisions],
            "stopped": self.stopped,
            "pending_question_id": self.pending_question_id,
        }


# ---------------------------------------------------------------------------
# 언급 목록 + create_person 힌트 매칭 (R-25 (ㄱ))
# ---------------------------------------------------------------------------


def _ordered_mentions(
    proposal: Proposal, verdict: GateVerdict
) -> tuple[list[str], dict[str, int]]:
    """`accepted`(`execute` 버킷) 안의 서로 다른 `person` 언급을 처음
    등장한 순서대로 모은다(결정 C(i) "순차 처리"). 둘째 반환값은 언급 ->
    그 언급이 처음 나타난 `tool_calls[]` 인덱스(관측성 표시용,
    `MentionDecision.index`)."""

    mentions: list[str] = []
    first_index: dict[str, int] = {}
    for accepted in verdict.accepted:
        if accepted.bucket != BUCKET_EXECUTE:
            continue
        mention = proposal.tool_calls[accepted.index].args.get("person")
        if not isinstance(mention, str) or not mention:
            continue
        if mention not in first_index:
            first_index[mention] = accepted.index
            mentions.append(mention)
    return mentions, first_index


def _match_create_person_hints(
    proposal: Proposal, verdict: GateVerdict, mentions: list[str]
) -> dict[str, dict[str, str]]:
    """R-25 (ㄱ) -- `create_person`(`hint_only`) 제안의 `relation_tag`/
    `hierarchy` 를 어느 언급에 붙일지 정한다(모듈 docstring 참고).
    반환값에 없는 언급은 힌트가 없다는 뜻이고, `resolve_mentions` 는 그
    언급을 `hints=None` 으로 넘겨 ER 의 사전 기반 유도에 맡긴다."""

    mention_set = set(mentions)
    matched: dict[str, dict[str, str]] = {}
    for accepted in verdict.accepted:
        if accepted.bucket != BUCKET_HINT_ONLY:
            continue
        args = proposal.tool_calls[accepted.index].args

        names: set[str] = set()
        display_name = args.get("display_name")
        if isinstance(display_name, str):
            names.add(display_name)
        for alias in args.get("aliases") or []:
            if isinstance(alias, str):
                names.add(alias)

        target = next((m for m in mentions if m in names and m in mention_set), None)
        if target is None or target in matched:
            continue

        hint: dict[str, str] = {}
        relation_tag = args.get("relation_tag")
        if relation_tag in RELATION_TAGS:
            hint["relation_tag"] = relation_tag
        hierarchy = args.get("hierarchy")
        if hierarchy in HIERARCHIES:
            hint["hierarchy"] = hierarchy
        if hint:
            matched[target] = hint
    return matched


# ---------------------------------------------------------------------------
# 되묻기 재료 -- `pending_calls`(재실행 근거)·`held_drafts`(버려도 되는 미리보기)
# ---------------------------------------------------------------------------


def _needs_schedule_question(name: str, args: dict[str, Any]) -> bool:
    """`add_schedule` 제안인데 `scheduled_at` 이 아직 확정되지 않았는가
    (결정 K(i)·M-2(i)). U4(`_pending_calls_from` 의 예외)·U5(기록 단계)가
    같은 판정을 공유한다(단일 출처) -- 두 자리에서 다른 조건을 쓰면 등식이
    깨진다(사용자 수정 요청 2026-09-24)."""

    return name == "add_schedule" and args.get("scheduled_at") is None


def _pending_calls_from(
    proposal: Proposal, verdict: GateVerdict, resolved_mentions: set[str]
) -> list[PendingCall]:
    """게이트를 통과했지만(`execute` 버킷) 아직 `person_id` 가 확정되지
    않은 언급에 딸린 제안 -- 첫 되묻기 시점까지 `merge` 로 확정된 언급
    (`resolved_mentions`)은 기록 단계(U5)가 `person_ids` 맵으로 바로
    실행하므로 여기 담지 않는다(결정 D(i)).

    **예외(사용자 수정 요청 2026-09-24)**: `merge` 로 이미 확정된 언급이라도
    그 제안이 `scheduled_at` 미확정 `add_schedule` 이면 이 목록에 **담는다**.
    이유: 이 턴은 이미 다른 언급 때문에 되묻기로 끝나므로(한 턴에 질문은
    하나만, 결정 C(i)) 기록 단계가 이 제안을 위해 **두 번째** `ask_user`
    를 부를 수 없다 -- 그렇다고 `scheduled_at=None` 으로 `add_schedule` 을
    강행해 `InvalidValue` 로 잃어버리면(이전 구현) 사용자가 방금 확정한
    인물 연결이 헛수고가 된다. 이 되묻기가(identity/new_person 답으로)
    재개되면 U7 이 이 `pending_calls` 항목을 이어 실행하다 마찬가지로
    시각이 없다는 것을 보고 `schedule` 질문을 새로 띄운다(01-plan U7
    "재개 중 남은 언급의 resolve() 가 다시 되묻거나 schedule 질문이 나오면
    그 자리에서 재개 턴을 끝내고" 흐름 그대로 -- R-14 "identity 답 뒤
    schedule 질문"과 같은 모양). 판정 함수는 `_needs_schedule_question()`
    하나로 U5 기록 단계와 공유한다(이중 판정 금지)."""

    calls: list[PendingCall] = []
    for accepted in verdict.accepted:
        if accepted.bucket != BUCKET_EXECUTE:
            continue
        args = proposal.tool_calls[accepted.index].args
        mention = args.get("person")
        is_resolved = isinstance(mention, str) and mention in resolved_mentions
        if is_resolved and not _needs_schedule_question(accepted.name, args):
            continue
        calls.append(PendingCall(index=accepted.index, name=accepted.name, args=dict(args)))
    return calls


_PREVIEW_FIELDS: tuple[str, ...] = ("content", "title")


def _preview_drafts(pending_calls: list[PendingCall]) -> list[dict[str, Any]]:
    """R-25 (ㄴ) -- `held_drafts`: 사람이 읽는 보조 요약뿐이고 재실행에는
    쓰이지 않는다(모듈 docstring 참고)."""

    drafts: list[dict[str, Any]] = []
    for call in pending_calls:
        preview: dict[str, Any] = {"name": call.name}
        for key in _PREVIEW_FIELDS:
            value = call.args.get(key)
            if isinstance(value, str):
                preview[key] = value[:200]
        drafts.append(preview)
    return drafts


def _apply_resume_byte_limit(resume: PendingResume, *, limit: int) -> PendingResume:
    """M-0 "크기 통제" 이중 안전장치 -- `resume` 전체 직렬화가 `limit`
    을 넘으면 `held_drafts` 만 비우고 `dropped` 에 버린 개수를 남긴다.
    `pending_calls` 는 손대지 않는다(판정 표 24행). `pending_calls[].args`
    에는 아직 문자열로 바뀌지 않은 `datetime` 이 섞여 있을 수 있어
    (`add_event.occurred_at` 등) `to_jsonable`(`ask_user` 가 저장 직전에
    쓰는 것과 같은 변환)로 먼저 정규화한 뒤 크기를 잰다 -- 실제 저장될
    바이트 수와 어긋나지 않게 한다."""

    encoded = json.dumps(to_jsonable(resume.to_dict()), ensure_ascii=False).encode("utf-8")
    if len(encoded) <= limit:
        return resume
    return replace(resume, held_drafts=[], dropped=len(resume.held_drafts))


# ---------------------------------------------------------------------------
# M-0 -- `context` 확장 (identity: "resume" 한 키 / new_person: M-1(d)·M-3 안 A)
# ---------------------------------------------------------------------------


def _extend_identity_payload(resolution: Resolution, resume: PendingResume) -> Resolution:
    """`identity` 질문은 `"resume"` 한 키만 더한다 -- 질문 문구·`options`
    등 ER 원본은 그대로다(M-0)."""

    payload = resolution.ask_payload
    assert payload is not None
    context = {**payload["context"], "resume": resume.to_dict()}
    return replace(resolution, ask_payload={**payload, "context": context})


def _extend_new_person_payload(resolution: Resolution, resume: PendingResume) -> Resolution:
    """M-1(d) + M-3 안 A -- 힌트 유무와 관계없이 항상 태그 옵션(5) + ER
    원본 부정 옵션으로 교체한다. `relation_tag` 는 언제나 답에서만
    온다(재개, U7) -- `hints` 는 위계 판단에만 쓰인다."""

    payload = resolution.ask_payload
    assert payload is not None
    negative = [o for o in payload["options"] if o not in payload["affirmative_options"]]
    tags = list(NEW_PERSON_TAG_OPTIONS)
    context = {
        **payload["context"],
        AFFIRMATIVE_KEY: tags,
        "resume": resume.to_dict(),
    }
    new_payload = {
        **payload,
        "options": tags + negative,
        "affirmative_options": tags,
        "context": context,
    }
    return replace(resolution, ask_payload=new_payload)


def _extend_for_ask(
    resolution: Resolution,
    *,
    mention: str,
    hints: dict[str, str],
    pending_calls: list[PendingCall],
    resume_byte_limit: int,
) -> Resolution:
    """되묻기로 이어질 `resolution` 에 재개 재료(`PendingResume`)를 얹은
    새 `Resolution` 을 만든다. `apply_resolution()` 을 부르기 전에
    호출해야 한다(M-0)."""

    resume = PendingResume(
        mention=mention,
        hints=dict(hints),
        pending_calls=pending_calls,
        held_drafts=_preview_drafts(pending_calls),
        dropped=0,
    )
    if resolution.band == "new_person":
        tags = list(NEW_PERSON_TAG_OPTIONS)
        # strict=True -- app/agent/types.py 모듈 레벨 assert 가 두 튜플의
        # 길이가 같음을 보장한다(1:1 매핑, FIX-021).
        resume = replace(resume, tag_by_answer=dict(zip(tags, RELATION_TAGS, strict=True)))

    resume = _apply_resume_byte_limit(resume, limit=resume_byte_limit)

    if resolution.band == "new_person":
        return _extend_new_person_payload(resolution, resume)
    return _extend_identity_payload(resolution, resume)


# ---------------------------------------------------------------------------
# 해석 구간 본체
# ---------------------------------------------------------------------------


def _resolve_mentions_impl(
    ctx: ToolContext,
    proposal: Proposal,
    verdict: GateVerdict,
    utterance: str,
    *,
    judge: Judge | None,
    config: ERConfig | None,
    resume_byte_limit: int,
    preresolved: dict[str, int] | None = None,
) -> ResolveOutcome:
    mentions, first_index = _ordered_mentions(proposal, verdict)
    hints_by_mention = _match_create_person_hints(proposal, verdict, mentions)

    #: U7 -- 재개(`resume_turn`)가 이번 답으로 이미 확정한 언급(`person_ids`
    #: 시드). `run_turn`(인식부터 도는 첫 턴)은 이 인자를 넘기지 않아 빈
    #: dict 그대로다 -- 기존 동작은 바뀌지 않는다.
    person_ids: dict[str, int] = dict(preresolved or {})
    decisions: list[MentionDecision] = []

    for mention in mentions:
        if mention in person_ids:
            # U7 -- 이미 확정된 언급(재개 답이 가리키는 인물)은 resolve()
            # 를 다시 부르지 않는다(결정 E, 원칙8 재현성). `trace_id=None`
            # 은 "이번 해석 구간에서 새로 만든 er_resolve 행이 없다"는
            # 뜻일 뿐이다 -- 확정 자체의 근거(merge/create_person)는 그
            # 답을 처리한 `resume_turn` 이 이미 다른 tool_call 행으로
            # 남겼다.
            decisions.append(
                MentionDecision(
                    mention=mention,
                    index=first_index[mention],
                    band="merge",
                    person_id=person_ids[mention],
                )
            )
            continue

        hints = hints_by_mention.get(mention)
        resolution = resolve(ctx, mention, utterance, hints, judge=judge, config=config)

        if resolution.band == "merge":
            applied = apply_resolution(ctx, resolution)
            assert applied.person_id is not None
            person_ids[mention] = applied.person_id
            decisions.append(
                MentionDecision(
                    mention=mention,
                    index=first_index[mention],
                    band="merge",
                    person_id=applied.person_id,
                    trace_id=applied.trace_id,
                    resolution=resolution,
                )
            )
            continue

        # identity / new_person -- 되묻기로 이 턴을 끝낸다(결정 C(i)).
        pending_calls = _pending_calls_from(proposal, verdict, set(person_ids))
        resolution = _extend_for_ask(
            resolution,
            mention=mention,
            hints=hints_by_mention.get(mention, {}),
            pending_calls=pending_calls,
            resume_byte_limit=resume_byte_limit,
        )
        applied = apply_resolution(ctx, resolution)
        decisions.append(
            MentionDecision(
                mention=mention,
                index=first_index[mention],
                band=resolution.band,
                pending_question_id=applied.pending_question_id,
                trace_id=applied.trace_id,
                resolution=resolution,
            )
        )
        return ResolveOutcome(
            person_ids=person_ids,
            decisions=decisions,
            stopped=True,
            pending_question_id=applied.pending_question_id,
        )

    return ResolveOutcome(person_ids=person_ids, decisions=decisions, stopped=False)


def resolve_mentions(
    ctx: ToolContext,
    proposal: Proposal,
    verdict: GateVerdict,
    utterance: str,
    *,
    judge: Judge | None = None,
    config: ERConfig | None = None,
    resume_byte_limit: int | None = None,
    preresolved: dict[str, int] | None = None,
) -> ResolveOutcome:
    """U4 해석 구간의 공개 진입점. 게이트를 통과한 제안이 가리키는
    언급마다 `app.er.resolve()` -> `app.er.apply_resolution()` 을 부른다
    (모듈 docstring "순차 처리와 첫 되묻기에서 턴 종료").

    `judge`/`config` 는 `app.er.resolve()` 에 그대로 전달만 한다 -- 이
    함수는 그 값들의 내용을 보지 않는다(원칙1·2·4, 확신도 판정은 ER
    안에서만). 회귀 테스트는 `judge=FakeJudge(...)` 를 주입해 실 LLM 호출
    없이 결정적으로 돈다. `resume_byte_limit` 을 생략하면
    `app.settings.LOOP_MAX_RESUME_BYTES` 를 쓴다(테스트는 작은 값을 주입해
    상한 초과 케이스를 재현한다, `GateConfig` 와 같은 관례).

    `preresolved`(U7 재개 전용, 기본 `None`)는 이미 확정된 언급 ->
    `person_id` 시드다 -- `run_turn`(첫 턴)은 이 인자를 넘기지 않으므로
    기존 동작은 바뀌지 않는다. `resume_turn` 이 답으로 확정한 언급을 다시
    `resolve()` 하지 않기 위해서만 쓴다(결정 E).

    `agent_traces` 에 `step="loop_resolve_done"` 행 1개를 남긴다 --
    `output` 은 `ResolveOutcome.to_dict()`(언급별 결정 요약). `judge`/
    `config` 는 JSON 으로 의미 있게 직렬화되지 않으므로(`app.er.resolve()`
    와 같은 이유) 클로저로 감싸 trace 입력에 나타나지 않게 한다."""

    limit = resume_byte_limit if resume_byte_limit is not None else LOOP_MAX_RESUME_BYTES

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_RESOLVE_DONE)
    def _traced_resolve_mentions(
        ctx: ToolContext,
        proposal: Proposal,
        verdict: GateVerdict,
        utterance: str,
        resume_byte_limit: int,
    ) -> ResolveOutcome:
        return _resolve_mentions_impl(
            ctx,
            proposal,
            verdict,
            utterance,
            judge=judge,
            config=config,
            resume_byte_limit=resume_byte_limit,
            preresolved=preresolved,
        )

    return _traced_resolve_mentions(ctx, proposal, verdict, utterance, limit)


# ---------------------------------------------------------------------------
# U5 -- 인식/게이트 단계를 loop_extract/loop_gate trace 로 감싸는 얇은 래퍼
# (인식·게이트 자체 구현은 U2 propose.py·U3 gate.py 의 몫 -- 여기서는 그
# 결과를 trace 로 남기는 것만 한다, R-16·결정 F)
# ---------------------------------------------------------------------------


def _propose(ctx: ToolContext, utterance: str, now: datetime, proposer: Proposer) -> Proposal:
    """`loop_extract` trace 행 1개(01-plan 범위 27행 "인식 단계"). `proposer`
    는 클로저로 감싼다 -- trace `input` 에 공급자 객체가 그대로 찍히지
    않게 한다(`resolve_mentions` 가 `judge`/`config` 를 다루는 것과 같은
    방식)."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_EXTRACT)
    def _traced(ctx: ToolContext, utterance: str, now: datetime) -> Proposal:
        return proposer.propose(utterance, now)

    return _traced(ctx, utterance, now)


def _gate(ctx: ToolContext, proposal: Proposal) -> GateVerdict:
    """`loop_gate` trace 행 1개(결정 F -- L(iii) 반영으로 더해진 step).
    `gate.check()` 는 세션을 건드리지 않는 순수 함수이므로(U3), 이 함수가
    trace 를 남기는 유일한 이유는 `agent_traces` 에 게이트 판정을
    기록하기 위해서다."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_GATE)
    def _traced(ctx: ToolContext, proposal: Proposal) -> GateVerdict:
        return gate_check(proposal)

    return _traced(ctx, proposal)


# ---------------------------------------------------------------------------
# U5 -- 기록 구간: 게이트 통과 + person_id 확정 제안만 실행
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordOutcome:
    """`loop_record.output` 스키마(U1 81행) + `run_turn` 이 응답·`TurnResult
    .stored` 를 조립하는 데 쓰는 부가 정보. `to_dict()` 는 U1 이 고정한
    두 키(`executed`/`failed`)만 낸다 -- 나머지 필드는 이중 출처를 만들지
    않기 위해 trace 출력에는 담지 않는다(같은 값이 필요하면 `loop_turn`
    행이 `TurnResult.to_dict()` 로 따로 남긴다).

    `event_person_ids`(U6 추가) -- 이번 턴에 **실행에 성공한** `add_event`
    의 `person_id`, 중복 제거·첫 등장 순(01-plan 72행). `app.memory.
    after_record()` 가 어느 인물의 패턴·승격을 다시 볼지 정하는 유일한
    재료다. `to_dict()` 에는 담지 않는다(U1 스키마 규약 -- `loop_record`
    의 기존 키를 바꾸지 않는다, 03-log U6 항목에 이 결정을 남긴다).

    `event_ids_by_person`/`fact_keys_by_person`(U7 추가) -- 결정 G(ii)
    "같은 턴·같은 인물의 이벤트에 잇는다"를 실행하는 재료다.
    `event_ids_by_person`: 이번 턴에 **실행에 성공한** `add_event` 가
    돌려준 `EventOut.id` 를, `person_id` 별로 실행 순서 그대로 담는다
    (같은 인물에 이벤트가 여러 건이면 전부 담긴다 -- U7 이 그 전부를
    근거로 삼는다, 03-log U7 항목 참고). `fact_keys_by_person`: 이번
    턴에 **실행에 성공한** `update_person(facts=…)` 호출의 키를
    `person_id` 별로 중복 제거해 담는다 -- 키는 `app/tools/persons.py::
    update_person` 이 실제로 저장하는 것과 같게 `key.strip()` 으로
    정규화한다(그래야 `app.memory.direct_facts.link_direct_facts` 의
    `(person_id, key)` 조회가 들어맞는다). `pattern:` 접두는 방어적으로
    한 번 더 걸러 담지 않는다(U3 가 `update_person` 안에서 이미 거부하므로
    실행 성공 호출에는 나타날 수 없지만, 이 딕셔너리는 그 불변식에 기대지
    않는다). 둘 다 `to_dict()` 에는 담지 않는다(U1 스키마 규약)."""

    executed: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    events: int = 0
    schedules: int = 0
    schedule_question: PendingQuestionOut | None = None
    event_person_ids: list[int] = field(default_factory=list)
    event_ids_by_person: dict[int, list[int]] = field(default_factory=dict)
    fact_keys_by_person: dict[int, list[str]] = field(default_factory=dict)

    @property
    def facts(self) -> int:
        """FIX-016 -- 이번 턴에 직접 쓴 사실 수(인물별 중복 제거한 키 수 =
        `person_facts` 에 쓰인 행 수). 응답 문장(`build_reply`)에만 쓴다."""

        return sum(len(keys) for keys in self.fact_keys_by_person.values())

    def to_dict(self) -> dict[str, Any]:
        return {"executed": list(self.executed), "failed": list(self.failed)}


#: M-2(i) -- 후보 시각 생성 규칙(모듈 docstring "후보 시각 생성 규칙" 참고,
#: 이 단위에서 정한다). 내일(1)·모레(2) 저녁 7시 두 후보.
_SCHEDULE_CANDIDATE_DAY_OFFSETS: tuple[int, ...] = (1, 2)
_SCHEDULE_CANDIDATE_HOUR = 19


def _schedule_candidates(now: datetime) -> list[tuple[str, datetime]]:
    """`now` 와 같은 tzinfo 를 유지한 채 내일·모레 저녁 7시 두 후보를
    `(사람이 읽는 문자열, datetime)` 쌍으로 만든다(모듈 docstring "후보
    시각 생성 규칙")."""

    candidates: list[tuple[str, datetime]] = []
    for offset in _SCHEDULE_CANDIDATE_DAY_OFFSETS:
        target = now + timedelta(days=offset)
        dt = target.replace(
            hour=_SCHEDULE_CANDIDATE_HOUR, minute=0, second=0, microsecond=0
        )
        label = f"{dt.month}월 {dt.day}일 저녁 {_SCHEDULE_CANDIDATE_HOUR - 12}시"
        candidates.append((label, dt))
    return candidates


def _ask_schedule(
    ctx: ToolContext,
    *,
    person_id: int,
    title: str,
    pending_calls: list[PendingCall],
    resume_byte_limit: int,
    now: datetime,
    utterance: str,
) -> PendingQuestionOut:
    """M-2(i) -- `scheduled_at` 이 확정되지 않은 `add_schedule` 제안을
    대신해 `ask_user(kind="schedule")` 를 직접 부른다. `pending_calls[0]`
    이 이 질문을 일으킨 `add_schedule` 제안 자신이다(`ScheduleResumeRef.
    call_index=0`, 호출자가 그렇게 순서를 맞춰 넘긴다). `now` 는 호출자
    (`_record_impl`)가 이미 읽은 값을 그대로 받는다 -- `ctx.now()` 를 이
    턴 안에서 두 번 불러 값이 갈릴 여지를 남기지 않는다.

    **U7 확장** -- `context["utterance"]` 를 identity/new_person 질문과
    같은 모양으로 최상위에 싣는다. `resume.pending_calls` 에 담긴
    `add_event` 제안이 이 질문 답 뒤에 재개(U7)로 실행되려면 `raw_utterance`
    가 필요한데, 이 질문 자신은(`_build_ask_payload` 가 만드는 identity/
    new_person 질문과 달리) 그 값을 갖고 있지 않았다 -- 재개가 필요로
    하는 값이므로 여기서 함께 싣는다(S3.4 13행 "재개에 필요한 것만"과
    같은 방향, 발화 원문은 여전히 이 한 자리뿐이다)."""

    candidates = _schedule_candidates(now)
    schedule_options = {label: dt.isoformat() for label, dt in candidates}
    options = [label for label, _ in candidates] + [SCHEDULE_UNKNOWN_OPTION]

    resume = PendingResume(
        pending_calls=pending_calls,
        held_drafts=_preview_drafts(pending_calls),
        schedule=ScheduleResumeRef(person_id=person_id, title=title, call_index=0),
        schedule_options=schedule_options,
    )
    resume = _apply_resume_byte_limit(resume, limit=resume_byte_limit)

    question = f"'{title}' 약속, 언제로 기억할까요?"
    return app_tools.ask_user(
        ctx,
        kind="schedule",
        question=question,
        options=options,
        context={"utterance": utterance, "resume": resume.to_dict()},
    )


def _fact_keys_from_args(args: dict[str, Any]) -> list[str]:
    """U7 -- 실행에 성공한 `update_person(facts=…)` 호출 하나에서 직접 쓴
    사실의 키를 뽑는다(모듈 docstring `RecordOutcome.fact_keys_by_person`
    참고). `app/tools/persons.py::update_person` 이 실제로 저장하는 키와
    같게 앞뒤 공백만 제거한다(대소문자는 그대로 -- 그 툴이 키 자체를
    `casefold()` 하지 않고 `pattern:` 접두 비교에만 `casefold()` 를 쓴다,
    `app/tools/persons.py` 547행 부근). `pattern:` 접두(공백·대소문자
    변형 포함)는 이 함수도 한 번 더 거른다 -- U3 가 `update_person` 안에서
    이미 거부해 실행 성공 호출에는 나타날 수 없는 불변식이지만, 이 함수는
    그 불변식에 기대지 않는다(01-plan 73행 "pattern: 접두 키는 대상이
    아니다", 03-log U7 항목 ③)."""

    keys: list[str] = []
    for fact in args.get("facts") or []:
        if not isinstance(fact, dict):
            continue
        key = fact.get("key")
        if not isinstance(key, str):
            continue
        normalized = key.strip()
        if not normalized:
            continue
        if normalized.casefold().startswith(PATTERN_KEY_PREFIX.casefold()):
            continue
        if normalized not in keys:
            keys.append(normalized)
    return keys


def _execute_call(
    ctx: ToolContext, name: str, args: dict[str, Any], person_id: int, utterance: str, now: datetime
) -> Any:
    """게이트를 통과한 실행 대상 제안 하나를 실제 툴로 옮긴다. `person_id`
    는 호출자(`_record_impl`)가 해석 구간에서 확정한 값을 넘긴다 -- 이
    함수 자신은 해석을 하지 않는다."""

    if name == "add_event":
        occurred_at = args.get("occurred_at")
        if occurred_at is None:
            # 결정 K(i) -- 이벤트는 확정 못 하면 now 로 채운다.
            occurred_at = now
        return app_tools.add_event(
            ctx, person_id, args["type"], args["content"], occurred_at, utterance
        )
    if name == "add_schedule":
        # 시각 미확정(scheduled_at is None) 제안은 호출자(_record_impl)가
        # _needs_schedule_question() 으로 미리 갈라내 여기 닿지 않는다
        # (되묻기(새 질문) 또는 pending_calls 로 옮겨진다, 사용자 수정
        # 요청 2026-09-24) -- 방어적으로 그대로 넘겨도 add_schedule 자신의
        # InvalidValue 가 막는다.
        return app_tools.add_schedule(ctx, person_id, args["title"], args.get("scheduled_at"))
    if name == "update_person":
        return app_tools.update_person(
            ctx, person_id, facts=args.get("facts"), new_alias=args.get("new_alias")
        )
    raise AssertionError(f"게이트가 execute 버킷으로 통과시킨 알 수 없는 툴 이름: {name!r}")


def _record_impl(
    ctx: ToolContext,
    proposal: Proposal,
    verdict: GateVerdict,
    outcome: ResolveOutcome,
    utterance: str,
    *,
    resume_byte_limit: int,
) -> RecordOutcome:
    # FIX-005 -- 일정 후보(_schedule_candidates)의 달력 연산은 사용자
    # 시간대 기준이어야 "내일 저녁 7시" 칩 문구와 저장값이 같은 현지
    # 시각을 가리킨다. ctx.now() 자체(UTC)·DB 저장은 바뀌지 않는다(위
    # 모듈 docstring "사용자 시간대" 절).
    now = ctx.now().astimezone(user_timezone())
    accepted_execute = [a for a in verdict.accepted if a.bucket == BUCKET_EXECUTE]

    executed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    events = 0
    schedules = 0
    schedule_question: PendingQuestionOut | None = None
    event_person_ids: list[int] = []
    event_ids_by_person: dict[int, list[int]] = {}
    fact_keys_by_person: dict[int, list[str]] = {}

    for position, accepted in enumerate(accepted_execute):
        call = proposal.tool_calls[accepted.index]
        mention = call.args.get("person")
        if not isinstance(mention, str) or mention not in outcome.person_ids:
            # 해석 구간이 아직 확정하지 못한 언급 -- 되묻기로 멈춘 턴이면
            # 이미 context["resume"]["pending_calls"] 에 실려 있다(위
            # resolve_mentions 절). 여기서 다시 담지 않는다(이중 기록 금지).
            continue

        if outcome.stopped and _needs_schedule_question(accepted.name, call.args):
            # 사용자 수정 요청(2026-09-24) -- 언급은 merge 로 확정됐지만
            # 이 턴은 이미 다른 언급 때문에 identity/new_person 되묻기로
            # 끝났다(한 턴에 질문은 하나만, 결정 C(i)). 그래서 여기서
            # add_schedule(..., None) 을 강행해 실패시키지 않는다 -- 이
            # 제안은 `_pending_calls_from` 의 예외로 이미 그 질문의
            # `context["resume"]["pending_calls"]` 에 실려 있다(U4). 두
            # 번 담지 않도록(이중 기록 금지) 여기서는 건너뛰기만 한다.
            continue
        person_id = outcome.person_ids[mention]

        if (
            not outcome.stopped
            and schedule_question is None
            and _needs_schedule_question(accepted.name, call.args)
        ):
            remaining = accepted_execute[position:]
            pending_calls = [
                PendingCall(
                    index=a.index, name=a.name, args=dict(proposal.tool_calls[a.index].args)
                )
                for a in remaining
            ]
            schedule_question = _ask_schedule(
                ctx,
                person_id=person_id,
                title=call.args.get("title", ""),
                pending_calls=pending_calls,
                resume_byte_limit=resume_byte_limit,
                now=now,
                utterance=utterance,
            )
            break

        try:
            result = _execute_call(ctx, accepted.name, call.args, person_id, utterance, now)
        except ToolError as exc:
            failed.append({"index": accepted.index, "name": accepted.name, "error": type(exc).__name__})
            continue

        executed.append({"index": accepted.index, "name": accepted.name, "trace_id": ctx.last_trace_id})
        if accepted.name == "add_event":
            events += 1
            # U6 -- app.memory.after_record() 가 다시 볼 인물 목록(중복
            # 제거·첫 등장 순). add_event 가 성공했을 때만 담는다(위 try
            # 블록을 통과한 뒤라 이 지점은 항상 성공 실행이다).
            if person_id not in event_person_ids:
                event_person_ids.append(person_id)
            # U7 -- 결정 G(ii) "같은 턴·같은 인물의 이벤트에 잇는다"가 이을
            # 이벤트 id 자체(같은 인물에 여러 건이면 전부 담는다, 03-log
            # U7 항목 ①).
            event_ids_by_person.setdefault(person_id, []).append(result.id)
        elif accepted.name == "add_schedule":
            schedules += 1
        elif accepted.name == "update_person":
            # U7 -- 이번 턴에 이 인물로 직접 쓴 사실의 키(중복 제거, 첫
            # 등장 순). facts 없이(new_alias/display_name 만) 성공한
            # update_person 은 아무 키도 없어 딕셔너리에 빈 항목을 만들지
            # 않는다(after_record 의 "keys 가 없으면 건너뛴다" 판정과
            # 별개로, 여기서부터 깔끔하게 둔다).
            new_keys = _fact_keys_from_args(call.args)
            if new_keys:
                bucket = fact_keys_by_person.setdefault(person_id, [])
                for key in new_keys:
                    if key not in bucket:
                        bucket.append(key)

    return RecordOutcome(
        executed=executed,
        failed=failed,
        events=events,
        schedules=schedules,
        schedule_question=schedule_question,
        event_person_ids=event_person_ids,
        event_ids_by_person=event_ids_by_person,
        fact_keys_by_person=fact_keys_by_person,
    )


def _record(
    ctx: ToolContext,
    proposal: Proposal,
    verdict: GateVerdict,
    outcome: ResolveOutcome,
    utterance: str,
    *,
    resume_byte_limit: int,
    extractor: FactExtractor | None = None,
) -> RecordOutcome:
    """`loop_record` trace 행 1개(U1 81행 "게이트를 지난 턴마다 정확히
    1행" -- 되묻기로 실행이 0건이어도 `executed: []` 로 남긴다).

    U6 추가 -- `loop_record` trace 가 끝난 **뒤**(01-plan 72행) 한 줄로
    `app.memory.after_record()` 를 부른다. `extractor` 는 `_traced` 의
    바인딩 서명 밖에 둔다(`_propose`/`resolve_mentions` 가 `judge`/
    `config`/`proposer` 를 trace `input` 에 안 찍히게 클로저로 감싸는 것과
    같은 이유) -- `loop_record.output` 은 여전히 `executed`/`failed` 두
    키뿐이다. `after_record` 는 `SQLAlchemyError` 를 제외하면 예외를
    올리지 않으므로(`app/memory/hooks.py` 참고) 이 호출 뒤에도 `_record()`
    의 반환은 항상 정상 `RecordOutcome` 이다.

    U7 추가 -- `record.fact_keys_by_person`/`record.event_ids_by_person`
    도 같은 호출에 함께 넘긴다(결정 G(ii), `app/memory/hooks.py::
    after_record()` 가 패턴·승격 뒤 같은 세이브포인트 안에서
    `app.memory.direct_facts.link_direct_facts()` 를 부른다)."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_RECORD)
    def _traced(
        ctx: ToolContext,
        proposal: Proposal,
        verdict: GateVerdict,
        outcome: ResolveOutcome,
        utterance: str,
    ) -> RecordOutcome:
        return _record_impl(
            ctx, proposal, verdict, outcome, utterance, resume_byte_limit=resume_byte_limit
        )

    record = _traced(ctx, proposal, verdict, outcome, utterance)
    after_record(
        ctx,
        record.event_person_ids,
        extractor,
        fact_keys_by_person=record.fact_keys_by_person,
        event_ids_by_person=record.event_ids_by_person,
    )
    return record


# ---------------------------------------------------------------------------
# U5 -- run_turn(): 인식 -> 게이트 -> 해석 -> 기록 -> 응답
# ---------------------------------------------------------------------------


def _pending_question_from_resolve(outcome: ResolveOutcome) -> PendingQuestionOut:
    """해석 구간이 만든 identity/new_person 질문을 `PendingQuestionOut`
    으로 다시 만든다 -- `PendingQuestion` ORM 을 조회하지 않고, 이 루프가
    이미 들고 있는 `Resolution.ask_payload`(`MentionDecision.resolution`)
    dict 의 `kind`/`question`/`options` 를 그대로 옮겨 담는다(판정 표
    23행 -- 대기 질문 ORM 을 이 파일이 직접 다루지 않는다)."""

    last = outcome.decisions[-1]
    resolution = last.resolution
    assert resolution is not None and resolution.ask_payload is not None
    payload = resolution.ask_payload
    assert last.pending_question_id is not None
    return PendingQuestionOut(
        question_id=last.pending_question_id,
        status="pending",
        kind=payload["kind"],
        question=payload["question"],
        options=list(payload["options"]),
    )


def run_turn(
    ctx: ToolContext,
    utterance: str,
    *,
    proposer: Proposer | None = None,
    judge: Judge | None = None,
    config: ERConfig | None = None,
    extractor: FactExtractor | None = None,
    answerer: QueryAnswerer | None = None,
) -> TurnResult:
    """U5 오케스트레이션 진입점(01-plan U5 "게이트를 통과하고 person_id
    가 확정된 제안만 실행 ... respond.py 가 결과를 문장으로 만든다").

    `proposer` 를 생략하면 `app.agent.propose.proposer_from_env()`(실
    LLM)를 쓴다 -- 테스트는 `FakeProposer` 를 주입해 네트워크 0 으로
    돈다(원칙8). `judge`/`config` 는 `resolve_mentions()` 로 그대로
    전달한다.

    `extractor`(U6 추가) -- `_record()` 를 거쳐 `app.memory.after_record()`
    로 그대로 전달한다. 생략(`None`)하면 `after_record()` 가
    `_LazyFactExtractor` 로 감싸 승격 트리거가 걸릴 때만
    `extractor_from_env()` 를 해소한다(★ R-10 해소,
    `app/memory/hooks.py` 참고) -- `proposer`/`judge` 와 달리 이 함수
    자신은 `extractor` 를 **즉시 해소하지 않는다**. 그래야 이 함수를
    `extractor` 없이 부르는(대부분의) 회귀 테스트가 API 키 없는 환경에서
    그대로 통과한다.

    `resume_turn(ctx, resume_input) -> TurnResult` 은 이 단위(U5)가 아니라
    U7 이 채운다 -- 여기서는 이름조차 선언하지 않는다(해석 단계부터
    다시 도는 재개는 저장된 `context` 를 읽는 별도 진입점이 필요하고,
    그 조립(`app.api.deps.load_resume_input`)은 U6/U7 의 산출물이다)."""

    # FIX-005 -- 인식 프롬프트의 now 는 사용자 시간대로 준다. ctx.now()
    # 자체(UTC)는 바뀌지 않는다(위 모듈 docstring "사용자 시간대" 절).
    now = ctx.now().astimezone(user_timezone())
    active_proposer = proposer if proposer is not None else proposer_from_env()

    proposal = _propose(ctx, utterance, now, active_proposer)
    extract_trace_id = ctx.last_trace_id
    verdict = _gate(ctx, proposal)
    gate_trace_id = ctx.last_trace_id
    if proposal.intent == INTENT_QUERY:
        return _run_query_turn(
            ctx,
            utterance,
            proposal,
            now,
            answerer=answerer,
            judge=judge,
            config=config,
            trace_ids=[extract_trace_id, gate_trace_id],
        )
    outcome = resolve_mentions(ctx, proposal, verdict, utterance, judge=judge, config=config)
    resolve_trace_id = ctx.last_trace_id
    record = _record(
        ctx,
        proposal,
        verdict,
        outcome,
        utterance,
        resume_byte_limit=LOOP_MAX_RESUME_BYTES,
        extractor=extractor,
    )
    record_trace_id = ctx.last_trace_id

    if record.schedule_question is not None:
        pending_question = record.schedule_question
    elif outcome.stopped:
        pending_question = _pending_question_from_resolve(outcome)
    else:
        pending_question = None

    if pending_question is not None:
        stop_reason = "ask_user"
    else:
        stop_reason = verdict.stop_reason

    reply = build_reply(
        stored_events=record.events,
        stored_schedules=record.schedules,
        stored_facts=record.facts,
        failed_count=len(record.failed),
        limit_hit=verdict.stop_reason == "limit",
        pending_question=pending_question,
        rejected_bad_args=any(r.reason == REASON_BAD_ARGS for r in verdict.rejected),
    )

    turn = TurnResult(
        reply=reply,
        session_id=ctx.session_id,
        stored=StoredSummary(persons=0, events=record.events, schedules=record.schedules),
        pending_question=pending_question,
        stop_reason=stop_reason,
        trace_ids=[
            trace_id
            for trace_id in (extract_trace_id, gate_trace_id, resolve_trace_id, record_trace_id)
            if trace_id is not None
        ],
    )

    return _log_turn(ctx, utterance, turn)


# ---------------------------------------------------------------------------
# P5b U4 -- 조회 분기: 해석 재사용 -> 카드 조회 -> 답 -> trace (저장 0)
# ---------------------------------------------------------------------------

#: `loop_query.output.answer_source` 어휘(결정 C).
_SRC_LLM = "llm"
_SRC_TEMPLATE = "template"
_SRC_NO_RECORD = "no_record"
_SRC_NO_MENTION = "no_mention"
_SRC_ASK = "ask"


@dataclass(frozen=True)
class _QueryTrace:
    """`loop_query.output` 스키마(결정 C) + `traced` 가 읽는 토큰.
    `trace_tokens()` 는 `app.tools.context.traced` 의 관례(반환값이 이 메서드를
    가지면 `tokens_in`/`tokens_out` 으로 기록)를 따른다. 토큰은 `to_dict()`
    에 싣지 않는다 -- 같은 값이 `agent_traces` 의 전용 컬럼에 있다."""

    mentions: list[str]
    mentions_dropped: int
    resolutions: list[dict[str, Any]]
    person_id: int | None
    evidence_counts: dict[str, int]
    answer_source: str
    fallback_reason: str | None
    rejected_answer: str | None
    reply: str
    tokens: tuple[int, int] = field(default=(0, 0), repr=False)
    model: str | None = None
    llm_call: LlmCall | None = None

    def trace_tokens(self) -> tuple[int, int]:
        return self.tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent": INTENT_QUERY,
            "mentions": list(self.mentions),
            "mentions_dropped": self.mentions_dropped,
            "resolutions": [dict(r) for r in self.resolutions],
            "person_id": self.person_id,
            "evidence_counts": dict(self.evidence_counts),
            "answer_source": self.answer_source,
            "fallback_reason": self.fallback_reason,
            "rejected_answer": self.rejected_answer,
            "reply": self.reply,
            "llm": llm_trace(self.model, self.llm_call),
        }


def _query_mentions(proposal: Proposal) -> list[str]:
    """결정 B-3 (b) -- 제안을 인덱스 순으로 훑어 `search_person` 은 `query`,
    그 밖의 툴은 `person` 의 문자열을 모은다(`strip()`, 빈 값 제외, 첫 등장
    순 중복 제거). 게이트 판정과 무관하게 제안에서 읽는다(조회 턴에서는
    기록 툴이 전부 거부돼 있다). 코드로 "나" 를 거르지 않는다(결정 J).

    B-3 (b) 보정(U7, 2026-11-07): 실 LLM 이 `search_person` 인자를 `query` 가
    아니라 `person` 으로 내는 경우를 수용한다(`query` 우선, 문자열이 아니거나
    비면 `person`)."""

    mentions: list[str] = []
    for call in proposal.tool_calls:
        value = call.args.get("person")
        if call.name == "search_person":
            primary = call.args.get("query")
            if isinstance(primary, str) and primary.strip():
                value = primary
        if not isinstance(value, str):
            continue
        text = value.strip()
        if text and text not in mentions:
            mentions.append(text)
    return mentions


def _read_card(ctx: ToolContext, person_id: int) -> Any | None:
    """확정 인물의 카드를 읽는다(결정 L (a)). `app.api.read` 는 `app.agent` 를
    거쳐 import 되는 라우트 층과 순환할 수 있어 모듈 최상단이 아니라 여기서
    지연 import 한다. 없거나 남의 소유면 `None`("기록 없음")."""

    from app.api.read import get_person_card  # 순환 import 회피 -- 지연 import

    try:
        return get_person_card(ctx.session, ctx.user_id, person_id, ctx.now())
    except PersonNotFound:
        return None


def _log_query(ctx: ToolContext, utterance: str, record: _QueryTrace) -> _QueryTrace:
    """`loop_query` trace 행 1개(결정 C)."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_QUERY)
    def _traced(ctx: ToolContext, utterance: str, record: _QueryTrace) -> _QueryTrace:
        return record

    return _traced(ctx, utterance, record)


def _run_query_turn(
    ctx: ToolContext,
    utterance: str,
    proposal: Proposal,
    now: datetime,
    *,
    answerer: QueryAnswerer | None,
    judge: Judge | None,
    config: ERConfig | None,
    trace_ids: list[int | None],
) -> TurnResult:
    """조회 턴 본체(결정 B·C·D·E·F·I·J·K·L). 저장은 identity 되묻기 질문 1행뿐
    이다. `resolve_mentions`·`_record`·`after_record`·기록 툴은 부르지 않는다."""

    mentions = _query_mentions(proposal)
    resolutions: list[dict[str, Any]] = []
    unrecorded: list[str] = []
    card: Any | None = None
    person_id: int | None = None
    pending_question: PendingQuestionOut | None = None
    resolved = 0

    for mention in mentions[:LOOP_MAX_MENTIONS]:
        resolution = resolve(ctx, mention, utterance, None, judge=judge, config=config)
        resolved += 1
        entry: dict[str, Any] = {
            "mention": mention,
            "band": resolution.band,
            "person_id": resolution.matched_person_id if resolution.band == "merge" else None,
            "er_trace_id": resolution.trace_id,
            "applied": False,
            "question_id": None,
        }
        resolutions.append(entry)

        if resolution.band == "merge":
            # 결정 I (a) -- apply_resolution() 을 부르지 않는다(별칭 누적 0).
            assert resolution.matched_person_id is not None
            card = _read_card(ctx, resolution.matched_person_id)
            if card is None:
                unrecorded.append(mention)
            else:
                person_id = resolution.matched_person_id
            break  # 답하는 인물은 1명(QUERY_MAX_PERSONS) -- 남은 언급은 해석하지 않는다.

        if resolution.band == "new_person":
            # 질문 행 0 -- 조회 발화로 인물을 만들지 않는다(D16 결정 3).
            unrecorded.append(mention)
            continue

        # identity -- 그 자리에서 되묻고 턴을 끝낸다(결정 J, 결정 G).
        resume = PendingResume(mention=mention, intent=INTENT_QUERY, pending_calls=[])
        resolution = _extend_identity_payload(resolution, resume)
        applied = apply_resolution(ctx, resolution)
        payload = resolution.ask_payload
        assert payload is not None
        assert applied.pending_question_id is not None
        pending_question = PendingQuestionOut(
            question_id=applied.pending_question_id,
            status="pending",
            kind=payload["kind"],
            question=payload["question"],
            options=list(payload["options"]),
        )
        entry["applied"] = True
        entry["question_id"] = applied.pending_question_id
        break

    return _query_finish(
        ctx,
        utterance,
        now,
        mentions=mentions,
        dropped=len(mentions) - resolved,
        resolutions=resolutions,
        card=card,
        person_id=person_id,
        unrecorded=unrecorded,
        pending_question=pending_question,
        answerer=answerer,
        trace_ids=trace_ids,
    )


def _query_finish(
    ctx: ToolContext,
    utterance: str,
    now: datetime,
    *,
    mentions: list[str],
    dropped: int,
    resolutions: list[dict[str, Any]],
    card: Any | None,
    person_id: int | None,
    unrecorded: list[str],
    pending_question: PendingQuestionOut | None,
    answerer: QueryAnswerer | None,
    trace_ids: list[int | None],
) -> TurnResult:
    """조회 턴 ③~⑥ 공용 꼬리(P5b U5 -- `_run_query_turn` 과 `_resume_query_turn`
    이 함께 부른다): 카드 근거 → 템플릿/답 생성기 → 검증·폴백 → 힌트 →
    `loop_query` trace → `TurnResult` → `loop_turn`."""

    counts = {"facts": 0, "patterns": 0, "timeline": 0, "schedules": 0}
    fallback_reason: str | None = None
    rejected_answer: str | None = None
    tokens = (0, 0)
    model: str | None = None
    llm_call: LlmCall | None = None

    if not mentions:
        reply, source = no_mention_reply(), _SRC_NO_MENTION
    elif pending_question is not None:
        reply, source = pending_question.question, _SRC_ASK
    elif card is None:
        reply, source = no_record_reply(unrecorded), _SRC_NO_RECORD
    else:
        counts = {
            "facts": len(card.facts),
            "patterns": len(card.patterns),
            "timeline": min(len(card.timeline), QUERY_TIMELINE_LIMIT),
            "schedules": len(card.upcoming_schedules),
        }
        reply, source = template_query_answer(card, now), _SRC_TEMPLATE
        if not has_evidence(card):
            fallback_reason = "no_evidence"  # LLM 호출 0 (결정 E)
        else:
            try:
                if answerer is None:
                    # 결정 K R-1 -- 모듈 속성 호출(테스트가 바꿔 끼울 수 있게).
                    from app.agent import respond as _respond

                    answerer = _respond.answerer_from_env()
                answer = answerer.answer(utterance, card, now)
            except JudgeUnavailable as exc:
                fallback_reason = f"answerer_error:{exc}"
            else:
                tokens = answer.trace_tokens()
                model, llm_call = answer.model, answer.llm_call
                invalid = validate_query_answer(answer.text)
                if invalid is None:
                    reply, source = answer.text.strip(), _SRC_LLM
                else:
                    fallback_reason, rejected_answer = invalid, answer.text

    if dropped > 0 and source != _SRC_ASK:
        reply = f"{reply}\n{QUERY_ONE_AT_A_TIME_HINT}"
    if source == _SRC_LLM:
        reply = f"{reply}\n{QUERY_MORE_HINT}"

    record = _log_query(
        ctx,
        utterance,
        _QueryTrace(
            mentions=mentions,
            mentions_dropped=dropped,
            resolutions=resolutions,
            person_id=person_id,
            evidence_counts=counts,
            answer_source=source,
            fallback_reason=fallback_reason,
            rejected_answer=rejected_answer,
            reply=reply,
            tokens=tokens,
            model=model,
            llm_call=llm_call,
        ),
    )
    query_trace_id = ctx.last_trace_id

    turn = TurnResult(
        reply=record.reply,
        session_id=ctx.session_id,
        stored=StoredSummary(),
        pending_question=pending_question,
        stop_reason="ask_user" if pending_question is not None else None,
        trace_ids=[t for t in (*trace_ids, query_trace_id) if t is not None],
    )
    return _log_turn(ctx, utterance, turn)


# ---------------------------------------------------------------------------
# U7 -- resume_turn(): POST /answers/{question_id} 뒤 절반
# (`app/api/deps.py::load_resume_input` 이 `PendingQuestion` 에서 값만 뽑아
# 만든 `ResumeInput` 을 받는다 -- 이 파일은 그 ORM 을 직접 다루지 않는다,
# 판정 표 23행)
# ---------------------------------------------------------------------------


def _log_turn(ctx: ToolContext, utterance: str, turn: TurnResult) -> TurnResult:
    """`loop_turn` trace 행 1개(결정 F -- `run_turn`/`resume_turn` 공용,
    U7 에서 `run_turn` 말미의 인라인 클로저를 이 이름으로 뽑아냈다. 동작은
    바뀌지 않는다 -- 감싸는 대상·인자·step 이름이 전과 같다)."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_TURN)
    def _traced(ctx: ToolContext, utterance: str, turn: TurnResult) -> TurnResult:
        return turn

    return _traced(ctx, utterance, turn)


def _log_resume_entry(ctx: ToolContext, resume_input: ResumeInput) -> ResumeInput:
    """`loop_resume` trace 행 1개(결정 F -- 재개 진입 자체를 기록한다).
    `resume_input.to_dict()` 가 `input`/`output` 양쪽에 처음 실린다
    (`kind`·`context`·`answer`; identity 거절 → 후속 질문 경로에서는
    FIX-035 가 `output` 에 `identity_rejected`·`followup_question_id` 두
    키를 더한다 -- `amend_trace_output`) -- `context` 는 이미 `pending_questions`
    에 저장돼 있던 값이므로 새로 노출되는 비밀은 없다."""

    @traced(LOOP_TRACE_TOOL_NAME, step=STEP_LOOP_RESUME)
    def _traced(ctx: ToolContext, resume_input: ResumeInput) -> ResumeInput:
        return resume_input

    return _traced(ctx, resume_input)


def _followup_new_person_turn(
    ctx: ToolContext,
    *,
    resume_trace_id: int | None,
    mention: str,
    utterance: str,
    resume_raw: dict[str, Any],
    pending_calls: list[PendingCall],
) -> TurnResult:
    """FIX-035 -- identity 거절 뒤 같은 `mention` 의 new_person 질문을
    새로 내고 재개 턴을 끝낸다. 질문 모양은 ER 이 내는 new_person 질문과
    같고(`_extend_for_ask` -> `_extend_new_person_payload`), 재개 재료에는
    원래 `pending_calls`·`hints` 를 그대로 싣는다. ER 은 다시 돌리지 않는다
    (`apply_resolution` 대신 `ask_user` 를 직접 부른다 -- 쓸 `er_resolve`
    행이 없다).

    context 에 확신도 분해를 싣지 않는다 -- 그 근거는 원래 identity 질문
    행과 `er_resolve` 행에 있고, 이 모듈은 확신도·임계치 토큰을 쓰지 않는다
    (판정 표 6행, `tests/test_agent_loop.py` 금지 토큰 테스트)."""

    context = {
        "mention": mention,
        "utterance": utterance,
        "candidate_ids": {},
        AFFIRMATIVE_KEY: [NEW_PERSON_CONFIRM_OPTION],
    }
    ask_payload = {
        "kind": "new_person",
        "question": f'"{mention}"을(를) 새 인물로 기억해둘까요?',
        "options": [NEW_PERSON_CONFIRM_OPTION, NEW_PERSON_REJECT_OPTION],
        "affirmative_options": [NEW_PERSON_CONFIRM_OPTION],
        "context": context,
    }
    hints = resume_raw.get("hints")
    resolution = Resolution(
        trace_id=None,
        mention=mention,
        band="new_person",
        band_by_threshold="new_person",
        ask_payload=ask_payload,
    )
    resolution = _extend_for_ask(
        resolution,
        mention=mention,
        hints=hints if isinstance(hints, dict) else {},
        pending_calls=pending_calls,
        resume_byte_limit=LOOP_MAX_RESUME_BYTES,
    )
    payload = resolution.ask_payload
    assert payload is not None
    question = app_tools.ask_user(
        ctx,
        kind=payload["kind"],
        question=payload["question"],
        options=payload["options"],
        context=payload["context"],
    )

    # 원칙9 -- 이 전환을 loop_resume 행에 남긴다(진입 때 쓴 행에 두 키만 더한다).
    amend_trace_output(
        ctx,
        resume_trace_id,
        {"identity_rejected": True, "followup_question_id": question.question_id},
    )

    # `ask_user` 의 반환값이 이미 저장된 질문 그대로(status="pending")이므로
    # 다시 만들지 않는다.
    pending_question = question
    turn = TurnResult(
        reply=build_reply(
            stored_events=0,
            stored_schedules=0,
            stored_facts=0,
            failed_count=0,
            limit_hit=False,
            pending_question=pending_question,
        ),
        session_id=ctx.session_id,
        stored=StoredSummary(persons=0, events=0, schedules=0),
        pending_question=pending_question,
        stop_reason="ask_user",
        trace_ids=[resume_trace_id] if resume_trace_id is not None else [],
    )
    return _log_turn(ctx, utterance, turn)


def _synthetic_proposal_and_verdict(
    pending_calls: list[PendingCall],
) -> tuple[Proposal, GateVerdict]:
    """재개(U7)가 보류 제안(`resume.pending_calls`)을 다시 `resolve_mentions()`
    -> `_record()` 에 먹이기 위한 합성 `Proposal`/`GateVerdict`. 게이트를
    다시 태우지 않는다 -- `pending_calls` 는 이미 첫 턴에서
    `bucket="execute"` 로 통과한 제안들이다(R-12 "같은 검사를 두 자리에서
    하지 않는다"). 인덱스는 이 합성 턴 안에서만 의미가 있는 새 `0..n-1`
    번호를 쓴다 -- 원본 `loop_extract` 인덱스와는 무관하며(그 행은 첫 턴의
    별도 trace 행에 이미 있다, 이중 출처 금지), 이 합성 턴이 다시 되물으면
    `_pending_calls_from` 이 **이 인덱스 기준으로** 새 `pending_calls` 를
    만들어 다음 재개가 또 일관되게 이어받는다."""

    tool_calls = [ToolCallProposal(name=c.name, args=dict(c.args)) for c in pending_calls]
    accepted = [
        AcceptedProposal(index=index, name=c.name, bucket=BUCKET_EXECUTE)
        for index, c in enumerate(pending_calls)
    ]
    proposal = Proposal(tool_calls=tool_calls, raw={})
    verdict = GateVerdict(
        accepted=accepted, rejected=[], limits=GateLimits(0, 0, 0, 0), stop_reason=None
    )
    return proposal, verdict


#: M-1(d) -- `new_person` 재개 답이 태그를 확정할 때, LLM 힌트(`resume.hints
#: .hierarchy`)가 없거나 `HIERARCHIES` 밖이면 이 값으로 둔다(01-plan 확정
#: M-1(d) "위계는 브리핑 영향이 작고 3종뿐이다").
_DEFAULT_HIERARCHY = "동"


#: U7 -- 저장된 `resume.pending_calls[].args` 안에서 `datetime` 이었다가
#: JSON 저장(`ask_user` 의 `to_jsonable`)을 거쳐 ISO 문자열로 바뀌는 키.
#: `add_event.occurred_at`/`add_schedule.scheduled_at` 뿐이다(둘 다
#: `_execute_call` 이 실제 `datetime` 을 기대한다).
_DATETIME_ARG_KEYS: tuple[str, ...] = ("occurred_at", "scheduled_at")


def _hydrate_pending_call_args(args: dict[str, Any]) -> dict[str, Any]:
    """재개가 저장된 제안 인자를 다시 실행 가능한 값으로 되살린다 -- 원래
    턴(`run_turn`)에서는 `occurred_at`/`scheduled_at` 이 인식 단계(U2)가
    만든 실제 `datetime` 객체였지만, `pending_questions.context` 로
    저장되며 ISO 문자열이 됐다(`ask_user` 의 `to_jsonable`). 문자열이
    아니거나(`None` 등) 파싱에 실패하면 원래 값을 그대로 둔다 -- 그
    경우는 `add_event`/`add_schedule` 자신의 검증(`ToolError`)이 막고
    `loop_record.output.failed[]` 로 남는다(R-24)."""

    hydrated = dict(args)
    for key in _DATETIME_ARG_KEYS:
        value = hydrated.get(key)
        if isinstance(value, str):
            try:
                hydrated[key] = datetime.fromisoformat(value)
            except ValueError:
                pass
    return hydrated


def _drop_calls_for_mention(pending_calls: list[PendingCall], mention: str) -> list[PendingCall]:
    """부정 답(`new_person` 태그 옵션 밖; identity 거절은 FIX-035 부터 이
    함수를 부르지 않고 후속 new_person 질문으로 간다) -- 그 언급에 딸린
    보류 제안을 버린다(그 인물이 확정되지 않았으므로 실행할 `person_id`
    가 없다). 다른(아직 손대지 않은) 언급의 제안은 그대로 남는다."""

    return [c for c in pending_calls if c.args.get("person") != mention]


def _resume_query_turn(
    ctx: ToolContext,
    *,
    resume_trace_id: int | None,
    question_id: int,
    context: dict[str, Any],
    answer: str,
    answerer: QueryAnswerer | None,
) -> TurnResult:
    """P5b U5 -- 조회 턴 identity 되묻기에 대한 답을 받아 그 인물 카드로 답한다
    (결정 G (a): 별칭 누적 0, 저장 0). 답이 `candidate_ids` 안이면 그 인물로
    조회 턴 ③~⑥(`_query_finish`)을 재사용하고, 후보 밖(ER 거절 옵션)이면
    FIX-035 의 new_person 후속 질문을 내지 않고 "기록 없음" 답으로 끝낸다.
    이 재개 턴에는 새 ER 행이 없어 `resolutions[0]["er_trace_id"]` 는 None 이다."""

    utterance = context.get("utterance", "")
    mention = context.get("mention", "")
    candidate_ids = context.get("candidate_ids")
    candidate_ids = candidate_ids if isinstance(candidate_ids, dict) else {}
    now = ctx.now().astimezone(user_timezone())

    card: Any | None = None
    person_id: int | None = None
    unrecorded: list[str] = []
    entry: dict[str, Any] = {
        "mention": mention,
        "band": "identity",
        "person_id": None,
        "er_trace_id": None,
        "applied": False,
        "question_id": question_id,
    }
    if answer in candidate_ids:
        chosen = candidate_ids[answer]
        entry["person_id"] = chosen
        entry["applied"] = True
        card = _read_card(ctx, chosen)
        if card is None:
            unrecorded.append(mention)
        else:
            person_id = chosen
    else:
        unrecorded.append(mention)

    return _query_finish(
        ctx,
        utterance,
        now,
        mentions=[mention],
        dropped=0,
        resolutions=[entry],
        card=card,
        person_id=person_id,
        unrecorded=unrecorded,
        pending_question=None,
        answerer=answerer,
        trace_ids=[resume_trace_id],
    )


def resume_turn(
    ctx: ToolContext,
    resume_input: ResumeInput,
    *,
    question_id: int,
    judge: Judge | None = None,
    config: ERConfig | None = None,
    extractor: FactExtractor | None = None,
    answerer: QueryAnswerer | None = None,
) -> TurnResult:
    """U7 -- `POST /answers/{question_id}` 뒤 절반. 답 저장(`answer_question`,
    무수정 재사용) **뒤에** 저장된 `context` 로 해석 단계부터 다시 돈다
    (결정 E -- 인식 LLM 을 다시 부르지 않는다). `resume_input` 은
    `app.api.deps.load_resume_input` 이 `PendingQuestion` 행에서 값만 뽑아
    만든 것이다 -- 이 함수도, `app/agent/` 어디도 그 ORM 을 직접 다루지
    않는다(판정 표 23행).

    `extractor`(U6 추가) -- `run_turn()` 과 같은 뜻으로 `_record()` 에
    그대로 전달한다(모듈 docstring 대신 `run_turn` docstring "extractor"
    절 참고 -- 지연 해소는 같은 `after_record()` 한 자리에서 일어난다).

    ## `ResumeInput` 표기 정리 (01-plan 70행 vs U1 구현, 보고에 남긴다)

    01-plan 70행은 `ResumeInput{kind, context, session_id}` 라 적었지만
    U1(`app/agent/types.py`)이 실제로 만든 필드는 `kind`·`context`·`answer`
    다 -- `session_id` 는 없다. 이 구현은 **U1 쪽(실제 타입)을 그대로
    따른다**: `session_id` 는 이미 `ctx.session_id`(호출자 `build_ctx()` 가
    답한 행의 세션으로 채운다, 결정 12)가 담당하므로 `ResumeInput` 에
    다시 넣지 않는다. 대신 이 함수가 `create_person`(D1) 직전에 필요로
    하는 **`question_id`**(어느 질문이 confirmed 인지)는 `ResumeInput`
    안이 아니라 이 함수의 **별도 키워드 인자**로 받는다(`app.agent.types`
    는 고치지 않는다) -- 라우트가 이미 경로 파라미터로 들고 있는 값이고,
    `pending_questions.context`(저장되는 값)의 모양과는 무관한 "이 답이
    어느 질문을 확정하는가"라는 호출 경로 정보이기 때문이다(같은 값을
    두 자리에 중복해서 싣지 않는다).

    ## 답 종류별 동작 (01-plan U7 확정 M-1(d)·M-2(i), 결정 J)

    - **`identity`**: `context["candidate_ids"][answer]` 가 가리키는 그
      인물에만 `update_person` 을 `new_alias=context["mention"]` 으로 부른다.
      답이 후보 밖(ER 거절 옵션)이면(FIX-035) 보류 제안을 버리지 않고 같은
      언급으로 new_person 질문을 새로 낸 뒤 이 재개 턴을 그 자리에서 끝낸다
      (`_followup_new_person_turn` -- ER 재실행 없음, 자동 생성 없음: 후속
      질문에 태그 칩으로 답해야만 `create_person`, D1).
    - **`new_person`**(M-1(d)): 답이 `resume.tag_by_answer` 의 키이면
      `relation_tag = tag_by_answer[answer]`(**답에서만** 온다),
      `hierarchy` 는 `resume.hints.hierarchy` 가 `HIERARCHIES` 안이면 그
      값, 아니면 `_DEFAULT_HIERARCHY`. `ctx.confirmed_question_id` 를
      **이 함수 자신이** 세운 채(판정 표 5a -- 호출자가 미리 세워 뒀더라도
      다시 명시적으로 확정한다) `context["mention"]` **하나만** 대상으로
      `create_person` 을 부른다. 답이 태그 옵션 밖(ER 부정 옵션)이면
      `create_person` 을 **0회** 부르고, 그 언급에 딸린 보류 제안도
      버린다(판정 표 28행).
    - **`schedule`**(M-2(i)): `resume.schedule_options[answer]` 로 시각을
      **사전 조회**해(문자열을 다시 파싱하지 않는다) `add_schedule(
      resume.schedule.person_id, resume.schedule.title, scheduled_at)`.
      답이 `"모르겠어요"` 이거나 그 표 밖이면 0회. 이 질문을 일으킨
      제안(`resume.schedule.call_index`)은 항상 `resume.pending_calls`
      에서 제외하고 처리한다(중복 실행 금지) -- 스케줄링 여부와 무관하게
      그 언급의 `person_id` 는 이미 알려져 있으므로(원래 턴에서 merge
      됐던 값) 같은 언급에 딸린 **다른** 보류 제안이 있으면 재해석 없이
      이어 실행한다.

    ## 조회 재개 분기 (P5b-query-turn U5, CR-004·D16)

    `kind == "identity"` 이고 `resume.intent == "query"` 이면 위 기록 경로를
    타지 않고 `_resume_query_turn()` 으로 가서 끝낸다. 답이 `candidate_ids`
    안이면 그 인물 카드로 답하고(질문 = `context["utterance"]`), 후보 밖
    (ER 거절 옵션)이면 후속 new_person 질문을 내지 않고 `no_record_reply` 로
    끝낸다. 별칭은 쌓지 않고 `update_person` 도 부르지 않는다 -- 저장 0.
    trace 는 `loop_resume`·`loop_query`·`loop_turn` 3행(`loop_resolve_done`/
    `loop_record` 없음). `resume.intent` 키가 없는 옛 context(P5-loop 형식)는
    기본값 `"record"` 로 읽혀 기존 기록 경로를 그대로 탄다.

    ## 남은 보류 제안 (`resume.pending_calls`)

    이번 답으로 버려지지 않은 나머지 제안은 합성 `Proposal`/`GateVerdict`
    (`_synthetic_proposal_and_verdict` -- 게이트를 다시 태우지 않는다)로
    `resolve_mentions()`/`_record()` 를 다시 타되, 이번 답이 확정한 언급은
    `preresolved` 로 넘겨 `resolve()` 를 다시 부르지 않는다(결정 E, 원칙8).
    그 결과 또 되묻거나(identity/new_person) `schedule` 질문이 새로
    나오면 **그 자리에서 이 재개 턴을 끝낸다**(01-plan U7 "재개 중 남은
    언급이 또 되물으면 그 자리에서 재개 턴을 끝내고") -- 방금 답한 첫
    질문은 이미 `answer_question()` 이 `answered` 로 저장해 두었고, 이
    함수는 그 행을 다시 건드리지 않는다(결정 J 의 1회 소비는 그 저장이
    이미 지킨다).

    `agent_traces` 에 `loop_resume`(재개 진입 자체) 행 1개를 남기고,
    이어지는 `resolve_mentions()`/`_record()` 가 각자의 step 행을
    남긴다(`loop_resolve_done`/`loop_record`) -- 진행할 보류 제안이
    없어도(예: identity 답만 처리하고 끝나는 턴) 빈 목록으로 각 1행씩
    남는다(U1 81행 "정확히 1행"과 같은 방향). 단 identity 거절 → 후속
    질문 경로(FIX-035)는 두 행을 남기지 않고 `loop_resume` 행 + `ask_user`
    행 + `loop_turn` 행만 남긴다. `loop_extract`/`loop_gate`
    행은 남기지 않는다 -- 인식 LLM 을 다시 부르지 않으므로(결정 E) 제안할
    것도, 거를 것도 없다."""

    kind = resume_input.kind
    context = resume_input.context if isinstance(resume_input.context, dict) else {}
    answer = resume_input.answer
    utterance = context.get("utterance", "")
    resume_raw = context.get("resume")
    resume_raw = resume_raw if isinstance(resume_raw, dict) else {}

    _log_resume_entry(ctx, resume_input)
    resume_trace_id = ctx.last_trace_id

    if kind == "identity" and resume_raw.get("intent", INTENT_RECORD) == INTENT_QUERY:
        # P5b U5 -- 조회 턴이 낸 identity 질문의 답: 별칭 누적 없이 카드로 답한다.
        return _resume_query_turn(
            ctx,
            resume_trace_id=resume_trace_id,
            question_id=question_id,
            context=context,
            answer=answer,
            answerer=answerer,
        )

    pending_calls = [
        PendingCall(
            index=call.get("index", position),
            name=call["name"],
            args=_hydrate_pending_call_args(call.get("args", {})),
        )
        for position, call in enumerate(resume_raw.get("pending_calls") or [])
    ]

    preresolved: dict[str, int] = {}
    persons_created = 0
    schedules_direct = 0

    if kind == "identity":
        mention = context.get("mention", "")
        candidate_ids = context.get("candidate_ids")
        candidate_ids = candidate_ids if isinstance(candidate_ids, dict) else {}
        if answer in candidate_ids:
            person_id = candidate_ids[answer]
            app_tools.update_person(ctx, person_id, new_alias=mention)
            preresolved[mention] = person_id
        else:
            # FIX-035 -- 거절(ER 옵션 밖)은 "이 후보가 아니다"일 뿐 "기억하지
            # 마라"가 아니다. 보류 제안을 버리지 않고 같은 언급으로 new_person
            # 질문을 새로 내고 이 재개 턴을 그 자리에서 끝낸다(ER 재실행 없음 --
            # 사용자가 방금 "다른 사람"이라 했으므로 band 는 new_person 확정).
            # 자동 생성은 없다: 후속 질문에 태그 칩으로 답해야만 create_person
            # (D1).
            return _followup_new_person_turn(
                ctx,
                resume_trace_id=resume_trace_id,
                mention=mention,
                utterance=utterance,
                resume_raw=resume_raw,
                pending_calls=pending_calls,
            )

    elif kind == "new_person":
        mention = context.get("mention", "")
        tag_by_answer = resume_raw.get("tag_by_answer")
        tag_by_answer = tag_by_answer if isinstance(tag_by_answer, dict) else {}
        if answer in tag_by_answer:
            relation_tag = tag_by_answer[answer]
            hints = resume_raw.get("hints")
            hierarchy_hint = hints.get("hierarchy") if isinstance(hints, dict) else None
            hierarchy = hierarchy_hint if hierarchy_hint in HIERARCHIES else _DEFAULT_HIERARCHY
            # 판정 표 5a -- create_person 바로 앞줄에서 confirmed_question_id
            # 를 세운다(D1, 이 함수가 스스로 확정한다).
            ctx.confirmed_question_id = question_id
            created = app_tools.create_person(
                ctx,
                display_name=mention,
                aliases=[mention] if mention else [],
                relation_tag=relation_tag,
                hierarchy=hierarchy,
            )
            preresolved[mention] = created.id
            persons_created = 1
        else:
            # 판정 표 28행 -- 답이 태그 옵션 밖(ER 부정 옵션)이면
            # create_person 을 0회 부른다.
            pending_calls = _drop_calls_for_mention(pending_calls, mention)

    elif kind == "schedule":
        schedule_ref = resume_raw.get("schedule")
        schedule_ref = schedule_ref if isinstance(schedule_ref, dict) else None
        schedule_options = resume_raw.get("schedule_options")
        schedule_options = schedule_options if isinstance(schedule_options, dict) else {}
        call_index = schedule_ref.get("call_index") if schedule_ref is not None else None

        schedule_mention: str | None = None
        if isinstance(call_index, int) and 0 <= call_index < len(pending_calls):
            person_field = pending_calls[call_index].args.get("person")
            if isinstance(person_field, str):
                schedule_mention = person_field

        if (
            schedule_ref is not None
            and answer != SCHEDULE_UNKNOWN_OPTION
            and answer in schedule_options
        ):
            scheduled_at = datetime.fromisoformat(schedule_options[answer])
            app_tools.add_schedule(ctx, schedule_ref["person_id"], schedule_ref["title"], scheduled_at)
            schedules_direct = 1
        # "모르겠어요"·표 밖 답 -- add_schedule 0회(M-2(i)).

        if schedule_ref is not None and schedule_mention is not None:
            # 스케줄링 여부와 무관하게 이 언급의 person_id 는 이미 알려져
            # 있다(원래 턴의 merge) -- 같은 언급에 딸린 다른 보류 제안이
            # 있으면 재해석 없이 이어 실행한다.
            preresolved[schedule_mention] = schedule_ref["person_id"]

        if isinstance(call_index, int) and 0 <= call_index < len(pending_calls):
            # 이 질문을 일으킨 제안 자신은 위에서 이미 처리했다(성공이든
            # "모르겠어요" 든) -- 중복 실행 금지.
            pending_calls = [c for i, c in enumerate(pending_calls) if i != call_index]

    proposal, verdict = _synthetic_proposal_and_verdict(pending_calls)
    outcome = resolve_mentions(
        ctx,
        proposal,
        verdict,
        utterance,
        judge=judge,
        config=config,
        preresolved=preresolved,
    )
    resolve_trace_id = ctx.last_trace_id
    record = _record(
        ctx,
        proposal,
        verdict,
        outcome,
        utterance,
        resume_byte_limit=LOOP_MAX_RESUME_BYTES,
        extractor=extractor,
    )
    record_trace_id = ctx.last_trace_id

    if record.schedule_question is not None:
        pending_question = record.schedule_question
    elif outcome.stopped:
        pending_question = _pending_question_from_resolve(outcome)
    else:
        pending_question = None

    stop_reason = "ask_user" if pending_question is not None else None

    reply = build_reply(
        stored_events=record.events,
        stored_schedules=record.schedules + schedules_direct,
        stored_facts=record.facts,
        failed_count=len(record.failed),
        limit_hit=False,
        pending_question=pending_question,
    )

    turn = TurnResult(
        reply=reply,
        session_id=ctx.session_id,
        stored=StoredSummary(
            persons=persons_created,
            events=record.events,
            schedules=record.schedules + schedules_direct,
        ),
        pending_question=pending_question,
        stop_reason=stop_reason,
        trace_ids=[
            trace_id
            for trace_id in (resume_trace_id, resolve_trace_id, record_trace_id)
            if trace_id is not None
        ],
    )

    return _log_turn(ctx, utterance, turn)
