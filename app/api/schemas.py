"""Refs: P2-tools U8 결정 11 -- HTTP 요청/응답 스키마(pydantic v2).

`app/tools/types.py` 의 `*Out` dataclass(툴 반환 DTO, LLM/함수 경계)와
섞지 않는다 -- 이 모듈의 모델은 HTTP 경계에만 쓰인다(결정 11).

응답 모델 어디에도 접속 문자열·비밀번호·예외 원문을 담는 필드가 없다
(security.md §1) -- `HealthOut` 은 상태 문자열과 alembic 리비전 번호만
돌려준다.

## U6 추가분 -- `ChatIn`/`ChatOut` (P5-loop `POST /chat`)

`ChatOut` 은 `app.agent.types.TurnResult.to_dict()` 와 같은 모양이다 --
루프가 이미 고정한 스키마(01-plan U1 "세 output 스키마" 근처)를 HTTP
경계에서 그대로 반사할 뿐, 새 직렬화 규칙을 만들지 않는다. 라우트는
`ChatOut.model_validate(turn.to_dict())` 로 옮긴다.

## U7 추가분 -- `AnswerOut` 확장 (재개, R6·R7)

`AnswerOut` 은 답 저장 결과(`question_id`·`status`, P2 그대로) **뒤에**
`ChatOut` 과 같은 다섯 필드(`reply`·`stored`·`pending_question`·
`stop_reason`·`trace_ids`)를 이어 붙인다 -- `resume_turn()` 이 돌려주는
`TurnResult` 를 `ChatOut` 과 같은 방식으로 그대로 반사한다(같은 값을
두 가지 모양으로 만들지 않는다). 이 확장은 **기존 응답 모양을 바꾼다**
-- `POST /answers/{question_id}` 는 이제 항상 재개까지 돈 결과를
돌려주므로, `question_id`/`status` 두 필드만 보던 P2 시절의 응답과는
다르다(`tests/test_api.py` 의 기존 단언은 이 확장에 맞춰 갱신했다 --
단언을 없애지 않고 기대값만 넓혔다, 01-plan 리스크 절 "AnswerOut 확장은
기존 테스트를 건드린다" 그대로).

## U6 추가분 -- `BriefingRunIn`/`BriefingRunOut` (P6-briefing `POST /briefings/run`)

Refs: P6-briefing S3.6 R12 원칙9 -- U6. `app.briefing.types.
BriefingRunResult.briefings[]`/`skipped[]` 는 평범한 dict 목록이라
(모듈 docstring 참고) 이 모듈이 그 모양을 그대로 pydantic 모델로
감싼다(결정 11과 같은 경계 -- `*Out` dataclass 를 재사용하지 않는다).
`run_id` 는 `BriefingRunResult.session_id`(`"briefing:<uuid4>"`, 결정
I)를 그대로 옮긴 것이다 -- 그 실행이 남긴 `briefing_run`/
`briefing_compose` trace 를 사용자가 되짚을 수 있다(원칙9). 어떤
필드에도 `raw_utterance` 원문을 담지 않는다(01-plan "지킬 불변식" --
`get_briefing` 의 `EventOut` 결정과 같은 이유, `BriefingItemOut` 은
`app.briefing.run` 이 이미 원문을 뺀 dict 를 그대로 받는다)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

StorableText = Annotated[str, Field(pattern=r"^[^\x00]*$")]


class AnswerIn(BaseModel):
    """`POST /answers/{question_id}` 요청 본문. `answer` 는 저장된
    `pending_questions.options` 안의 문자열이어야 하며, 그 검증은
    `app.tools.questions.answer_question` 이 한다(여기서는 형식만 본다)."""

    answer: str


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db: Literal["up", "down"]
    alembic_revision: str | None = None
    worker: Literal["up", "down"]
    jobs: Literal["ok", "dead"]


#: `POST /chat` 발화 최대 길이(결정 V -- OpenAI 월 한도 보호, 시연 발화는 한두 문장).
CHAT_UTTERANCE_MAX_LENGTH = 2000


class ChatIn(BaseModel):
    """`POST /chat` 요청 본문. 발화 한 건 = 턴 한 번(01-plan U6 "요청 1건 =
    발화 1건 = 턴 1회")."""

    # 결정 V(P9b-auth) -- 최대 2000자. 넘으면 기본 422(DB·LLM 호출 0).
    utterance: StorableText = Field(min_length=1, max_length=CHAT_UTTERANCE_MAX_LENGTH)


class StoredOut(BaseModel):
    """그 턴에 실제로 늘어난 행 수(`app.agent.types.StoredSummary` 와 같은
    모양 -- `app/tools/types.py` 의 `*Out` dataclass 와 섞지 않는다는 결정
    11 을 따라 이 모듈에 별도 pydantic 모델로 둔다)."""

    persons: int
    events: int
    schedules: int


class ChatPendingQuestionOut(BaseModel):
    """되묻기로 끝난 턴의 대기 질문(`app.tools.types.PendingQuestionOut` 과
    같은 모양)."""

    question_id: int
    status: str
    kind: str
    question: str
    options: list[str]


class AnswerOut(BaseModel):
    """`POST /answers/{question_id}` 응답. `question_id`/`status` 는 답
    저장 자체의 결과(P2, 변경 없음)이고, 나머지 다섯 필드는 그 답으로
    재개된 턴(`resume_turn()` 의 `TurnResult`)의 결과다(U7, 모듈 docstring
    "U7 추가분" 참고) -- `ChatOut` 과 같은 다섯 필드를 그대로 쓴다."""

    question_id: int
    status: str
    reply: str
    stored: StoredOut
    pending_question: ChatPendingQuestionOut | None = None
    stop_reason: str | None = None
    trace_ids: list[int] = Field(default_factory=list)


class TurnOut(BaseModel):
    key: UUID
    status: Literal["queued", "running", "done", "failed"]
    error: Literal["ai_unavailable", "turn_failed", "busy", "internal_error", "gave_up"] | None
    retry_until: datetime | None


class ChatOut(BaseModel):
    turn: TurnOut
    reply: str | None
    session_id: str
    stored: StoredOut | None
    pending_question: ChatPendingQuestionOut | None
    stop_reason: str | None
    trace_ids: list[int]


# ---------------------------------------------------------------------------
# P9b-auth U4 -- `GET /chat/history`
# ---------------------------------------------------------------------------


class ChatHistoryItemOut(BaseModel):
    """`GET /chat/history` 한 줄(결정 R). 질문을 던진 assistant 줄에는 그 질문의
    `question_id` 가, 칩 답을 담은 user 줄에는 답한 질문의 id 가 실린다(프론트가 칩을 붙이는 근거).
    `created_at` 은 ISO 8601(타임존 포함) 문자열로 직렬화된다."""

    id: int
    role: Literal["user", "assistant"]
    content: str
    question_id: int | None
    created_at: datetime
    turn: TurnOut | None


# ---------------------------------------------------------------------------
# U6 추가분 -- `POST /briefings/run` (P6-briefing, 모듈 docstring 참고)
# ---------------------------------------------------------------------------


class BriefingRunIn(BaseModel):
    """`POST /briefings/run` 요청 본문. 본문 전체가 선택이다(결정 C(ii))
    -- 본문을 아예 안 보내면 `app.api.routes` 가 이 모델의 기본값
    (`schedule_id=None`)으로 다룬다(`routes.run_briefings_endpoint` 의
    파라미터가 `BriefingRunIn | None = None` 인 이유는 그 라우트 docstring
    참고)."""

    schedule_id: int | None = None


class BriefingBasisOut(BaseModel):
    """줄·제안 공통 근거 모양(`app.briefing.types.BriefingLine`/
    `Suggestion` 의 `basis` 그대로, 결정 D)."""

    fact_keys: list[str] = Field(default_factory=list)
    event_ids: list[int] = Field(default_factory=list)


class BriefingLineOut(BaseModel):
    """요약 줄 하나(`app.briefing.types.BriefingLine.to_dict()` 그대로)."""

    text: str
    basis: BriefingBasisOut


class BriefingSuggestionOut(BaseModel):
    """한 줄 행동 제안(원칙7, `app.briefing.types.Suggestion.to_dict()`
    그대로)."""

    text: str
    basis: BriefingBasisOut


class BriefingPatternSentenceOut(BaseModel):
    """패턴 문장 하나 -- 패턴 판정은 규칙(원칙6), 문장화만 LLM/템플릿."""

    key: str
    sentence: str


class BriefingItemOut(BaseModel):
    """브리핑 생성 성공 일정 하나(`app.briefing.run.run_briefings()` 가
    조립한 `briefings[]` 항목 그대로, 01-plan 76행 응답 모양). `push` 는
    `Notifier.notify()` 의 반환 문자열(결정 J, `NullNotifier` 는 항상
    `"not_configured"`). **원문(`raw_utterance`)을 담는 필드가 없다**
    (01-plan "지킬 불변식")."""

    schedule_id: int
    person_id: int
    composer: Literal["llm", "template"]
    pattern_sentences: list[BriefingPatternSentenceOut] = Field(default_factory=list)
    lines: list[BriefingLineOut] = Field(default_factory=list)
    suggestion: BriefingSuggestionOut | None = None
    push: str


class BriefingScheduleOut(BaseModel):
    id: int
    title: str
    scheduled_at: datetime


class BriefingPersonOut(BaseModel):
    id: int
    display_name: str


class BriefingRecordOut(BaseModel):
    """`GET /briefings` 항목 하나 -- 저장된 `briefing_compose` trace 의
    `output` 을 읽어 낸 것(P8-frontend U3, 결정 G). `generated_at`·`trace_id`
    는 그 trace 행의 `created_at`·`id` 다. **원문(`raw_utterance`)을 담는 필드가
    없다** -- 근거는 `basis{fact_keys, event_ids}` 뿐."""

    schedule: BriefingScheduleOut
    person: BriefingPersonOut
    generated_at: datetime
    composer: Literal["llm", "template"]
    pattern_sentences: list[BriefingPatternSentenceOut] = Field(default_factory=list)
    lines: list[BriefingLineOut] = Field(default_factory=list)
    suggestion: BriefingSuggestionOut | None = None
    push: str
    trace_id: int


class BriefingSkippedOut(BaseModel):
    """실패해 격리된 일정 하나(`run_briefings()` 의 `skipped[]` 항목 --
    `app/briefing/run.py` "SQLAlchemyError 처리 규약" 절). `reason` 은
    예외 클래스명뿐이다(security §1, 예외 원문 미포함)."""

    schedule_id: int
    reason: str


class BriefingRunOut(BaseModel):
    """`POST /briefings/run` 응답(01-plan 76행 응답 모양). `run_id` 는
    `app.briefing.types.BriefingRunResult.session_id`(`"briefing:<uuid4>"`,
    결정 I)를 그대로 옮긴 것 -- 그 실행이 남긴 `briefing_run`/
    `briefing_compose` trace 를 이 값으로 되짚을 수 있다(원칙9).
    `generated_at` 은 그 실행의 `ctx.now()`(`BriefingRunResult.now`)다."""

    run_id: str
    generated_at: datetime
    briefings: list[BriefingItemOut] = Field(default_factory=list)
    skipped: list[BriefingSkippedOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# P7-push U2 추가분 -- `GET /push/vapid-public-key` · `POST /push/subscriptions`
# (Refs: P7-push S3.1 S3.6 R12)
# ---------------------------------------------------------------------------

#: 엔드포인트 길이 상한(01-plan U2 "endpoint 는 … 길이 상한"). 알려진 푸시
#: 서비스(FCM 등) 엔드포인트는 수백 자 수준이고, 2048 은 흔히 쓰이는 URL
#: 길이 상한 관행과 같다 -- `PUSH_*` 코드 상수(U1, `app/settings.py`)와
#: 같은 "근거를 docstring 에" 관례.
_PUSH_ENDPOINT_MAX_LENGTH = 2048

#: base64url 문자 집합(패딩 `=` 없음 -- 브라우저가 돌려주는 `p256dh`/`auth`
#: 값의 실제 인코딩, 01-plan U2 "base64url").
_BASE64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class VapidPublicKeyOut(BaseModel):
    """`GET /push/vapid-public-key` 응답(결정 F). 공개키만 담는다 --
    개인키 값은 어떤 응답 모델에도 필드로 두지 않는다(security §1)."""

    public_key: str


class PushSubscriptionKeysIn(BaseModel):
    """브라우저 `PushSubscription.toJSON().keys` 그대로(결정 F). 두 값
    모두 비지 않은 base64url 문자열이어야 한다(01-plan U2 판정 3행) --
    그 밖의 값은 pydantic 이 422 로 되돌린다(`ChatIn.utterance` 의
    `Field(min_length=1)` 과 같은 경계, 결정 11)."""

    p256dh: str
    auth: str

    @field_validator("p256dh", "auth")
    @classmethod
    def _validate_base64url(cls, value: str) -> str:
        if not value or not _BASE64URL_RE.fullmatch(value):
            raise ValueError("push subscription key must be a non-empty base64url string")
        return value


class PushSubscriptionIn(BaseModel):
    """`POST /push/subscriptions` 요청 본문(결정 F) -- 브라우저
    `PushSubscription.toJSON()` 모양 그대로 받는다. `expirationTime` 은
    **받기만 하고 저장하지 않는다**(`push_subscriptions` 에 그 열이
    없다, 01-plan 결정 F)."""

    endpoint: StorableText
    keys: PushSubscriptionKeysIn
    expirationTime: float | None = None

    @field_validator("endpoint")
    @classmethod
    def _validate_endpoint(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("endpoint must start with https://")
        if len(value) > _PUSH_ENDPOINT_MAX_LENGTH:
            raise ValueError("endpoint exceeds maximum length")
        return value


class PushSubscriptionOut(BaseModel):
    """`POST /push/subscriptions` 응답(결정 F, 01-plan 판정 1·2행) --
    개인키·구독 비밀 값을 담지 않는다(security §1)."""

    id: int
    created: bool


# ---------------------------------------------------------------------------
# P8-frontend U1 -- 읽기 전용 조회 응답 (GET /persons, GET /persons/{id})
# ---------------------------------------------------------------------------
# 이 응답 모델 어디에도 `raw_utterance` 필드가 없다(S3.1 원문 보존·원칙9) --
# 원문은 U2 의 별도 엔드포인트로만 나간다. 필드 자체가 없으므로 직렬화
# 결과에도 키가 나타날 수 없다.


class PersonListItemOut(BaseModel):
    """`GET /persons` 의 한 행. `aliases` 는 카드 응답과 같은 값·같은 순서(P8b U0)."""

    id: int
    display_name: str
    relation_tag: str
    hierarchy: str
    last_contact_at: datetime | None
    aliases: list[str]


class PersonBasicOut(BaseModel):
    id: int
    display_name: str
    relation_tag: str
    hierarchy: str


class PersonFactOut(BaseModel):
    id: int
    key: str
    value: str
    updated_at: datetime
    source_count: int


class PersonPatternOut(BaseModel):
    id: int
    key: str
    value: str
    source_count: int


class TimelineEventOut(BaseModel):
    id: int
    type: str
    content: str
    occurred_at: datetime


class UpcomingScheduleOut(BaseModel):
    id: int
    title: str
    scheduled_at: datetime
    briefed_at: datetime | None


class PersonCardOut(BaseModel):
    """`GET /persons/{person_id}` 인물 카드."""

    person: PersonBasicOut
    aliases: list[str]
    last_contact_at: datetime | None
    facts: list[PersonFactOut]
    patterns: list[PersonPatternOut]
    timeline: list[TimelineEventOut]
    upcoming_schedules: list[UpcomingScheduleOut]


# ---------------------------------------------------------------------------
# P8-frontend U2 -- 원문 조회 응답 (GET /events/{id}/raw, 사실 근거 목록)
# ---------------------------------------------------------------------------
# `raw_utterance` 가 응답에 실리는 **유일한** 모델 두 개다. 저장된 문자열을
# 가공 없이 그대로 담는다(S3.1 원문 보존).


class EventRawOut(BaseModel):
    """`GET /events/{event_id}/raw` 응답."""

    event_id: int
    person_id: int
    type: str
    content: str
    occurred_at: datetime
    raw_utterance: str


class FactBriefOut(BaseModel):
    id: int
    key: str
    value: str


class FactSourceEventOut(BaseModel):
    event_id: int
    type: str
    content: str
    occurred_at: datetime
    raw_utterance: str


class FactSourcesOut(BaseModel):
    """`GET /persons/{person_id}/facts/{fact_id}/sources` 응답."""

    fact: FactBriefOut
    sources: list[FactSourceEventOut]


# ---------------------------------------------------------------------------
# P9b-auth U2 -- `/auth/*` (D18, CR-006)
# ---------------------------------------------------------------------------
#
# 비밀번호가 든 요청 모델의 형식 오류(422)는 FastAPI 기본 본문의 `input` 에 요청 본문(비밀번호
# 포함)이 되돌아 실린다 -- `app/auth/routes.py` 의 라우트 클래스가 `input` 을 뺀다(D18 지킬 것 3).


class SignupIn(BaseModel):
    """`POST /auth/signup` 요청. 아이디·비밀번호 규칙(결정 A·B)은 라우트가 검사해
    `invalid_username`/`invalid_password` 코드로 422 를 낸다(형식만 여기서)."""

    username: str
    password: str
    # CR-007 결정 W: 필수 문자열. 규칙(`normalize_nickname`)은 라우트가 검사해
    # `invalid_nickname` 으로 422 를 낸다.
    nickname: str
    # CR-009 · D20(U4 보강 R-2): OpenAI API 전송 고지 동의. 타입을 걸지 않고 받아 라우트가
    # `is True`(JSON 불리언 true 하나)로만 판정한다. `bool`/`StrictBool` 로 걸면 pydantic 검증이
    # 라우트보다 먼저 돌아 (a) 불리언이 아닌 값이 detail 목록 422 로 나가고 (b) 형식 3종 -> 동의
    # 순서가 깨진다. 그래서 없음·false·"true"·1 등 true 가 아닌 모든 값이 같은 422
    # `{"detail":{"code":"notice_required"}}` 가 된다(기존 `invalid_*` 코드와 같은 방식).
    privacy_notice_accepted: Any = None


class LoginIn(BaseModel):
    """`POST /auth/login` 요청."""

    username: str
    password: str


class LogoutIn(BaseModel):
    """`POST /auth/logout` 요청(본문은 선택). `endpoint` 는 그 브라우저의 푸시 구독
    endpoint -- 있으면 그 사용자의 그 구독 행을 지운다(U5)."""

    endpoint: str | None = None


class MeOut(BaseModel):
    """`POST /auth/signup`·`POST /auth/login`·`GET /auth/me` 응답. 비밀번호·해시·토큰은
    담지 않는다."""

    id: str
    username: str
    nickname: str
    # CR-009 · D20(U4): 현재 판(`PRIVACY_NOTICE_VERSION`)에 동의하지 않았으면 true.
    notice_required: bool


class McpTokenCreatedOut(BaseModel):
    """`POST /auth/mcp-token` 201 응답(CR-008 · D19). `token` 은 이 응답 하나에만 실린다 --
    상태 응답(`McpTokenStatusOut`)에는 필드 자체가 없다."""

    token: str
    created_at: datetime
    expires_at: datetime


class McpTokenStatusOut(BaseModel):
    """`GET /auth/mcp-token` 응답. 토큰 값은 담지 않는다(필드 자체가 없다)."""

    active: bool
    created_at: datetime | None
    expires_at: datetime | None
    last_used_at: datetime | None


class AvailabilityOut(BaseModel):
    """`GET /auth/availability` 응답(CR-007). 묻지 않은 필드는 `None`(JSON `null`).
    id·다른 필드는 담지 않는다."""

    username: Literal["available", "taken", "invalid"] | None = None
    nickname: Literal["available", "taken", "invalid"] | None = None
