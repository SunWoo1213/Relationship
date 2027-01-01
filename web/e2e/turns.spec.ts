import { expect, test, type Page } from '@playwright/test'
import { expectNoStrayRequests, installFakeApi, type ApiCall, type ApiTable, type FakeReply } from './fixtures.ts'

const Q3 = { question_id: 3, status: 'pending', kind: 'identity', question: '어느 민수인가요?', options: ['민수 (친구)', '민수 (직장)'] }

const turn = (key: string, patch: object) => ({
  turn: { key, status: 'done', error: null, retry_until: null, ...patch },
  reply: null,
  session_id: 's-1',
  stored: null,
  pending_question: null,
  stop_reason: null,
  trace_ids: [],
})
const keyOf = (call: ApiCall) => call.headers['idempotency-key'] ?? call.path.split('/')[4]
const answer = (key: string, reply: string): FakeReply => ({
  json: { ...turn(key, {}), reply, stored: { persons: 0, events: 1, schedules: 0 } },
})
const running = (key: string, status: number): FakeReply => ({
  status,
  json: turn(key, { status: 'running' }),
  headers: { 'Retry-After': '1' },
})

const notAnswered = (key: string): FakeReply => ({
  json: turn(key, { status: 'failed', error: 'ai_unavailable', retry_until: '2999-01-01T00:00:00Z' }),
})

function inOrder(...replies: ((key: string) => FakeReply)[]) {
  let n = 0
  return (call: ApiCall) => replies[Math.min(n++, replies.length - 1)](keyOf(call))
}

async function open(page: Page, baseURL: string, table: ApiTable) {
  const api = await installFakeApi(page, baseURL, {
    'GET /api/persons': { json: [] },
    'GET /api/questions/pending': { json: [] },
    ...table,
  })
  await page.goto('/#/chat')
  await expect(page.getByRole('log', { name: '대화' })).toBeVisible()
  return api
}

async function fixKeys(page: Page) {
  await page.addInitScript(() => {
    let n = 0
    crypto.randomUUID = () => `00000000-0000-4000-8000-00000000000${++n}`
  })
}
const KEY = '00000000-0000-4000-8000-000000000001'

async function say(page: Page, text: string) {
  const box = page.getByRole('textbox', { name: '메시지 입력' })
  await box.fill(text)
  await box.press('Enter')
}

const bubbles = (page: Page) => page.locator('[data-role]')

test('답이 늦어 202 를 받으면 물어보다가 답을 한 번 보여 준다', async ({ page, baseURL }) => {
  await fixKeys(page)
  const api = await open(page, baseURL!, {
    'POST /api/chat': (call) => running(keyOf(call), 202),
    [`GET /api/chat/turns/${KEY}`]: inOrder((key) => running(key, 200), (key) => answer(key, '기억했어요: 이벤트 1건.')),
  })
  await say(page, '민수랑 저녁')
  await expect(page.getByText('답을 만드는 중')).toBeVisible()
  await expect(bubbles(page)).toContainText(['민수랑 저녁', '기억했어요: 이벤트 1건.'])
  await expect(bubbles(page)).toHaveCount(2)
  await expect(page.getByText('답을 만드는 중')).toHaveCount(0)
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)
  expectNoStrayRequests(api, baseURL!)
})

test('보내는 도중 연결이 끊기면 같은 열쇠로 다시 보내고 답을 한 번 보여 준다', async ({ page, baseURL }) => {
  const api = await open(page, baseURL!, {
    'POST /api/chat': inOrder(() => ({ json: null, cut: true }), () => ({ status: 502, json: null }), (key) => answer(key, '기억했어요: 이벤트 1건.')),
  })
  await say(page, '민수랑 저녁')
  await expect(bubbles(page)).toContainText(['민수랑 저녁', '기억했어요: 이벤트 1건.'])
  await expect(bubbles(page)).toHaveCount(2)
  const sent = api.callsTo('POST /api/chat')
  expect(sent).toHaveLength(3)
  expect(new Set(sent.map(keyOf)).size).toBe(1)
  expect(sent.map((call) => call.body)).toEqual(Array(3).fill({ utterance: '민수랑 저녁' }))
  expectNoStrayRequests(api, baseURL!)
})

test('칩 답이 202 가 된 뒤 답이 오고, 누른 글자가 내 말로 보인다', async ({ page, baseURL }) => {
  await fixKeys(page)
  const api = await open(page, baseURL!, {
    'GET /api/questions/pending': { json: [Q3] },
    'POST /api/answers/3': (call) => running(keyOf(call), 202),
    [`GET /api/chat/turns/${KEY}`]: inOrder((key) => running(key, 200), (key) => answer(key, '친구 민수로 기억했어요.')),
  })
  await page.getByRole('button', { name: '민수 (친구)' }).click()
  await expect(bubbles(page)).toContainText(['어느 민수인가요?', '민수 (친구)', '친구 민수로 기억했어요.'])
  await expect(page.getByRole('button', { name: '민수 (직장)' })).toBeDisabled()
  expect(api.callsTo('POST /api/answers/3')).toHaveLength(1)
  expectNoStrayRequests(api, baseURL!)
})

test('답하지 못한 말을 다시 시도하면 같은 열쇠로 /retry 만 부르고 답이 그 말 아래에 온다', async ({ page, baseURL }) => {
  await fixKeys(page)
  const api = await open(page, baseURL!, {
    'POST /api/chat': inOrder(notAnswered, (key) => answer(key, '둘째 답')),
    [`POST /api/chat/turns/${KEY}/retry`]: (call) => answer(keyOf(call), '첫 답'),
  })
  await say(page, '첫 말')
  await expect(page.getByText('답하지 못했어요')).toBeVisible()
  await say(page, '둘째 말')
  await expect(bubbles(page)).toContainText(['첫 말', '둘째 말', '둘째 답'])
  const retry = page.getByRole('button', { name: '다시 시도' })
  expect((await retry.boundingBox())!.height).toBeGreaterThanOrEqual(44)
  await retry.click()
  await expect(bubbles(page)).toContainText(['첫 말', '첫 답', '둘째 말', '둘째 답'])
  await expect(retry).toHaveCount(0)
  expect(api.callsTo(`POST /api/chat/turns/${KEY}/retry`)).toHaveLength(1)
  expect(api.callsTo('POST /api/chat')).toHaveLength(2)
  expectNoStrayRequests(api, baseURL!)
})

test('도는 중에 새로 고쳐도 손대지 않고 답이 온다', async ({ page, baseURL }) => {
  await fixKeys(page)
  let finished = false
  let rows: unknown[] = []
  const api = await open(page, baseURL!, {
    'GET /api/chat/history?limit=50': () => ({ json: rows }),
    'POST /api/chat': (call) => {
      rows = [{ id: 1, role: 'user', content: '민수랑 저녁', question_id: null, created_at: '2027-01-01T09:00:00Z', turn: turn(keyOf(call), { status: 'running' }).turn }]
      return running(keyOf(call), 202)
    },
    [`GET /api/chat/turns/${KEY}`]: (call) => (finished ? answer(keyOf(call), '기억했어요: 이벤트 1건.') : running(keyOf(call), 200)),
  })
  await say(page, '민수랑 저녁')
  await expect(page.getByText('답을 만드는 중')).toBeVisible()
  await page.reload()
  await expect(page.getByText('답을 만드는 중')).toBeVisible()
  finished = true
  await expect(bubbles(page)).toContainText(['민수랑 저녁', '기억했어요: 이벤트 1건.'])
  await expect(bubbles(page)).toHaveCount(2)
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)
  expectNoStrayRequests(api, baseURL!)
})

test('서버에 닿지 않은 말은 새로 고쳐도 남고, 누르면 같은 열쇠로 한 번 보낸다', async ({ page, baseURL }) => {
  let reachable = false
  const api = await open(page, baseURL!, {
    'POST /api/chat': (call) => (reachable ? answer(keyOf(call), '기억했어요: 이벤트 1건.') : { json: null, cut: true }),
  })
  await say(page, '민수랑 저녁')
  await expect.poll(() => api.callsTo('POST /api/chat').length).toBe(1)
  reachable = true
  await page.reload()
  await expect(page.getByText('보내지 못했어요')).toBeVisible()
  expect(api.callsTo('POST /api/chat')).toHaveLength(1)
  const resend = page.getByRole('button', { name: '다시 보내기' })
  expect((await resend.boundingBox())!.height).toBeGreaterThanOrEqual(44)
  await resend.click()
  await expect(bubbles(page)).toContainText(['민수랑 저녁', '기억했어요: 이벤트 1건.'])
  await expect(bubbles(page)).toHaveCount(2)
  const sent = api.callsTo('POST /api/chat')
  expect(sent).toHaveLength(2)
  expect(new Set(sent.map(keyOf)).size).toBe(1)
  await page.reload()
  await expect(page.getByRole('log', { name: '대화' })).toBeVisible()
  await expect(page.getByText('보내지 못했어요')).toHaveCount(0)
  expectNoStrayRequests(api, baseURL!)
})
