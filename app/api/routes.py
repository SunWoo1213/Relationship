"""Refs: P2-tools U8 R6 R7 D1 D2 S3.4 -- FastAPI 라우트(`GET /health`,
`POST /answers/{question_id}`, `POST /chat`, `POST /briefings/run`).

이 모듈은 도메인 예외를 잡지 않는다 -- 예외가 나면 그대로 올라가
`app/main.py` 의 예외 핸들러(결정 11 "예외 매핑은 한 곳에서")가 처리한다.
유일한 예외는 `GET /health` 의 `alembic_version` 조회 실패(테이블 없음)를
그 자리에서 `None` 으로 흡수하는 것과, `POST /chat`·`POST /answers/{id}`
가 루프 예외를 결정 G·H(01-plan U6/U7)에 따라 직접 삼키는 것뿐이다 --
둘 다 "판정"이 아니라 정해진 규약대로 흡수하는 것이다. `POST
/briefings/run`(P6-briefing U6, 아래 절)은 이 둘과 달리 예외를 전혀
삼키지 않는다 -- `ScheduleNotFound` 도 `app/main.py` 의 공통 404 매핑에
맡긴다(아래 "P6-briefing U6" 절 참고).

(CR-009 · D20, P9d U4) `POST /chat`·`POST /answers/{id}`·`POST /briefings/run` 은 현재 판의
OpenAI 전송 고지에 동의하지 않은 계정에 403 `{"detail":{"code":"notice_required"}}` 를 낸다
(`require_notice` 의존성 -- 루프·LLM·DB 쓰기 전에 거절). `GET /health` 는 해당 없음.

## P6-briefing U6 -- `POST /briefings/run` (Refs: P6-briefing S3.6 R12 원칙9)

`run_briefings(ctx, ...)`(U5, `app/briefing/run.py`)를 `trigger="manual"`
로 그대로 부른다 -- 1분 주기 작업(U7)과 **같은 함수**(S3.6 "수동 트리거
= 같은 함수", `trigger` 값만 다르다). `ScheduleNotFound`(요청한
`schedule_id` 가 없거나 다른 사용자 소유, 결정 C(ii))는 이 라우트가
잡지 않는다 -- `app/main.py` 가 이미 `PersonNotFound`/`QuestionNotFound`/
`ScheduleNotFound` 를 공통으로 404 `{"detail":{"code":"not_found"}}` 에
매핑해 두었으므로(결정 11) 그대로 올리면 된다. `run_briefings()` 자신이
일정마다 세이브포인트로 실패를 격리하므로(U5 "SQLAlchemyError 처리
규약") 이 라우트는 `/chat`/`/answers/{id}` 처럼 호출 전체를
`session.begin_nested()` 로 다시 감싸지 않는다 -- 그 장치는 "언급
여러 개 중 하나가 실패하면 그 턴 전체를 저장 0 으로 되돌린다"는 루프
고유의 요구(결정 G "저장 0") 때문이었고, 이 엔드포인트는 일정 단위
결과를 그대로 보여주는 것이 맞다(실패한 일정은 `skipped[]` 에, 성공한
일정은 `briefings[]` 에). `ToolContext` 조립은 `build_briefing_ctx()`
(`app/api/deps.py` "U6 추가분" 절)가 하고, `now`·`composer` 는 각각
`get_now()`/`get_briefing_composer()` 의존성이 공급한다(운영 경로는
실제 시계·`composer_from_env()`, 테스트는 고정 시계·`FakeBriefingComposer`).

## U7 -- `POST /answers/{question_id}` 뒤 절반 (01-plan 94행, R6·R7 을 닫는다)

P2(`answer_question` 호출까지, 답 저장)와 이 라우트를 나눴던 경계가
사라졌다 -- 이제 `submit_answer()` 는 답을 저장한 **뒤에** 같은 요청
안에서 `app.agent.resume_turn()` 을 돌려 저장된 `context` 로 해석 단계부터
재개한다(S3.4 턴 N+1 전체). 예외 처리·부분 롤백 규약은 아래 U6 절과
**같다**(`_record_loop_error` 를 그대로 재사용) -- 유일한 차이는 이
라우트는 인식 LLM 을 다시 부르지 않으므로(결정 E) `get_proposer()` 를
주입하지 않고, 대신 `get_judge()`(재개 중 남은 언급의 `resolve()` 가
쓴다)·`get_embedder()`(재개가 만드는 새 별칭의 임베딩, R-15)만 `POST
/chat` 과 같은 의존성으로 재사용한다는 것이다.

## U6 -- `POST /chat` (01-plan 93행)

`run_turn()`(인식→게이트→해석→기록→응답)을 요청 1건 안에서 한 번 돌린다.
`get_session()`(요청 단위 commit/rollback)을 그대로 재사용하고 툴은
여전히 flush 까지만 한다(P2 결정 2). `LoopError` 계층·공급자 오류
(`app.er.JudgeUnavailable`, judge.py 오류 어휘 6종)·`ToolError` 계층만
여기서 잡아 삼킨다(R-3) -- `sqlalchemy.exc.SQLAlchemyError` 는 잡지
않고 그대로 올려 `get_session()` 의 rollback 을 타게 한다(결정 H,
`PendingRollbackError` 회피). 삼킨 예외는 200 + 결정 G 의 한 줄 응답 +
저장 0 + `loop_error` trace 1행으로 내린다 -- 예외 코드·공급자명·프롬프트는
응답 본문에 담지 않는다(security §1, `_record_loop_error` 참고).

**부분 롤백(사용자 승인, U6 추가 수정)** -- 발화 한 건에 언급이 둘 이상이면
`run_turn()` 내부 해석 구간이 언급을 순서대로 처리한다(결정 C(i)). 앞선
언급이 이미 `merge` 로 확정돼 별칭·trace 가 flush 된 뒤 **다음** 언급의
해석에서 예외가 나면, 앞선 언급의 flush 분이 그대로 남아 결정 G "저장 0"
과 어긋난다(F-b3f6a1). 이를 막기 위해 `run_turn()` 호출 전체를
`session.begin_nested()` 세이브포인트로 감싼다 -- 삼키는 예외가 나면
세이브포인트만 롤백하고(그 턴이 flush 한 모든 행 -- 업무 데이터는 물론
`loop_extract`/`loop_gate`/`tool_call`/`tool_error`/`er_resolve` 등 중간
trace까지 전부) 바깥 트랜잭션에는 손대지 않은 채 `_record_loop_error` 로
`loop_error` 한 행만 새로 남긴다. 그 턴에 무슨 일이 있었는지는 사라진
중간 trace 대신 이 `loop_error` 행의 `output.error`/`output.message` 로만
남는다 -- 이 트레이드오프는 "저장 0"을 정확히 지키기 위해 의도한 것이다
(원칙9의 예외: 실패한 턴은 근거 대신 실패 사실 자체를 남긴다).

## P7-push U2 -- `GET /push/vapid-public-key` · `POST /push/subscriptions`
(Refs: P7-push S3.1 S3.6 R12)

구독 저장 API 는 "툴"이 아니다(`ToolContext`를 쓰지 않는다) -- 인물·사건·
일정과 달리 구독은 에이전트 루프가 호출하는 자원이 아니라 브라우저가
직접 등록하는 자원이다. 그래서 이 두 라우트는 `agent_traces` 를 남기지
않는다(`GET /health` 와 같은 이유, 01-plan 결정 F "구독 저장 API 는
판정이 아니므로 trace 를 남기지 않는다").

`GET /push/vapid-public-key` 는 `app.settings.vapid_config()` 를 직접
부른다(의존성으로 감싸지 않는다 -- 이 값은 요청마다 달라질 이유가 없고,
`push_dev_page_enabled()`/`briefing_scheduler_enabled()` 와 같이 설정
함수를 라우트가 그대로 호출하는 기존 관례를 따른다). 세 이름이 모두
있으면 공개키만 200 으로 돌려주고, 전무(`None`)·반쪽(`VAPID_PARTIAL`)이면
**둘 다** 404 `{"detail":{"code":"push_not_configured"}}` 다(01-plan U2
"미설정·반쪽 404" -- 어느 쪽인지 구분해 응답하지 않는다. "반쪽"을
구분해 알리는 것은 **발송 결과**(U4 `WebPushNotifier`, 상태
`"misconfigured"`) 몫이고, 이 공개키 조회는 "지금 구독을 받을 수
있는가"만 답한다). `app.main.create_app()` 에 새 예외 핸들러를 등록하지
않고 `fastapi.HTTPException` 을 라우트가 직접 던진다 -- `current_user`
(`app/auth/deps.py`)의 401 과 같은 경계(이 코드는 `app.tools.types.ToolError`
계층이 아니다, U2 범위에서 `app/main.py` 를 고치지 않는다).

`POST /push/subscriptions` 는 본문 검증(`https://` 시작·길이 상한·
base64url)을 `app/api/schemas.py::PushSubscriptionIn` 의 pydantic
필드 검증기가 맡는다(`ChatIn.utterance` 의 `Field(min_length=1)` 과
같은 경계 -- 어긋나면 FastAPI 기본 422). 사용자 귀속은
로그인한 계정(`current_user`, P9b-auth U3b)이고, 저장은 `app.push.save_subscription()`(U2, 같은 `(user_id, endpoint)`
는 행을 늘리지 않고 `keys` 만 갱신)에 그대로 맡긴다."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.agent import LoopError, Proposer, resume_turn, run_turn
from app.agent.types import LOOP_TRACE_TOOL_NAME, STEP_LOOP_ERROR
from app.api.deps import (
    build_briefing_ctx,
    build_chat_ctx,
    build_ctx,
    get_briefing_composer,
    get_embedder,
    get_fact_extractor,
    get_judge,
    get_notifier,
    get_now,
    get_proposer,
    load_resume_input,
)
from app.api.schemas import (
    AnswerIn,
    AnswerOut,
    BriefingItemOut,
    BriefingRecordOut,
    BriefingRunIn,
    BriefingRunOut,
    BriefingSkippedOut,
    ChatHistoryItemOut,
    ChatIn,
    ChatOut,
    ChatPendingQuestionOut,
    EventRawOut,
    FactSourcesOut,
    HealthOut,
    PersonCardOut,
    PersonListItemOut,
    PushSubscriptionIn,
    PushSubscriptionOut,
    StoredOut,
    VapidPublicKeyOut,
)
from app.api.read import (
    get_event_raw,
    get_fact_sources,
    get_person_card,
    list_briefings,
    list_persons,
)
from app.auth.deps import current_user, require_notice
from app.briefing import BriefingComposer, Notifier, run_briefings
from app.chat.history import (
    HISTORY_DEFAULT_LIMIT,
    HISTORY_MAX_LIMIT,
    append as append_chat_message,
    recent as recent_chat_messages,
)
from app.db.models import AgentTrace, User
from app.db.session import RequestSession
from app.embedding import EmbeddingProvider
from app.er import Judge, JudgeUnavailable
from app.memory import FactExtractor
from app.push import VAPID_PARTIAL, save_subscription
from app.settings import vapid_config
from app.tools.context import TRACE_MAX_STRING, ToolContext
from app.tools.questions import answer_question, list_pending
from app.tools.types import ToolError

logger = logging.getLogger(__name__)

router = APIRouter()

#: 결정 G -- 루프 예외를 삼켰을 때 보이는 한 줄. 감정·고민 상담 문장이 아니라
#: "지금은 처리하지 못했다"는 사실만 말한다(원칙7 경계 문장과 같은 방향).
_LOOP_ERROR_REPLY = "지금은 기억하지 못했어요. 잠시 뒤 다시 말씀해 주세요."


@router.get("/health", response_model=HealthOut)
def health(session: RequestSession) -> HealthOut | JSONResponse:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        logger.exception("health_db_down")
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "db": "down", "alembic_revision": None},
        )
    try:
        revision = session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
    except Exception:
        session.rollback()
        revision = None
    return HealthOut(status="ok", db="up", alembic_revision=revision)


@router.post("/answers/{question_id}", response_model=AnswerOut)
def submit_answer(
    question_id: int,
    body: AnswerIn,
    session: RequestSession,
    user: User = Depends(require_notice),
    judge: Judge | None = Depends(get_judge),
    embedder: EmbeddingProvider | None = Depends(get_embedder),
    extractor: FactExtractor | None = Depends(get_fact_extractor),
) -> AnswerOut:
    ctx = build_ctx(session, question_id, user, embedder=embedder)
    result = answer_question(ctx, question_id, body.answer)
    resume_input = load_resume_input(session, question_id)
    append_chat_message(session, user.id, "user", body.answer, question_id=question_id)

    try:
        with session.begin_nested():
            turn = resume_turn(
                ctx, resume_input, question_id=question_id, judge=judge, extractor=extractor
            )
    except (LoopError, JudgeUnavailable, ToolError) as exc:
        error_trace = _record_loop_error(ctx, body.answer, exc)
        append_chat_message(session, user.id, "assistant", _LOOP_ERROR_REPLY)
        return AnswerOut(
            question_id=result.question_id,
            status=result.status,
            reply=_LOOP_ERROR_REPLY,
            stored=StoredOut(persons=0, events=0, schedules=0),
            pending_question=None,
            stop_reason=None,
            trace_ids=[error_trace.id],
        )

    answer_out = AnswerOut(
        question_id=result.question_id,
        status=result.status,
        reply=turn.reply,
        stored=StoredOut(**turn.stored.to_dict()),
        pending_question=(
            ChatPendingQuestionOut(**turn.pending_question.to_dict())
            if turn.pending_question is not None
            else None
        ),
        stop_reason=turn.stop_reason,
        trace_ids=list(turn.trace_ids),
    )
    append_chat_message(
        session,
        user.id,
        "assistant",
        answer_out.reply,
        question_id=(
            answer_out.pending_question.question_id
            if answer_out.pending_question is not None
            else None
        ),
    )
    return answer_out


def _record_loop_error(ctx: ToolContext, utterance: str, exc: Exception) -> AgentTrace:
    """결정 G·H -- 루프 예외를 삼키며 `loop_error` trace 행 하나를 남긴다
    (모듈 docstring "U6" 참고). `app/tools/context.py::traced()` 가 예외
    시 만드는 `step="tool_error"` 행과는 **다른** 행이다 -- 그 행은 루프
    내부의 어느 `@traced` 단계가 실패했는지를 가리키고, 이 행은 라우트가
    그 예외를 여기서 삼키기로 했다는 턴 단위 사실 자체를 가리킨다(F-4d8d96
    ·F-ca12ad 가 P5 로 넘긴 결정, 결정 H -- 같은(아직 커밋되지 않은)
    세션에 `add()`+`flush()` 할 뿐이므로 라우트가 200 으로 끝나야
    `get_session()` 의 `commit()` 과 함께 이 행도 남는다).

    `type(exc).__name__`·`str(exc)` 만 담는다 -- `LoopError`/`ToolError`/
    `JudgeUnavailable` 서브클래스는 전부 "짧은 코드성 메시지만 담는다"는
    관례를 따르므로(각 클래스 docstring), 예외 원문을 그대로 옮겨도
    프롬프트·공급자명·키가 섞이지 않는다(security §1)."""
    trace = AgentTrace(
        session_id=ctx.session_id,
        step=STEP_LOOP_ERROR,
        tool_name=LOOP_TRACE_TOOL_NAME,
        input={"utterance": utterance[:TRACE_MAX_STRING]},
        output={"error": type(exc).__name__, "message": str(exc)[:TRACE_MAX_STRING]},
        tokens_in=0,
        tokens_out=0,
    )
    ctx.session.add(trace)
    ctx.session.flush()
    return trace


@router.post("/chat", response_model=ChatOut)
def chat(
    body: ChatIn,
    session: RequestSession,
    user: User = Depends(require_notice),
    proposer: Proposer | None = Depends(get_proposer),
    judge: Judge | None = Depends(get_judge),
    embedder: EmbeddingProvider | None = Depends(get_embedder),
    extractor: FactExtractor | None = Depends(get_fact_extractor),
) -> ChatOut:
    ctx = build_chat_ctx(session, user, embedder)
    append_chat_message(session, user.id, "user", body.utterance)
    try:
        with session.begin_nested():
            turn = run_turn(
                ctx, body.utterance, proposer=proposer, judge=judge, extractor=extractor
            )
    except (LoopError, JudgeUnavailable, ToolError) as exc:
        error_trace = _record_loop_error(ctx, body.utterance, exc)
        append_chat_message(session, user.id, "assistant", _LOOP_ERROR_REPLY)
        return ChatOut(
            reply=_LOOP_ERROR_REPLY,
            session_id=ctx.session_id,
            stored=StoredOut(persons=0, events=0, schedules=0),
            pending_question=None,
            stop_reason=None,
            trace_ids=[error_trace.id],
        )
    chat_out = ChatOut.model_validate(turn.to_dict())
    append_chat_message(
        session,
        user.id,
        "assistant",
        chat_out.reply,
        question_id=(
            chat_out.pending_question.question_id if chat_out.pending_question is not None else None
        ),
    )
    return chat_out


@router.get("/chat/history", response_model=list[ChatHistoryItemOut])
def read_chat_history(
    session: RequestSession,
    limit: int = Query(HISTORY_DEFAULT_LIMIT, ge=1, le=HISTORY_MAX_LIMIT),
    user: User = Depends(current_user),
) -> list[ChatHistoryItemOut]:
    return [
        ChatHistoryItemOut.model_validate(row, from_attributes=True)
        for row in recent_chat_messages(session, user.id, limit)
    ]


@router.post("/briefings/run", response_model=BriefingRunOut)
def run_briefings_endpoint(
    session: RequestSession,
    body: BriefingRunIn | None = None,
    user: User = Depends(require_notice),
    composer: BriefingComposer = Depends(get_briefing_composer),
    now: Callable[[], datetime] = Depends(get_now),
    notifier: Notifier = Depends(get_notifier),
) -> BriefingRunOut:
    schedule_id = body.schedule_id if body is not None else None
    ctx = build_briefing_ctx(session, now, user)
    result = run_briefings(
        ctx, composer=composer, notifier=notifier, schedule_id=schedule_id, trigger="manual"
    )
    return BriefingRunOut(
        run_id=result.session_id,
        generated_at=result.now,
        briefings=[BriefingItemOut(**item) for item in result.briefings],
        skipped=[BriefingSkippedOut(**item) for item in result.skipped],
    )


@router.get("/push/vapid-public-key", response_model=VapidPublicKeyOut)
def get_vapid_public_key(user: User = Depends(current_user)) -> VapidPublicKeyOut:
    """P7-push U2(모듈 docstring 절 참고) -- VAPID 공개키만 돌려준다.
    세 이름(`VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT`)이
    전무하거나 반쪽이면 404 `push_not_configured`(01-plan 결정 D·F)."""
    config = vapid_config()
    if config is None or config is VAPID_PARTIAL:
        raise HTTPException(status_code=404, detail={"code": "push_not_configured"})
    return VapidPublicKeyOut(public_key=config.public_key)


@router.post("/push/subscriptions", response_model=PushSubscriptionOut)
def create_push_subscription(
    body: PushSubscriptionIn,
    session: RequestSession,
    user: User = Depends(current_user),
) -> PushSubscriptionOut:
    result = save_subscription(
        session,
        user.id,
        body.endpoint,
        {"p256dh": body.keys.p256dh, "auth": body.keys.auth},
    )
    return PushSubscriptionOut(id=result.id, created=result.created)


@router.get("/persons", response_model=list[PersonListItemOut])
def read_persons(
    session: RequestSession,
    user: User = Depends(current_user),
) -> list[PersonListItemOut]:
    return list_persons(session, user.id)


@router.get("/persons/{person_id}", response_model=PersonCardOut)
def read_person_card(
    person_id: int,
    session: RequestSession,
    user: User = Depends(current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> PersonCardOut:
    return get_person_card(session, user.id, person_id, now())


@router.get("/events/{event_id}/raw", response_model=EventRawOut)
def read_event_raw(
    event_id: int,
    session: RequestSession,
    user: User = Depends(current_user),
) -> EventRawOut:
    return get_event_raw(session, user.id, event_id)


@router.get("/persons/{person_id}/facts/{fact_id}/sources", response_model=FactSourcesOut)
def read_fact_sources(
    person_id: int,
    fact_id: int,
    session: RequestSession,
    user: User = Depends(current_user),
) -> FactSourcesOut:
    return get_fact_sources(session, user.id, person_id, fact_id)


@router.get("/questions/pending", response_model=list[ChatPendingQuestionOut])
def read_pending_questions(
    session: RequestSession,
    user: User = Depends(current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> list[ChatPendingQuestionOut]:
    ctx = replace(build_chat_ctx(session, user, None), now=now)
    return [ChatPendingQuestionOut(**q.to_dict()) for q in list_pending(ctx)]


@router.get("/briefings", response_model=list[BriefingRecordOut])
def read_briefings(
    session: RequestSession,
    schedule_id: int | None = None,
    user: User = Depends(current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> list[BriefingRecordOut]:
    return list_briefings(session, user.id, now(), schedule_id)
