# 대화형 관계 메모리 에이전트

> 2026-12-19: 기존 개발 방침(에이전트 팀·역할 분리, 불변 원칙 목록, 개발 프로세스·훅·브랜치 전략)은 새 개발 방침을 세우기 위해 지웠다.
> **개발 방식(2026-12-19~)**: pstack 스킬로 진행한다 — 진입점 `/pstack:poteto-mode`(플레이북·원칙), 역할별 모델은 `~/.claude/rules/pstack-models.md`.
> 아래는 지금 코드가 어떤 모습인지에 대한 **사실 설명**이다. 옛 방침과 결정 이력은 `docs/wiki/`(결정 카드 D·CR·FIX)에 남아 있다.

## 이 프로젝트가 만드는 것

사용자가 평소처럼 대화하면, 제품 속 **관계 메모리 에이전트**가 인물·사건·일정을 스스로 추출·해석해 장기 메모리를 구축하고, 만남 직전에 필요한 맥락만 요약(브리핑)한다.

확정 제목(D8): **대화형 관계 메모리 에이전트 — 자연어 대화에서 자동 구축되는 개인 관계 메모리 기반 브리핑 시스템**
(기획서 원본의 "관계 그래프"는 "관계 메모리"로 변경 확정. 저장되는 것은 사용자–인물 관계뿐이다.)

## 기술 스택

- 백엔드: FastAPI (Python), Docker
- 프론트: React + PWA — 정적 빌드를 **같은 EC2 의 Caddy 가 서빙**(CR-005 · D17 개정 ②, 2026-11-14. 원안 S3 + CloudFront 는 폐기)
- DB: PostgreSQL + pgvector (RDS). 별도 벡터 DB 미도입 — 인물·별칭 테이블과 임베딩을 같은 DB에서 조인.
- 임베딩: 별도 공급자 필요(Claude API에는 임베딩 엔드포인트가 없다). 공급자·차원은 임베딩 파일럿(D4) 후 확정.
- 인프라(CR-005 · D17 개정 ②, 2026-11-14): **AWS 최소 구성** — EC2 1대에 Docker Compose 서비스 4개(`worker` 뒤에서 일하는 작업자, 같은 이미지 `python -m app.worker` — 2027-01-01 추가 · `caddy` 자동 HTTPS + `/api/*` 접두 제거 프록시 + 프론트 정적 서빙 · `backend` FastAPI, 기동 시 `alembic upgrade head` · `postgres` pgvector 볼륨). DB 는 RDS 가 아니라 **compose 안 Postgres**. 브리핑 주기 작업은 컨테이너 안 1분 루프(`BRIEFING_SCHEDULER_ENABLED=1`). 비밀은 사용자가 EC2 에 올린 `.env`. 갱신은 SSH `git pull` 뒤 `compose build` → `stop worker backend` → `up -d`(되돌리는 순서까지 `docs/RUNNING.md` "운영 compose 로 띄우기"). ~~공개 기간 한정(~2026-11-19, 졸업평가 11-18) 뒤 인스턴스 종료~~ → **가드레일(CR-009) 해결 때까지 유지, 종료일 미정**(사용자 2026-11-18, D17 보충 — 종료일은 CR-009 완료 확인 때 사용자가 정한다). 원안(Terraform·SSM·CloudFront·RDS, D7)과 1차 CR-005 안(Vercel + Neon)은 폐기. **실제 기동은 사용자가 따로 지시할 때.**
- 인증(CR-006 · D18, 2026-11-15): 서비스 안 **아이디 + 비밀번호** 가입·로그인(비밀번호는 해시로만). 같은 출처 **HttpOnly 쿠키** + 서버 세션 테이블(`auth_sessions`, 토큰 해시만 저장). `/health`·`/auth/signup`·`/auth/login` 밖의 API 는 로그인 필수(401). 모든 데이터는 로그인 계정 기준으로 격리, 계정마다 채팅방 하나. `APP_USER_ID` 고정 사용자는 폐지. (CR-007 · D18 결정 10·11, 2026-11-16) 가입 때 **닉네임 필수**(사용자 자신의 표시 이름 — 사이드바·`/auth/*` 응답에만, 에이전트 답·브리핑에는 쓰지 않음), 아이디·닉네임 **중복검사**(가입 409 `username_taken`/`nickname_taken` + 가입 전 조회 `GET /auth/availability` — 로그인 없이 열린 네 번째 예외). (CR-009 · D20, 2026-11-22) 가입 때 **OpenAI API 전송 고지·필수 동의**, 기존 가입자는 다음 접속 때 채팅 화면의 안내 영역에서 동의한다(판 번호 `PRIVACY_NOTICE_VERSION`. 화면 전체를 막는 모달이 아니다 — 동의 전에는 채팅 입력·칩 답변·"지금 브리핑"만 잠기고 읽기·로그아웃은 열려 있다, 사용자 2026-11-22 · D20 결정 27). 미동의 계정은 `POST /chat`·`POST /answers/{id}`·`POST /briefings/run` 403 `notice_required`, 주기 브리핑·푸시 건너뜀. 로그인 없이 열린 예외는 늘지 않는다.
- MCP(CR-008 · D19, 2026-11-17): `https://relmemo.com/mcp` 에 **읽기 전용 도구 4개**(`list_people`·`find_person`·`get_person_card`·`list_briefings` — LLM 0·원문 0)를 연다. 자격은 세션 쿠키가 아니라 **계정별 개인 접근 토큰**(`Authorization: Bearer`, 웹 "AI 연결" 화면에서 발급·한 번만 표시·폐기, 계정당 1개·7일, DB 에는 해시만). 같은 FastAPI 앱·공식 MCP Python SDK·Caddy `handle /mcp`·`MCP_ENABLED`(코드 기본 꺼짐, 운영 compose 가 켬). MCP 도구는 툴 7종과 다른 어댑터다(툴 7종 불변). OAuth 로그인 연결·Claude 앱·ChatGPT·쓰기 도구는 다음 단계.
- 배포 전 필수: AWS Budgets 알림($10 / $30 / $50 — 계정 무료 자격에 따라 EC2 비용 발생 가능) + **OpenAI 대시보드 월 지출 한도**(공개 기간 중 LLM 비용 상한). 둘 다 사용자 몫.

## 툴 7종 (제품 속 에이전트가 호출) — 시그니처 v2

| 툴 | 시그니처 |
|----|----------|
| `search_person` | `(query: str, hints?: {hierarchy?, relation_tag?}) → Candidate[]` |
| `create_person` | `(display_name, aliases: str[], relation_tag, hierarchy) → Person` |
| `update_person` | `(person_id, facts?: {key,value}[], new_alias?: str, display_name?: str) → Person` |
| `add_event` | `(person_id, type, content, occurred_at, raw_utterance) → Event` |
| `add_schedule` | `(person_id, title, scheduled_at) → Schedule` |
| `get_briefing` | `(person_id, schedule_id?) → Briefing` |
| `ask_user` | `(kind, question, options, context) → PendingQuestion` |

- `Candidate` = `{person, similarity, aliases_matched, rule_flags}` — 3단계 LLM 판정의 입력.
- `ask_user`는 "에이전트가 모른다를 스스로 판단하는 행동"이다. 반드시 별도 툴로 유지한다.
- **`ask_user`는 비동기 대기 질문 모델이다**: 질문을 `pending_questions`에 저장하고 `{question_id, status:"pending"}`을 반환한 뒤 그 턴을 종료한다. 사용자가 칩을 누르면 `POST /answers/{question_id}`가 답을 턴 하나로 저장하고 저장된 context로 루프를 재개한다. `kind`는 `identity` / `new_person` / `schedule` / `sensitive`(CR-009 · D20 — 민감 범주 동의. 사전 동의는 라우트가 툴을 부르지 않고 같은 저장소에 쓰고, 사후 확인은 루프가 툴로 부른다).

## 데이터 모델 (권위 있는 정의 — 스키마 v2)

```sql
persons(id, user_id, display_name, relation_tag, hierarchy, created_at, updated_at)
person_aliases(id, person_id, alias, source, embedding vector(N), confirmed_at)  -- N은 임베딩 파일럿(D4) 후 확정
person_facts(id, person_id, key, value, confidence, updated_at)
fact_sources(fact_id, event_id)                          -- 시맨틱 사실 → 근거 원문 링크
events(id, person_id, type, content, raw_utterance, occurred_at, created_at)
schedules(id, person_id, title, scheduled_at, briefed_at)
pending_questions(id, session_id, user_id, kind, question, options, context, answer, created_at, answered_at)  -- user_id: CR-006
push_subscriptions(id, user_id, endpoint, keys, created_at)
agent_traces(id, session_id, step, tool_name, input, output, tokens_in, tokens_out, created_at)
-- CR-006 · D18 (리비전 0003): 계정과 계정별 격리
users(id, username, nickname, password_hash, created_at)  -- nickname: CR-007 · 리비전 0004 (필수, UNIQUE, 표시 이름 — 인물이 아님)
mcp_tokens(id, user_id, token_hash, created_at, expires_at, last_used_at)  -- CR-008 · D19 · 리비전 0005: user_id UNIQUE(계정당 1개)·users FK CASCADE, 토큰은 해시만
auth_sessions(id, user_id, token_hash, created_at, expires_at)
chat_messages(id, user_id, role, content, question_id, created_at, turn_id)  -- turn_id: 리비전 0008 (옛 줄은 NULL)
-- CR-009 · D20 (리비전 0006): 민감 표시·고지 동의
events(+ sensitive_category, + consent_question_id)  person_facts(+ sensitive_category)  schedules(+ sensitive_category)  -- NULL = 일반
users(+ privacy_notice_version, + privacy_notice_accepted_at)  -- NULL = 고지 미동의
pending_questions.kind CHECK  -- identity / new_person / schedule / sensitive
-- 1층 기초 (리비전 0007, 2027-01-01): 뒤에서 하는 일과 작업자
jobs(id, kind, person_id, status, run_at, attempt, lease_until, ai_calls, last_error, created_at, finished_at)  -- kind: promote / briefing / push(뒤의 둘은 리비전 0009, 아직 안 씀) · status: queued / running / done / dead · persons FK CASCADE
-- 1층 기초 (리비전 0008, 2027-01-01): 말 하나 = 턴 하나
turns(id, user_id, request_key, kind, question_id, status, attempt, tries, ai_calls, lease_until, result, error_code, received_at, queued_at, finished_at)  -- kind: chat / answer(칩 답, question_id 가 있다) · status: queued / running / done / failed · error_code: ai_unavailable / turn_failed / busy / internal_error / gave_up · users FK CASCADE · 계정마다 running 은 하나
worker_heartbeat(id, seen_at)  -- 한 줄짜리, 작업자가 살아 있는지
events(+ promoted_at)  -- NULL = 아직 기억으로 올리지 않음
-- 1층 기초 (리비전 0009, 2027-01-02): 브리핑 표와 넓어진 작업
briefings(schedule_id, version, composer, pattern_sentences, lines, suggestion, generated_at)  -- 일정마다 한 줄(PK = schedule_id, schedules FK CASCADE) · 다시 만들면 version 이 1 늘어난다 · composer: llm / template · 옛 판은 agent_traces 에 남는다
jobs(+ schedule_id, + subscription_id, + asked)  -- schedule_id 는 briefing·push 에만, subscription_id 는 push 에만, asked 는 briefing 만 참 · (schedule_id, person_id) 는 schedules 묶음 FK CASCADE · push_subscriptions FK CASCADE
```

- `POST /chat` 과 `POST /answers/{question_id}` 는 헤더 `Idempotency-Key: <UUID>` 가 필수다. 같은 키는 한 번만 저장된다. 질문 하나의 답 턴도 하나뿐이고, 다른 키로 또 답하면 409 `already_answered` 다. 요청은 답을 25초(`LIMITS.turn_answer_wait_seconds`)까지만 기다리고, 그 뒤이거나 계정의 앞선 턴이 안 끝났으면 바로 202 를 준다. 턴은 요청과 따로 끝까지 돈다. 상태는 `GET /chat/turns/{key}`, 실패한 말은 `POST /chat/turns/{key}/retry`(받은 지 24시간까지). 서버가 죽어 남은 턴은 같은 키의 재전송이나 작업자가 끝낸다. 계정마다 안 끝난 턴은 6개(`LIMITS.turn_max_open`)까지고, 넘는 새 말·새 답은 저장하지 않고 429 `too_many_waiting` 이다.
- 웹은 보냈는지 모르는 말(끊김·5xx)을 같은 키로 1·2·5초 뒤 다시 보내고, 안 끝난 말은 상태를 물어 이어 본다. 서버가 아직 안 받은 말은 `sessionStorage`(`web/src/unsent.ts`)에만 두고 로그아웃·401 때 지운다.
- (CR-006) `auth_sessions.user_id`·`chat_messages.user_id` 는 `users.id` FK(ON DELETE CASCADE). `persons`·`push_subscriptions`·`pending_questions` 의 `user_id` 는 `users.id` 값을 담지만 FK 는 두지 않는다(S3.1 보충, P9b 결정 O). 대화 `session_id` 는 서버가 계정에서 만든다(`chat:<user_id>`).

- **`person_embeddings` 테이블은 없다.** 임베딩은 **별칭 단위**로 `person_aliases.embedding`에 둔다. 후보 검색은 별칭 top-K → 인물별 max 유사도로 집계한다.
- (2027-01-01) **기억 승격은 채팅 턴 안에서 돌지 않는다.** 채팅은 `jobs` 에 작업만 남기고, 작업자 프로세스가 가져가 실행한다. 상태는 `GET /health` 의 `worker`·`jobs` 와 `python -m app.jobs status` 로 본다.
- (2027-01-02) **브리핑은 `briefings` 표에서 읽는다.** `run_briefings` 가 `schedules.briefed_at` 과 같은 트랜잭션에서 그 줄을 쓰고, `GET /briefings` 와 MCP `list_briefings` 는 이 표만 읽는다. 만드는 길은 아직 API 프로세스 안이다.
- `events.type` 고정 집합: `conflict / praise / meal / meeting / personal_share / favor / other`. 추출 F1의 라벨 집합이 된다.
- ER 단계의 `agent_traces.output`에는 `candidates[]`, `confidence_breakdown{}`, `decision`을 JSON으로 넣는다.

관계 태그: 가족 / 연인 / 친구 / 직장 / 지인 × 위계 상 / 동 / 하. 사용자가 고르지 않고 대화에서 자동 추론한다.

## 산출물 위치

- `docs/proposal.md` — 기획서 원본
- `docs/proposal-review.md` — 기획서 검증 결과 20항목과 처리 상태
- `docs/resolution-plan.md` — 결정 사항(D1~D10)·설계 명세·구현 순서(P1~P11)
- `docs/backlog.md` — 작업 목록(옛 방침 시기)
- `reports/` — 평가 산출물(`eval.md`, `metrics.json`, `calibration.json`)
