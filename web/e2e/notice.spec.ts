// P9d U9a — 재고지 안내 영역·전송 자리 세 곳 잠금 E2E (D20 결정 27·28·29, review-u9a M-1). 가짜 API, 실제 Chromium, `vite preview` 빌드.
// Vitest(jsdom)는 "잠금 속성이 붙는다" 까지만 보장한다. "사용자 조작으로 실제 전송이 나가지 않는다" 는 여기서 판정한다:
// 호출을 막는 쪽의 단언은 가짜 표에 그 라우트를 일부러 정상 응답으로 넣어 두고(잠금이 풀리면 호출이 잡힌다) 호출 수 0 을 본다.
// 기존 E2E 파일(fixtures.ts 포함)은 고치지 않는다 — 기본 `/auth/me` 응답은 표에서 덮어쓴다.
import { expect, test, type Page } from '@playwright/test'
import { expectNoStrayRequests, freezeClock, installFakeApi, type ApiTable } from './fixtures.ts'

// D20 ④⑤ 글자 그대로
const PARAGRAPH =
  '이 서비스는 입력한 대화를 분석하고 기억하기 위해 그 문장을 OpenAI API로 전송합니다. 대화에 나오는 다른 사람에 관한 내용도 함께 전송·저장될 수 있습니다. 저장된 내용은 브리핑을 만들거나 질문에 답하거나 기억을 정리하는 과정에서 다시 OpenAI API로 전송될 수 있습니다. 동의를 거쳐 저장한 민감한 기록은 다시 전송하지 않습니다. 주민등록번호·여권번호·운전면허번호·계좌번호·카드번호·비밀번호로 보이는 부분은 전송 전에 가리고, 민감할 수 있는 내용은 보내기 전에 한 번 더 묻습니다. 다만 모든 경우를 찾아내지는 못합니다.'
const TITLE = '대화 전송 안내'
const LOCK = '동의하기 전에는 대화를 보낼 수 없어요.'
const BUTTON = '동의하고 계속하기'
const FAILED = '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.'

const ME = { id: 'u-e2e', username: 'e2e_user', nickname: '이투이' }
const stored0 = { persons: 0, events: 0, schedules: 0 }
const Q3 = { question_id: 3, status: 'pending', kind: 'identity', question: '어떤 관계인가요?', options: ['직장', '친구'] }
const CHAT_OK = { json: { turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null, retry_until: null }, reply: '기록했어요.', session_id: 's-1', stored: stored0, pending_question: null, stop_reason: null, trace_ids: [1] } }
const ANSWER_OK = { json: { turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null, retry_until: null }, reply: '친구로 기록했어요.', session_id: 's-1', stored: stored0, pending_question: null, stop_reason: null, trace_ids: [2] } }
const RECORD = {
  schedule: { id: 2, title: '저녁 약속', scheduled_at: '2026-10-16T06:00:00Z' },
  person: { id: 3, display_name: '김팀장' },
  generated_at: '2026-10-15T00:00:00Z',
  composer: 'template',
  pattern_sentences: [],
  lines: [],
  suggestion: null,
  push: '김팀장 브리핑',
  trace_id: 20,
}
const PERSONS = [{ id: 3, display_name: '김팀장', relation_tag: '직장', hierarchy: '상', last_contact_at: '2026-10-14T09:00:00+09:00', aliases: [] }]
const CARD_3 = {
  person: { id: 3, display_name: '김팀장', relation_tag: '직장', hierarchy: '상' },
  aliases: [],
  last_contact_at: '2026-10-14T09:00:00+09:00',
  facts: [],
  patterns: [],
  timeline: [],
  upcoming_schedules: [],
}
const RUN_OK = { json: { run_id: 'r1', generated_at: '2026-10-15T00:00:00Z', briefings: [], skipped: [] } }

/** 부정 단언(호출 0)이 "아직 안 나갔을 뿐" 으로 통과하지 않게, 사용자 조작 뒤 잠시 기다렸다가 센다. */
const settle = (page: Page) => page.waitForTimeout(300)

async function setup(page: Page, baseURL: string, table: ApiTable) {
  await freezeClock(page)
  return installFakeApi(page, baseURL, {
    'GET /api/persons': { json: [] },
    'GET /api/questions/pending': { json: [] },
    'GET /api/briefings': { json: [] },
    ...table,
  })
}

test.use({ viewport: { width: 1280, height: 800 } })

test('(가) 잠금 상태: 안내 영역 네 요소가 보이고, 입력·Enter·보내기 버튼·칩을 강제로 눌러도 POST /chat·/answers 는 0 이다', async ({ page, baseURL }) => {
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': { json: { ...ME, notice_required: true } },
    'GET /api/questions/pending': { json: [Q3] },
    // 잠금이 풀리면 호출이 잡히도록 정상 응답을 일부러 넣어 둔다
    'POST /api/chat': CHAT_OK,
    'POST /api/answers/3': ANSWER_OK,
  })
  await page.goto('/#/chat')

  const region = page.getByRole('region', { name: TITLE })
  await expect(region.getByRole('heading', { name: TITLE })).toBeVisible()
  await expect(region.getByText(PARAGRAPH, { exact: true })).toBeVisible()
  await expect(region.getByText(LOCK, { exact: true })).toBeVisible()
  await expect(region.getByRole('button', { name: BUTTON })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  // 대화 목록과 사이드바는 그대로 보인다(화면 전체를 덮지 않는다)
  await expect(page.getByText('어떤 관계인가요?')).toBeVisible()
  await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeVisible()

  const textarea = page.getByRole('textbox', { name: '메시지 입력' })
  const send = page.getByRole('button', { name: '보내기' })
  await expect(textarea).toBeDisabled()
  await expect(send).toBeDisabled()
  await expect(page.getByRole('button', { name: '직장' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '친구' })).toBeDisabled()

  // 입력 칸을 강제로 누르고 키보드로 입력·Enter. (포커스는 안내 제목에 있으므로 Enter 는 어디에도 동의로 이어지지 않는다)
  await textarea.click({ force: true })
  await page.keyboard.type('안녕하세요')
  await page.keyboard.press('Enter')
  // 보내기 버튼·칩을 강제로 누른다
  await send.click({ force: true })
  await page.getByRole('button', { name: '직장' }).click({ force: true })
  await page.getByRole('button', { name: '친구' }).click({ force: true })
  await settle(page)

  expect(api.callsTo('POST /api/chat'), '잠금 중 POST /api/chat').toHaveLength(0)
  expect(api.callsTo('POST /api/answers/3'), '잠금 중 POST /api/answers/3').toHaveLength(0)
  await expect(page.locator('[data-role="user"]')).toHaveCount(0)
  expectNoStrayRequests(api, baseURL!)
})

test('(나) 잠금 없이 시작 → 전송이 403 notice_required → 안내 영역, 일반 실패 문구 0, 문장이 입력 칸에 돌아오고, 포커스는 안내 제목이며, 실제 Enter 를 더 눌러도 동의 POST 0·POST /chat 은 1 그대로', async ({ page, baseURL }) => {
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': { json: ME },
    'POST /api/chat': { status: 403, json: { detail: { code: 'notice_required' } } },
    // 포커스가 동의 버튼으로 가면 Enter 가 이 호출을 만든다 — 잡히도록 정상 응답을 넣어 둔다
    'POST /api/auth/privacy-notice': { status: 204, json: null },
  })
  await page.goto('/#/chat')

  const textarea = page.getByRole('textbox', { name: '메시지 입력' })
  await textarea.fill('어제 김팀장이랑 점심 먹었어')
  await textarea.press('Enter')

  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()
  await expect(textarea).toHaveValue('어제 김팀장이랑 점심 먹었어')
  await expect(page.getByText(FAILED)).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.locator('[data-role="user"]')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: TITLE })).toBeFocused() // 안내 영역이 포커스를 제목으로 가져간다
  await expect(page.getByRole('button', { name: BUTTON })).not.toBeFocused()
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)

  // 연달아 누르는 실제 Enter — 동의로 이어지지 않는다(안내 영역 그대로)
  await page.keyboard.press('Enter')
  await settle(page)
  expect(api.callsTo('POST /api/auth/privacy-notice'), '403 직후 Enter 로 동의가 나갔다').toHaveLength(0)
  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()
  // 잠긴 입력 칸을 눌러 실제 키로 다시 입력·Enter, 보내기 버튼 강제 클릭 — 호출 수는 그대로
  await textarea.click({ force: true })
  await page.keyboard.type('다시')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: '보내기' }).click({ force: true })
  await settle(page)
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)
  expect(api.callsTo('POST /api/auth/privacy-notice')).toHaveLength(0)
  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()
  expectNoStrayRequests(api, baseURL!)
})

test('(나-2) 처음부터 notice_required 인 채팅을 열고 Enter·Space 를 눌러도 동의 POST 는 0 이고 안내 영역이 그대로다', async ({ page, baseURL }) => {
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': { json: { ...ME, notice_required: true } },
    'POST /api/auth/privacy-notice': { status: 204, json: null },
  })
  await page.goto('/#/chat')
  await expect(page.getByRole('heading', { name: TITLE })).toBeFocused()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Space')
  await settle(page)
  expect(api.callsTo('POST /api/auth/privacy-notice'), '처음 열고 Enter·Space 로 동의가 나갔다').toHaveLength(0)
  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()
  expectNoStrayRequests(api, baseURL!)
})

test('(다) 브리핑 화면: 잠금이면 "지금 브리핑" 이 비활성이고 강제로 눌러도 POST /briefings/run 은 0 이며 잠긴 이유 안내는 없다', async ({ page, baseURL }) => {
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': { json: { ...ME, notice_required: true } },
    'GET /api/briefings': { json: [RECORD] },
    'POST /api/briefings/run': RUN_OK,
  })
  await page.goto('/#/briefings')

  const run = page.getByTestId('briefing-2').getByRole('button', { name: '지금 브리핑' })
  await expect(run).toBeVisible()
  await expect(run).toBeDisabled()
  await run.click({ force: true })
  await settle(page)
  expect(api.callsTo('POST /api/briefings/run'), '잠금 중 POST /api/briefings/run').toHaveLength(0)
  // 결정 29: 이 화면에서는 잠긴 이유를 알리지 않는다
  await expect(page.getByTestId('notice-panel')).toHaveCount(0)
  await expect(page.getByText(LOCK)).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  expectNoStrayRequests(api, baseURL!)
})

test('(라) 잠금 중에도 인물 카드가 열리고, "AI 연결"으로 이동되며, 로그아웃이 된다', async ({ page, baseURL }) => {
  let loggedIn = true
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': () =>
      loggedIn ? { json: { ...ME, notice_required: true } } : { status: 401, json: { detail: { code: 'unauthenticated' } } },
    'GET /api/persons': { json: PERSONS },
    'GET /api/persons/3': { json: CARD_3 },
    'GET /api/auth/mcp-token': { json: { active: false, created_at: null, expires_at: null, last_used_at: null } },
    'POST /api/auth/logout': () => {
      loggedIn = false
      return { status: 204, json: null }
    },
  })
  await page.goto('/#/chat')
  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()

  // 인물 카드: 눌러서 열린다(GET 이 나간다)
  await page.getByTestId('sidebar-persons').getByRole('link', { name: /김팀장/ }).click()
  await expect(page).toHaveURL(/#\/persons\/3$/)
  await expect(page.getByTestId('person-card').getByRole('heading', { name: '김팀장' })).toBeVisible()
  expect(api.callsTo('GET /api/persons/3')).toHaveLength(1)

  // "AI 연결" 화면으로 이동된다
  await page.getByTestId('sidebar-connect').click()
  await expect(page.locator('[data-screen="connect"]')).toBeVisible()
  expect(api.callsTo('GET /api/auth/mcp-token')).toHaveLength(1)

  // 로그아웃 → POST 1 → 로그인 화면
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page.locator('[data-screen="auth"]')).toBeVisible()
  expect(api.callsTo('POST /api/auth/logout')).toHaveLength(1)
  expectNoStrayRequests(api, baseURL!)
})

// M2-1: 좁은 화면에서도 동의 버튼이 스크롤 없이 전부 보이고 그대로 눌린다(스크롤은 문단 안에만 있다).
for (const [width, height] of [
  [390, 664],
  [360, 640],
  [320, 568],
] as const) {
  test(`(바) 좁은 화면 ${width}x${height}: 동의 버튼이 스크롤 없이 전부 보이고 그대로 눌러 POST /auth/privacy-notice 1`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height })
    const api = await setup(page, baseURL!, {
      'GET /api/auth/me': { json: { ...ME, notice_required: true } },
      'POST /api/auth/privacy-notice': { status: 204, json: null },
    })
    await page.goto('/#/chat')
    const button = page.getByRole('button', { name: BUTTON })
    await expect(page.getByRole('heading', { name: TITLE })).toBeVisible()
    await expect(button).toBeInViewport({ ratio: 1 }) // 스크롤 조작 없이
    await button.click()
    await expect(page.getByTestId('notice-panel')).toHaveCount(0)
    expect(api.callsTo('POST /api/auth/privacy-notice')).toHaveLength(1)
    expectNoStrayRequests(api, baseURL!)
  })
}

test('(마) 동의하고 계속하기 → POST /auth/privacy-notice 1 → 안내 영역이 걷히고 → 문장을 보내면 POST /chat 1', async ({ page, baseURL }) => {
  let accepted = false
  const api = await setup(page, baseURL!, {
    'GET /api/auth/me': () => ({ json: { ...ME, notice_required: !accepted } }),
    'POST /api/auth/privacy-notice': () => {
      accepted = true
      return { status: 204, json: null }
    },
    'POST /api/chat': CHAT_OK,
  })
  await page.goto('/#/chat')

  await expect(page.getByRole('region', { name: TITLE })).toBeVisible()
  expect(api.callsTo('POST /api/auth/privacy-notice')).toHaveLength(0)
  await page.getByRole('button', { name: BUTTON }).click()
  await expect(page.getByTestId('notice-panel')).toHaveCount(0)
  expect(api.callsTo('POST /api/auth/privacy-notice')).toHaveLength(1)
  expect(api.callsTo('POST /api/chat'), '동의만으로는 대화가 나가지 않는다').toHaveLength(0)

  const textarea = page.getByRole('textbox', { name: '메시지 입력' })
  await expect(textarea).toBeEnabled()
  await textarea.fill('어제 김팀장이랑 점심 먹었어')
  await textarea.press('Enter')
  await expect(page.getByText('기록했어요.')).toBeVisible()
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)
  expectNoStrayRequests(api, baseURL!)
})
