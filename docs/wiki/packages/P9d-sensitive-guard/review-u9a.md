# P9d-sensitive-guard · U9a 커밋 전 코드 리뷰 (review-u9a)

검토자: verifier (fable) — 구현자(frontend-agent, sonnet)와 다른 모델·새 컨텍스트
대상: dev2 작업 트리의 U9a 미커밋 변경 — `web/` 만. 새 파일 `web/src/lib/privacyNotice.ts` · `web/src/__tests__/notice.test.tsx`, 고친 파일 `web/src/api/types.ts` · `web/src/api/client.ts` · `web/src/screens/AuthScreen.tsx` · `web/src/components/AppShell.tsx` · `web/src/auth.tsx` · `web/src/__tests__/auth.test.tsx`. 기준 커밋 `5fc2b79`(리뷰 도중 HEAD 가 `2a9b65d` U4 보강으로 옮겨 갔다 — `git diff --stat 5fc2b79 HEAD -- web` 출력 없음, `web/` 대상은 그대로다)
작성: 2026-11-22 20:05

결과: 보류

열린 [필수] 1(M-1) · [권고] 5(R-1~R-5) · 사용자 결정 필요 2(UD-1·UD-2) · [참고] 9.
제품 코드의 동작은 계획의 수용 기준과 맞는다(실제 Chromium 에서 직접 확인 — §3). 보류 사유는 ① 수용 기준 "모달 동의 전 `POST /chat` 호출 0" 을 저장소 안 시험이 실제로는 검사하지 않는 것(M-1) ② 계획·카드가 정하지 않은 화면 동작 2건이 이 단위 코드에 그대로 걸려 있는 것(UD-1·UD-2)이다. 셋을 한 번에 돌리면 재작업 1회로 끝난다.

## 1. 본 것

- 계획: `01-plan.md` U9a 항목(227~231행) · "값으로 고정하는 계약" 표(49~61행) · "가드 문구 상수의 주인"(63~65행) · 고정 단언 전수 확인 123행 · 판정 표 13행 · 단위 공통 회귀(280행) · 개정 이력 R-6·N-R6·P3-R7.
- 카드: `decisions/D20-sensitive-guard.md` 결정 5·21(20·36행)·지킬 것 6(47행)·① 표 #13(76행)·확정 문구 4·5(101~102행) · `changes/CR-009.md` 1.2 표(43~44행)·2.4 원칙5 행(93행)·2.7(124행)·4.2 U9a(280~281행)·8.2 ④⑤(446~447행)·8.3 · `decisions/D18-login-user-isolation.md` 46행 · `specs/S3.6-briefing-push.md` 12행 · CLAUDE.md 원칙 5·7.
- 코드: `git diff 5fc2b79 -- web` 전부, `privacyNotice.ts`·`notice.test.tsx` 전부, `AppShell.tsx` 전부, `App.tsx`, `AuthScreen.tsx::onSubmit`(159~181행), `ChatScreen.tsx::pick`(218~246행)·전송 실패 처리(210~211행), `web/public/sw.js`(fetch 리스너 0·`postMessage` 2곳), `web/e2e/fixtures.ts`·`auth.spec.ts`, `web/package.json`(react 19.3.0).
- 백엔드 계약: `app/auth/routes.py:245~258`(`POST /auth/privacy-notice` 204)·`app/api/schemas.py:454·479`(가입 동의 값, `MeOut.notice_required: bool`)·`app/auth/deps.py`(403 `notice_required`) — U4 리뷰(`review-u4.md`)에서 본 것과 같다.
- 구현자 증거: `evidence/20261122-19{46,48,49,50}-u9a-*.txt` 7개(참고만 — 아래에서 다시 실행).

## 2. 직접 실행한 명령과 결과

증거는 전부 `docs/wiki/packages/P9d-sensitive-guard/evidence/`. 저장소 파일은 고치지 않았다. 변이·탐침은 저장소 밖 사본(`<스크래치패드>/vu9a/web` — `web/` 복사 + `node_modules` 심볼릭 링크)에서만 했다.

| 무엇 | 명령 | 결과 | 증거 |
|---|---|---|---|
| **Vitest 전체** | `npm --prefix web exec -- vitest run --root web` | **13 파일 · 263 passed · 실패 0**(기준선 12 파일·246 + 새 17 — 구현자 수치와 같음) | `20261122-1952-verifier-u9a-vitest.txt` |
| 타입 검사 | `npm --prefix web run typecheck` | exit 0 | `…-1952-verifier-u9a-typecheck.txt` |
| 린트 | `npm --prefix web run lint` | exit 0 · 오류 0 · 경고 21줄(구현자 증거와 같은 수) | `…-1952-verifier-u9a-lint.txt` |
| 빌드 | `npm --prefix web run build` | exit 0 · `✓ built` | `…-1952-verifier-u9a-build.txt` |
| 범위(시험) | `git diff --stat 5fc2b79 -- web/src/__tests__` | 추적 파일은 `auth.test.tsx` 1개(+10 −1). 새 `notice.test.tsx` 는 미추적 | `…-1952-verifier-u9a-test-diff.txt` |
| 범위(web 전체) | `git status --short -- web` | 고친 6 + 새 2 = 요청서의 8개 그대로 | `…-1952-verifier-u9a-web-status.txt` |
| 범위(그 밖) | `git diff --stat 5fc2b79 -- web/e2e web/public web/package.json web/package-lock.json` | 출력 없음(E2E 픽스처·서비스 워커·의존성 변경 0) | `…-1952-verifier-u9a-e2e-diff.txt` |
| **문구 대조** | `python3 <스크래치패드>/vu9a/compare_text.py` | §4 — 5개 문자열 전부 같음 | `…-1953-verifier-u9a-text-compare.txt` |
| 금지 표현 | `.venv/bin/python <스크래치패드>/vu9a/forbidden.py` | `금지 표현 수: 14 · 문구 리터럴 수: 5 · 걸린 것: 없음` | `…-2001-verifier-u9a-forbidden.txt` |
| **변이 14종 + 대조군** | `python3 <스크래치패드>/vu9a/run_muts.py` | §3 — 12 잡힘 · 2 통과 | `…-1957-verifier-u9a-mutations.txt` |
| **jsdom 탐침** | 사본에 `zz-probe.test.tsx` 를 두고 Vitest | §3 P1~P3 | `…-1958-verifier-u9a-jsdom-probe.txt` |
| **실제 Chromium 탐침** | 사본에 `e2e/zz-probe.spec.ts` 를 두고 Playwright(`vite preview` 빌드 + 가짜 API) | §3 B1~B6 | `…-1958-verifier-u9a-chromium-probe.txt` |
| Chromium, `inert` 제거 사본 | 같은 탐침 B1·B2 | §3 — 뒤 화면에 키보드가 닿고 `POST /chat` 2회 | `…-2000-verifier-u9a-chromium-noinert2.txt` |
| 기존 E2E | 사본에서 Playwright 전체 | 11 passed = 기존 5건(`auth` 1·`briefing` 1·`card` 2·`chat` 1) + 탐침 6건 | `…-1959-verifier-u9a-e2e-existing.txt` |

`…-2000-verifier-u9a-chromium-noinert.txt`(끝이 `2` 가 아닌 것)는 **무효**다 — 명령의 `|` 를 셸이 파이프로 읽어 exit 127 로 끝났다. 같은 실행을 `noinert2` 로 다시 했다.

## 3. 변이·탐침 (저장소 무수정)

**변이 — 사본에서 소스 한 곳씩 치환.** 대조군 263 passed, 끝에 복원 263 passed · 사본과 저장소 차이 없음.

| 변이 | 결과 |
|---|---|
| V1 모달 뒤 화면 `inert` 제거(계획의 변이 후보) | **잡힘** — `…뒤 화면 전체가 inert 이고…`(속성 단언으로 잡힌다 → M-1) |
| V2 `inert` 를 모달까지 감싸는 바깥에 건다 | **잡힘** — 같은 시험(`closest('[inert]')`) |
| V3 Esc 를 누르면 요청 없이 모달이 닫힌다 | **잡힘** — 같은 시험 |
| V4 동의 요청이 실패해도 모달을 닫는다 | **잡힘** — `동의 요청이 실패하면 모달은 그대로 남고…` |
| V5 요청을 기다리지 않고 먼저 닫는다 | **잡힘** — 같은 시험 |
| V6 판정을 느슨하게(`=== true` → `!= null`) | **잡힘** — `notice_required 가 false 다 면 모달이 없다` |
| V7 로그인·가입 응답의 `notice_required` 를 버린다 | **잡힘** — `로그인 응답이 notice_required:true 면…` |
| V8 403 신호에서 상태 코드 검사만 뺀다(코드 문자열만 본다) | **통과(시험 공백)** → N-6 |
| V9 403 신호에서 코드 검사를 뺀다(모든 403 이 모달) | **잡힘** — `403 이어도 코드가 notice_required 가 아니면…` |
| V10 가입 본문 `true` → 숫자 `1` | **잡힘** — `auth.test.tsx` 가입 본문 등식 + `…JSON 불리언 true 다` |
| V11 가입 본문에서 동의 키를 뺀다 | **잡힘** — 같은 2건 |
| V12 로그인 화면에도 고지 문단·체크 | **잡힘** — `로그인 화면에는 고지 문단·체크가 없다` |
| V13 동의 버튼의 중복 클릭 막기 제거 | **통과(시험 공백)** → N-6 |
| V14 가입 버튼 비활성 조건에서 체크를 뺀다 | **잡힘** — 2건 |

**탐침 — 시험이 주장하는 것과 실제로 보장되는 것.**

| # | 환경 | 한 일 | 관찰 |
|---|---|---|---|
| P1 | jsdom | 모달이 뜬(`inert` 속성이 걸린) 상태에서 `user.type(입력 칸, '안녕{Enter}')` | `inert 속성: true · POST /chat 호출 수: 1` — **jsdom 에서는 `inert` 가 걸려 있어도 전송이 나간다** |
| P2a | jsdom | 가입 칸을 채우고 체크 없이 확인 칸에서 Enter | 가입 호출 0 |
| P2b | jsdom | 체크 없이 폼에 `submit` 이벤트를 직접 | 가입 호출 **1**, 본문 `"privacy_notice_accepted":true` → R-1 |
| P3 | jsdom | 모달이 뜬 직후 `document.activeElement` | `BODY`(모달 밖) → R-3 |
| B1 | Chromium | `/auth/me` `notice_required:true` → 입력 칸 강제 클릭·키보드 입력·Enter·Tab 12회·칩 강제 클릭 | Tab 정지 지점은 `동의하고 계속하기` 버튼과 `BODY` 뿐 · `POST /chat` 0 · `POST /answers/3` 0 · `POST /auth/logout` 0. 주소를 `#/briefings` 로 바꾸면 모달은 그대로이고 뒤에서 `GET /api/briefings`(읽기)만 나간다 |
| B2 | Chromium | 대화 전송 → 403 → 모달. 입력 칸에 포커스가 있던 채로 다시 입력·Enter | 모달 직후 포커스 `BODY` · `POST /chat` **1 그대로**. 동의 뒤에도 1(자동 재전송 없음) · 입력 칸 값 `""` · 화면에 `첫 문장` 과 `요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.` 가 남는다 → R-2 |
| B2′ | Chromium, `inert` 제거 사본 | B2 와 같음 | 모달 직후 포커스 `TEXTAREA` · `POST /chat` **2** — Tab 정지 지점에 `채팅`·`인물`·`브리핑`·`AI 연결`·`로그아웃`·칩·입력 칸이 전부 나온다. **`inert` 가 실제 잠금이고, 이 시나리오가 그것을 가른다** |
| B3 | Chromium | 가입 칸을 채우고 체크 없이 확인 칸에서 Enter / `form.requestSubmit()` | Enter: 가입 호출 **0**(제출 버튼 `disabled:true`, `form.id="auth-form"` 으로 연결됨 — 기본 버튼이 비활성이면 암묵 제출이 일어나지 않는다) / `requestSubmit()`: 가입 호출 **1**, 본문 `privacy_notice_accepted:true` → R-1 |
| B4 | Chromium | 체크 상자 속성, Space 로 체크, 그 뒤 Enter | `required:false · aria-required:null · form:null · labels:1` · Space 로 체크됨 · 체크 뒤 Enter 로 가입 1회 |
| B5 | Chromium 390×600 | 모달 크기, 동의 요청 500 | 모달 358×368(화면 안) · 실패 뒤 모달 그대로·`alert` 0·버튼 다시 활성 — **화면에 실패를 알리는 것이 없다** → UD-1 |
| B6 | Chromium | 칩 답 403 → 모달 → 동의 → 같은 칩 다시 누름 | 동의 뒤 칩 1개·활성, 다시 누르면 `POST /answers/3` 2번째가 나간다(D18 46행 "동의하면 떠 있던 칩에 그대로 답할 수 있다" 와 맞음). 화면에 일반 실패 안내가 남는다 → R-2 |

Chromium: Playwright 1.64.0 의 번들 Chromium(`chromium-1248`). Safari·Firefox 는 돌려 보지 않았다.

## 4. 판정 근거 — 항목별

**문구 ④⑤(`web/src/lib/privacyNotice.ts`)** — D20 카드 101~102행에서 따옴표·대괄호 안 문자열을 뽑아 코드 리터럴과 글자 단위로 비교했다. 문단 301자·체크 문구 20자·모달 제목 8자·잠금 안내 22자·버튼 9자 **전부 같음**, CR-009 8.2 와도 같음, `notice.test.tsx` 의 리터럴(구현 상수를 import 하지 않고 옮겨 적은 것)과도 같음. NFC 정규화·보이지 않는 문자 0. 파일의 문자열 리터럴은 5개뿐이고 카드에 없는 것은 0. 화면에 새로 생긴 글자는 이 5개가 전부다 — 모달·가입 화면의 diff 에 다른 한글 리터럴이 없다(`aria-label` 도 추가 0). 금지 표현 14개 중 걸리는 것 0. 감정·평가·조언 표현 없음(원칙7 경계 문장 "가드 문구에 감정·평가·조언 표현을 쓰지 않는다").

**화면 수·라우트(원칙5, CR-009 93행 "재고지는 기존 화면 위 모달")** — `routes.ts`·`App.tsx` diff 0, 모달은 `AppShell` 안 조건부 요소, 가입 고지는 `AuthScreen` 안 문단. 새 라우트 0, 채팅방 목록 0.

**계획 파일 목록 밖 `web/src/auth.tsx` — 필요한 변경, 위반으로 보지 않는다.** 수용 기준 "로그인 상태에서 `notice_required: true` 면 바로 모달" 과 "로그인 응답…직후 모달" 은 `/auth/me`·로그인·가입 응답의 값을 화면까지 가져와야 하는데, 그 세 응답을 받는 곳은 `AuthProvider` 하나이고(`fetchMe`·`signedIn`) 기존 상태는 `username`·`nickname` 만 남기고 나머지를 버린다. `auth.tsx` 를 건드리지 않고 하려면 `AppShell` 이 `/auth/me` 를 한 번 더 부르거나 별도 전역 상태를 새로 만들어야 하고, 그래도 로그인 응답은 닿지 않는다. 바뀐 것은 상태 필드 1개·구독 1개·함수 1개(+26 −5)로 인증 흐름(401 처리·로그아웃·재시도)은 그대로다. **계획의 파일 목록이 빠뜨린 것**(CR-009 2.7 도 같다)이고, 목록 확장을 이 리뷰에서 승인한다 — `03-log.md` 에 사유를 남긴다(R-4).

**폼 밖 버튼 + `form="auth-form"`** — 실제 브라우저에서 문제없다(B3·B4). 제출 버튼은 `form` 속성으로 폼의 기본 버튼이 되고, 그것이 비활성이라 입력 칸 Enter 로 가입이 나가지 않는다. 체크 뒤에는 Enter 로 제출된다. 체크 상자 라벨 연결 1, 키보드(Space)로 켜진다. **사용자 조작으로 체크 없이 가입이 나가는 길은 찾지 못했다.** 다만 막는 것이 버튼의 `disabled` 하나이고 제출 처리(`onSubmit`)는 체크를 다시 보지 않으며 본문의 동의 값이 체크 상태와 무관한 리터럴 `true` 다(P2b·B3) → R-1. 구조를 고른 이유(기존 "폼 안 입력 칸 순서" 시험 보존)는 타당하고 `auth.test.tsx` 단언 변경을 1줄로 묶었다.

**전송 잠금이 `inert` 하나에 기대는 것** — 실제 브라우저에서는 충분하다. 따져 본 길:
- 마우스·터치: `inert` + 전면 배경(`fixed inset-0 z-50`)(B1).
- 키보드: 모달이 뜨는 순간 뒤 화면에 있던 포커스가 풀리고(B2 — `BODY`), Tab 은 동의 버튼만 돈다(B1). `inert` 가 없으면 뚫린다(B2′).
- 이미 진행 중인 요청: 서버가 403 을 낸다(U4). 화면이 다시 보내지 않는다(B2).
- 서비스 워커: `web/public/sw.js` 는 `fetch` 리스너가 없고 `postMessage` 2종(배너·해시 이동)만 보낸다. 배너의 링크·버튼은 `<main>` 안이라 `inert` 안이다.
- 다른 화면 라우트: 해시를 바꿔도 모달은 `AppShell` 에 있어 그대로 뜨고 뒤 화면은 `inert` 다. 읽기 `GET` 은 나간다(LLM 0 — review-u4 N-4 와 같은 범위).
- 모바일 서랍(Radix 포털)은 `inert` 요소 밖에 그려지지만, 서랍 안에는 전송하는 것이 없고 여는 버튼이 `inert` 안이다.
- `inert` 를 모르는 옛 브라우저에서는 화면 잠금이 없다. 그때도 서버 403 → 같은 모달이 다시 뜨고 전송은 0 이다.

**시험이 주장하는 것과 보장하는 것의 차이(M-1 의 근거)** — `notice.test.tsx:181` 시험의 이름은 "대화(POST /chat)는 한 번도 나가지 않는다", 187행 주석은 "입력·전송을 시도해도 나가지 않는다" 인데, 시험이 하는 조작은 189행 `user.keyboard('{Escape}')` 하나다. 입력도 전송도 시도하지 않으므로 `POST /api/chat` 호출 0·`POST /api/answers/1` 호출 0 단언은 구현이 무엇이든 참이다. 실제로 jsdom 에서 같은 상태로 입력·Enter 를 하면 전송이 나간다(P1). 이 시험이 V1 을 잡는 것은 `toHaveAttribute('inert')` 한 줄 덕이다. 즉 저장소 안 증거가 보장하는 것은 "**`inert` 속성이 붙는다**" 이고, "**전송이 나가지 않는다**" 는 브라우저가 그 속성을 지킨다는 전제에 기대며 저장소 안 어느 시험도 그것을 돌려 보지 않는다. 구현자는 jsdom 한계를 밝혔지만 시험 이름·주석은 그 한계를 넘어 적혀 있다. 계획의 수용 기준 문장("모달 동의 전 `POST /chat` 호출 0", CR-009 281행 "가짜 fetch 호출 횟수")과 계획의 변이 문장("전송 잠금 빼기 → '동의 전 호출 0' FAILED")은 **행동**을 가리킨다. 그 행동 자체는 내가 Chromium 에서 확인했다(B1·B2·B2′) — 제품 코드 결함이 아니라 시험의 공백이다.

**403 뒤 자동 재전송 없음** — 계획·카드와 맞다. D18 46행·CR-009 43행은 "동의하면 떠 있던 칩에 **그대로 답할 수 있다**" 로 사용자가 다시 누르는 것을 말하고(B6 로 확인), 막힌 대화 문장을 화면이 대신 다시 보내라는 문장은 계획·D20·CR-009 어디에도 없다. 동의 직후 사용자 조작 없이 문장이 OpenAI 로 가는 것보다 보수적이다. 남는 화면 상태는 R-2.

**`auth.test.tsx` 에서 고친 것 = 계획이 허용한 것뿐** — `git diff 5fc2b79 -- web/src/__tests__/auth.test.tsx`: import 1줄 + 고지 체크 클릭 준비 줄 8줄(가입을 제출하는 시험 8개) + 단언 1줄(가입 본문 등식에 `privacy_notice_accepted: true`). `expect` 가 바뀐 줄은 그 1줄뿐이다 — 계획 228행 "단언 변경은 272행 가입 본문 하나, 준비 줄은 가입을 제출하는 시험 전부에 고지 체크 클릭 한 줄"(N-R6)과 같다. E2E 픽스처·`auth.spec.ts` 는 diff 0 이고(R-6) 기존 E2E 5건이 그대로 통과한다.

**백엔드 계약** — 가입 본문 JSON 불리언 `true`(V10·V11, `2a9b65d` 의 "불리언 true 일 때만" 과 맞음) · `MeOut.notice_required` 선택 필드·`=== true` 판정(V6, P3-R7) · `POST /auth/privacy-notice` 본문 없음·204 처리(`apiFetch` 의 204 분기) · 403 `{"detail":{"code":"notice_required"}}` 세 라우트 → 같은 모달(시험 3건, V9). 재고지 요청이 401 이면 기존 전역 401 신호로 로그인 화면이 된다(`signalUnauthorized` 기본값).

## 5. 소견

### [필수]

- **M-1 수용 기준 "모달 동의 전 `POST /chat` 호출 0" 을 저장소 안 시험이 실제로 검사하지 않는다(`web/src/__tests__/notice.test.tsx:181~194`).** 근거는 §4 "시험이 주장하는 것과 보장하는 것의 차이"·§3 P1·B2·B2′. 고칠 자리 두 곳:
  1. **실제 브라우저 시험을 더한다 — `web/e2e/notice.spec.ts`(새 파일).** 계획의 U9a 파일 목록 밖이라 **이 리뷰에서 목록 확장을 승인한다**(`fixtures.ts`·`auth.spec.ts` 는 고치지 않는다 — 표를 spec 안에서 덮어쓰면 된다. `u9a-test-diff` 판정은 `web/src/__tests__` 만 보므로 그대로다). 최소 내용: (가) 대화 전송 → 403 `notice_required` → 모달 → **포커스를 옮기지 않고** 다시 입력·Enter → `POST /api/chat` 호출 수가 1 그대로(B2) (나) `/auth/me` `notice_required:true` → Tab 순회에서 포커스가 닿는 것이 동의 버튼뿐·`POST /chat`·`POST /answers/{id}` 0(B1) (다) 동의 뒤 다시 보내면 나간다. 변이 확인: `AppShell.tsx:209` 의 `inert` 를 빼면 (가)가 실패해야 한다(내 사본에서는 호출 수 2 — B2′). CI 의 `web` job 이 ubuntu 에서 E2E 를 돌리므로 회귀 방어가 된다.
  2. **Vitest 시험의 이름·주석을 실제 단언에 맞춘다.** 181행 이름과 187행 주석에서 "전송이 나가지 않는다"·"입력·전송을 시도해도" 를 빼고 "뒤 화면에 `inert` 속성이 걸린다(실제 차단은 E2E `notice.spec.ts`)" 로. 공허한 `toHaveLength(0)` 두 줄(190~191행)은 지우거나 그대로 두되 근거로 세지 않는다.

### 사용자 결정 필요 (계획·카드가 정하지 않았다 — 구현자가 임의로 정할 수 없는 것)

- **UD-1 동의 요청이 실패했을 때 화면에 아무 안내가 없다(`AppShell.tsx:244·256~258`, B5).** 버튼이 잠깐 비활성이 됐다가 돌아올 뿐이라 사용자는 눌렸는지 알 수 없다. D20 ⑤ 가 모달의 구성 요소를 열거해 고정했으므로(제목 + 문단 + 잠금 안내 + 버튼) 무엇을 더하든 카드가 정할 일이다. 후보:
  - (a) **기존 문구를 그대로 쓴다** — `요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.`(`AUTH_NOTICE.failed` = `ChatScreen` `NOTICE.failed`, 같은 문자열). 버튼 위에 `role="alert"` 한 줄. 새 문구 0, 감정·평가·조언 없음. **권장.**
  - (b) 지금대로 안내 없음.
  - (c) 새 문구를 정한다(D20 확정 문구에 한 줄 추가, 판 번호와는 무관 — 고지 내용이 아니다).
- **UD-2 동의하지 않으려는 사용자가 나갈 길이 없다.** 모달이 떠 있는 동안 사이드바 전체가 `inert` 라 `로그아웃` 에 닿지 않고(B1 — Tab 정지 지점에 없음), 인물·브리핑 읽기와 "AI 연결" 도 막힌다. 모달에는 닫기가 없다(카드 ⑤ 의 버튼은 하나 — 이것은 카드 그대로다). 남는 출구는 탭을 닫는 것이고 세션 쿠키는 만료까지 남는다. `grep -n 로그아웃` 결과 D20·CR-009·01-plan 에 이 경우를 정한 문장이 0건이고, 카드가 말하는 잠금 범위는 "동의 전 **채팅 전송** 403"(결정 5)·"동의하기 전에는 **대화를 보낼 수 없어요**"(⑤)·"동의 전 **채팅 입력** 막음"(CR-009 280행)이다 — 화면 전체 잠금은 구현 선택이다. 후보:
  - (a) 지금대로(전면 잠금, 출구 없음).
  - (b) **모달 안에 로그아웃을 둔다** — 기존 문구 `로그아웃`(`ACCOUNT_NOTICE.logout`)을 버튼 아래 작은 글자 버튼으로. 새 문구 0 이지만 카드 ⑤ 의 구성 요소가 하나 늘어난다. 뒤 화면 잠금은 그대로라 M-1 의 판정이 바뀌지 않는다. **권장.**
  - (c) 전송하는 자리(채팅 입력·칩·"지금 브리핑")만 잠그고 읽기·로그아웃은 연다 — 카드의 잠금 범위 문장과는 가장 가깝지만 배경을 덮는 모달이 아니게 되어 결정 5 "모달" 을 다시 정해야 하고 잠금 자리가 3곳으로 늘어 시험이 커진다.

### [권고]

- **R-1 가입 제출 처리가 체크를 다시 보지 않고, 동의 값이 체크 상태와 무관한 리터럴이다(`web/src/screens/AuthScreen.tsx:159~172`).** 체크 없이 폼에 `submit` 이벤트가 오면 `privacy_notice_accepted: true` 로 가입이 나간다(P2b·B3 `requestSubmit()`). 사용자 조작 경로는 아니지만(Enter 는 막힌다 — B3), 동의 기록을 지키는 것이 버튼 속성 하나다. 고칠 자리: `onSubmit` 맨 앞 `if (pending) return` 다음에 `if (isSignup && !agreed) return` 한 줄 + `notice.test.tsx` 에 "체크 없이 `fireEvent.submit` → 가입 호출 0" 1건. M-1 재작업 때 같이 넣는다.
- **R-2 403 `notice_required` 를 채팅 화면이 일반 실패로 처리한다(`web/src/screens/ChatScreen.tsx:210~211·240~241`) — U9b 에서.** 동의하고 모달이 닫히면 화면에 `요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.` 가 남고, 대화의 경우 입력 칸은 비워졌는데 보낸 줄(`첫 문장`)은 화면에만 남는다(서버 저장 0 — 새로고침하면 사라진다)(B2·B6). 틀린 안내는 아니지만 방금 동의한 사용자에게 실패로 읽힌다. `ChatScreen.tsx` 는 U9a 목록 밖·U9b 목록 안이므로 U9b 에서: `notice_required` 면 일반 실패 안내를 띄우지 않고, 대화는 입력 칸에 문장을 되돌리고 화면 줄을 걷는다(자동 재전송은 하지 않는다 — §4). `BriefingScreen` 의 "지금 브리핑" 실패 안내도 같은 방식으로 본다.
- **R-3 모달 접근성(`AppShell.tsx:260~277`·`AuthScreen.tsx:255`).** ① 모달이 떠도 포커스가 `BODY` 에 남는다(P3·B1) — 화면 낭독기가 대화상자가 열린 것을 알리지 않는다. 동의 버튼에 `autoFocus` 를 주거나 열릴 때 대화상자로 포커스를 옮긴다. ② 대화상자에 `aria-describedby`(문단) 없음. ③ 가입 체크 상자에 `aria-required="true"` 를 더한다(B4 — 지금은 필수라는 것이 라벨 글자 "(필수)" 로만 전달된다). 네이티브 `required` 는 쓰지 않는다 — 폼 밖이라 효과가 없고, 폼에 이으면 브라우저가 카드에 없는 문구의 말풍선을 띄운다.
- **R-4 `tests.md` · `03-log.md` · `registry.md` 에 U9a 기록이 없다(커밋에 같이).** `grep -n "U9a\|notice.test" tests.md` 0건, `registry.md` 에 `privacyNotice`·`NoticeModal`·`onNoticeRequired` 0건. 새 시험 17건(표 1줄씩 — 사용자 지시 2026-10-15), 고친 단언 1줄·준비 줄 8줄, 계획에 없이 정한 3가지(`auth.tsx` 수정과 사유 · 폼 밖 버튼 구조 · 뒤 화면 전체 `inert`), jsdom 한계, 목록 확장 2건(`auth.tsx`·`web/e2e/notice.spec.ts` — 이 리뷰 승인)을 적는다.
- **R-5 낡은 설명 3곳.** ① `AuthScreen.tsx:170` 주석 "가입 본문 = {username, nickname, password}" — 이제 네 키다. ② `auth.test.tsx:266` 시험 이름 "본문은 {username, nickname, password}" — 이름만 고치는 것은 단언 변경이 아니다(고치면 03-log 에 한 줄). ③ `AppShell.tsx:244` "동의 실패 때의 안내 문구는 계획에 없어 만들지 않는다" 는 UD-1 결정 뒤 맞춘다.

### [참고]

- N-1 `auth.tsx` 수정은 위반이 아니다(§4). 계획 228행은 `SignupIn` 을 `client.ts` 에 적었지만 실제 위치는 `types.ts` 이고 구현이 맞다. `client.ts` 에 더해진 것(`onNoticeRequired`·`postPrivacyNotice`·403 신호)은 목록 안 파일이다.
- N-2 모달은 `aria-modal="true"` 를 달았지만 포커스 가두기는 뒤 화면 `inert` 가 맡는다. 뒤 화면이 접근성 트리에서도 빠지는지는 Playwright 의 역할 조회로는 판정하지 못했다(B1 의 "로그아웃 버튼 수 1" 은 `inert` 를 반영하지 않는 조회다) — 키보드·클릭이 닿지 않는 것만 확인했다.
- N-3 `inert` 지원: Chrome 102·Safari 15.5·Firefox 112 부터다(내 지식 기준, 이 리뷰에서 직접 돌린 것은 Chromium 뿐). 지원하지 않는 브라우저에서도 서버 403 이 전송을 막는다(§4).
- N-4 탭이 둘일 때: 한 탭에서 동의하면 다른 탭의 모달은 버튼을 누를 때 204(행 변경 0 — U4 계약)로 닫힌다. 반대로 화면 상태는 동의인데 서버가 미동의면(판 번호가 올라간 배포 뒤 열려 있던 탭) 다음 전송의 403 이 모달을 연다.
- N-5 미동의 계정의 화면은 모달 뒤에서 기록·인물·브리핑 목록을 읽어 온다(읽기 `GET` — LLM 0). review-u4 N-4 의 범위와 같다.
- N-6 변이 2종이 통과한다. V8(상태 코드 검사 제거): 가입 422 `notice_required` 는 로그인 전이라 `prev.status === 'user'` 조건이 무시한다 — 지금은 해가 없다. V13(중복 클릭 막기 제거): 서버가 재호출에 행 변경 0 으로 답한다. 둘 다 결함이 아니고 시험을 더할지는 선택이다.
- N-7 문구 ④ 와 설계의 어긋남(CR-009 8.3 A3·B1)은 이미 사용자에게 보고돼 문구를 그대로 두기로 한 것이다 — 이 단위는 글자를 옮겼을 뿐이다.
- N-8 문구를 바꾸면 서버 판 번호를 같은 커밋에서 올린다는 규칙(계획 65행)은 `privacyNotice.ts` 머리 주석에 적혀 있다. 기계적으로 묶여 있지는 않다(계획이 한계로 적음).
- N-9 커밋 대상: `web/src/lib/privacyNotice.ts`·`web/src/__tests__/notice.test.tsx` 는 미추적이라 `git diff --stat` 에 나오지 않는다 — 명시 경로로 `git add` 한다. 작업 트리에 다른 단위의 변경이 같이 있다.

## 6. 결론

결과: 보류

- 통과한 것: Vitest 263 passed(기준선 246 + 17) · 타입 검사 · 린트 · 빌드 · 범위(`web/` 8파일, E2E·서비스 워커·의존성 변경 0) · **문구 ④⑤ 5개 문자열 글자 단위 일치** · 변이 14종 중 12종 검출 · 실제 Chromium 에서 "모달 뒤 화면에 클릭·키보드가 닿지 않고 `POST /chat`·`POST /answers` 0", "체크 없이 Enter 로 가입 0", "동의 뒤 떠 있던 칩에 그대로 답함" · 새 라우트 0 · `auth.test.tsx` 단언 변경 1줄.
- 보류 사유: **M-1**(수용 기준 "동의 전 호출 0" 의 저장소 안 증거가 속성 단언뿐 — E2E 1편 추가 + 시험 이름·주석 정정) · **UD-1**(동의 실패 안내) · **UD-2**(로그아웃 출구) 사용자 결정.
- 다음: 메인 세션이 UD-1·UD-2 를 사용자에게 한 번에 묻는다 → frontend-agent 가 M-1 + 결정 반영 + R-1·R-3·R-5(같은 파일) → R-4 문서 → verifier 2회차(E2E 가 `inert` 제거 변이에 실패하는지 직접 확인). R-2 는 U9b 로 넘긴다.

---

# 2회차 (2026-11-22 21:55)

검토자: verifier (fable) — 구현자(frontend-agent, sonnet)·계획 개정자(architect, opus)와 다른 모델·새 컨텍스트
대상: dev2 작업 트리의 U9a 미커밋 변경(기준 `de005a1`) — `web/` 11개 파일. 고친 7(`auth.test.tsx`·`client.ts`·`types.ts`·`auth.tsx`·`AuthScreen.tsx`·`BriefingScreen.tsx`·`ChatScreen.tsx`) + 새 4(`e2e/notice.spec.ts`·`__tests__/notice.test.tsx`·`components/NoticePanel.tsx`·`lib/privacyNotice.ts`). 같은 작업 트리의 `app/guard/`·`tests/test_guard_rules.py`(U2)는 대상이 아니다.
함께 판정한 것: `01-plan.md` U9a 개정(`de005a1`, architect — verifier 가 처음 본다).

결과(2회차): 보류 — 열린 [필수] 1(M2-1). 1회차 소견 M-1·R-1·R-2·R-3·R-5 는 닫혔다. 사용자 결정이 필요한 항목은 없다.

## 2-1. 본 것

- 계획: `01-plan.md` U9a 항목 전체(227~274행 — 방식 1~10·함께 처리·수용 기준·검증·변이 후보·이력) · 산출물 프론트 목록(45행) · 전수 확인 표 `web/src`·`web/e2e` 행(123행) · 개정 이력 "U9a 리뷰 1차 보류 뒤 사용자 결정 27·28 반영" 표(421~434행) · BZ-1 답(360행).
- 카드: `decisions/D20-sensitive-guard.md` 확정 문구 4·5(101~104행) · 결정 5·21(20·36행) · 보충 결정 27(131~132행)·28(136행)·29(137행) · "메인 세션 판단"(142행 — 작업 트리에만 있는 미커밋 줄) · `changes/CR-009.md` 1.2 표(43~44행)·8.2 ④⑤·8.3 B7·B8(472~473행)·사용자 27 행(166행) · CLAUDE.md 원칙 5·7.
- 코드: `git diff de005a1 -- web` 전부, 새 파일 4개 전부, `web/e2e/fixtures.ts`, `web/playwright.config.ts`, `web/public/sw.js`(리스너 4·`postMessage` 2), `app/auth/deps.py:55~67`·`app/api/routes.py:220·340·440`(`require_notice` 세 라우트).
- 구현자 증거: `evidence/20261122-21{08,09,15,16}-u9a-*.txt`(참고만 — 아래에서 전부 다시 실행).

## 2-2. 직접 실행한 명령과 결과

증거는 전부 `docs/wiki/packages/P9d-sensitive-guard/evidence/`. 저장소 파일은 이 문서와 증거 파일 말고는 고치지 않았다. 변이·탐침은 저장소 밖 사본(`<스크래치패드>/vu9a2/web` — `web/` 복사 + `node_modules` 심볼릭 링크)에서만 했고, 끝에 `diff -rq` 로 사본과 저장소가 같음을 확인했다.

| 무엇 | 명령 | 결과 | 증거 |
|---|---|---|---|
| **Vitest 전체** | `npm --prefix web exec -- vitest run --root web` | exit 0 · **278 passed (278)** — 구현자 수치와 같음 | `20261122-2140-verifier-u9a2-vitest.txt` |
| **E2E 전체** | `npm --prefix web run e2e` | exit 0 · **11 passed** = 기존 5(`auth` 1·`briefing` 1·`card` 2·`chat` 1) + `notice.spec.ts` 6((가)·(나)·(나-2)·(다)·(라)·(마)) | `…-2140-verifier-u9a2-e2e.txt` |
| 타입 검사 | `npm --prefix web run typecheck` | exit 0 | `…-2140-verifier-u9a2-typecheck.txt` |
| 린트 | `npm --prefix web run lint` | exit 0 · 오류 0 · 경고 22(1회차 21 + `src/auth.tsx` `only-export-components` 1 — `useNoticeRequired` 내보내기, 기존 `useAuth` 와 같은 종류) | `…-2140-verifier-u9a2-lint.txt` |
| 빌드 | `npm --prefix web run build` | exit 0 · `✓ built` | `…-2140-verifier-u9a2-build.txt` |
| 범위 | `git status --short web/ app/ tests/` · `git diff de005a1 --stat -- web/e2e web/src/__tests__ web/public web/package.json web/package-lock.json web/src/components/AppShell.tsx web/src/routes.ts web/src/App.tsx` · `git diff 5fc2b79 --stat -- web/src/components/AppShell.tsx` | `web/` 는 위 11개뿐 · 추적 파일 diff 는 `auth.test.tsx`(+11 −2) 하나 · `AppShell.tsx` 는 `de005a1`·`5fc2b79` 양쪽 대비 빈 출력 · `app/` 추적 파일 변경 0(미추적 `app/guard/`·`tests/test_guard_rules.py` 는 U2) | 이 표(명령 출력 인용) |
| 모달 흔적 | `grep -rnE 'inert\|aria-modal\|role="dialog"' web/src --include='*.tsx'` | 제품 코드에서는 `NoticePanel.tsx:2` 주석 한 줄("…inert 가 없고…")뿐, 나머지 5줄은 `notice.test.tsx` 의 부정 단언 | 이 표 |
| **문구 대조** | `python3 <스크래치패드>/vu9a2/compare_text.py` | §2-4 — 6개 문자열 전부 같음 | `…-2145-verifier-u9a2-text-compare.txt` |
| **변이 33종 + 대조군** | `python3 <스크래치패드>/vu9a2/run_muts.py` | §2-3 | `…-2141-verifier-u9a2-mutations.txt` |
| 잠금 변이 4종(타입 유지 꼴) | 같은 스크립트 `V-bx V-b1x V-cx V-c1x` | §2-3 | `…-2148-verifier-u9a2-mutations-lock.txt` |
| 호출 수 단언만 남긴 스펙으로 변이 | `COUNT_ONLY=1 … run_muts.py CTRL V-a V-bx V-cx` | §2-3 — 속성 단언 5줄을 지운 사본 스펙도 세 변이를 잡는다 | `…-2149-verifier-u9a2-mutations-countonly.txt` |
| **jsdom·Chromium 탐침** | `python3 <스크래치패드>/vu9a2/run_probe.py` | §2-3 A~I | `…-2151-verifier-u9a2-probes2.txt` |
| **좁은 화면 버튼 가시 비율** | 사본에서 `npx playwright test e2e/zz-shot.spec.ts --workers=1` | §2-3 A — M2-1 의 근거 | `…-2152-verifier-u9a2-narrow.txt` |

`…-2150-verifier-u9a2-probes.txt` 는 **무효**다 — 탐침 스펙이 `tsc -b` 에 걸려 미리보기 서버가 뜨지 않았고(Chromium 탐침 0건), jsdom 탐침은 콘솔 출력이 잡히지 않았다. 탐침 파일을 고쳐 `probes2` 로 다시 했다.

## 2-3. 변이·탐침 (저장소 무수정)

**변이.** 대조군 Vitest 278 passed · E2E 11 passed, 끝에 복원 · 사본과 저장소 차이 없음.

| 변이 | Vitest | E2E | 판정 |
|---|---|---|---|
| **V-a** 채팅 입력 잠금 전부 해제(`disabled` 2 + `send()` 가드) | 2 failed | **2 failed — (가)·(나)** | 잡힘 |
| V-a1 `disabled` 만 해제(가드 남김) | 1 failed | 1 failed — (가) | 잡힘 |
| V-a2 `send()` 가드만 제거 | 1 failed("처리 함수 가드…") | 11 passed | Vitest 가 잡음 |
| **V-bx** 칩 잠금 전부 해제(`disabled` + `pick()` 가드) | 3 failed | **1 failed — (가)** | 잡힘 |
| V-b1x 칩 `disabled` 만 해제 | 3 failed | 1 failed — (가) | 잡힘 |
| **V-b2** `pick()` 가드만 제거 | 278 passed | 11 passed | **안 잡힘** → R2-1 |
| **V-cx** "지금 브리핑" 잠금 전부 해제(`disabled` + `run()` 가드) | 2 failed | **1 failed — (다)** | 잡힘 |
| V-c1x "지금 브리핑" `disabled` 만 해제 | 2 failed | 1 failed — (다) | 잡힘 |
| **V-c2** `run()` 가드만 제거 | 278 passed | 11 passed | **안 잡힘** → R2-1 |
| **V-focus** 포커스를 제목이 아니라 동의 버튼으로 | 3 failed | **2 failed — (나)·(나-2)** | 잡힘 |
| V-nofocus 포커스를 옮기지 않음 | 2 failed | 2 failed — (나)·(나-2) | 잡힘 |
| V-cond 표시 조건 `=== true` → `!== false` | 8 failed | 3 failed(기존 `briefing`·`chat` E2E 포함) | 잡힘 |
| V-d 동의 실패 때 alert 없음 / V-d2 실패 문구를 다른 글자로 / V-d3 실패 때 안내 영역을 걷음 / V-d4 다시 눌러도 실패 줄 유지 | 각 1 failed | — | 잡힘 |
| V-dup 동의 중복 클릭 가드 제거 | 1 failed | — | 잡힘(1회차 N-6 V13 공백이 메워짐) |
| V-early 응답을 기다리지 않고 먼저 잠금 해제 | 2 failed | 11 passed | Vitest 가 잡음 |
| V-e `onSubmit` 체크 가드 제거(R-1) | 1 failed | — | 잡힘 |
| V-f1 `send()` 403 을 일반 실패로 / V-f1b 문장을 돌려주지 않음 / V-f1c 사용자 줄을 걷지 않음 | 각 1 failed | 각 1 failed — (나) | 잡힘 |
| V-f2 `pick()` 403 을 일반 실패로 / V-f3 `run()` 403 을 일반 실패로 | 각 1 failed | — | 잡힘 |
| V-sig 모든 403 이 잠금 / V-sig2 신호를 내지 않음 | 1 / 3 failed | — / 1 failed | 잡힘 |
| V-t1 문단 글자 하나 / V-t2 잠금 안내 글자 | 각 2 failed | 각 1 failed — (가) | 잡힘 |
| V-t3 버튼 글자 / V-t4 체크 문구 / V-t5 제목 글자 | 7 / 6 / 16 failed | — | 잡힘 |
| V-brief 브리핑 화면에도 안내 영역(결정 29 위반) | 2 failed | — | 잡힘 |
| V-keep 로그인·가입 응답의 `notice_required` 를 버림 | 1 failed | — | 잡힘 |

- 첫 실행의 V-b·V-b1·V-c·V-c1(`noticeLocked` 를 지우는 꼴)은 **E2E 판정으로 세지 않는다** — 쓰이지 않는 prop 때문에 `tsc -b` 가 빌드를 막아 미리보기 서버가 뜨지 않았다(`Process from config.webServer was not able to start. Exit code: 2`). 시험이 잡은 것이 아니므로 타입이 맞는 꼴(`noticeLocked && false`)로 다시 돌린 것이 위 V-bx·V-b1x·V-cx·V-c1x 다.
- **호출 수 단언이 공허하지 않은가(M-1 의 핵심)**: 사본 `notice.spec.ts` 에서 `toBeDisabled()` 5줄을 지워 속성 단언을 없앤 뒤에도 V-a 는 (가)·(나), V-bx 는 (가), V-cx 는 (다)가 실패한다. 즉 E2E 가 변이를 잡는 것은 속성이 아니라 "가짜 응답을 정상으로 넣어 두고 센 호출 수" 다.

**탐침.**

| # | 환경 | 한 일 | 관찰 |
|---|---|---|---|
| **A** | Chromium | `/auth/me` `notice_required:true`, 기록 6줄. 화면 크기별로 동의 버튼이 스크롤 없이 보이는 비율(IntersectionObserver)과 `toBeInViewport({ratio:1})` | **390×844: 전부 보임 · 390×664: 0.83 · 375×667: 0.32 · 360×640: 0 · 320×568: 0**(가로 844×390 도 버튼 아래쪽이 영역에 잘린다 — 버튼 282~318, 영역 아래끝 296). 360×640 화면 캡처에서 안내 영역은 "동의하기 전에는 대화를 보낼 수 없어요." 에서 깔끔하게 끝나 보이고 **버튼도 스크롤 표시도 없다**. 영역 안을 스크롤하면 누를 수 있다(네 크기 모두 동의 POST 1) → **M2-1** |
| B | Chromium | 제목에서 Tab 10회, 접근성 트리 | 정지 지점: 제목 → `동의하고 계속하기` → `BODY` → `채팅`·`인물`·`브리핑`·`AI 연결`·`로그아웃` → 다시 버튼. 잠긴 입력 칸·칩은 건너뛴다. 영역 = `region "대화 전송 안내"` 안에 `heading`(2수준)·문단 2·버튼 1. 제목에 프로그램 포커스가 가면 `:focus-visible` 참·`outline: solid 2px`(첫 그림 때도 같음) |
| C | Chromium | 동의(마우스 / Tab→Enter) 직후 `document.activeElement` | 둘 다 **`BODY`** — 키보드로 동의한 뒤 그대로 타이핑하면 입력 칸 값 `""` → R2-2 |
| D | Chromium | 전송 → 응답 대기 중 새 글자 입력 → 늦은 403 | 403 전 입력 칸 `둘째 문장을 치는 중` → 403 뒤 `첫 문장`(새로 친 글자가 덮임) → R2-3 |
| E | Chromium | 칩 답 403 → 동의 → 같은 칩 다시 | 403 뒤 칩 비활성·alert 0·포커스 제목 → 동의 뒤 칩 활성 → 다시 누르면 `POST /answers/3` 2번째가 나가 답이 보임(D18 "떠 있던 칩에 그대로 답할 수 있다") |
| F | Chromium | 잠긴 계정 로그아웃 → `notice_required` 없는 다른 계정 로그인 → 새로 고침 | 안내 영역 0·입력 칸 활성, 새로 고침 뒤에도 0 — 잠금 상태가 계정을 넘어 남지 않는다 |
| G | Chromium | A 계정의 전송 응답(403)을 2.5초 늦추고 그 사이 로그아웃 → B 로그인 | B 로그인 직후 안내 영역 0 → A 의 늦은 403 뒤 **1** → N2-2 |
| H | Chromium | 동의 응답을 0.6초 늦추고 버튼 3연타, 첫 응답 500 | 요청 1회 · `role="alert"` = `요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.` · alert 가 좌표상 버튼 위 · 다시 누른 직후 alert 0 · 최종 요청 2회 뒤 안내 영역 걷힘 |
| I | Chromium 390×844 | 브리핑 화면 "지금 브리핑" → 403 → 서랍으로 채팅 이동 → 서랍에서 로그아웃 | 403 뒤 버튼 비활성·글자 `지금 브리핑`·alert 0·안내 영역 0(결정 29) → 채팅으로 가면 안내 영역이 보이고 포커스 제목 → 서랍 로그아웃 `POST /api/auth/logout` 1 |
| J | jsdom | 잠긴(disabled) 칩·"지금 브리핑" 버튼에 `fireEvent.click`, 이어서 React 가 DOM 노드에 붙인 `__reactProps$…`.onClick 을 직접 호출 | 무변이: 둘 다 POST 0 / 0. **V-b2+V-c2: `fireEvent.click` 뒤 POST 0, React onClick 직접 호출 뒤 POST 1** → R2-1 |

Chromium: Playwright 번들(1회차와 같은 설치). Safari·Firefox 는 돌려 보지 않았다. 화면 캡처는 스크래치패드(`vu9a2/shots/`)에만 있고 저장소에는 좌표·비율 출력만 남겼다.

## 2-4. 판정 근거 — 항목별

**1회차 소견 닫힘 여부**

| 소견 | 판정 | 근거 |
|---|---|---|
| **M-1** "동의 전 전송 0" 을 실제 브라우저 시험이 판정하는가 | **닫힘** | `web/e2e/notice.spec.ts` (가)·(나)·(다)가 막는 라우트를 가짜 표에 **정상 응답으로** 넣고(`CHAT_OK`·`ANSWER_OK`·`RUN_OK`, 64~65·160행) 강제 클릭·실제 키 입력 뒤 300ms 기다려 호출 수를 센다(96~97·135·169행). V-a·V-bx·V-cx 에서 각각 실패하고, 속성 단언을 지운 사본 스펙에서도 실패한다(§2-3). Vitest 쪽 공허한 단언(옛 181~194행)은 사라졌고 파일 머리 주석·`describe` 이름이 "jsdom 이 보장하는 범위: 속성과 처리 함수 가드" 로 범위를 제한한다(`notice.test.tsx:5~7·270`) |
| R-1 체크 없이 submit 이벤트로 가입 0 | 닫힘 | `AuthScreen.tsx:163` `if (isSignup && !agreed) return` · `notice.test.tsx:143~154`(체크 없이 0, 체크 뒤 같은 이벤트로 1 — 양쪽을 다 본다) · V-e 1 failed |
| R-2 403 `notice_required` 를 일반 실패와 가름 | 닫힘 | `ChatScreen.tsx` `send()`·`pick()`, `BriefingScreen.tsx` `run()` 세 갈래. 일반 실패 문구 0·alert 0·사용자 줄 걷음·입력 칸 복원·`POST /chat` 1 그대로(자동 재전송 0)를 E2E (나) 115~136행과 Vitest 445~495행이 단언. V-f1·f1b·f1c·f2·f3 전부 잡힘. 동의 뒤에도 `POST /chat` 0(E2E (마) 228행 · Vitest 382행) |
| R-3 접근성 | 닫힘(남은 것은 R2-2) | 영역 `aria-labelledby`·`aria-describedby`(`NoticePanel.tsx:44~45`) · 나타날 때 포커스 → 제목(D20 142행, V-focus·V-nofocus 잡힘) · 잠긴 입력 칸 `aria-describedby` = 잠금 안내(`ChatScreen.tsx:332`, Vitest 277~279행) · 가입 체크 `aria-required="true"`·네이티브 `required` 없음(Vitest 115~120행) |
| R-4 tests.md·03-log·registry | **열림(커밋 조건)** | `grep -n "U9a\|notice.test" tests.md` · `grep -n "privacyNotice\|NoticePanel\|useNoticeRequired\|onNoticeRequired\|postPrivacyNotice" registry.md` · `grep -n "U9a" 03-log.md` 모두 U9a 기록 0건. 계획 "함께 처리 ⑤" 가 "커밋 때" 로 정했으므로 지금 없는 것은 위반이 아니다 — 커밋에 함께 들어가야 한다(R2-4) |
| R-5 낡은 설명 | 닫힘 | `AuthScreen.tsx:172` 주석 네 키 · `auth.test.tsx:266` 시험 이름 네 키 · `client.ts:75` "같은 안내 영역" · `NoticePanel.tsx:3` 에 결정 28. `grep -rn 모달 web/src` 는 "모달이 아니다" 두 줄뿐 |
| UD-1·UD-2 | 닫힘 | 사용자 결정 28·27(D20 131~136행)로 반영 |

**문구(④⑤ + 결정 28)** — D20 카드 101~102·136행에서 따옴표·대괄호 안 문자열을 뽑아 구현 리터럴·두 시험 파일의 리터럴과 글자 단위로 비교했다. 문단 301자·체크 20자·제목 8자·잠금 안내 22자·버튼 9자·실패 문구 31자 **전부 같음**(NFC, 숨은 문자 0). `privacyNotice.ts` 의 한글 리터럴은 5개이고 카드에 없는 것 0. 실패 문구는 새 리터럴이 아니라 `AUTH_NOTICE.failed` import(`NoticePanel.tsx:10·65`)이고 그 값이 카드 136행 인용과 같다. **제품 코드에 더해진 줄 가운데 주석이 아닌 곳의 한글은 0** — 화면에 새로 생긴 글자는 5개 + 기존 실패 문구가 전부다(`aria-label` 추가 0). `notice.test.tsx`·`notice.spec.ts` 는 `@/lib/privacyNotice` 를 import 하지 않고 리터럴로 단언한다(체크 문구는 Vitest 에만 — 가입 화면 E2E 는 계획에 없다). `BRIEFING_FORBIDDEN_EXPRESSIONS` 14개 중 걸리는 것 0. 감정·평가·조언 표현 없음(원칙7 "가드 문구에 감정·평가·조언 표현을 쓰지 않는다").

**잠긴 자리·열린 자리** — 잠금 값 `noticeLocked` 를 읽는 곳은 `ChatScreen.tsx`(입력 칸·보내기·`send()`·칩 `locked`·`pick()`)와 `BriefingScreen.tsx`("지금 브리핑" `disabled`·`run()`) 뿐이고, 서버가 `require_notice` 로 막는 세 라우트(`app/api/routes.py:220·340·440`)와 1:1 이다(D20 132행 "잠기는 자리는 서버가 403 `notice_required` 로 막는 세 라우트의 화면 자리"). `client.ts` 의 쓰기 호출 10개(`grep -n "method: '"`: `/chat`·`/answers/{id}`·`/briefings/run`·`/push/subscriptions`·`/auth/signup`·`/auth/login`·`/auth/privacy-notice`·`/auth/logout`·`/auth/mcp-token` POST·DELETE)는 계획 방식 3·4 의 두 표 + 로그인 전 호출 + 동의 자체와 정확히 같다 — 잠금 상태에서 LLM 호출·푸시 발송으로 이어지는 다른 길은 없다(서버 쪽 근거는 `review-u4.md` 74행: 세 라우트 밖에는 `get_proposer`·`get_judge`·`get_embedder`·`get_notifier` 의존이 없다). 열린 자리: `AppShell.tsx` diff 0(사이드바 이동·최근 인물·"AI 연결"·로그아웃·배너·알림 클릭 이동 그대로), `PushSubscribe`·`ConnectScreen`·`PersonCardScreen` diff 0. 실제 브라우저에서 인물 카드 열림·"AI 연결" 이동·로그아웃(E2E (라)), 390px 서랍 로그아웃(탐침 I)을 확인했다. 서비스 워커는 `postMessage` 2종(배너·해시 이동)만 보내고 E2E 는 워커를 막고 돈다(`playwright.config.ts` `serviceWorkers: 'block'`) — 알림 클릭 이동은 해시 이동뿐이라 잠금과 무관하다.

**동작의 빈틈** — 중복 클릭 1회(Vitest 385~399행, V-dup, 탐침 H) · 동의 뒤 미답 칩 재활성(Vitest 401~412행, 탐침 E) · 여러 탭: 다른 탭에서 이미 동의했으면 이 탭의 버튼은 204 로 닫히고, 판 번호가 오른 뒤 열려 있던 탭은 다음 전송의 403 이 잠근다(E2E (나)) · 다른 계정 로그인(탐침 F) · 새로 고침은 `/auth/me` 가 원천(E2E (마)의 `/auth/me` 가 동의 여부를 따라 답함) · `notice_required` 필드 없는 옛 응답(Vitest 229~240행, `fixtures.ts` 기본 응답을 쓰는 기존 E2E 5건 통과, V-cond 잡힘). 남은 것은 M2-1·R2-2·R2-3·N2-2.

**구현자가 계획에 없이 정한 것**

| 정한 것 | 판정 |
|---|---|
| `isNoticeRequiredError`(`client.ts:79`) | 받아들임 — 계획 방식 8 의 조건(`status === 403 && code === 'notice_required'`)을 세 화면 자리가 같이 쓰는 한 줄 함수. 목록 안 파일. registry 에 올린다(R2-4) |
| 안내 영역 `max-h-[50dvh] overflow-y-auto`(`NoticePanel.tsx:47`) | **받아들이지 않음 → M2-1** |
| 중복 클릭 가드 `useRef`(`NoticePanel.tsx:18·28`) | 받아들임 — 계획 방식 6 "요청 중 다시 눌러도 1회" 의 구현. 요청 중 버튼에 표시가 없는 것은 N2-3 |
| `useNoticeRequired()` 가 공급자 밖에서 `false` | 계획에 있다(방식 2 "공급자 밖이면 `false`") — 임의 결정이 아니다. `chat.test.tsx`·`briefing.test.tsx` diff 0 이 그 결과 |
| 포커스를 제목으로(`tabIndex={-1}` + `focus-visible` 외곽선) | D20 142행 그대로. 실제 브라우저에서 외곽선이 보인다(탐침 B·C) |
| `NoticePanel`(컴포넌트)이 `@/screens/AuthScreen` 에서 `AUTH_NOTICE` 를 import | 계획 방식 7 이 "상수를 import, 새 리터럴 0" 으로 정한 것. 컴포넌트 → 화면 방향의 의존이 하나 생긴다(순환은 아님 — 빌드 통과) → N2-4 |

**범위** — `chat.test.tsx`·`briefing.test.tsx`·기존 E2E 4파일·`fixtures.ts` diff 0. `auth.test.tsx` 변경(+11 −2) = import 1줄 + 고지 체크 클릭 8줄(가입을 제출하는 시험 8개) + 시험 이름 1줄 + 가입 본문 단언 1줄. `expect` 가 바뀐 줄은 본문 등식 하나 — 계획 229행 "단언 변경은 272행 가입 본문 하나, 준비 줄은 가입을 제출하는 시험 전부에 고지 체크 클릭 한 줄 … 266행 시험 이름만 네 키로 고치는 것은 단언 변경이 아니다" 와 같다. 새 라우트 0(`routes.ts`·`App.tsx` diff 0), 채팅방 목록 0(원칙5·7).

**계획 U9a 개정(`de005a1`) 자체** — 카드·사용자 결정과 **맞는다**, 다만 고칠 문장 3곳이 있다(계획은 architect 몫 — 구현을 막지 않는다).
- 맞는 것: 방식 3 의 잠금 3곳 = D20 132행·CR-009 43~44·166행. 방식 4 의 여는 자리 = D20 132행 "인물·브리핑 읽기·'AI 연결'·알림 받기·로그아웃·사이드바 이동은 열려 있다". 방식 5 의 놓이는 자리·구성 = D20 103행 "채팅 화면 안, 대화 목록과 입력 칸 사이 … 구성 요소는 위 넷 그대로(닫기 버튼 없음)". 방식 7 = D20 104·136행. 브리핑 화면 = 결정 29(137행). 서버 계약 무변경. 기계 검증 `verify-plan.sh` FAIL=0(`20261122-2032-verify-plan-u9a-rev.txt`).
- **P-1** 방식 9 ② "동의 버튼으로 포커스를 옮긴다" 와 수용 기준 E2E (나) "포커스가 동의 버튼" 은 D20 142행("포커스는 동의 버튼이 아니라 제목 요소 … 01-plan U9a 의 '동의 버튼으로 포커스' 문장보다 이 줄이 우선한다")과 어긋난 채 남아 있다. 구현·시험은 카드를 따랐고 그 판단은 타당하다 — 문장을 보내며 누른 Enter 가 동의 기록으로 이어지지 않아야 "필수 동의" 가 사용자가 고른 것이 된다(V-focus 에서 E2E (나)·(나-2)가 `privacy-notice` 호출로 실패하는 것이 그 위험의 실증). **그 카드 줄은 아직 미커밋이다** — U9a 커밋과 같이 또는 먼저 들어가야 코드의 근거가 저장소에 있다.
- **P-2** 수용 기준 Vitest 줄 "잠금 자리 3곳의 `disabled` 속성·처리 함수 가드(`fireEvent` 로 처리기를 직접 불러도 호출 0)" 는 세 자리 중 두 자리에서 기계적으로 판정할 수 없다(R2-1).
- **P-3** 방식 5 "좁은 화면(390px 너비)에서도 버튼이 화면 안에 보이게" 는 수용 기준·판정 명령에 대응하는 줄이 없다 — 그래서 구현이 어긋나도 어떤 시험도 걸리지 않았다(M2-1).
- 그 밖: 방식 5 끝의 "BZ-1 답이 (b) 면…" 은 결정 29 로 닫힌 뒤 남은 문장이다(해 없음).

## 2-5. 소견

### [필수]

- **M2-1 좁은 화면에서 동의 버튼이 스크롤 없이 보이지 않는다(`web/src/components/NoticePanel.tsx:47` `max-h-[50dvh] … overflow-y-auto`).** 영역 전체가 스크롤 상자라 내용이 높이를 넘으면 맨 아래의 버튼이 먼저 잘린다. 실측(§2-3 A, `…-2152-verifier-u9a2-narrow.txt`): 버튼이 보이는 비율 390×664 0.83 · 375×667 0.32 · **360×640 0 · 320×568 0**. 360×640 에서는 안내가 잠금 문장에서 끝난 것처럼 보이고 버튼·스크롤 표시가 없다 — 입력 칸은 잠겨 있고 잠금을 푸는 유일한 조작이 화면에 없다. 계획 방식 5 "좁은 화면(390px 너비)에서도 **버튼이 화면 안에 보이게** 영역 안 스크롤" 과 어긋나고(390 너비에서도 높이 664 면 버튼 아래가 잘린다), 저장소 안 어느 시험도 이 문장을 판정하지 않는다(E2E 는 1280×800 고정 — `notice.spec.ts:57`). 문구·구성 요소·잠금 계약은 그대로 두고 배치만 고치면 된다. 고칠 자리 두 곳:
  1. `NoticePanel.tsx` — 스크롤을 영역 전체가 아니라 **문단 쪽**에 두고 제목·잠금 안내·(실패 줄)·버튼은 스크롤 밖에 고정한다(예: 영역은 `flex-col` + 높이 상한, 문단만 `min-h-0 overflow-y-auto`). 스크롤 상자가 된 요소는 키보드로도 넘길 수 있어야 한다.
  2. `web/e2e/notice.spec.ts` — 좁은 화면 시험 1건: 최소 390×664 와 360×640 에서 `/auth/me` `notice_required:true` → 동의 버튼 `toBeInViewport({ ratio: 1 })`(스크롤 조작 없이) + 그대로 눌러 `POST /api/auth/privacy-notice` 1. 변이 확인: 지금의 클래스로 되돌리면 이 시험이 실패해야 한다(내 사본에서 지금 구현은 `toBeInViewport(ratio 1)=false`).

### [권고]

- **R2-1 `pick()`·`run()` 맨 앞 가드는 어떤 시험으로도 관측되지 않는다(V-b2·V-c2 안 잡힘) — [필수]로 보지 않는다. 한계로 기록한다.** 탐침 J: 비활성 버튼에는 `fireEvent.click` 을 해도 React 가 처리기를 부르지 않는다(무변이·변이 모두 POST 0). 가드가 관측되는 길은 React 내부 키(`__reactProps$…`)에서 `onClick` 을 꺼내 직접 부르는 것뿐이고(변이에서 POST 1), 공개 API 가 아니라 시험에 쓰라고 하지 않는다. `send()` 가드는 다르다 — 키보드 처리기는 비활성 입력 칸에서도 `fireEvent` 로 불리므로 Vitest 가 잡는다(V-a2). 수용 기준의 구속력 있는 줄("사용자 조작으로 실제 전송이 나가지 않는다" — E2E)은 세 자리 모두 성립하고(V-a·V-bx·V-cx), 가드만 빠져도 `disabled` 와 서버 403 두 겹이 남는다. 가드는 지우지 말고 둔다(속성 한 줄이 리팩터링에서 빠질 때의 방어). 할 일: `03-log.md`·`tests.md` 에 "칩·'지금 브리핑' 의 처리 함수 가드는 시험으로 관측 불가 — 변이 V-b2·V-c2 통과, 근거 탐침 J" 한 줄, 계획 수용 기준 문장은 다음 계획 개정 때 architect 가 "처리 함수 가드는 채팅 입력(키보드 처리기)만 Vitest 로 판정" 으로 고친다(P-2).
- **R2-2 동의 직후 포커스가 `BODY` 로 떨어진다(`NoticePanel.tsx:33` — 탐침 C).** 버튼이 영역과 함께 사라지기 때문이다. 키보드로 동의한 사용자가 그대로 타이핑하면 아무 데도 들어가지 않고, 화면 낭독기는 위치를 잃는다. 1회차 R-3 이 막으려던 것("포커스가 `BODY` 로 떨어지지 않게")과 같은 종류다. 동의 성공 뒤 채팅 입력 칸으로 포커스를 옮긴다(자동 전송은 없다 — 포커스만). M2-1 재작업 때 같이.
- **R2-3 전송 응답을 기다리는 사이 새로 친 글자가 403 뒤 덮인다(`ChatScreen.tsx:229` `setDraft(text)` — 탐침 D).** 판 번호가 오른 뒤 열려 있던 탭에서만 생기는 좁은 경우다. 입력 칸이 비어 있을 때만 되돌리거나, 되돌린 문장 뒤에 새 글자를 잇는다. 같이 고치면 Vitest 1건.
- **R2-4 커밋에 함께 들어가야 하는 문서(1회차 R-4 — 아직 0건).** `tests.md`(새 시험 1건 = 표 1줄: `notice.test.tsx` 32건(`it.each` 2건 포함)·`notice.spec.ts` 6건 + M2-1 로 더하는 것, `auth.test.tsx` 준비 줄 8·이름 1·단언 1) · `03-log.md`(계획 밖에서 정한 것: `isNoticeRequiredError`·영역 스크롤 방식·`useRef` 가드·포커스 제목(D20 142행) / jsdom 한계와 R2-1 / 목록 확장 2건) · `registry.md`(`privacyNotice`·`NoticePanel`·`NOTICE_LOCK_ID`·`useNoticeRequired`·`onNoticeRequired`·`isNoticeRequiredError`·`postPrivacyNotice`). 그리고 **D20 142행("메인 세션 판단")이 든 카드 변경이 같은 커밋 또는 그 앞 커밋에 있어야 한다**(P-1) — 지금 D20 의 미커밋 diff 에는 U2 의 결정 30~33 도 같이 들어 있으니 커밋을 나눌 때 그 줄이 빠지지 않게 한다.
- **R2-5 계획 문장 3곳(architect — 구현을 막지 않는다).** P-1 방식 9 ②·수용 기준 E2E (나)의 "동의 버튼" → "제목 요소(D20 보충)" · P-2 Vitest 가드 문장 · P-3 좁은 화면을 수용 기준 E2E 에 한 줄.

### [참고]

- N2-1 린트 경고가 1 늘었다(21 → 22, `src/auth.tsx` `react(only-export-components)` — `useNoticeRequired`). 같은 파일의 `useAuth` 와 같은 종류이고 exit 0 이다.
- N2-2 앞 계정의 늦은 403 이 다음 계정을 잠근다(탐침 G) — `onNoticeRequired` 구독이 어느 계정의 요청이었는지 가리지 않는다. 실제 403 은 서버가 루프 전에 바로 내므로 로그아웃·재로그인이 그 사이에 끼기 어렵고, 생겨도 동의 버튼 한 번(서버 204, 행 변경 0)이나 새로 고침으로 풀린다. 전송은 어느 경우에도 늘지 않는다(잠그는 쪽으로만 틀린다).
- N2-3 동의 요청 중 버튼에 표시가 없다(중복은 `useRef` 가 막는다 — 탐침 H). 카드 ⑤ 가 구성 요소를 고정했으므로 글자를 더하지 않는 범위(`disabled`·`aria-busy`)에서만 선택 사항이다.
- N2-4 `NoticePanel` 이 화면 파일(`AuthScreen.tsx`)에서 상수를 가져온다. 계획이 정한 재사용이고 순환은 없다. 실패 문구 상수를 공용 자리로 옮길지는 뒤 단위에서 정할 일이다.
- N2-5 브리핑 화면에서 403 을 받으면 버튼이 말없이 비활성이 된다(탐침 I — 포커스 `BODY`, 안내 0). 결정 29 "알리지 않는다" 그대로다.
- N2-6 E2E 가 덮지 않는 것(Vitest 만 판정): 동의 실패 안내·중복 클릭·미답 칩 재활성·응답 전에 잠금을 푸는 변이(V-early). 실제 Chromium 에서는 탐침 E·H 로 한 번 확인했다. 계획의 E2E 목록 (가)~(마)에 없는 항목이라 요구하지 않는다.
- N2-7 `notice.spec.ts` 의 (나)는 계획 문장("포커스를 옮기지 않고 다시 입력·Enter")과 순서가 다르다 — 포커스가 제목에 있는 채 Enter 를 먼저 누르고(동의 0), 그다음 잠긴 입력 칸을 강제로 눌러 입력한다. 포커스가 제목으로 옮겨 가는 지금 설계에서는 이쪽이 더 엄격하다.
- N2-8 커밋 대상: 새 파일 4개는 미추적이라 `git diff --stat` 에 나오지 않는다 — 명시 경로로 `git add` 한다. `web/dist`·`web/test-results` 는 `.gitignore` 안이다.

## 2-6. 결론

결과: 보류

- 통과한 것: Vitest 278 passed · E2E 11 passed · 타입 검사 · 린트(오류 0) · 빌드 · 범위(`web/` 11파일, `AppShell.tsx`·기존 시험·E2E 픽스처·서비스 워커·의존성 diff 0, `app/` 추적 변경 0) · **문구 6개 문자열 글자 단위 일치, 화면에 새로 생긴 글자 = 카드의 5개뿐** · 변이 33종 중 31종 검출(잠금 4종은 타입이 맞는 꼴로 다시 돌린 결과 기준. 안 잡힌 2종은 R2-1 — 관측 불가한 둘째 겹) · **핵심 계약 변이: 잠금 한 자리를 풀면 E2E 가 실패(V-a·V-bx·V-cx, 속성 단언 없이도), 포커스를 동의 버튼으로 되돌리면 "Enter 로 동의가 나가지 않는다" E2E (나)·(나-2)와 Vitest 3건이 실패** · 1회차 M-1·R-1·R-2·R-3·R-5 닫힘 · 계획 U9a 개정은 결정 27·28·29 와 맞음.
- 보류 사유: **M2-1** — 360×640·320×568 에서 동의 버튼이 스크롤 없이 0%, 375×667 에서 32% 만 보인다. 계획 방식 5 의 "버튼이 화면 안에 보이게" 를 만족하지 못하고 그것을 판정하는 시험이 없다.
- 다음: frontend-agent 가 M2-1(배치 + 좁은 화면 E2E 1건) + R2-2·R2-3(같은 파일) → R2-4 문서 → verifier 3회차는 M2-1 의 시험과 그 변이(지금 클래스로 되돌리기)만 다시 보면 된다. 사용자에게 물을 것은 없다.

---

# 3회차 (2026-11-22 22:10) — 이 단위의 마지막 리뷰

검토자: verifier (fable) — 구현자(frontend-agent, sonnet)와 다른 모델·새 컨텍스트
대상: dev2 작업 트리의 U9a 미커밋 변경(기준 `de005a1`) — 2회차와 같은 `web/` 11개 파일. 2회차 뒤 바뀐 것은 `NoticePanel.tsx`(스크롤을 문단에만 · 문단 `tabIndex={0}`) · `ChatScreen.tsx`(잠금이 풀릴 때 입력 칸 포커스 147~152행 · 403 뒤 빈 입력 칸일 때만 복원 236행) · `e2e/notice.spec.ts`((바) 3건) · `__tests__/notice.test.tsx`(R2-2·R2-3 2건).

결과(3회차): 통과 — 열린 [필수] 0. M2-1·R2-2·R2-3 닫힘. 새로 나온 것은 [권고] 2(R3-1 가로 방향에서 고지 문단이 접힘 · R3-2 키보드 동의의 Enter 가 복원된 문장 전송으로 이어짐) — 둘 다 커밋 때 한계로 적고 완성 확인 때 사용자에게 알린다.

## 3-1. 직접 실행한 명령과 결과

증거는 전부 `docs/wiki/packages/P9d-sensitive-guard/evidence/`. 저장소 파일은 이 문서와 증거 파일 말고는 고치지 않았다. 변이·탐침은 저장소 밖 사본(`<스크래치패드>/vu9a3v/web` — `web/` 복사 + `node_modules` 심볼릭 링크)에서만 했고, 두 번 모두 끝에 `diff -rq` 로 "사본과 저장소의 차이: 없음" 을 확인했다.

| 무엇 | 명령 | 결과 | 증거 |
|---|---|---|---|
| **Vitest 전체** | `npm --prefix web exec -- vitest run --root web` | exit 0 · **280 passed (280)** · 파일 13 — 구현자 수치와 같음(2회차 278 + 2) | `20261122-2201-verifier-u9a3-vitest.txt` |
| **E2E 전체** | `npm --prefix web run e2e` | exit 0 · **14 passed** = 기존 5 + `notice.spec.ts` 9((가)·(나)·(나-2)·(다)·(라)·(바)×3·(마)) | `…-2201-verifier-u9a3-e2e.txt` |
| 타입 검사 | `npm --prefix web run typecheck` | exit 0 | `…-2201-verifier-u9a3-typecheck.txt` |
| 린트 | `npm --prefix web run lint` | exit 0 · 오류 0(경고는 2회차와 같은 종류) | `…-2201-verifier-u9a3-lint.txt` |
| 빌드 | `npm --prefix web run build` | exit 0 · `✓ built` | `…-2201-verifier-u9a3-build.txt` |
| 범위 | `git status --short web/` · `git diff de005a1 --stat -- web/e2e web/src/__tests__ web/public web/package.json web/package-lock.json web/src/components/AppShell.tsx web/src/routes.ts web/src/App.tsx web/playwright.config.ts` | `web/` 는 2회차와 같은 11개(고친 7 + 새 4) · 추적 파일 diff 는 `auth.test.tsx`(+11 −2) 하나 — `AppShell.tsx`·`chat.test.tsx`·`briefing.test.tsx`·기존 E2E 4파일·`fixtures.ts`·`playwright.config.ts`·의존성 diff 0 | 이 표(명령 출력 인용) |
| **Chromium 탐침 41건** | `python3 <스크래치패드>/vu9a3v/run_probe.py` | §3-2 A~D · 41 passed | `…-2203-verifier-u9a3-probes.txt` |
| **변이 9종 + 대조군** | `python3 <스크래치패드>/vu9a3v/run_muts.py` | §3-3 | `…-2205-verifier-u9a3-mutations.txt` |

## 3-2. 실측·탐침 (저장소 무수정, Chromium)

**A. 동의 버튼이 스크롤 없이 보이는 비율** — 2회차와 같은 방법(`/auth/me` `notice_required:true`, IntersectionObserver 비율 + `toBeInViewport({ratio:1})`). 추가로 버튼 중심점의 맨 위 요소가 버튼인지(`elementFromPoint` — 다른 요소에 덮이지 않았는지), 그대로(스크롤 조작 없이) 눌러 동의 POST 가 1 나가는지를 봤다. 네 상황: 빈 기록 / 기록 40줄 / 동의 실패 줄(alert)이 떠 있음 / 기록 40줄 + 실패 줄 + 채팅 화면 알림 줄. **36개 조합 전부 비율 1 · `toBeInViewport(ratio 1)` 참 · 맨 위 요소 = 버튼 · 눌러서 동의 POST +1.**

| 화면 | 2회차 버튼 비율 | **3회차 버튼 비율**(네 상황 모두) | 문단이 보이는 높이 / 전체 (줄 수) — 실패 줄 없음 → 있음 | 문단을 끝까지 넘길 수 있나 | 대화 목록 높이 — 최소(알림까지 뜬 경우) |
|---|---|---|---|---|---|
| 390×844 | 1 | **1** | 200/200 (10줄, 스크롤 불필요) → 200/200 | — | 340 → 280 |
| 390×664 | 0.83 | **1** | 178/200 (8.9줄) → 146/200 (7.3줄) | 예 | 182 → 154 |
| 375×667 | 0.32 | **1** | 180/220 (9줄) → 128/220 (6.4줄) | 예 | 184 → 156 |
| 360×640 | 0 | **1** | 166/220 (8.3줄) → 114/220 (5.7줄) | 예 | 170 → 142 |
| 320×568 | 0 | **1** | 130/260 (6.5줄) → 78/260 (3.9줄) | 예 | 134 → 106 |
| 1280×800 | 1 | **1** | 80/80 (4줄) | — | 448 → 388 |
| **가로 844×390** | 잘림 | **1** | **41/80 (2.1줄) → 9/80 (0.5줄)** | 예(높이가 남아 있을 때) | 45 → 17 |
| **가로 640×360** | (안 봄) | **1** | **26/120 (1.3줄) → 0/120 (0줄)** | 프로그램으로는 넘어가나 보이는 높이 0 | 30 → 16 |
| **가로 568×320** | (안 봄) | **1** | **6/140 (0.3줄) → 0/140 (0줄)** | 위와 같음 | 16 |

- 세로 방향 다섯 크기: 버튼·제목·잠금 안내·실패 줄이 스크롤 밖에 고정돼 항상 보이고, 문단은 3.9줄 이상 보이며 끝까지 넘어간다(`scrollTop + clientHeight = scrollHeight`). 대화 목록은 가장 좁은 320×568 + 알림 두 줄에서도 106px 남고 맨 위까지 넘길 수 있다(기록 40줄: `scrollTop` 2774 → 0). 문서·`main` 은 스크롤되지 않는다(버튼 위치가 움직이지 않는다).
- **가로 방향(높이 390 이하): 버튼은 보이지만 고지 문단이 0~2줄로 접힌다 → R3-1.** 568×320 + 실패 줄에서는 버튼이 영역 테두리 밖으로 9px 넘친다(버튼 205~241, 영역 아래끝 232 — 덮이지 않고 눌린다).

**B. Tab 순서·문단 키 입력(360×640).** 정지 지점: 제목(`H2`) → **문단(`P#notice-panel-paragraph`)** → `동의하고 계속하기` → `BODY` → 사이드바(2회차와 같음). 버튼에서 Shift+Tab → 문단. 포커스가 문단에 있을 때 Enter·Space 뒤 **동의 POST 0**, Space 는 문단을 넘긴다(`scrollTop` 0 → 54 = 끝). 문단 포커스 표시: 브라우저 기본 외곽선(`:focus-visible` 참). 접근성 트리는 2회차와 같다(`region "대화 전송 안내"` 안 `heading`·`paragraph` 2·`button` 1 — 문단에 새 역할·이름 0). 1280×800 처럼 스크롤이 필요 없는 크기에서도 문단은 Tab 정지 지점이다(N3-1).

**C. 동의 뒤 포커스.**

| 경로 | 관찰 |
|---|---|
| 마우스로 동의 / Tab·Tab·Enter 로 동의 | 둘 다 `activeElement = TEXTAREA[메시지 입력]`, 그대로 친 `abc` 가 입력 칸에 들어감, `POST /chat` 0, 동의 POST 1 → **R2-2 닫힘** |
| 처음부터 잠금 없는 계정으로 채팅 열기 | `BODY` — 포커스를 가져가지 않는다(U9a 전과 같다) |
| 잠금 중 "AI 연결" 로 이동 → 채팅으로 돌아옴 | 이동 뒤 포커스는 누른 사이드바 버튼, 돌아오면 안내 제목 |
| 잠금 중 로그아웃 → 로그인 화면 | `BODY` |
| 잠금 없는 다른 계정으로 로그인 | `BODY` · 안내 영역 0 — 앞 계정의 잠금 해제로 오인해 포커스를 잡지 않는다(`ChatScreen` 이 로그인 화면에서 내려갔다 새로 올라와 `wasLocked` 가 새 값으로 시작) |
| 동의 뒤 브리핑 → 채팅 | `BODY` — 한 번 옮긴 포커스를 화면에 다시 들어올 때 또 잡지 않는다 |
| **C2** 403 으로 문장이 입력 칸에 복원된 상태 → Tab·Tab → 동의 버튼에서 Enter 를 **누른 채 유지** | 동의 뒤 포커스가 입력 칸으로 오고, 이어진 Enter 반복 keydown 이 복원된 문장을 보낸다 — `POST /chat` 1(처음 403) → **2** → R3-2 |

**D. R2-3 — 전송 응답(403)을 기다리는 사이.**

| 대기 중 친 것 | 403 뒤 입력 칸 | 화면 사용자 줄·alert·`POST /chat` |
|---|---|---|
| `둘째 문장을 치는 중` | `둘째 문장을 치는 중` (2회차: `첫 문장` 으로 덮임) → **R2-3 닫힘** | 0 · 0 · 1 |
| 아무것도 안 침 | `첫 문장` — 복원 그대로 | 0 · 0 · 1 |
| 공백 두 칸 | 공백 두 칸 — 보낸 `첫 문장` 은 화면 어디에도 남지 않는다(N3-2) | 0 · 0 · 1 |

## 3-3. 변이 (저장소 밖 사본)

대조군 Vitest 280 passed · E2E 14 passed.

| 변이 | Vitest | E2E | 판정 |
|---|---|---|---|
| **W-scroll** 영역 전체 스크롤로 되돌림(2회차 시점 클래스 그대로) | 280 passed | **3 failed — (바) 390×664 · 360×640 · 320×568** | 잡힘 — M2-1 의 시험이 공허하지 않다 |
| W-noscroll 문단의 `min-h-0 overflow-y-auto` 만 뺌(스크롤 없이 넘침) | 280 passed | 2 failed — (바) 360×640 · 320×568 | 잡힘 |
| W-nomax 영역 높이 상한 `max-h-[50dvh]` 제거 | 280 passed | 14 passed | 안 잡힘 — 버튼은 계속 보이므로 (바)의 계약 밖. 대화 목록이 남는 높이는 어떤 시험도 보지 않는다(N3-3) |
| W-notab 문단 `tabIndex={0}` 제거 | 다시 돌려 280 passed | 14 passed | **안 잡힘** — 저장된 첫 실행(`…-2205-…mutations.txt`)의 1 failed("포커스가 제목에 있고…")는 변이가 아니라 흔들림이었다. 같은 변이를 다시 돌리니 280 passed(저장 안 함), 그 시험은 `tabIndex` 를 보지 않는다 → N3-5. 문단의 키보드 스크롤은 탐침 B 로만 확인했다(N3-3) |
| **W-focus** 잠금 해제 때 입력 칸 포커스를 옮기지 않음(R2-2) | **1 failed — "(R2-2)"** | 14 passed | 잡힘 |
| W-focus-always 잠금이 아니면 마운트 때도 입력 칸 포커스(빼앗는 꼴) | 280 passed | 14 passed | 안 잡힘 — "다른 경로에서 포커스를 잡지 않는다" 는 시험이 없다(N3-3). 지금 구현은 탐침 C 에서 그렇지 않음을 확인 |
| **W-draft** 403 뒤 무조건 보낸 문장으로 덮음(R2-3) | **1 failed — "(R2-3)"** | 14 passed | 잡힘 |
| W-draft-never 403 뒤 보낸 문장을 돌려주지 않음 | 1 failed | 1 failed — (나) | 잡힘 — R2-3 수정이 "보낸 문장 복원" 을 깨는 쪽은 기존 시험이 막는다 |
| W-draft-append 새 글자 앞에 보낸 문장을 붙임 | 1 failed — "(R2-3)" | 14 passed | 잡힘 |

2회차의 변이 33종은 다시 돌리지 않았다(요청 범위 밖) — 그 판정을 지탱하는 시험이 그대로 통과하는 것은 전체 실행(280·14)으로 확인했다.

## 3-4. 판정 근거

| 항목 | 판정 | 근거 |
|---|---|---|
| **M2-1** 좁은 화면에서 동의 버튼 | **닫힘** | `NoticePanel.tsx:47` 영역에서 `overflow-y-auto` 가 빠지고 `:58` 문단이 `min-h-0 overflow-y-auto` · §3-2 A 세로 다섯 크기 × 네 상황 전부 비율 1(2회차 0.83·0.32·0·0) · `notice.spec.ts:211~232` (바) 3건이 `toBeInViewport({ ratio: 1 })` + 스크롤 없이 클릭 + POST 1 을 단언 · W-scroll 에서 3건 전부 실패. 계획 방식 5 "좁은 화면(390px 너비)에서도 버튼이 화면 안에 보이게" 를 만족한다 |
| **R2-2** 동의 뒤 포커스 | **닫힘** | `ChatScreen.tsx:147~152`(잠금 true → false 일 때만 `inputRef.focus()`) · 탐침 C(마우스·키보드 둘 다 입력 칸, 타이핑이 들어감, 자동 전송 0) · `notice.test.tsx:385` · W-focus 실패. 다른 경로에서 포커스를 빼앗지 않는다(탐침 C 다섯 경로). 남은 것은 R3-2 |
| **R2-3** 대기 중 새 글자 | **닫힘** | `ChatScreen.tsx:236` `setDraft((current) => (current === '' ? text : current))` · 탐침 D · `notice.test.tsx:479` · W-draft·W-draft-append 실패 · 복원 자체는 W-draft-never 가 Vitest·E2E (나)에서 실패 |
| 문단 `tabIndex={0}` | 받아들임 | 2회차 M2-1 고칠 자리 1 "스크롤 상자가 된 요소는 키보드로도 넘길 수 있어야 한다" 의 구현. Enter·Space 가 동의로 이어지지 않는다(탐침 B — POST 0). 새 글자·`aria-label` 0, 접근성 트리 불변 |
| D20 카드와의 일치 | 맞음 | `decisions/D20-sensitive-guard.md` 142행 "안내 영역이 나타날 때 포커스는 동의 버튼이 아니라 **제목 요소**로 간다" — `NoticePanel.tsx:23~25` 불변, E2E (나)·(나-2) 통과. 입력 칸 포커스는 영역이 **사라질 때** 의 일이라 이 줄과 겹치지 않는다. 103행 "구성 요소는 위 넷 그대로(닫기 버튼 없음)" · 136행 실패 문구 재사용 — 요소·글자 변화 0(이번 diff 에 한글 리터럴 추가는 시험 이름·주석뿐) |
| 1·2회차 판정 유지 | 깨지지 않음 | Vitest 280(기존 278 전부 포함)·E2E 14(기존 11 전부 포함) 통과, 범위 diff 동일 |

## 3-5. 소견

### [필수]

없음.

### [권고] — 커밋을 막지 않는다. 한계로 적고 완성 확인 때 사용자에게 알린다

- **R3-1 가로 방향(화면 높이 약 390 이하)에서는 고지 문단이 0~2줄로 접힌다(`NoticePanel.tsx:47·58` — `max-h-[50dvh]` 안에서 문단만 줄어든다).** 실측(§3-2 A): 844×390 2.1줄(실패 줄이 뜨면 0.5줄) · 640×360 1.3줄(실패 줄이 뜨면 **0줄**) · 568×320 **0.3줄**. 동의 버튼은 보이는데 동의할 내용은 읽을 수 없는 꼴이 된다. 대화 목록도 16~45px 로 줄어든다. [필수]로 보지 않은 이유: ① 계획 방식 5 의 기준은 "390px 너비" 세로 화면이고 그 범위는 전부 만족한다 ② 잘못되는 방향이 안전하다 — 동의 없이는 어떤 전송도 나가지 않는다 ③ 높이 320 에서는 고정 요소(제목·잠금 안내·버튼·여백 152px)와 입력 칸만으로 화면이 차서 "버튼 항상 보임" 과 "문단 보임" 을 스크롤 없이 함께 만족하는 배치가 없다 — 어느 쪽을 앞세울지는 설계 선택이다 ④ 세로로 돌리면 풀린다. 다만 2회차 배치(영역 전체 스크롤)에서는 가로에서도 문단을 읽을 수 있었으므로 **이번 수정이 만든 맞바꿈**이다. 뒤 FIX 후보: 낮은 화면(`max-height` 미디어 조건)에서만 영역 상한을 풀고 문단에 최소 2~3줄 높이를 준다(640×360·844×390 은 상한만 풀어도 문단 3줄 안팎이 나온다). 저장소 시험은 가로 방향을 보지 않는다.
- **R3-2 키보드로 동의할 때 Enter 가 복원된 문장의 전송으로 이어질 수 있다(`ChatScreen.tsx:150` + `:283` — 탐침 C2).** 전송이 403 으로 막혀 문장이 입력 칸에 돌아온 뒤, Tab 으로 동의 버튼에 가서 Enter 를 길게 누르거나 연달아 누르면: 동의 204 → 포커스가 입력 칸으로 → 다음 Enter keydown 이 `send()`. 실측 `POST /chat` 1 → 2. 2회차 R2-2 권고(동의 뒤 입력 칸 포커스)를 따른 결과로 생긴 길이다. [필수]로 보지 않은 이유: 동의는 사용자가 버튼에서 직접 누른 것이고 서버에 기록된 뒤이며, 나가는 것은 사용자가 방금 보내려던 자기 문장 하나다(계획의 "자동 재전송 0" 은 코드가 스스로 다시 보내지 않는다는 뜻이고 그것은 그대로다 — E2E (마)·Vitest 382행). 마우스·터치 동의에는 없다. 고치려면 `onKeyDown` 에서 `e.repeat` 인 Enter 를 무시하는 한 줄(길게 누름만 막고 연타는 남는다). D20 142행이 막으려던 것(Enter 연타 → 의도하지 않은 **동의**)과는 방향이 반대다.
- **R2-4(2회차에서 이어짐 — 커밋 조건)**: `tests.md`·`03-log.md`·`registry.md` 와 D20 142행이 같은 커밋 또는 앞 커밋에 들어간다. 이번 회차로 더할 것: `notice.test.tsx` +2건(R2-2·R2-3) · `notice.spec.ts` +3건((바)) · 03-log 에 "스크롤을 문단에만 · 문단 `tabIndex={0}` · 잠금 해제 때 입력 칸 포커스 · 빈 입력 칸일 때만 복원" + 아래 한계 문장.
- R2-1·R2-5(계획 문장 P-1·P-2·P-3)는 2회차 그대로 — 메인 세션이 커밋 때 01-plan 보충 줄로 적는다.

### [참고]

- N3-1 문단은 스크롤이 필요 없는 넓은 화면에서도 Tab 정지 지점이다(역할 없는 `p` 에 `tabIndex={0}`). 키보드 사용자에게 정지 한 번이 늘 뿐이고 Enter·Space 는 아무 일도 하지 않는다.
- N3-2 응답 대기 중 새 글자(공백만 친 경우 포함)를 쳤으면 먼저 보낸 문장은 입력 칸에도 화면에도 남지 않는다(사용자 줄은 걷히고 복원은 건너뛴다). 2회차가 제시한 두 방법 중 하나를 고른 결과이고, 판 번호가 오른 뒤 열려 있던 탭에서 응답을 기다리며 타이핑한 경우에만 생긴다.
- N3-3 시험이 보지 않는 것: 영역 높이 상한(W-nomax) · 잠금 해제 밖 경로에서 포커스를 잡지 않는 것(W-focus-always) · 가로 방향 · 실패 줄이 뜬 좁은 화면. 뒤 둘과 포커스는 이번 탐침으로 한 번 확인했다.
- N3-4 568×320 + 실패 줄에서 버튼이 영역 테두리 밖으로 9px 넘친다(눌리는 데 지장 없음) — R3-1 과 같은 원인.
- **N3-5 Vitest 가 드물게 흔들린다 — 원인 미확정.** 같은 소스로 전체를 되풀이했을 때 실패가 두 번 나왔다: ① 변이 실행 중 W-notab 차례의 "안내 영역이 처음 그려질 때 포커스가 제목에 있고…" 1건(16ms, 저장됨 — `…-2205-verifier-u9a3-mutations.txt`. 같은 변이를 다시 돌리니 통과) ② 무변이 사본 12회 반복 중 1회 `routes.test.tsx` "해시가 비어 있어도 #/chat 으로 보낸다" 1건(7ms — U9a 가 건드리지 않은 파일). 그 뒤 무변이 8회·30회는 전부 280 passed, 기준 커밋 `de005a1` 사본(246건) 25회는 전부 통과. 합쳐서 현재 소스 약 51회 중 2회, 기준 25회 중 0회 — **이 횟수로는 U9a 가 만든 흔들림인지 가릴 수 없다**(반복 실행은 ①을 빼고 저장하지 못했다 — 화면 출력으로만 봤다). `…-2217-verifier-u9a3-vitest-repeat.txt` 는 **무효**다: 실행 도중 기계가 멈췄다 깨어나(시험 한 건이 150~900초) 시간 초과가 쏟아진 기록이라 흔들림 근거로 쓰지 않는다. 저장된 정식 실행(`…-2201-…vitest.txt`)은 280 passed. 커밋 전 Vitest 가 한 번 실패하면 다시 돌려 보고, 되풀이되면 FIX 로 원인을 찾는다.
- 구현 증거 `…-2158-u9a-narrow-ratios.txt`·`…-2159-u9a-narrow-sizes.txt` 는 구현자가 무효라고 밝힌 실행이라 근거로 쓰지 않았다. 판정은 위 verifier 실행만으로 했다.

### 커밋 때 03-log·tests.md 에 남길 한계 문장

1. "칩·'지금 브리핑' 의 처리 함수 가드(`pick()`·`run()` 맨 앞)는 시험으로 관측할 수 없다 — 변이 V-b2·V-c2 통과, 근거 review-u9a 2회차 탐침 J. `disabled` 와 서버 403 두 겹이 남는다."
2. "좁은 화면 판정은 세로 방향 390×664·360×640·320×568 세 크기의 E2E (바)뿐이다. 가로 방향(높이 약 390 이하)에서는 동의 버튼은 보이지만 고지 문단이 0~2줄로 접힌다(verifier 실측 844×390 2.1줄 · 640×360 1.3줄 · 568×320 0.3줄, 동의 실패 줄이 뜨면 0줄) — review-u9a 3회차 R3-1, 뒤 FIX 후보."
3. "403 으로 문장이 입력 칸에 돌아온 뒤 키보드로 동의하면서 Enter 를 길게 누르거나 연달아 누르면, 동의 뒤 포커스가 입력 칸으로 가 그 문장이 전송된다(review-u9a 3회차 R3-2 · 탐침 C2). 마우스·터치 동의에는 없다."
4. "전송 응답을 기다리는 사이 새 글자를 쳤으면 403 뒤 먼저 보낸 문장은 복원하지 않는다(새 글자를 지킨다)."
5. "실제 브라우저 확인은 Playwright 번들 Chromium 뿐이다 — Safari·Firefox·실기기는 보지 않았다(`dvh`·문단 스크롤·포커스 이동은 기기에서 다시 볼 것)."

## 3-6. 결론

- 통과한 것: Vitest 280 passed · E2E 14 passed · 타입 검사 · 린트(오류 0) · 빌드 · 범위 2회차와 동일(`web/` 11파일) · **세로 다섯 크기 × 네 상황에서 동의 버튼 가시 비율 전부 1**(2회차 0.83·0.32·0·0) · 영역 전체 스크롤로 되돌리면 새 E2E (바) 3건 전부 실패 · R2-2·R2-3 변이 각각 Vitest 가 잡음 · D20 142행(포커스는 제목) 유지.
- 열린 [필수]: 없음. [권고] R3-1·R3-2 는 한계 문장 2·3 으로 적고, **완성 확인을 물을 때 사용자에게 함께 알린다**(가로 방향에서 고지 문단이 접히는 것은 사용자가 뒤 FIX 로 할지 정할 수 있는 맞바꿈이다).
- 커밋 조건: R2-4 문서(tests.md·03-log·registry) · D20 142행이 든 카드 변경 · 01-plan 보충 줄(P-1·P-2·P-3) · 위 한계 문장 5개.

결과: 통과
