# 실행 가이드

README에서 옮겨 온 로컬 실행 · 평가 재현 절차입니다. 요약은 [README 실행 방법](../README.md#실행-방법)에 있습니다.

## 로컬에서 해 보기

```bash
# 1. 환경변수 — 키 이름만 적힌 .env.example 을 복사해 값을 채운다 (.env 는 git 제외)
cp .env.example .env

# 2. 의존성 (Python 3.13) — 런타임 + 개발·테스트 의존성, 버전은 == 로 고정
pip install -r requirements-dev.txt

# 3. 테스트 (네트워크 불필요 — LLM·임베딩은 전부 스텁)
python -m pytest -q tests/

# 4. 임베딩 파일럿 재현 (OPENAI_API_KEY 필요, 호칭 30개 × 모델 2개 = 236 토큰)
python scripts/embed_pilot.py
```

로컬 DB가 떠 있지 않으면 DB가 필요한 통합 테스트는 **skip**되고 DB 없이 도는 테스트만 통과한다(예: P3-baselines 시점 627 passed · 232 skipped). 전체 통과(현재 918 passed)는 아래 "로컬 DB"와 "스키마 마이그레이션"을 마친 뒤 `POSTGRES_PORT`를 맞춰 실행한 결과다.

**테스트는 `relationship_test`를 쓴다(FIX-006)** — 로컬 서버·개발 DB(`relationship`)의 데이터와 완전히 분리된 DB다. `tests/conftest.py`가 pytest 세션 시작 시 이 DB가 없으면 만들고(`CREATE DATABASE`, 개발 DB는 건드리지 않음) `vector` 확장과 `alembic upgrade head`를 스스로 적용한다. 이름은 `TEST_POSTGRES_DB` 환경변수로 바꿀 수 있고, 개발 DB와 같은 이름을 주면 즉시 오류로 중단한다.

### 로컬 DB (docker-compose + pgvector)

사전 조건: Docker Desktop 실행 중. `.env`가 없다면 `.env.example`을 복사해 시작하고, DB 절의 `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_PORT` 4개와 `DATABASE_URL`을 **같은 값**으로 유지한다(포트를 바꾸면 둘 다 바꾼다).

```bash
# 1. 기동
docker compose up -d

# 2. 상태 확인 (STATUS 열이 healthy 인지 확인)
docker compose ps

# 3. 접속 검사 (psycopg 설치 후 실행)
pip install "psycopg[binary]"
python scripts/db_check.py
# 기대 출력: extversion, SELECT '[1,2,3]'::vector -> [1,2,3], 종료 코드 0

# 4. 중지 (컨테이너만 내린다 — 데이터 볼륨은 유지)
docker compose down
```

- **볼륨 삭제 금지**: 데이터 볼륨 `pgdata`를 지우는 옵션(`security.md` §4가 금지하는 compose 옵션·`docker volume rm`·prune)은 쓰지 않는다. `docker compose down`만 쓴다.
- **5432 포트 충돌**: 로컬에 이미 다른 PostgreSQL이 5432를 쓰고 있으면 기동이 실패한다. `.env`의 `POSTGRES_PORT`와 `DATABASE_URL`의 포트를 **같이** 다른 값(예: 5433)으로 바꾼다. `db_check.py`는 두 값이 어긋나면 변수 이름만 경고하고(비밀번호 값은 출력하지 않는다) 종료 코드는 바꾸지 않는다.
- **이미지 태그 메모(미결)**: `pgvector/pgvector:pg16`으로 시작한다. RDS PostgreSQL 메이저 버전이 정해지는 P9-infra에서 이 태그를 재확인한다.
- P1-schema(스키마 마이그레이션)는 이 로컬 DB가 떠 있는 것을 선행 조건으로 쓴다.

### 스키마 마이그레이션 (Alembic)

사전 조건: 로컬 DB가 기동 중(위 절)이고 `pip install -r requirements-dev.txt`로 런타임 의존성(`requirements.txt` — SQLAlchemy·Alembic·psycopg·pgvector·FastAPI·uvicorn·httpx·openai·anthropic·google-genai)과 개발 의존성(pytest·jsonschema)이 설치되어 있다. `alembic.ini`의 `sqlalchemy.url`은 비어 있다 — `alembic/env.py`가 `app.config`를 통해 환경변수에서 접속 정보를 읽는다(`.env`는 읽지 않는다).

```bash
# 적용 (9개 테이블 + CHECK 4 + FK CASCADE 6 + vector(1536) + 인덱스 10)
alembic upgrade head

# 검사 (서버 버전·확장·9테이블·CHECK·FK·인덱스·person_embeddings 부재)
python scripts/schema_check.py

# 모델↔마이그레이션 일치 확인 (변경 없음이 기대값)
alembic check

# 되돌리기 — 빈 개발 DB에서만. 데이터가 있는 DB에서는 사용자가 직접 판단한다(볼륨 삭제 대신 이 명령을 쓴다)
alembic downgrade base
```

로컬 포트가 5432가 아니면(위 절의 5433 예시) 셸 변수로 앞에 붙인다:

```bash
# bash
POSTGRES_PORT=5433 alembic upgrade head
```

```powershell
# PowerShell
$env:POSTGRES_PORT="5433"; alembic upgrade head
```

서버 버전은 로컬 pg16 기준으로 검증했다(`scripts/schema_check.py`·`scripts/db_check.py`의 `SELECT version()` 출력). RDS 메이저 버전은 P9-infra에서 재확인한다.

마이그레이션 설계 판단(P1-schema):

- `0001`은 `alembic revision --autogenerate` 초안을 검토해 보정했다 — 초안에 빠진 `CREATE EXTENSION IF NOT EXISTS vector`를 추가하고, `Vector(1536)`·CHECK 이름·부분 인덱스 조건·CASCADE 6·복합 PK는 항목별로 확인했다(원본 초안은 evidence에 보존, 보정 내역은 파일 머리 주석).
- **벡터 인덱스(HNSW/IVFFlat)는 일부러 만들지 않았다** — 데이터 0건 시점에는 순차 스캔이 더 빠르고, `m`·`ef_construction`·거리 연산자를 정당화할 측정치가 없다(원칙 8). 실제 후보 검색 쿼리와 데이터가 생긴 뒤 추가한다.
- 증거: upgrade → downgrade base → upgrade 왕복 출력, `alembic check` "변경 없음", `schema_check.py` 구조 검사 출력이 `docs/wiki/packages/P1-schema/evidence/`에 있다.
- 임베딩 공급자를 바꾸면 `person_aliases.embedding` 전체를 재임베딩하는 마이그레이션이 필요하다(D4).

### 백엔드 실행 (FastAPI)

사전 조건: 로컬 DB가 기동 중이고(위 절) `alembic upgrade head`가 적용되어 있다(9개 테이블). `pip install -r requirements.txt`로 `fastapi`·`uvicorn[standard]`·`httpx`가 설치되어 있어야 한다.

```bash
# bash — 로컬 포트가 5432가 아니면(위 절의 5433 예시) 셸 변수로 앞에 붙인다
POSTGRES_PORT=5433 python -m uvicorn app.main:app --reload --log-config app/log_config.json
```

```powershell
# PowerShell
$env:POSTGRES_PORT="5433"; python -m uvicorn app.main:app --reload --log-config app/log_config.json
```

```bash
curl http://localhost:8000/health
```

기대 출력: `{"status":"ok","db":"up","alembic_revision":"0001"}` (DB 접속이 안 되면 503 `{"status":"degraded","db":"down"}` — 접속 문자열·비밀번호는 어떤 경우에도 본문에 나오지 않는다).

**요청 하나의 로그 찾기** — 모든 답에 `X-Request-ID` 헤더가 있다. 서버 로그는 한 줄이 JSON 하나이고, 같은 요청의 줄은 `request_id`가 같다. 주기 브리핑이 한 번 돌 때의 줄은 `job-`으로 시작하는 번호를 함께 쓴다. 앞 말이 끝나기를 기다렸다가 돈 말의 줄도 보낸 요청의 번호가 아니라 `job-` 번호를 쓸 수 있다. 그때는 `user_id` 와 시각으로 찾는다.

```bash
curl -si http://localhost:8000/health | grep -i x-request-id
# 운영 compose 에서 그 번호의 줄만 보기
docker compose -f docker-compose.prod.yml logs --no-log-prefix backend | grep <번호>
```

오류 줄의 `error`에는 예외 종류와 코드 위치만 있다. 예외의 글은 채팅 내용이 섞일 수 있어 적지 않는다. `--log-config`를 빼고 띄우면 이 형식이 적용되지 않아 예외의 글이 그대로 콘솔에 찍힌다.

`POST /chat`으로 발화 한 건을 보내면 인식(LLM 1회로 `tool_calls` 제안) → 게이트(화이트리스트·인자 스키마·`person_id` 직접 지정 금지·개수 상한) → 해석(엔티티 해석 4단계) → 기록 → 응답이 턴 하나로 돈다. 턴은 요청과 따로 돌아서, 요청이 먼저 끝나거나 끊겨도 끝까지 간다. 요청은 답을 25초(`LIMITS.turn_answer_wait_seconds`)까지만 기다린다. 헤더 `Idempotency-Key`는 꼭 있어야 한다. 말 하나에 새 UUID 하나다. 같은 키로 다시 보내면 새로 저장하지 않고 그 말의 지금 상태를 돌려준다:

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"utterance": "어제 민수랑 저녁 먹었어"}'
```

기대 출력(요약): `{"turn": {"key": "...", "status": "done", "error": null, "retry_until": null}, "session_id": "...", "reply": "...", "stored": {"persons": 0, "events": 1, "schedules": 0}, "pending_question": null, "stop_reason": null}`(`stored` 는 그 턴에 실제로 늘어난 행 수 — 정수 3개. AI 가 답하지 못했으면 `turn.status` 가 `failed` 이고 `reply`·`stored` 는 `null`) — 인물이 처음 언급됐거나 동일 인물 여부가 애매하면 `pending_question`에 `question_id`·`options`가 함께 온다(확신도가 `T_merge` 미만이면 자동으로 합치지 않고 되묻는다).

`GET /chat/turns/{key}` 는 그 말이 어떻게 됐는지만 묻는다. AI 를 부르지 않고 아무것도 저장하지 않는다:

```bash
curl http://localhost:8000/chat/turns/<보낸 키>
```

실패한 말은 `POST /chat/turns/{key}/retry` 로만 다시 돌린다. 같은 키로 `POST /chat` 을 또 보내면 실패를 그대로 돌려준다. 받은 지 24시간(`turn.retry_until`)이 지나면 409 `retry_expired` 다.

| `POST /chat` 의 상태 코드 | 의미 |
|---|---|
| 200 | 끝났다. `turn.status` 가 `done` 또는 `failed` |
| 202 | 저장했고 아직 답이 없다. `Retry-After` 초 뒤 `GET /chat/turns/{key}` 로 묻는다. 25초 안에 답이 안 나왔거나, 이 계정의 앞선 말·답이 안 끝났거나(기다리지 않고 바로), 아직 안 끝난 키를 다시 보낸 때다 |
| 400 | `idempotency_key_missing`(키가 없음) · `idempotency_key_invalid`(따옴표 없는 UUID 가 아님) |
| 422 | `idempotency_key_reused`(같은 키에 다른 말), 요청 본문 형식 오류 |
| 429 | `too_many_waiting`. 이 계정의 안 끝난 말·답이 이미 6개(`LIMITS.turn_max_open`)다. 저장하지 않았으니 나중에 다시 보낸다. 이미 받은 키를 다시 보내는 것과 `/retry` 는 막지 않는다 |

기록이 아니라 **인물을 묻는 발화**(조회, CR-004 · D16)도 같은 엔드포인트로 보낸다 — 인식 단계가 `intent="query"` 로 분류하면 아무것도 저장하지 않고 인물 카드의 기록된 사실로만 답한다:

```bash
curl -X POST http://localhost:8000/chat -H "Content-Type: application/json" -H "Idempotency-Key: $(uuidgen)" -d '{"utterance": "박선우 과장님 어떤 분이었지?"}'
```

기대 출력(요약): `{"session_id": "...", "reply": "기록된 사실을 재진술한 답 + 자세한 건 인물 화면에서 볼 수 있어요.", "stored": {"persons": 0, "events": 0, "schedules": 0}, "pending_question": null, "stop_reason": null}` — 기록에 없는 인물이면 `reply` 가 `"박선우"에 대한 기록이 없어요.` 이고 새 인물을 만들지 않는다. 후보가 애매하면 `pending_question`(identity)이 오고, `POST /answers/{id}` 로 고르면 그 인물 카드로 답한다(이때도 `stored` 는 전부 0).

되묻기로 끝난 턴은 `POST /answers/{question_id}`로 이어받는다. 칩 답도 말과 똑같이 턴 하나다. 답을 먼저 저장하고, 저장된 `context`로 해석 · 기록 · 응답을 이어 간다. 헤더 `Idempotency-Key`도 꼭 있어야 한다. 누를 때마다 새 UUID 하나다:

```bash
curl -X POST http://localhost:8000/answers/1 \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"answer": "친구로 기억할게요"}'
```

답의 모양은 `POST /chat` 과 같다. 이어 가다가 다른 사람을 다시 되물으면 새 `question_id`가 `pending_question`에 온다. 상태를 묻는 것과 실패한 답을 다시 돌리는 것도 말과 같은 주소(`GET /chat/turns/{key}`, `POST /chat/turns/{key}/retry`)다. AI 가 실패해도 답은 저장된 채로 남는다. 그래서 새 키로 다시 누르면 409 이고, 다시 돌리려면 그 키로 retry 를 부른다.

| `POST /answers/{question_id}` 의 상태 코드 | 의미 |
|---|---|
| 200 | 끝났다. `turn.status` 가 `done` 또는 `failed` |
| 202 | 저장했고 아직 이어 가는 중이다. 언제 오는지는 `POST /chat` 과 같다 |
| 400 | `idempotency_key_missing` · `idempotency_key_invalid` |
| 404 | 그런 질문이 없거나 내 질문이 아님 |
| 409 | 다른 키로 이미 답했거나(`already_answered`) 24시간이 지나 만료됨(`expired`) |
| 422 | 저장된 `options` 밖의 답(`invalid_value`), 같은 키를 다른 답·다른 질문·`/chat` 에 이미 씀(`idempotency_key_reused`), 요청 본문 형식 오류 |
| 429 | `too_many_waiting`. `POST /chat` 과 같은 6개 안에서 함께 센다. 질문은 열린 채로 남는다 |

### 엔티티 해석(ER) 실행법

`app/er/`가 4단계(후보 검색 → 규칙 필터 → LLM 판정 → 확신도 분기)를 구현한다. 아래 명령은 실 PostgreSQL(로컬 포트가 5432가 아니면 `POSTGRES_PORT`를 앞에 붙인다)과 `.env`를 읽지 않는 `os.environ` 기반 설정을 전제로 한다 — **값·키 문자열은 이 문서에 적지 않는다.**

```bash
# 회귀 3종(승진 연결·이모 배제·동명이인 분리) 단독
POSTGRES_PORT=5433 python -m pytest tests/test_er_pipeline.py -q -rs -k "promotion or aunt or homonym"

# 전체 테스트
POSTGRES_PORT=5433 python -m pytest tests/ -q -rs
```

- 승진 회귀의 `agent_traces` 증거(SQL 조회 결과)를 다시 만들려면 `ER_EVIDENCE_STAMP`로 접두를 준다 — 접두가 없으면 파일을 만들지 않는다(반복 실행이 저장소를 어지럽히지 않도록):

```bash
ER_EVIDENCE_STAMP=<접두> POSTGRES_PORT=5433 python -m pytest tests/test_er_pipeline.py -q -rs -k promotion
```

- **NULL 임베딩 백필** (`person_aliases.embedding IS NULL`인 별칭을 채운다, 기본은 쓰기 없는 조회):

```bash
POSTGRES_PORT=5433 python scripts/backfill_embeddings.py --dry-run
POSTGRES_PORT=5433 python scripts/backfill_embeddings.py --apply   # OPENAI_API_KEY 필요 — 없으면 종료 코드 2
```

- **실 LLM 판정 스모크** (후보 2개짜리 판정 1회, 자동 테스트에는 포함하지 않는다 — 재현 불가능한 지표를 만들지 않기 위해):

```bash
python scripts/er_smoke.py                       # LLM_PROVIDER=openai(기본), OPENAI_API_KEY·OPENAI_MODEL 필요
python scripts/er_smoke.py --provider anthropic   # ANTHROPIC_API_KEY·ANTHROPIC_MODEL 필요
python scripts/er_smoke.py --provider gemini      # GEMINI_API_KEY·GEMINI_MODEL 필요(기본 모델 없음 — 미설정 시 InvalidValue)
```

  키가 없으면 종료 코드 2로 안내만 하고 끝난다(키·프롬프트 원문은 어떤 경우에도 출력하지 않는다). 출력은 `{provider, model, tokens_in, tokens_out, s_llm, matched_person_id, reason, confidence, band}` 키를 가진 JSON 한 줄이다. 지원 공급자는 `anthropic`·`openai`·`gemini` 세 가지이며(D11 등록표 `JUDGES`), `LLM_PROVIDERS_ENABLED`(쉼표 구분, 비우면 전체 켬)로 개발자가 원하는 공급자만 켤 수 있다 — 꺼진 공급자나 표에 없는 이름을 `LLM_PROVIDER`/`--provider`로 고르면 즉시 `InvalidValue`(메시지에 활성 목록)로 거부된다.

- **임계치·가중치 조정**: 환경변수 이름 `T_MERGE`·`T_NEW`·`W_LLM`·`W_EMB`·`W_RULE`(값은 `.env.example`에 이름만 있다 — 이 문서와 에이전트는 `.env`를 읽지 않는다). 조정은 P4-pilot-eval의 트레이드오프 곡선 결과로만 한다.

### 승격·패턴이 언제 도는가 (P6-memory)

`app/memory/`가 에피소드 메모리(`events`, 원문 보존)를 시맨틱 메모리(`person_facts`)로 끌어올리고, 같은 일이 반복되는지 규칙으로 찾는다. `POST /chat`·`POST /answers/{id}` 어느 경로든 `add_event`가 실제로 실행된 턴이면, 그 턴의 기록 단계(`app/agent/loop.py::_record()`)가 끝난 뒤 **같은 요청 안에서** `app/memory/hooks.py::after_record()`가 그 인물마다 아래 순서로 한 번씩 돈다(결정 C-1):

1. **패턴 감지** — `app/memory/patterns.py::detect_patterns()`. 같은 인물의 같은 `events.type`이 창(`PATTERN_WINDOW_DAYS`, 기본 365일) 안에 `PATTERN_MIN_COUNT`(기본 3)건 이상이면 `person_facts(key="pattern:{type}", value="{n}회 (날짜 목록)", confidence=1.0)`를 만들거나 갱신하고, 창 안 이벤트 전부를 `fact_sources`로 잇는다. 미달로 떨어지면(시간이 지나 창 밖으로 밀리면) 그 패턴 사실 행을 지운다 — 원문(`events`)은 그대로 둔다. **LLM·임베딩을 전혀 쓰지 않는다**(순수 SQL·파이썬, 원칙6) — `app/memory/patterns.py`는 `app.memory.extract`·`app.er.judge`·`app.embedding`을 import하지 않는다(테스트로 강제).
2. **승격 맡기기** — 그 인물의 아직 승격되지 않은 이벤트(`events.promoted_at IS NULL`)가 `MEMORY_PROMOTE_MIN_EVENTS`(기본 5)건 이상이면 `jobs`에 `promote` 일을 하나 넣는다(`app/jobs/store.py::add_promotion()`). 이미 기다리는 일이 있으면 더 넣지 않는다. **이 요청 안에서는 AI를 부르지 않는다.** 실제 승격은 작업자(아래 "작업자 실행" 절)가 `app/memory/promote.py::promote_person()`으로 한다. 사실 추출기를 부르고, 검증을 통과한 사실만 `person_facts`에 upsert하고, 근거 이벤트를 `fact_sources`로 잇는다.
3. **직접 사실 원문 링크**(U7, 결정 G(ii)) — `app/memory/direct_facts.py::link_direct_facts()`. 같은 턴에 같은 인물로 `update_person(facts=[...])`와 `add_event`가 **함께** 실행됐으면(인식 단계가 발화에서 곧바로 사실을 뽑아 쓴 경우), 그 사실들을 승격을 거치지 않고 그 턴의 이벤트에 바로 `fact_sources`로 잇는다. 이벤트가 없는 턴에 쓰인 사실은 링크 없이 두고 흔적만 trace에 남긴다.

**설정 상수는 6개이고, 그중 환경변수로 덮을 수 있는 것은 3개뿐이다**(`app/settings.py`, 값은 `.env.example`에 이름만 있다 — security §1):

| 이름 | 기본값 | 환경변수로 덮을 수 있는가 |
|------|--------|---------------------------|
| `PATTERN_WINDOW_DAYS` | 365 | 예 |
| `PATTERN_MIN_COUNT` | 3 | 예 |
| `MEMORY_PROMOTE_MIN_EVENTS` | 5 | 예 |
| `MEMORY_PROMOTE_MAX_EVENTS` | 20 | 아니오 — 코드 상수 |
| `MEMORY_MAX_FACTS` | 8 | 아니오 — 코드 상수 |
| `PATTERN_KEY_PREFIX` | `"pattern:"` | 아니오 — 코드 상수 |

**실패하면 어떻게 되나** — 패턴 감지·승격 맡기기·직접 링크 전체를 세이브포인트(`ctx.session.begin_nested()`) 하나로 감싼다. 이 안에서 예외가 나면 이 부분만 롤백되고 **그 턴에 저장된 이벤트는 잃지 않는다**. 삼킨 예외는 `memory_error` trace 한 행(`{person_id, stage, error}` — 예외 타입 이름만)으로 남는다. 승격 자체의 실패(예: LLM 공급자 시간 초과)는 `memory_error`가 아니라 `jobs.last_error`(예: `JudgeUnavailable: timeout`)와 작업자 로그의 `step_failed` 줄에 남고, 작업자가 다시 한다.

**trace를 어디서 보나** — `agent_traces`의 `step='memory_pattern'`(패턴 판정 1행, tokens 항상 0)과 `step='memory_promote'`를 본다. **`memory_promote`에는 세 종류가 섞여 있으므로 행 수를 세면 안 된다.**

| 무엇 | 어떻게 가려내나 | 특징 |
|------|----------------|------|
| LLM 승격 (실제로 사실이 생긴 것) | `output.source` 키 없음 **+ `considered_event_ids`가 비어 있지 않음** | tokens > 0, `llm`·`facts` 키 있음. `session_id`는 `job:<일 번호>` |
| 트리거 미달 (왜 승격하지 않았나) | `output.source` 키 없음 **+ `considered_event_ids == []`** | tokens 0/0. 승격이 대화 안에서 돌던 때(리비전 0006까지) 턴마다 남던 행이다. 지금은 거의 생기지 않는다 |
| 직접 사실 링크 (U7) | `output.source == "direct"` | `considered_event_ids` 키 **자체가 없다**, `links[]` 에 이은 사실 |

즉 **"승격이 몇 번 일어났나"는 `considered_event_ids`가 비어 있지 않은 행의 수**다. `source` 키만으로는 승격 행과 미달 행이 갈리지 않는다(둘 다 키가 없다) — 세 종류가 같은 키 하나로 갈리게 하는 것은 `PromotionResult.to_dict()` 에 `source: "llm"`/`"skipped"` 를 더하는 별건 수정이다(P6-memory 04-review §6, FIX 후보).

### 브리핑이 언제·어떻게 도는가 (P6-briefing)

`app/briefing/`이 만남 직전 맥락을 브리핑으로 만든다. 자료 조회·`briefed_at` 기록 자체는 기존 `get_briefing` 툴(P2-tools, 시그니처 무변경)이 그대로 하고, 이 패키지는 그 앞뒤에 ① 패턴 재계산 ② LLM 문장화·코드 검증 ③ 대상 선정·실행(주기·수동 공용)을 둔다.

**경로 두 개, 함수 하나** — 1분 주기 작업과 수동 트리거 `POST /briefings/run`은 **같은 함수** `app.briefing.run.run_briefings(ctx, *, composer, notifier=NullNotifier(), schedule_id=None, trigger, lead_hours=BRIEFING_LEAD_HOURS)`를 부른다(`trigger` 값만 `"scheduler"`/`"manual"`로 다르다). 대상은 `persons.user_id = ctx.user_id`인 일정 중 `now ≤ scheduled_at ≤ now + BRIEFING_LEAD_HOURS`(기본 24시간, 지난 일정은 제외)이고 `briefed_at IS NULL`인 것이다(`FOR UPDATE ... SKIP LOCKED`로 두 경로가 같은 일정을 동시에 집지 않는다).

```bash
# 본문 없음 — 창 안의 미브리핑 일정 전부를 브리핑
curl -s -X POST http://localhost:8000/briefings/run | python3 -m json.tool

# 일정 하나만 강제(이미 브리핑했어도 다시 생성, briefed_at 갱신)
curl -s -X POST http://localhost:8000/briefings/run \
  -H 'Content-Type: application/json' \
  -d '{"schedule_id": 1}' | python3 -m json.tool

# 존재하지 않거나 다른 사용자 소유의 schedule_id -- 404
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/briefings/run \
  -H 'Content-Type: application/json' -d '{"schedule_id": 999999999}'
```

응답 `BriefingRunOut`의 주요 필드:

| 필드 | 뜻 |
|------|-----|
| `run_id` | 이 실행의 `agent_traces.session_id`(`"briefing:<uuid4>"`) — 이 값으로 그 실행이 남긴 trace 전부를 조회할 수 있다 |
| `generated_at` | 이 실행이 쓴 "지금"(`ctx.now()`) |
| `briefings[]` | 새로 생성된 브리핑 — `schedule_id`·`person_id`·`composer`(`"llm"`\|`"template"`)·`pattern_sentences`·`lines`(근거 `fact_keys`/`event_ids` 포함)·`suggestion`(없을 수 있음)·`push`(`"not_configured"` — 웹푸시는 P7-push) |
| `skipped[]` | 처리 중 실패해 그 일정만 되돌려진 것 — `schedule_id`·`reason`(예외 이름). 창 밖·이미 브리핑된 일정은 처음부터 고르지 않으므로 여기 나오지 않는다 |

응답 어디에도 `raw_utterance`(원문) 필드는 없다 — 근거는 사실 키·이벤트 id 로만 돌려준다(`get_briefing`의 `EventOut` 결정과 같은 이유).

**만든 브리핑이 남는 곳** — `briefings` 표에 일정마다 한 줄이다(리비전 `0009`). 다시 만들면 그 줄이 바뀌고 `version` 이 1 늘어난다. `schedules.briefed_at` 과 같은 트랜잭션에서 적는다. `GET /briefings` 와 MCP `list_briefings` 는 이 표만 읽는다. 답에는 `version` 이 있고 `push`·`trace_id` 는 없다. 옛 판과 근거·푸시 결과는 `agent_traces` 의 `briefing_compose` 에 남는다.

**주기 작업 스위치** — 환경변수 `BRIEFING_SCHEDULER_ENABLED`(기본 꺼짐, `.env.example`에 이름만 있고 값은 비어 있다). 비우면 꺼짐, `1`이나 `true`(대소문자 무관 아님 — 정확히 이 두 문자열)만 켜짐이고, 그 밖의 값(`"0"`·`"yes"`·`"TRUE"` 등)을 주면 **앱 시작 자체가 실패**한다(`InvalidValue` — 원칙8, 조용히 꺼진 채로 넘어가지 않는다).

```bash
# 켜서 기동 — 1분(BRIEFING_INTERVAL_SECONDS)마다 창 안의 미브리핑 일정을 저절로 브리핑한다
BRIEFING_SCHEDULER_ENABLED=1 uvicorn app.main:create_app --factory --port 8000
```

**켜 둔 채 두면 매분 돈다** — 대상이 되는 사용자가 없으면 그 주기는 로그 한 줄만 남기고 끝난다(LLM 호출 0회, DB 기록 0줄). 대상이 있을 때만 일정 수만큼 LLM이 불린다. 여러 워커(프로세스)를 띄우면 그만큼 루프도 늘어난다 — `SKIP LOCKED`로 중복 브리핑은 막지만, **스위치는 한 프로세스에서만 켠다**(P9-infra 배포 시 주의).

**동작 확인법** — 루프가 살아 있는지는 로그로, 만든 브리핑은 DB와 trace로 확인한다:

- 루프는 돌 때마다 로그에 `"message": "briefing_loop"` 한 줄을 남긴다. `due_users`가 그 주기의 대상 사용자 수다(`--log-config app/log_config.json`으로 띄웠을 때 보인다).
- `schedules.briefed_at`이 그 실행의 `now`로 채워졌는지, `briefings`에 그 일정의 줄이 있는지 직접 조회한다.
- `agent_traces`에서 `tool_name='briefing' AND step='briefing_run' AND output->>'trigger'='scheduler'`(주기 작업. 대상이 있던 주기에만 남는다) 또는 `output->>'trigger'='manual'`(수동)로 그 실행의 `briefing_run` 1행을 찾고, 같은 `session_id`로 `step='briefing_compose'`(일정마다 1행 — 근거 `used_facts`/`excluded_facts`/`lines[].basis`/`suggestion.basis`·토큰 사용량) 또는 실패 시 `step='briefing_error'`(`stage`는 `briefing`\|`compose`\|`notify` 3종만 실제로 쓰인다)를 조회한다.

**패턴·사실의 세 출처** — 브리핑 직전에 `detect_patterns`를 다시 불러 `pattern:*` 사실을 최신으로 만든다(브리핑 대상 인물만, 인물 카드의 낡은 패턴까지 지우지는 않는다 — P8 인계). 브리핑에는 `pattern:*`와 `FACT_KEYS` 9종만 쓰고, 그 밖의 옛 자유 키(`소속`·`직장`·`이직` 등)는 브리핑 요약에서 빠지고 trace의 `excluded_facts`에만 남는다(삭제·수정하지 않는다).

**웹푸시는 P7-push** — 이 패키지는 `Notifier` Protocol과 기본 `NullNotifier`(항상 `"not_configured"`)만 둔다. 구독 저장(`push_subscriptions`)·VAPID 키·실제 발송은 다음 절(웹푸시 켜기·확인하기)이다. VAPID 키를 넣지 않으면 응답 `push` 는 계속 `"not_configured"` 다.

### 웹푸시 켜기·확인하기 (P7-push)

브리핑이 만들어지면 그 사용자의 구독마다 VAPID 로 서명한 푸시를 보낸다(`app/push/`). 키가 없으면 아무것도 보내지 않고 위 절의 동작 그대로다. 아래 ①~⑧ 은 데스크톱 Chrome 에서 알림이 실제로 뜨는지 사람이 확인하는 절차다(자동 테스트는 가짜 발송기만 쓰며 실제 푸시 서비스로 아무것도 보내지 않는다).

**① VAPID 키는 사용자가 직접 만든다** — 에이전트·자동 도구는 이 명령을 실행하지 않는다(키 값이 화면과 대화 기록에 남는다). 터미널에서 직접 한 번 실행해 나온 두 줄을 `.env` 에 붙여 넣는다. 설치된 `py-vapid`(`pywebpush` 의존성)의 키 생성을 쓰고 개인키는 32바이트 원시값, 공개키는 비압축 점(65바이트)을 base64url 로 인코딩한 값이다(브라우저 `applicationServerKey` 가 받는 형식).

```bash
# bash/zsh — 프로젝트 루트에서. 출력 두 줄(VAPID_PRIVATE_KEY=…, VAPID_PUBLIC_KEY=…)을 .env 에 옮긴다
.venv/bin/python -c "import base64;from py_vapid import Vapid;from cryptography.hazmat.primitives import serialization as s;v=Vapid();v.generate_keys();b=lambda x:base64.urlsafe_b64encode(x).rstrip(b'=').decode();print('VAPID_PRIVATE_KEY='+b(v.private_key.private_numbers().private_value.to_bytes(32,'big')));print('VAPID_PUBLIC_KEY='+b(v.public_key.public_bytes(s.Encoding.X962,s.PublicFormat.UncompressedPoint)))"
```

**② `.env` 에 넣을 이름** — 값은 이 문서·`.env.example`·코드·로그·증거 파일에 쓰지 않는다. `.env` 는 git 에 올라가지 않는다.

| 이름 | 값 |
|------|-----|
| `VAPID_PUBLIC_KEY` | ①에서 나온 공개키 |
| `VAPID_PRIVATE_KEY` | ①에서 나온 개인키 — 어디에도 공유하지 않는다 |
| `VAPID_SUBJECT` | 본인 연락처 `mailto:…` 형식(비우면 "반쪽 설정" 으로 본다) |
| `PUSH_DEV_PAGE_ENABLED` | `1` — 확인용 구독 페이지(`/push-dev/`)를 켠다. 비우면 꺼짐(경로 자체가 없다) |

세 VAPID 이름이 전부 비어 있으면 푸시를 보내지 않는다(`push == "not_configured"`). 일부만 있으면 보내지 않고 `push == "misconfigured"` 로 드러낸다(조용히 꺼진 것처럼 보이지 않게).

**③ 서버 기동** — 코드는 `.env` 를 읽지 않으므로 셸에 먼저 불러온다(값을 화면에 찍지 않는다). `localhost` 는 브라우저가 서비스 워커·푸시를 허용하는 보안 컨텍스트로 취급한다.

```bash
set -a; . ./.env; set +a
uvicorn app.main:create_app --factory --port 8000
```

포트 번호는 예시다 — 다른 번호(예: `8765`)로 띄웠다면 ④·⑥의 주소도 같은 번호로 바꾼다. 서버가 쓰는 Postgres(`capstone2-postgres-1`)가 떠 있어야 하므로 Docker Desktop 을 먼저 켠다.

**④ 구독하기** — 데스크톱 Chrome 으로 `http://localhost:8000/push-dev/` 를 열어 "알림 받기" 를 누르고 권한을 허용한다. 페이지에 `구독 저장됨 id=N` 이 뜨면 `push_subscriptions` 에 한 행이 생긴 것이다(같은 브라우저로 다시 눌러도 행이 늘지 않고 키만 갱신된다). 이 페이지는 제품 화면이 아닌 개발·확인 도구이며 인물·브리핑 데이터를 보여 주지 않는다.

**⑤ 브리핑 일정 준비** — 24시간 안에 들어오는 일정이 하나 있어야 한다. 예: `POST /chat` 으로 "내일 저녁 7시에 민수랑 저녁 약속" 한 건을 입력하고 만들어진 `schedule_id` 를 적어 둔다.

**⑥ 푸시 보내 보기** — 같은 함수를 부르는 수동 트리거로 확인한다(일정을 지정하면 이미 브리핑한 일정도 다시 만든다).

```bash
curl -s -X POST http://localhost:8000/briefings/run \
  -H 'Content-Type: application/json' -d '{"schedule_id": 1}' | python3 -m json.tool
```

기대: `briefings[0].push == "sent"`. 그 밖 값의 뜻 — `no_subscription`(구독 0건) · `partial`/`failed`(일부/전부 실패, 푸시 서비스가 404·410 으로 돌려준 만료 구독은 행이 삭제된다) · `not_configured`/`misconfigured`(②). 발송이 실패해도 `briefed_at` 은 기록되므로 자동 재발송은 없다 — 다시 보내려면 이 명령을 다시 실행한다. 1분 주기 작업(`BRIEFING_SCHEDULER_ENABLED=1`)도 같은 알림기를 쓴다.

**⑦ 기록 확인** — 푸시 서비스가 받았는지(`results[].status_code` 가 2xx)는 trace 로 본다. 엔드포인트 URL·암호 키·VAPID 키는 trace 에 남지 않고 구독 id 와 응답 코드만 남는다.

```sql
SELECT id, session_id, input, output FROM agent_traces
 WHERE tool_name='push' AND step='push_send' ORDER BY id DESC LIMIT 1;
```

확인 페이지의 **수신 기록** 줄(시각·`schedule_id`·`tag`)은 서비스 워커까지 도착했다는 증거다.

**⑧ macOS 알림 권한** — 푸시가 도착해도 OS 가 막으면 화면에 안 보인다. "시스템 설정 → 알림 → Google Chrome" 에서 알림 허용이 켜져 있는지, 집중 모드(방해 금지)가 꺼져 있는지 확인한다. Chrome 이 완전히 종료돼 있으면 데스크톱 Chrome 은 푸시를 받지 못한다. ⑦ 은 보이는데 알림이 안 뜨면 "전달됨·표시 안 됨" 으로 원인을 나눠 적는다.

**끄는 법** — `.env` 의 `PUSH_DEV_PAGE_ENABLED` 를 비우고 서버를 다시 띄우면 `/push-dev/` 경로가 사라진다(운영에서는 켜지 않는다). 푸시 자체를 끄려면 `VAPID_*` 세 이름을 비운다(응답 `push` 가 `not_configured`). 이미 만든 구독 행은 남아 있어도 무해하다. 구독 해제 API 는 아직 없다(P8).

### 작업자 실행 (대화가 끝난 뒤에 해도 되는 일)

`app/worker.py`는 `jobs` 표에서 할 일을 꺼내 실행하는 별도 프로세스다. 백엔드와 같은 DB 접속 변수·AI 키를 쓴다. 작업자가 꺼져 있어도 대화는 된다. 할 일은 `jobs`에 쌓였다가 작업자가 켜지면 처리된다.

```bash
# bash — 백엔드를 띄운 것과 다른 터미널에서
POSTGRES_PORT=5433 python -m app.worker
```

```powershell
# PowerShell
$env:POSTGRES_PORT="5433"; python -m app.worker
```

- 멈출 때는 `Ctrl+C`(운영은 `SIGTERM`). 하던 일을 끝내고 종료 코드 0으로 끝난다.
- 로그는 백엔드와 같은 JSON 한 줄이고 `request_id`가 `job-<일 번호>.<시도 번호>`다. 일 하나의 줄만 보려면 `grep '"job-12\.'`.
- 작업자가 갑자기 죽으면 하던 일은 90초 뒤 다시 줄을 선다. 같은 일의 결과가 두 번 저장되지는 않는다.
- 실패하면 30초·60초·120초·240초 간격으로 다시 하고, 다섯 번째에도 실패하면 `status='dead'`로 남는다.
- 서버가 죽어서 답하지 못한 말도 작업자가 끝낸다. 받고 5초 넘게 아무도 안 집은 말, 120초짜리 빌린 시간이 지난 말이다. 세 번 죽으면 `gave_up` 으로 실패한다. 이때 로그의 `request_id` 는 `job-turn-<턴 번호>.<시도 번호>` 다.
- 끝난 일(`done`)은 7일 뒤 작업자가 지운다. 멈춘 일(`dead`)은 저절로 지우지 않는다. 같은 인물의 다음 일이 성공하면 그때 같이 지워진다.

`GET /health`는 `worker`(`up`·`down`, 마지막 신호가 60초 안이면 `up`)와 `jobs`(`ok`·`dead`)만 말한다. 로그인 없이 열린 주소라 개수와 시각은 넣지 않는다. 작업자가 꺼져 있어도 대화는 되므로 응답 코드는 200이다. 자세한 것은 서버에서 본다.

```bash
# 작업자가 언제 살아 있었나, 밀린 일·멈춘 일 몇 개, 멈춘 이유.
# turns: 기다리는 말·도는 말, 빌린 시간이 지난 말(past_lease), 가장 오래 기다린 초, 최근 하루에 실패한 이유별 개수
python -m app.jobs status
# 멈춘 일을 처음부터 다시(번호를 빼면 전부)
python -m app.jobs requeue 12
# 운영 서버에서
docker compose -f docker-compose.prod.yml exec worker python -m app.jobs status
```

### 프론트 실행 (P8-frontend)

화면은 `web/`(Vite + React + TypeScript)에 있고 세 개뿐이다 — 채팅(`#/chat`)·인물(`#/persons`, 카드는 `#/persons/<id>`)·브리핑(`#/briefings`). 프론트는 백엔드 API 를 읽고 보여 줄 뿐이라 **백엔드가 먼저 떠 있어야** 한다. Node 24 이상·npm 11 이상이 필요하다(`web/package.json` 의 `engines`).

**① 백엔드를 띄운다** — 위 "백엔드 실행 (FastAPI)" 절 그대로(기본 주소 `http://localhost:8000`).

**② 프론트를 띄운다** — 저장소 루트에서. `npm ci` 는 `package-lock.json` 대로 설치하므로 처음 한 번(의존성이 바뀌었을 때만 다시) 실행한다.

```bash
# macOS / Linux (bash·zsh)
cd web
npm ci
npm run dev
```

```powershell
# Windows (PowerShell) — Windows PowerShell 5.1 은 && 를 못 쓰므로 한 줄씩 실행한다
cd web
npm ci
npm run dev
```

터미널에 나오는 주소(기본 **http://localhost:5173**)를 브라우저로 연다. 처음 열면 `#/chat` 으로 간다.

**로그인 (CR-006 · P9b-auth, 2026-11-16)** — 처음 열면 로그인 화면이 뜬다. "계정 만들기" 로 아이디(3~20자 영문 소문자·숫자·밑줄)·비밀번호(8자 이상)를 정해 가입하면 바로 로그인된다. 계정마다 인물·일정·대화 기록이 따로다. 알아 둘 것:
- **로컬 http 에서는 백엔드를 `AUTH_COOKIE_SECURE=0` 으로 띄운다**(예: `AUTH_COOKIE_SECURE=0 POSTGRES_PORT=5433 python -m uvicorn app.main:app --reload`). 기본값은 켜짐(운영 HTTPS 용, 쿠키 이름 `__Host-rel_session`)이라 http 에서는 브라우저가 쿠키를 돌려보내지 않아 로그인이 유지되지 않는다. 끄면 쿠키 이름은 `rel_session`.
- **로컬에서 MCP 서버(`/mcp`)를 켜려면 `MCP_ENABLED=1`** 을 같이 준다(코드 기본값은 꺼짐 — 꺼져 있으면 `/mcp` 는 404 이고 SDK 를 불러오지 않는다. 운영은 `docker-compose.prod.yml` 이 기본으로 켠다). 토큰 발급 API(`/auth/mcp-token`)는 이 스위치와 무관하게 있다. 연결 방법은 `docs/user-setup/15-mcp-connect.md`(CR-008 · D19).
- **리비전 0003 을 처음 올리면(`alembic upgrade head`) 그 DB 의 기존 인물·사건·일정·질문·푸시 구독·판단 기록이 한 번 비워진다**(사용자 결정 2026-11-15). 다시 올려도 또 비우지 않는다.
- 옛 `APP_USER_ID` 환경변수는 폐지됐다 — `.env` 에 남아 있어도 무시된다.
- 다른 주소에서 온 요청(`Origin` 이 접속 주소와 다른 POST)은 403 `bad_origin` 으로 막힌다. 개발 서버 프록시가 원래 주소를 넘기므로(`xfwd`) `localhost:5173` 에서는 그대로 된다.
- `/chat` 발화는 2000자까지다.

**③ 프록시 규칙** — 브라우저는 항상 같은 주소의 `/api/...` 로 요청하고, 개발 서버(Vite)가 앞의 `/api` 를 떼어 백엔드로 넘긴다. 예: 브라우저 `GET /api/persons` → 백엔드 `GET http://localhost:8000/persons`. 그래서 CORS 설정이 필요 없다. 규칙의 코드는 `web/src/proxy.ts`(`stripApiPrefix`)·`web/vite.config.ts` 이다. 운영에서 정적 파일을 누가 내는지는 P9-infra 에서 정한다.

**④ 포트 일치** — 백엔드를 8000 이 아닌 포트로 띄웠다면(예: `--port 8001`) 프론트가 같은 곳을 보게 `VITE_API_TARGET` 을 맞춘다. 두 쪽이 어긋나면 화면에 "불러오지 못했어요" 류 안내가 뜬다. 값은 주소뿐이며 비밀이 아니다(`web/.env.example` 참고, 기본값 `http://localhost:8000`). 바꾼 뒤에는 `npm run dev` 를 다시 시작한다.

```bash
# macOS / Linux
VITE_API_TARGET=http://localhost:8001 npm run dev
```

```powershell
# Windows (PowerShell)
$env:VITE_API_TARGET="http://localhost:8001"; npm run dev
```

**⑤ "알림 받기"(웹푸시)** — 브리핑 화면의 버튼이다. 서버에 VAPID 키가 있어야 켜지고, 없으면 "이 서버는 아직 알림을 준비하지 않았어요" 한 줄이 뜬다. 키 만들기·`.env` 이름·확인 절차는 위 "웹푸시 켜기·확인하기 (P7-push)" 절을 따른다(브라우저가 키를 받는 경로는 `GET /api/push/vapid-public-key` 라 프론트에는 키를 넣지 않는다). 서비스 워커·푸시는 HTTPS 가 필요하지만 `localhost` 는 예외라 위 주소에서 그대로 된다.

**⑥ 자동 테스트** — 실제 백엔드·LLM·푸시 서비스는 쓰지 않는다(API 는 가짜 응답으로 바꿔 끼운다).

```bash
cd web
npm run typecheck          # 타입 검사
npm test -- --run          # 단위 테스트(Vitest)
npm run build              # 빌드 — web/dist 가 비워지고 새로 만들어진다(Vite emptyOutDir)
npx playwright@1.64.0 install chromium   # E2E 용 브라우저 — 처음 한 번만
npm run e2e                # E2E(Playwright). 빌드 후 vite preview(4173 포트)를 스스로 띄운다
```

PowerShell 도 같은 명령이다(`cd web` 뒤 한 줄씩). E2E 는 4173 포트가 비어 있어야 한다. 어떤 테스트가 무엇을 확인하는지는 `docs/wiki/packages/P8-frontend/tests.md` 에 있다.

### 운영 compose 로 띄우기 (P9-infra — EC2 한 대, 로컬 스모크도 같은 명령)

운영 구성(CR-005 · D17)은 `docker-compose.prod.yml` 하나다 — `caddy`(80/443, 자동 HTTPS, `/api/*` 접두 제거 프록시, 프론트 정적 서빙) · `backend`(FastAPI, 기동 시 `alembic upgrade head`) · `worker`(backend 와 같은 이미지에서 `python -m app.worker` 만 실행. backend 가 healthy 가 된 뒤, 즉 마이그레이션이 끝난 뒤에 뜬다) · `postgres`(pgvector, 볼륨 `pgdata`, **호스트 포트 없음**). 위 "로컬 DB" 절의 `docker-compose.yml` 과는 별개 프로젝트(`name: relationship-prod`)라 개발 DB 에 영향이 없다. 제품 코드는 그대로고 이미지 빌드가 프론트 `npm run build` 까지 한다.

```
# 필수 변수가 든 파일(값은 여기에만) — 서버에서는 ./.env, 로컬 스모크는 비밀 없는 더미 파일
docker compose -f docker-compose.prod.yml --env-file <파일> config --quiet      # 필수 변수 빠지면 거부
GIT_SHA=$(git rev-parse --short HEAD) docker compose -f docker-compose.prod.yml --env-file <파일> up -d --build
docker compose -f docker-compose.prod.yml ps                                      # 넷 다 running, backend·postgres healthy
curl -sS http://localhost:<포트>/api/health                                       # {"status":"ok","db":"up","alembic_revision":"…"}
docker compose -f docker-compose.prod.yml down                                    # -v 는 쓰지 않는다(security §4)
```

필수 변수 이름: `POSTGRES_USER`·`POSTGRES_PASSWORD`·`POSTGRES_DB`·`SITE_ADDRESS`(Caddy 호스트명; 로컬 스모크는 `:80`). `DATABASE_URL` 은 compose 가 비밀번호 없는 값으로 덮어쓰고 비밀번호는 `POSTGRES_PASSWORD` 로 채운다(결정 O) — `.env` 에 넣지 않는다. `OPENAI_API_KEY` 가 없으면 브리핑할 일정이 있는 주기마다 예외가 로그에 남는다. 서버 절차 전체는 `docs/user-setup/11-ec2-minimal-deploy.md`, 종료는 `12-shutdown.md`. 로컬 스모크 증거는 `docs/wiki/packages/P9-infra/evidence/*-u1-smoke-*.txt`.

**새 리비전이 있는 판으로 올리기** — 옛 프로세스를 먼저 끄고 올린다. 옛 코드는 새 스키마에서 돌지 못할 수 있다. 예를 들어 리비전 `0009` 뒤에 옛 `worker` 나 `backend` 가 남아 있으면, 그 프로세스가 집은 말은 `internal_error` 로 실패한다. 이미지를 먼저 만들어 두면 서비스가 멈추는 시간이 짧다. 멈춘 사이에는 화면만 뜨고 새 말은 못 받는다. 줄에 있던 말은 새 `worker` 가 잇는다.

```
git checkout <새 해시>
export GIT_SHA=$(git rev-parse --short HEAD)
docker compose -f docker-compose.prod.yml --env-file <파일> build
docker compose -f docker-compose.prod.yml --env-file <파일> stop worker backend
docker compose -f docker-compose.prod.yml --env-file <파일> up -d     # 새 backend 가 이주를 마치고 healthy 가 된 뒤 새 worker 가 뜬다
```

이주가 5초 넘게 잠금을 기다리면 그만두고 리비전은 그대로다. `backend` 는 재시작하며 다시 해 보지만, `up -d` 가 실패로 끝났으면 `worker` 는 안 뜬 것이다. `up -d` 를 한 번 더 돌린다.

**되돌리기** — 이미지만 되돌리면 옛 `backend` 가 `Can't locate revision` 으로 뜨지 못하고 화면의 모든 요청이 502 다. 새 이미지로 스키마를 먼저 내린다.

```
docker compose -f docker-compose.prod.yml --env-file <파일> stop worker backend
GIT_SHA=<새 해시> docker compose -f docker-compose.prod.yml --env-file <파일> run --rm backend python -m alembic downgrade <옛 판의 리비전>
git checkout <옛 해시>
GIT_SHA=<옛 해시> docker compose -f docker-compose.prod.yml --env-file <파일> up -d --no-build     # 옛 이미지가 지워졌으면 --no-build 대신 --build
```

`downgrade` 가 "거부"로 끝나면 잃을 것이 있다는 뜻이고 아무것도 지우지 않은 것이다. 그때는 옛 판을 띄우지 않는다. `0009` 는 `agent_traces` 에 기록이 없는 브리핑이나 안 끝난 부탁·알림이 있으면 거부한다.

### 평가 데이터셋(파일럿 40건)

`data/scenarios/`는 엔티티 해석·이벤트 추출을 채점하기 위한 **한국어 대화 시나리오 40건**과 그 골드 라벨이다. 지표 계산(오병합률·미검출률·트레이드오프 곡선)은 여기서 하지 않는다 — P4-pilot-eval이 이 데이터를 읽어서 한다. 실명·연락처는 들어 있지 않다(가상 성명 목록 밖 이름은 검증기가 FAIL 한다).

- 5 카테고리: `promotion` 8(sc-001~008, 승진 호칭 변경) · `alias` 8(sc-009~016, 별칭 혼용) · `pronoun` 8(sc-017~024, 지시대명사) · `normal` 10(sc-025~034, 함정 없는 기준선) · `new_person` 6(sc-035~040, 신규 등록 판정).
- `schema_version` 2. 시나리오 1건 = 발화열 + 골드 라벨: `persons[]`(가상 성명·관계 태그·위계·별칭) · `seed_persons`(대화 전 이미 등록돼 있는 인물) · `mentions[]`(지칭 표면형 → 골드 인물) · `passing_mentions[]`(등록하면 안 되는 지나가는 언급) · `events[]`(`turn`·`type` 7종·`occurred_at_kind`) · `expected_ask_user.allowed`(허용 집합) · `trap`(오병합 유도 함정).
- 오병합 유도 함정 12건, `ambiguous` mention 3건, 일정 발화 4건. 일정(schedule) 골드 라벨은 없다 — P10에서 덧붙인다.

실행법(네트워크·DB·LLM을 쓰지 않는다):

```bash
python scripts/validate_scenarios.py --strict              # 검사 (0)~(15), rc 0/1
python scripts/validate_scenarios.py --strict --json       # 기계 판독 요약(ok·total·counts·issue_count)
python scripts/validate_scenarios.py --write-distribution  # manifest.json 배분표 재계산(멱등, 항상 LF)
python scripts/dump_scenarios.py --out <경로>.md            # 사람이 읽는 검수 패킷
python -m pytest tests/test_validate_scenarios.py -q       # 검증기 자체 테스트 69건
```

라벨 규칙 요약(권위는 `data/scenarios/schema.json`의 각 필드 description):

- `persons[].aliases`는 **대화 시작 전에 이미 알려진 별칭만** 적는다. 승진 후 호칭처럼 시스템이 대화에서 배워야 할 호칭은 넣지 않고, 두 인물이 나눠 쓸 수 있는 호칭(팀장님·부장님 …)은 양쪽 다 넣거나 양쪽 다 뺀다 — 비대칭이면 별칭 완전일치만으로 정답이 새어 나가 함정이 함정이 아니게 된다.
- `events` 규칙: (a) `occurred_at_kind`는 **그 턴 안의 시점 낱말만** 본다(앞 턴에서 상속하지 않고 문장 성분을 가리지 않는다. 시점 낱말이 있으면 `relative`, 날짜·시각이면 `absolute`, 없으면 `none`. 기간 표현은 시점이 아니다) (b) 미래 약속·계획은 이벤트가 아니다 (c) 승진·이직·취업 같은 신상 소식은 `personal_share` (d) 사용자가 참여하지 않은 사건(전해 들은 근황·인물끼리 한 일)도 `personal_share` — `meal`/`meeting`/`favor`/`conflict`/`praise`/`other`는 **사용자–인물 사이 사건**에만 쓴다 (e) 잔소리는 `conflict`. 행위의 한쪽이 사용자이면 어느 방향이든 호의는 `favor`, 업무 지시·과제 부과는 `other`이고, 부작위("그냥 넘어가주셨는데")는 사건이 아니다.
- `mentions[].ambiguous: true`인 지칭만 `gold_person_id: null`을 허용하며, 그 지칭은 오병합률·미검출률·F1 분모에서 뺀다(개수는 `manifest.json`의 `ambiguous_mention_count`).
- `passing_mentions[]`는 정답 인물이 **없는** 지칭이다. 여기서 인물 생성이나 `ask_user(kind=new_person)`이 나오면 오탐으로 센다.

검수 절차(데이터를 만든 쪽이 검수하지 않는다):

1. eval-agent가 시나리오를 쓰고 `dump_scenarios.py`로 검수 패킷을 만든다 — 패킷은 판정하지 않고 판정할 것을 나열한다.
2. verifier가 **새 컨텍스트**에서 전건 40/40을 검수해 지적을 남기고, 반영본을 재검수해 상태를 닫는다(반영한 사람이 자기 지적을 닫지 않는다).
3. 사용자가 함정 건과 지나가는 언급 건을 검수한다.
4. 기록은 한 파일: `docs/wiki/packages/P1-pilot-dataset/evidence/20260906-1938-label-review.md`(지적 22건 → 반영 21·기각 1·**열림 0**, 사용자 12/12 동의). 수용 기준 기계 검증 출력은 같은 폴더의 `20260907-1300-u7-acceptance.txt`.

라벨 결정 이력(검수 4라운드 — 위 규칙 요약은 이 과정에서 생겼다):

| 라운드| 지적| 무엇이 드러났고 어떻게 정했나 | 반영 커밋|
|---|---|---|---|
| 최초 검수<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | #1~#17<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | 오병합 유도 함정 8건(promotion 4 + alias 4) 중 **실제로 문맥 판정을 요구하는 것은 3건**뿐이었다 — 별칭 목록이 비대칭이라 완전일치만으로 정답이 새거나, 함정이 발화에 없거나, 사람도 못 푸는 연결을 정답으로 둔 건이 있었다. → 결정 I(aliases는 대화 전 알려진 것만·공유 호칭은 대칭), 결정 J(events 규칙 — 전해 들은 사건은 `personal_share`) 로 전건 재라벨, sc-002·sc-012 재작성. 실존 공인과 동명인 가상 성명 4건은 결정 L로 허용(흔한 이름, 문맥이 공인 아님) | 76add8a<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; |
| 재검수 | #18~#20 | 시간 표현 판정에 eval-agent가 임의로 세운 통사 하위 규칙이 끼어들었고(→ 결정 M: 그 턴에 시점 낱말이 있으면 문장 성분과 무관하게 `relative`), 지시 표현 mention 누락과 같은 구조인데 이벤트가 빠진 턴이 나왔다(→ 사용자–인물 행위 규칙). 라벨 규칙에 맞추려고 사용자 결정 없이 발화를 바꾼 sc-005 t4는 원문으로 되돌리고 이벤트만 뺐다(결정 N — 라벨을 맞추려고 데이터를 바꾸지 않는다) — 그 결과 `absolute` 표본이 1 → 0이 됐지만 성능에 유리하게 고치지 않고 손실을 그대로 기록했다 | 6906af4 |
| 3차 재검수 | #21~#22 | 사용자가 한쪽인 행위 규칙을 전건(160턴)에 적용하자 sc-034 t1 1건이 어긋났고(결정 O), `favor` 정의 문구가 한 방향만 적고 있었다(결정 P — 방향 무관) | aeed0bd |
| 4차 재검수 | — | 열림 0 확인, `--strict` rc=0 → 사용자 12건(함정 9 + 지나가는 언급 3) 검수 12/12 동의 | f78e9dc |

원칙: 검수자는 데이터를 고치지 않고 지적만 남기며, 반영은 eval-agent가, 지적을 닫는 것은 다시 검수자가 한다. 기각도 사용자 결정으로만 한다.

### 베이스라인 3종 실행법

`evaluation/`은 **평가 장치**다 — 제품 런타임(`app/`)이 아니고, 의존 방향은 `evaluation → app` 한쪽뿐이다(제품 코드는 이 패키지를 import 하지 않는다). 여기 있는 것은 "엔티티 해석을 LLM 한 번으로 하지 않는다"(불변 원칙 4)를 **숫자로 반박당할 수 있게** 만드는 대비군이다: 같은 사전 상태·같은 지칭·같은 `ERConfig`로 네(등록 이름으로는 다섯) 방식을 돌려 S3.7이 요구하는 동일 데이터·동일 지표 비교를 성립시킨다.

| 등록 이름| 정의 | 임베딩 / LLM 호출| 모듈 |
|---|---|---|---|
| `proposed` | 제안 4단계 하이브리드(후보 검색 → 규칙 필터 → LLM 판정 → 두 임계치) 어댑터 | 1 / 0~1 | `evaluation/resolvers/proposed.py` |
| `exact_raw` | 문자열 완전일치(앞뒤 공백·대소문자만 정리) | 0 / 0 | `evaluation/resolvers/exact_match.py` |
| `exact_norm` | 완전일치 + 호칭 정규화(`app.er.dictionary.normalize()`를 지칭·별칭 양쪽에) | 0 / 0 | `evaluation/resolvers/exact_match.py` |
| `embedding_only` | 별칭 임베딩 top-K → 인물별 max 유사도에 두 임계치만 적용(규칙·LLM 없음) | 1 / 0 | `evaluation/resolvers/embedding_only.py` |
| `llm_single` | 사전 상태 **전체 인물 목록** + 발화를 구조화 출력 **한 번**에 보내 결정까지 받는다 | 0 / 1 | `evaluation/resolvers/llm_single.py` |

다섯 방식의 호출 형태는 글자 그대로 같다 — `get_resolver(name, **kwargs).resolve_mention(ctx, mention, utterance, hints=None, *, config=ERConfig())` → `MentionDecision{method, decision, person_id, score, candidates, signals, detail, tokens_in, tokens_out}`. `decision`은 `merge`/`identity`/`new_person`(D10과 같은 어휘)이고 `person_id`는 `merge`일 때만 채워진다. 어떤 방식도 인물·별칭·질문을 **쓰지 않는다**(부수효과 0 — 무엇을 할지만 답하고 실행은 P4 러너 몫이다). 시나리오의 사전 상태(`seed_persons` + `aliases`)를 DB에 적재하는 단일 출처는 `evaluation/scenario_state.py`의 `load_scenario_state(ctx, scenario, embedder=…)`이다(`embedder`를 주지 않으면 별칭 임베딩이 비어 임베딩 기반 두 방식이 `embedding_skipped`로 떨어진다).

```bash
# 방식 목록(= metrics.json 키)
python -c "from evaluation.resolvers import ALL_METHODS; print(ALL_METHODS)"

# 동일 인터페이스 계약 — 다섯 방식을 같은 함수·같은 인자로 호출(실물 시나리오 2건 적재)
POSTGRES_PORT=5433 python -m pytest tests/test_baseline_parity.py -q -rs

# 방식별 정의(완전일치 임베딩·LLM 0회 / 임베딩 단독 LLM 0회 / 단일 프롬프트 LLM 정확히 1회)
POSTGRES_PORT=5433 python -m pytest tests/test_baseline_exact_match.py tests/test_baseline_embedding_only.py tests/test_baseline_llm_single.py -q -rs
```

위 테스트는 전부 스텁(가짜 임베딩·`FakeJudge`·스텁 클라이언트)으로 돌아 **네트워크 호출 0**이다. 실제 공급자로 한 번 확인하려면:

```bash
python scripts/baseline_smoke.py                    # LLM_PROVIDER=openai(기본) · 사전 상태 3명 · 지칭 1건 · 실 LLM 1회, DB 미사용
python scripts/baseline_smoke.py --provider gemini   # GEMINI_API_KEY·GEMINI_MODEL 필요(기본 모델 없음 — 미설정 시 InvalidValue)
```

  환경변수 이름은 제안 방식과 같다 — `LLM_PROVIDER`·`ANTHROPIC_MODEL`·`OPENAI_MODEL`·`GEMINI_MODEL`과 키 이름 `ANTHROPIC_API_KEY`·`OPENAI_API_KEY`·`GEMINI_API_KEY`(값은 이 문서에도 `.env`에도 의존하지 않는다. 셸 환경에만 둔다). 세 공급자는 같은 등록표(D11 `JUDGES`)와 활성 스위치 `LLM_PROVIDERS_ENABLED`를 `judge.py`에서 재사용한다(표를 두 벌 두지 않는다). 종료 코드는 **2 = 키 없음**(이름만 안내), **3 = LLM 호출·응답 오류**이며, 출력 JSON 한 줄에는 프롬프트 **길이와 인물 수**만 들어간다(프롬프트 원문·키는 어떤 경우에도 출력하지 않는다).

이 절은 **인터페이스까지**다. 밴드 분포·정답률·오병합률·트레이드오프 곡선은 P4-pilot-eval이 이 다섯 이름으로 측정해 `reports/metrics.json`에 남긴다 — 여기서 수치를 말하지 않는 이유는 재현 가능한 수치만 리포트에 넣기 위해서다(불변 원칙 8).

### 파일럿 평가 실행법 (P4)

`scripts/run_pilot_eval.py` 하나가 사슬 전체를 돈다 — runner(40 시나리오 × 5방식 × `T_merge` 10점 → 원시 JSONL) → metrics → calibration → curve → validate → report. 임계치 10점은 같은 LLM 응답을 재사용하므로 LLM 호출은 mention 당 방식별 1회다(`proposed`·`llm_single` 만 LLM 을 부른다).

```bash
# 1) 비용 추정만 (네트워크·DB 0, 키 불필요)
PYTHONIOENCODING=utf-8 python scripts/run_pilot_eval.py --dry-run --stub --estimate-only

# 2) 사슬 전체를 스텁으로 (네트워크 0, DB 필요) — 산출물은 임시 디렉터리에
POSTGRES_PORT=5433 PYTHONIOENCODING=utf-8 python scripts/run_pilot_eval.py --dry-run --stub --out <tmp>

# 3) 실 실행 (키를 실은 셸에서 한 번만 — 절차는 docs/user-setup/10-pilot-eval-run.md)
POSTGRES_PORT=5433 PYTHONIOENCODING=utf-8 python scripts/run_pilot_eval.py --out reports/pilot --commit "$(git rev-parse HEAD)" --max-cost-usd 5

# 4) 커밋된 원시 파일 하나로 지표 재계산 (원칙8) / trace 확신도 재계산
PYTHONUTF8=1 python -m evaluation.metrics --rows reports/pilot/raw-<ts>.jsonl.gz --out <tmp>/metrics.json
python scripts/run_pilot_eval.py --recheck-traces reports/pilot/traces-<ts>.jsonl
```

환경변수는 **이름**만 적는다: `OPENAI_API_KEY`(필수 — 판정과 임베딩 `text-embedding-3-small` 이 같은 키), `OPENAI_MODEL`(선택, 기본 `gpt-4o-mini`), `POSTGRES_PORT`(로컬 컨테이너 5433). `.env` 는 스크립트가 읽지 않으며 키가 없으면 rc=2 로 이름만 안내한다. `DATABASE_URL` 이 환경에 있으면 `POSTGRES_PORT` 보다 우선하므로 포트가 어긋나면 그쪽을 맞춘다(`app/config.py`). Windows 에서 JSON 을 읽는 한 줄 명령은 `PYTHONUTF8=1` 을 앞에 둔다.

산출물: `reports/pilot/raw-<ts>.jsonl.gz`(원시 판정, 결정적 gzip — 평문은 커밋하지 않는다) · `reports/pilot/traces-<ts>.jsonl`(er_resolve trace 전량) · `reports/metrics.json`(`gate` 포함) · `reports/calibration.json` · `reports/curve.csv` · `reports/eval.md`(멱등) · `reports/cost_estimate.md`(실측 토큰·150건 외삽) · `reports/failure_cases.md`(미달 시 실패 케이스 분석). 게이트 판정은 `metrics.json.gate`(결정 K: `T_merge` 0.8 에서 어떤 베이스라인도 제안 방식을 지배하지 않고 곡선이 D10 방향) 한 곳에서만 내리고, 미달이면 같은 설정으로 다시 돌리지 않는다.

**P4b 재실행(같은 명령·같은 40건)** — 위 P4 문단은 첫 실행 기준선이고 고치지 않는다. 그 실행이 게이트에 미달해(`embedding_only` 가 제안 방식을 지배) CR-001 로 확신도 결합과 규칙 필터를 바꾼 뒤 **한 번만** 다시 돌렸다. 바뀐 것은 둘이다 — **D12 관측 신호 재정규화**: `s_rule` 이 미측정(`rule_checked == 0`)이면 0 으로 합산하지 않고 분모에서 빼 `(0.5·s_llm + 0.3·s_emb)/0.8` 로 계산한다(세 신호가 다 있으면 예전 식과 같은 값). **D13 규칙 필터 감점**: 관계 태그·위계 충돌은 후보를 목록에서 빼지 않고 `penalized_by` 로 감점만 하며, 배제는 호칭 사전 모순일 때만 한다. 감점 후보가 자동 연결 구간에 들어오면 `ER_PENALIZED_MERGE_POLICY=ask`(기본) 가 되묻기로 강등한다. 재실행 stamp 는 `reports/pilot/raw-20260922-150931.jsonl.gz`·`traces-20260922-150931.jsonl` 이고, `reports/` 최상위 4파일(`metrics.json`·`calibration.json`·`curve.csv`·`eval.md`)이 그 결과로 갱신됐다 — 첫 실행 결과는 `reports/pilot/<이름>-20260922-042440.*` 사본으로 그대로 남아 있다. 게이트 결과 한 줄: `gate` 의 `t_merge dominated_by d10_direction pass` 가 **`0.8 [] True True`**(첫 실행은 `0.8 ['embedding_only'] True False`). 전후 비교는 `reports/failure_cases.md` §13, 판정식은 그대로다(우리가 미달한 뒤 기준을 고치지 않았다).
