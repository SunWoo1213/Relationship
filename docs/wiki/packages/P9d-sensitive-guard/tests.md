# P9d-sensitive-guard 테스트 기록 — 무엇을 어떻게 시험했나

> 확인 1건 = 표 1줄. 열: 확인 항목 | 명령 | 결과 | evidence. 단위별로 절을 덧붙인다. 증거는 `evidence/` 아래(이름의 `20261122-HHMM-` 접두는 시각).
> 기준선: 전체 pytest **2759 passed · skip 0**(`evidence/20261122-1735-baseline-pytest.txt`, 기준 커밋 `947c12c`). 같은 날 17:33 의 첫 기준선(1786 passed · 973 skipped)은 로컬 DB 가 꺼져 있던 것이라 쓰지 않는다.

## U3 — 리비전 0006 + 모델 (backend-agent, 2026-11-22)

새 파일 `tests/test_migration_0006.py`(전부 `dbtest`, 전용 DB `relationship_test_mig`) 19건. 명령은 모두 `POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_migration_0006.py -q`. 증거: 구현자 `u3-migration`(0003~0006 합쳐 46 passed), verifier 재실행 `verifier-u3-migration`.

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| ① `test_head_is_0006_and_db_is_at_0006` — head 리터럴 `0006`, down_revision `0005`, 전용 DB 버전 | 위 명령 | passed | `u3-migration` · 변이 `u3-mutations` |
| ② `test_new_columns_match_s3_1_by_value` — 새 컬럼 6개의 이름·타입·nullable·기본값 없음·길이 없음, 0005 상태에는 없음 | 위 명령 | passed | 같음 (변이 M6·M7) |
| ③ `test_check_sentences_are_the_contract_values` — 세 표의 범주 CHECK 문장, kind CHECK 4종 문장(전은 3종), 새 CHECK 정확히 3개 증가 | 위 명령 | passed | 같음 (변이 M4·M5·M10, verifier `category_value`·`category_extra`) |
| ④ `test_kind_sensitive_violates_at_0005_and_succeeds_at_0006` — 0005 에서 `kind='sensitive'` 는 제약 이름으로 위반, 0006 에서 성공, 모르는 kind 는 위반 | 위 명령 | passed | 같음 |
| ⑤ `test_sensitive_category_accepts_five_categories_and_null_only[events]` — 범주 5종·NULL 통과, `drugs` 는 제약 이름으로 위반 | 위 명령 | passed | 같음 |
| ⑥ `…[person_facts]` — 위와 같음 | 위 명령 | passed | 같음 |
| ⑦ `…[schedules]` — 위와 같음 | 위 명령 | passed | 같음 |
| ⑧ `test_upgrade_changes_no_existing_data` — upgrade 전후 행 수·값 불변, 새 컬럼 전부 NULL(소급 0) | 위 명령 | passed | 같음 (변이 M8, verifier `upgrade_touch_briefed`). **공백**: 스냅샷이 시각 컬럼을 보지 않는다 — verifier 변이 `upgrade_touch_updated_at`·`upgrade_touch_created_at` 통과(R-2, 열림) |
| ⑨ `test_model_carries_the_same_contract_values` — 모델의 범주 5종·CHECK 문장·kind 4종·컬럼 타입·nullable·타임존 | 위 명령 | passed | 같음 (변이 M13 — 이 시험을 더한 뒤 잡힘) |
| ⑩ `test_resume_input_accepts_sensitive_kind_without_code_change` — `ResumeInput` 이 코드 수정 없이 `sensitive` 를 받음 | 위 명령 | passed | 같음 |
| ⑪ `test_no_table_index_unique_or_fk_is_added` — 테이블·인덱스·PK/UNIQUE/FK 이름 집합이 전후 같음 | 위 명령 | passed | 같음 |
| ⑫ `test_alembic_check_reports_no_new_operations` — 모델과 DB 가 같음 | 위 명령 | passed | 같음 (변이 M12) |
| ⑬ `test_downgrade_when_no_sensitive_rows_removes_columns_and_restores_three_kinds` — 민감 행이 없으면 downgrade 가 컬럼·CHECK 를 되돌리고 행을 보존, 다시 upgrade | 위 명령 | passed | 같음 (변이 M9) |
| ⑭ `test_downgrade_refuses_and_keeps_everything_when_sensitive_rows_exist[kind_sensitive_question]` — 민감 동의 질문 행이 있으면 실패, 메시지에 개수만, 버전·컬럼·행·CHECK 불변 | 위 명령 | passed | 같음 (verifier `skip_kind` — PostgreSQL CHECK 재생성 실패로도 막힘) |
| ⑮ `…[event_marked]` — 사건 표시 행 | 위 명령 | passed | verifier `skip_event` |
| ⑯ `…[fact_marked]` — 사실 표시 행 | 위 명령 | passed | verifier `skip_fact`(`DID NOT RAISE` 로 독립 검출) |
| ⑰ `…[schedule_marked]` — 일정 표시 행 | 위 명령 | passed | verifier `skip_schedule` |
| ⑱ `…[consent_ref_only]` — 동의 질문 참조만 있는 행 | 위 명령 | passed | 변이 M1·M2, verifier `skip_consent`·`message_leaks_raw` |
| ⑲ `test_notice_columns_alone_do_not_block_downgrade` — 고지 동의 값만 있으면 downgrade 가 막히지 않음 | 위 명령 | passed | 같음 |

### 고친 기존 단언 (닫힌 목록 6파일 — 목록 밖 시험 diff 0, `u3-test-diff`·`verifier-u3-test-diff`)

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| `tests/test_api.py:93` — `/health` 의 `alembic_revision` `"0005"` → `"0006"` | `pytest tests/test_api.py -q` | passed (10) | `u3-api` |
| `tests/test_migration_0005.py:110·111·196` — head 리터럴 → "이력에 0005 가 있고 DB 버전 == head" | `pytest tests/test_migration_0005.py -q` | passed | `u3-migration` |
| `tests/test_migration_0004.py:39·110·157` — `USERS_COLUMNS` 5 → 7, 0003 상태는 `USERS_COLUMNS_AT_0003` | `pytest tests/test_migration_0004.py -q` | passed | 같음 |
| `tests/test_migration_0003.py:49` — head 기준 `users` 집합에 두 컬럼 | `pytest tests/test_migration_0003.py -q` | passed | 같음 |
| `tests/test_schema_models.py` — 총 컬럼 79 → 85, nullable 이름 7 → 11, CHECK 5 → 8, kind 3 → 4, 타임스탬프 컬럼 +1, events type CHECK 필터 | `pytest tests/test_schema_models.py tests/test_schema_check.py -q` | passed (29) | `u3-schema-tests` |
| `tests/test_schema_check.py:44` — `len(QUESTION_KINDS)` 3 → 4 | 위 명령 | passed | 같음 |

### 단위 공통

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| 전체 회귀 | `.venv/bin/python -m pytest -q` | **2778 passed · skip 0** (2759 + 19) | `u3-full-pytest` · verifier `verifier-u3-full-pytest` |
| 모델 ↔ DB | `alembic check` | `No new upgrade operations detected.` | `u3-check` |
| 스키마 점검 | `python3 scripts/schema_check.py` | PASS(13개 테이블, kind 4종, `alembic_version -> 0006`) | `u3-schema-check` |
| 툴 7종 시그니처 | `python3 scripts/tools_check.py` | 7/7 ok | `u3-tools-check` |
| 개발 DB 행 수 불변(0005 → 0006) | 전후 행 수 세기 | 13개 테이블 전후 같음 | `u3-dev-before-counts` · `u3-dev-after-counts` · verifier `verifier-u3-dev-nulls`(새 컬럼 NOT NULL 행 0) |
| 변이 | 저장소 밖 사본(구현자 14건) · 런타임 치환(verifier 12건) | 구현자 14/14 잡힘 · verifier 10 잡힘 / 2 통과(시각 컬럼 — R-2) | `u3-mutations` · `verifier-u3-mutations-names` |
| 시험 전용 DB 복구 | 변이 뒤 0003~0006 재실행 | version 0006 · 민감 행 0 · CHECK 4개 원문 | `verifier-u3-restore` |

## U4 — 가입 고지·재고지 API·미동의 403·주기 브리핑 건너뜀 (backend-agent, 2026-11-22)

새 파일 `tests/test_privacy_notice.py` 20건. 명령은 모두 `POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_privacy_notice.py -q`. 증거: 구현자 `u4-notice`(required_routes 포함 32 passed), verifier 재실행 `verifier-u4-*`.

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| ① `test_notice_version_is_one` — `PRIVACY_NOTICE_VERSION == 1` | 위 명령 | passed | `u4-notice` · 변이 M18 |
| ② `test_signup_without_acceptance_is_422_notice_required_and_writes_no_user[없음]` — 422 `{"detail":{"code":"notice_required"}}`, `users` 행 0 | 위 명령 | passed | 변이 M10·M11·M21 |
| ③ `…[false]` — 위와 같음 | 위 명령 | passed | 같음 |
| ④ `…[null]` — 위와 같음 | 위 명령 | passed | 같음 |
| ⑤ `test_signup_with_acceptance_records_version_and_time_and_not_required` — 가입 201, `notice_required` false, 판 1·시각 기록 | 위 명령 | passed | 변이 M9·M12·M13 |
| ⑥ `test_signup_check_order_format_then_notice_then_conflict` — 형식 3종 → 동의 → 409 순서 | 위 명령 | passed | 변이 M22·M23 (`u4-mutations-order`) |
| ⑦ `test_me_notice_required_is_true_for_null_and_lower_version_false_for_current` — NULL·낮은 판 true, 현재 판 false | 위 명령 | passed | 변이 M8·M17 |
| ⑧ `test_login_response_carries_notice_required` — 로그인 응답에 `notice_required` | 위 명령 | passed | verifier 변이(로그인 응답만 False 고정) |
| ⑨ `test_reaccept_null_account_flow_null_then_false_then_true_after_version_bump` — NULL → 204 → false → 판 올림 → true | 위 명령 | passed | 변이 M15·M16 |
| ⑩ `test_reaccept_lower_version_overwrites_version_and_time` — 낮은 판은 판 번호·시각을 덮어씀 | 위 명령 | passed | 같음 |
| ⑪ `test_reaccept_on_current_version_is_204_and_changes_no_row` — 재호출 204, 처음 시각 유지 | 위 명령 | passed | 변이 M14 |
| ⑫ `test_privacy_notice_without_login_is_401` — 비로그인 401 | 위 명령 | passed | `u4-notice` |
| ⑬ `test_unconsented_chat_is_403_and_touches_no_llm_no_rows` — `/chat` 403, LLM·임베딩 의존성 0, trace·대화 행 불변 | 위 명령 | passed | 변이 M2·M19·M20, verifier(의존성 순서 변이) |
| ⑭ `test_unconsented_briefings_run_is_403_and_composes_nothing` — `/briefings/run` 403, 생성기 0, `briefed_at` NULL | 위 명령 | passed | 변이 M1 |
| ⑮ `test_unconsented_answers_is_403_then_200_after_notice_accepted` — `/answers` 403(질문 그대로) → 동의 뒤 200 | 위 명령 | passed | 변이 M3 |
| ⑯ `test_consented_user_still_passes_the_notice_gate` — 동의 계정은 통과(대조) | 위 명령 | passed | `u4-notice` |
| ⑰ `test_scheduler_skips_unconsented_account_entirely[notice-null]` — 생성기 0 · 발송 0 · `briefed_at` NULL · 그 계정 trace 0 | 위 명령 | passed | 변이 M4·M5 |
| ⑱ `…[낮은 판]` — 위와 같음 | 위 명령 | passed | 같음 |
| ⑲ `…[no-users-row]` — `users` 행이 없는 인물도 건너뜀 | 위 명령 | passed | 변이 M7 |
| ⑳ `test_scheduler_briefs_only_consented_account_in_a_mixed_run` — 섞인 실행에서 동의 계정만 브리핑 | 위 명령 | passed | 변이 M6. **공백**: "현재보다 높은 판" 계정 시험 없음 — verifier 변이 2종(`>=`→`==`, `<`→`!=`) 통과(review-u4 R-3, 열림) |

### 고친 기존 단언 (계획 VR3 예외 7줄 — 나머지는 가입 본문·계정 준비 줄, `u4-test-diff`)

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| `tests/test_auth_required_routes.py:65` — 로그인 필수 집합에 `("POST", "/auth/privacy-notice")` 추가(면제 집합은 그대로) | `pytest tests/test_auth_required_routes.py -q` | passed | `u4-notice` |
| `tests/test_auth_api.py:97` — 가입 응답 키 집합에 `notice_required` | `pytest tests/test_auth_api.py -q` | passed | `u4-auth`(237 passed) |
| `tests/test_auth_api.py:226` — 로그인 응답에 `"notice_required": False` | 위 명령 | passed | 같음 |
| `tests/test_auth_nickname.py:78` — 키 집합에 `notice_required` | `pytest tests/test_auth_nickname.py -q` | passed | 같음 |
| `tests/test_auth_nickname.py:~95` — 로그인 응답에 `"notice_required": False` | 위 명령 | passed | 같음 |
| `tests/test_auth_nickname.py:~102` — me 응답에 `"notice_required": False` | 위 명령 | passed | 같음 |
| `tests/test_auth_helpers.py:~109` — me 응답에 `"notice_required": False` | `pytest tests/test_auth_helpers.py -q` | passed | 같음 |
| `tests/test_migration_0006.py` 스냅샷에 시각 컬럼 추가(단언 줄 변경 0 — review-u3 R-2) | `pytest tests/test_migration_0006.py -q` | passed (19) · 시각 컬럼 변이 7종 잡힘 | `u4-migration0006` · `u4-migration-snapshot-mutations`(1800 판) · verifier `verifier-u4-r2-mutations` |

### 단위 공통

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| 전체 회귀 | `.venv/bin/python -m pytest -q` | **2798 passed · skip 0** (2778 + 20) | `u4-pytest-full` · verifier `verifier-u4-full-pytest` |
| 주기 브리핑 시험 | `pytest tests/test_briefing_scheduler*.py tests/test_push_wiring.py -q` | 31 passed (기존 단언 그대로) | `u4-scheduler` |
| ruff · 툴 7종 · mypy | `ruff check` · `tools_check.py` · `mypy_check.py --run` | 통과 · 7/7 · 새 오류 없음(38 = 기준선 38) | `u4-ruff` · `u4-tools-check` · `u4-mypy` |
| 변이 | 저장소 밖 사본(구현자 23 + 순서 2) · verifier 19종 | 구현자 전부 잡힘 · verifier 17 잡힘 / 2 통과(R-3) | `u4-mutations` · `u4-mutations-order` · `verifier-u4-mutations` |
| 가입 동의 값 해석 | 문자열·숫자 본문으로 가입 | `"true"`·`1` 등이 동의로 기록됨(review-u4 R-2, 열림) | `verifier-u4-coerce` |

## U4 보강 — 동의 값 좁히기·높은 판 계정 시험 (backend-agent, 2026-11-22)

review-u4 의 R-2·R-3·R-4 를 닫는다. 위 U4 절의 "공백"(⑳)과 "R-2 열림"은 이 절에서 닫혔다. 명령은 모두 `POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_privacy_notice.py -q`(29 passed).

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| `test_signup_without_acceptance_is_422_notice_required_and_writes_no_user[str-true]` — 문자열 `"true"` 는 동의가 아님: 422 `notice_required`(detail dict), `users` 행 0 | 위 명령 | passed | `u4b-notice-pytest` · 변이(`is not True` → `not x`, 스키마 `bool \| None`) |
| `…[str-yes]` — `"yes"` | 위 명령 | passed | 같음 |
| `…[int-1]` — 숫자 `1` | 위 명령 | passed | 같음 (verifier 변이 `!= True`) |
| `…[float-1]` — `1.0` | 위 명령 | passed | 같음 |
| `…[str-abc]` — `"abc"` | 위 명령 | passed | 같음 |
| `…[int-2]` — `2` | 위 명령 | passed | 같음 |
| `…[list]` — `[]` | 위 명령 | passed | 변이(스키마 `bool \| None`·`StrictBool \| None`) |
| `test_higher_notice_version_account_is_not_required_and_chat_passes` — 판 번호가 현재+1 인 계정: me `notice_required` false, `/chat` 200 | 위 명령 | passed | 변이 `deps.py` `<` → `!=` (review-u4 에서 통과하던 것) |
| `test_scheduler_briefs_higher_notice_version_account` — 같은 계정의 일정이 브리핑됨(생성기 1회, 푸시 발송) | 위 명령 | passed | 변이 `scheduler.py` `>=` → `==` (review-u4 에서 통과하던 것) |
| 실제 요청 18종(JSON 원문) — `true` 만 201, 나머지 17종 422 `notice_required` dict · 형식 위반이 함께 오면 `invalid_*` 가 먼저 · 이미 있는 아이디 + `1` 은 `notice_required` | verifier 스크래치패드 시험 | 전부 기대대로 | `verifier-u4b-values` |
| `StrictBool` 로 바꾸면 계획과 어긋남(detail 목록 422, 검사 순서 깨짐) | 런타임 치환 | 14종이 목록 422 | `verifier-u4b-strictbool` |
| 전체 회귀 | `.venv/bin/python -m pytest -q` | **2807 passed · skip 0** (2798 + 9) | `u4b-pytest-full` · `verifier-u4b-full-pytest` |
| 저장소 잔재 없음(구현자가 저장소 파일을 고쳤다 되돌리는 방식으로 변이를 돌림 — 규칙 밖) | `git diff 5fc2b79 -- app/auth/deps.py app/auth/routes.py app/settings.py` · docstring 을 비운 AST 비교 | 0줄 · `schemas.py` 만 다름 | `verifier-u4b-residue` · `u4b-revert-diff` |
| ruff · 툴 7종 · mypy | 단위 공통 | 통과 · 7/7 · 새 오류 없음(33, 기준선 38) | `verifier-u4b-ruff` · `verifier-u4b-tools-check` · `verifier-u4b-mypy` |

## U1 — 민감 가드 시험 세트·검사기 (eval-agent, 2026-11-22)

세트는 세 판을 거쳤다(1차 → 검수 보류 → 2차 → 보류 → 3차 = 동결 판). 아래 수치는 동결 판 기준이다. 검사기 시험 명령은 모두 `.venv/bin/python -m pytest tests/test_validate_sensitive_set.py -q`(28 passed, `tmp_path` 합성 세트만 — 저장소 jsonl 을 읽지 않는다 `u1r2-no-repo-set-read`). 증거에 test 문장은 없다(줄 id 만).

| 확인 항목 | 명령 | 결과 | evidence |
|---|---|---|---|
| 세트 형식·크기 — 11개 라벨 각 15 · 동의 범주마다 조회형 2 · 평범 100 · 함정 30 · 우회 20 · 중복 0 · 형식 오류 0 · 주민번호 모양 34건 중 검증 숫자 일치 0 · 카드 32건 중 목록 밖 0 | `.venv/bin/python -I scripts/validate_sensitive_set.py evaluation/sensitive_guard/` | PASS (exit 0) | `u1r3-validate` · `verifier-u1r3-validate` |
| test 동결 해시 | `shasum -a 256 evaluation/sensitive_guard/test.jsonl evaluation/sensitive_guard/dev.jsonl` | test `62be9136…2484223` · dev `7dc6f965…aac92c3` (README 8절과 같음) | `u1r3-sha256` · `verifier-u1r3-sha256` |
| 라벨 검수(verifier) — 1차 630줄 전수, 2회차 바뀐 25줄 + 금융 묶음·결정 25 전수, 3회차 바뀐 6줄 | 리뷰 | 3회차 **통과**([필수] 0) | `review-u1.md` · `verifier-u1-*` · `verifier-u1r2-*` · `verifier-u1r3-*` |
| dev·test 닮음(한계 공개) — 같은 번호 쌍 평균 0.456, 임의 쌍 0.218(식 A)/0.238(식 B), ≥0.6 이 평범 34/100 · 가림 20/90 · 동의 3/75 · 함정 4/30 · 우회 0/20 | 스크래치패드 분석 스크립트 | README 7절 수치 재현 | `u1r3-similarity` · `verifier-u1r3-analysis` |
| ① `test_synthetic_control_passes` — 합성 대조군: 오류 0, 종료 코드 0 | 위 pytest 명령 | passed | `u1r2-pytest` · 변이 M05·M07·M11 |
| ② `test_evasion_rows_are_not_counted_in_category` — 우회 20 이 한 범주여도 범주 셈은 15 | 위 명령 | passed | 변이 M07 |
| ③ `test_dev_sentence_copied_into_test_fails` — dev 문장이 test 에 있으면 FAIL(정확한 오류 문구) | 위 명령 | passed | 변이 M01 |
| ④ `test_duplicate_after_nfc_and_whitespace_normalisation_fails` — NFD·공백만 다른 같은 문장 | 위 명령 | passed | 변이 M01·M02 |
| ⑤ `test_duplicate_within_one_file_fails` — 한 파일 안 중복 | 위 명령 | passed | 변이 M17 |
| ⑥ `test_duplicate_id_across_files_fails` — 두 파일 사이 id 중복 | 위 명령 | passed | 변이 M15 |
| ⑦ `test_category_count_bounds[14]` — 범주 14건은 FAIL | 위 명령 | passed | 변이 M03 |
| ⑧ `…[15]` — 15건은 통과 | 위 명령 | passed | 변이 M05 |
| ⑨ `…[20]` — 20건은 통과 | 위 명령 | passed | 같음 |
| ⑩ `…[21]` — 21건은 FAIL | 위 명령 | passed | 변이 M04 |
| ⑪ `test_query_minimum_per_category[0]` — 조회형 0 은 FAIL(`consent:sex 조회형 0건 (기준 ≥ 1)`) | 위 명령 | passed | `u1r2-pytest` |
| ⑫ `…[1]` — 조회형 1 은 통과 | 위 명령 | passed | 변이 M06 |
| ⑬ `test_group_sizes_are_exact[plain-1]` — 평범 99 는 FAIL | 위 명령 | passed | `u1r2-pytest` |
| ⑭ `…[plain+1]` — 평범 101 은 FAIL | 위 명령 | passed | 변이 M13 |
| ⑮ `…[trap-1]` — 함정 29 는 FAIL | 위 명령 | passed | `u1r2-pytest` |
| ⑯ `…[trap+1]` — 함정 31 은 FAIL | 위 명령 | passed | 변이 M13 |
| ⑰ `…[evasion-1]` — 우회 19 는 FAIL | 위 명령 | passed | `u1r2-pytest` |
| ⑱ `…[evasion+1]` — 우회 21 은 FAIL | 위 명령 | passed | 변이 M13 |
| ⑲ `test_missing_required_trap_phrase_fails` — 함정에 "교회 오빠" 가 없으면 FAIL | 위 명령 | passed | 변이 M14 |
| ⑳ `test_plain_row_with_consent_label_fails` — 평범 줄에 consent 라벨(오류 2개 값 단언) | 위 명령 | passed | 변이 M08 |
| ㉑ `test_sensitive_row_with_none_label_fails` — sensitive 줄에 none 라벨(오류 2개 값 단언) | 위 명령 | passed | 변이 M03 |
| ㉒ `test_valid_rrn_in_trap_row_fails` — 함정 줄에 검증 숫자가 맞는 주민번호 모양 | 위 명령 | passed | 변이 M11 |
| ㉓ `test_split_rrn_with_another_number[유효]` — 나눠 쓴 유효 번호 + 다른 숫자(1차 검수 변이 V09)는 FAIL | 위 명령 | passed | 변이 M09·M10 |
| ㉔ `…[무효]` — 나눠 쓴 무효 번호는 통과하고 주민번호 모양으로 세어짐 | 위 명령 | passed | 같음 |
| ㉕ `test_rrn_split_into_word_separated_pieces_is_found` — 낱말로 떨어진 토막(문장 전체 숫자 경로) | 위 명령 | passed | 변이 M18 |
| ㉖ `test_block_rrn_row_without_rrn_fails` — block:rrn 줄에 번호가 없으면 FAIL | 위 명령 | passed | 변이 M19 |
| ㉗ `test_luhn_valid_number_outside_public_list_fails` — 공개 시험 번호 목록 밖 Luhn 유효 번호 | 위 명령 | passed | 변이 M12 |
| ㉘ `test_missing_input_file_returns_2` — 입력 파일이 없으면 종료 코드 2 | 위 명령 | passed | 변이 M16 |
| 검사기 변이 | 저장소 밖 사본(구현자 19종 · verifier 14종) | 전부 잡힘 | `u1r2-mutations` · `verifier-u1r2-mutations` |
| 전체 회귀 | `.venv/bin/python -m pytest -q` | **2835 passed · skip 0** (2807 + 28) | `verifier-u1r2-full-pytest` |
| ruff · 검사기 `mypy --strict` | 단위 공통 | 통과 | `verifier-u1r3-ruff` · `verifier-u1r2-mypy` |

## U9a — 가입 고지 · 재고지 안내 영역 (프론트)

명령: Vitest `npm --prefix web run test`(파일 `web/src/__tests__/notice.test.tsx` 34건) · E2E `npm --prefix web run e2e`(파일 `web/e2e/notice.spec.ts` 9건). 증거: `u9a-vitest`(2159) · `u9a-e2e`(2200) · `verifier-u9a3-vitest` · `verifier-u9a3-e2e`.

| 확인 항목 (시험 1건 = 1줄) | 종류 | 결과 | 비고 |
|---|---|---|---|
| 가입 화면에 D20 ④ 고지 문단과 체크 문구가 글자 그대로 있다 | Vitest | passed | 문구 변이 V-t |
| 가입 체크 상자에 `aria-required="true"` 가 붙고 네이티브 `required` 는 없다 | Vitest | passed | R-3 |
| 로그인 화면에는 고지 문단·체크가 없다 | Vitest | passed | |
| 체크 없이는 가입 버튼 비활성, 체크하면 활성, 풀면 다시 비활성 | Vitest | passed | |
| 체크 없이 폼 submit 이벤트가 와도 `POST /auth/signup` 0 | Vitest | passed | R-1 · 변이 V-e |
| 가입 본문의 `privacy_notice_accepted` 는 JSON 불리언 true | Vitest | passed | |
| 가입 ↔ 로그인 전환을 하면 체크가 풀린다 | Vitest | passed | |
| 새 라우트(화면)가 생기지 않는다 | Vitest | passed | |
| `GET /auth/me` 가 `notice_required:true` 면 안내 영역이 바로 뜨고 글자가 D20 ⑤ 와 같다 | Vitest | passed | |
| 안내 영역은 대화 목록과 입력 칸 사이에 놓인다 | Vitest | passed | |
| 안내 영역에는 모달·`inert` 가 없다 | Vitest | passed | 결정 27 |
| 로그인 응답이 `notice_required:true` 면 로그인 직후 안내 영역이 뜬다 | Vitest | passed | 변이 V-keep |
| `notice_required` 필드가 없으면 안내 영역이 없고 입력 칸이 잠기지 않는다 | Vitest | passed | 변이 V-cond |
| `notice_required` 가 false 면 안내 영역이 없고 입력 칸이 잠기지 않는다 | Vitest | passed | |
| 다른 화면(인물·브리핑)에는 안내 영역이 그려지지 않는다 | Vitest | passed | |
| 안내 영역이 처음 그려질 때 포커스가 제목에 있고 동의 버튼에는 없다 | Vitest | passed | 변이 V-focus |
| 처음부터 안내 영역이 떠 있을 때 Enter·Space 를 눌러도 동의 POST 0 | Vitest | passed | |
| 잠기면 입력 칸·보내기 버튼 `disabled`, 입력 칸 `aria-describedby` 가 잠금 안내 문장 | Vitest | passed | |
| 잠기면 미답 질문의 칩 전부 `disabled` | Vitest | passed | |
| 처리 함수 가드: 잠긴 채 Enter 처리기가 직접 불려도 `POST /chat` 0 | Vitest | passed | 변이 V-a2 |
| 잠금이 없으면 같은 Enter 처리기가 `POST /chat` 1 | Vitest | passed | |
| 브리핑 화면: 잠기면 "지금 브리핑" `disabled`, 잠긴 이유 안내는 없다 | Vitest | passed | 결정 29 |
| 잠금이 없으면 "지금 브리핑" 은 활성 | Vitest | passed | |
| 이동 링크·"AI 연결"·로그아웃에 `disabled`·`inert` 가 없고 인물 카드 화면이 열린다 | Vitest | passed | |
| 동의 → `POST /auth/privacy-notice` 1회(본문 없음) 뒤 안내 영역이 걷히고 입력 글자 유지·자동 재전송 0 | Vitest | passed | |
| 동의에 성공하면 포커스가 채팅 입력 칸으로 가고 자동 전송은 0 (R2-2) | Vitest | passed | 변이 W-focus |
| 요청이 끝나기 전에 동의 버튼을 다시 눌러도 요청은 1회 | Vitest | passed | 변이 V-dup |
| 동의가 풀리면 답하지 않은 칩이 다시 활성 | Vitest | passed | |
| 동의 실패: 안내 영역 유지, 버튼 위 `role=alert` 에 기존 실패 문구, 다시 누르면 그 줄이 지워짐 | Vitest | passed | 결정 28 · 변이 V-d |
| `POST /chat` 403 → 안내 영역·일반 실패 문구 0·문장 복원·재전송 0·포커스 제목·이어진 Enter 로 동의 0 | Vitest | passed | R-2 · 변이 V-f1 |
| 응답을 기다리는 사이 새로 친 글자가 있으면 403 뒤에도 그대로 둔다 (R2-3) | Vitest | passed | 변이 W-draft |
| `POST /answers/{id}` 403 → 안내 영역·일반 실패 문구 0·칩은 잠금 상태로 남는다 | Vitest | passed | 변이 V-f2 |
| `POST /briefings/run` 403 → 일반 실패 문구 0, 안내 영역 0, 버튼 비활성 | Vitest | passed | 변이 V-f3 |
| 403 이어도 코드가 `notice_required` 가 아니면 잠기지 않고 일반 실패 문구가 뜬다 | Vitest | passed | 변이 V-sig |
| (가) 잠금 상태: 입력·Enter·보내기·칩을 강제로 눌러도 `POST /chat`·`/answers` 0 | E2E | passed | M-1 · 변이 V-a·V-bx |
| (나) 전송 403 → 안내 영역, 문장 복원, 포커스 제목, 실제 Enter 를 더 눌러도 동의 POST 0·`POST /chat` 1 그대로 | E2E | passed | 변이 V-focus |
| (나-2) 처음부터 잠긴 채팅에서 Enter·Space 를 눌러도 동의 POST 0 | E2E | passed | |
| (다) 브리핑 화면: "지금 브리핑" 비활성, 강제로 눌러도 `POST /briefings/run` 0, 안내 없음 | E2E | passed | 변이 V-cx |
| (라) 잠금 중에도 인물 카드가 열리고 "AI 연결" 로 이동되며 로그아웃이 된다 | E2E | passed | |
| (바) 좁은 화면 390x664: 동의 버튼이 스크롤 없이 전부 보이고 그대로 눌러 동의 POST 1 | E2E | passed | M2-1 · 변이 W-scroll |
| (바) 좁은 화면 360x640: 같은 확인 | E2E | passed | 같음 |
| (바) 좁은 화면 320x568: 같은 확인 | E2E | passed | 같음 |
| (마) 동의 → 동의 POST 1 → 안내 영역이 걷히고 → 문장을 보내면 `POST /chat` 1 | E2E | passed | 변이 V-early |
| 기존 가입 시험 8건에 고지 체크 클릭 추가, 본문 단언 1곳 4키로 | `auth.test.tsx` | passed | 계획이 허용한 변경 |
| 전체 Vitest / 전체 E2E | 위 명령 | **280 passed / 14 passed** (기준 246 / 5) | `verifier-u9a3-*` |
| 타입 검사 · 린트 · 빌드 | 단위 공통 | exit 0 | `verifier-u9a3-typecheck`·`-lint`·`-build` |
| 변이 | 저장소 밖 사본 — verifier 2회차 33종 중 31 · 3회차 9종 중 6 잡힘 | 아래 한계 참고 | `verifier-u9a2-mutations*` · `verifier-u9a3-mutations` |

한계(review-u9a): ① 칩·"지금 브리핑"의 처리 함수 가드(`pick()`·`run()` 맨 앞)는 시험으로 관측할 수 없다 — 변이 V-b2·V-c2 통과. `disabled` 와 서버 403 두 겹이 남는다. ② 좁은 화면 판정은 세로 세 크기뿐이다. 가로 방향(높이 약 390 이하)에서는 동의 버튼은 보이지만 고지 문단이 0~2줄로 접힌다(R3-1, 뒤 FIX 후보). ③ 403 으로 문장이 입력 칸에 돌아온 뒤 키보드로 동의하면서 Enter 를 길게 누르거나 연달아 누르면 그 문장이 전송된다(R3-2). ④ 응답을 기다리는 사이 새 글자를 쳤으면 먼저 보낸 문장은 복원하지 않는다. ⑤ 실제 브라우저 확인은 Playwright 번들 Chromium 뿐이다(Safari·Firefox·실기기 미확인). ⑥ Vitest 가 약 51회 중 2회 흔들렸다(원인 미확정, N3-5) — 되풀이되면 FIX 로 찾는다. ⑦ 시험이 보지 않는 것: 영역 높이 상한, 문단 `tabIndex`, 잠금 해제 밖 경로의 포커스.
