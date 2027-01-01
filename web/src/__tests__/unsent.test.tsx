import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App, { GATE_NOTICE } from '@/App'
import { ACCOUNT_NOTICE } from '@/components/AppShell'
import { AUTH_NOTICE } from '@/screens/AuthScreen'
import { NOTICE } from '@/screens/ChatScreen'
import { installFakeMatchMedia } from './helpers'

type Reply = () => Response

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const me = (id: string): Reply => () => json({ id, username: id, nickname: id })
const turn = { key: 'k', status: 'done', error: null, retry_until: null }
const done: Reply = () =>
  json({ turn, reply: '기억했어요', session_id: 's', stored: null, pending_question: null, stop_reason: null, trace_ids: [] })
const running: Reply = () => json({ turn: { ...turn, status: 'running' } }, 202)
const refused = (status: number, code: string): Reply => () => json({ detail: { code } }, status)
const cut: Reply = () => {
  throw new TypeError('Failed to fetch')
}
const Q3 = { question_id: 3, status: 'pending', kind: 'identity', question: '어느 민수인가요?', options: ['친구', '직장'] }

let routes: Record<string, Reply>
let posts: { to: string; key: string; body: unknown }[]

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const box = () => screen.getByRole('textbox', { name: '메시지 입력' })
const button = (name: string) => screen.getByRole('button', { name })
const mine = () => Array.from(document.querySelectorAll('[data-role="user"]')).map((el) => el.textContent)
const kept = () => JSON.stringify({ ...window.sessionStorage })

async function press(name: string) {
  fireEvent.click(button(name))
  await pass(0)
}

async function say(text: string) {
  fireEvent.change(box(), { target: { value: text } })
  await press('보내기')
}

async function open() {
  const shown = render(<App />)
  await pass(0)
  return shown
}

async function sendInVain(text: string) {
  routes['POST /chat'] = cut
  const shown = await open()
  await say(text)
  await pass(8000)
  expect(screen.getByText(NOTICE.unsent)).toBeInTheDocument()
  expect(kept()).toContain(text)
  return shown
}

async function logIn(username: string) {
  fireEvent.change(screen.getByLabelText(AUTH_NOTICE.username, { exact: true }), { target: { value: username } })
  fireEvent.change(screen.getByLabelText(AUTH_NOTICE.password, { exact: true }), { target: { value: 'password-2' } })
  await press(AUTH_NOTICE.submitLogin)
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  installFakeMatchMedia(1280)
  window.sessionStorage.clear()
  window.localStorage.clear()
  window.history.replaceState(null, '', '#/chat')
  posts = []
  routes = {
    'GET /auth/me': me('u1'),
    'GET /persons': () => json([]),
    'GET /questions/pending': () => json([]),
    'GET /chat/history?limit=50': () => json([]),
    'POST /auth/logout': () => new Response(null, { status: 204 }),
    'POST /auth/login': me('u2'),
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const to = `${init.method} ${String(input).replace('/api', '')}`
      const key = (init.headers as Record<string, string>)['Idempotency-Key']
      if (key) posts.push({ to, key, body: JSON.parse(String(init.body)) })
      return routes[to]()
    }),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  window.sessionStorage.clear()
})

it('서버가 못 받은 말은 새로 고쳐도 남아 있고, 스스로 보내지 않으며, 누르면 같은 열쇠로 보낸다', async () => {
  const { unmount } = await sendInVain('민수랑 저녁')
  unmount()
  posts = posts.slice(0, 1)
  routes['POST /chat'] = done

  await open()
  await pass(60_000)
  expect(mine()).toEqual(['민수랑 저녁'])
  expect(posts).toHaveLength(1)
  await press(NOTICE.resend)

  expect(screen.getByText('기억했어요')).toBeInTheDocument()
  expect(posts[1]).toEqual(posts[0])
  expect(kept()).not.toContain('민수랑 저녁')
})

it('보내는 도중에 새로 고쳐도, 기록을 못 읽어도 남아 있다', async () => {
  routes['POST /chat'] = cut
  const { unmount } = await open()
  await say('민수랑 저녁')
  unmount()
  routes['GET /chat/history?limit=50'] = refused(500, 'internal_error')
  await open()
  expect(mine()).toEqual(['민수랑 저녁'])
  expect(button(NOTICE.resend)).toBeEnabled()
})

it('서버에 닿지 않아 화면이 안 열려도 남고, 다시 열리면 보인다', async () => {
  const { unmount } = await sendInVain('민수랑 저녁')
  unmount()
  routes['GET /auth/me'] = refused(502, '')
  await open()
  routes['GET /auth/me'] = me('u1')
  await press(GATE_NOTICE.retry)
  await pass(0)
  expect(mine()).toEqual(['민수랑 저녁'])
})

it('서버가 이미 받았던 말이면 기록의 것만 보인다', async () => {
  const { unmount } = await sendInVain('민수랑 저녁')
  unmount()
  const row = { id: 1, role: 'user', content: '민수랑 저녁', question_id: null, created_at: '2027-01-01T00:00:00Z' }
  routes['GET /chat/history?limit=50'] = () => json([{ ...row, turn: { ...turn, key: posts[0].key } }])
  await open()
  expect(mine()).toEqual(['민수랑 저녁'])
  expect(screen.queryByText(NOTICE.unsent)).toBeNull()
  expect(kept()).not.toContain('민수랑 저녁')
})

it.each([
  ['받음', running],
  ['받지 않음', refused(429, 'too_many_waiting')],
])('서버가 대답한 말(%s)은 기기에 두지 않는다', async (_name, reply) => {
  routes['POST /chat'] = reply
  await open()
  await say('민수랑 저녁')
  expect(kept()).not.toContain('민수랑 저녁')
})

it('로그아웃하고 다른 계정으로 들어가면 남은 글이 없다', async () => {
  await sendInVain('민수랑 저녁')
  await press(ACCOUNT_NOTICE.logout)
  expect(kept()).not.toContain('민수랑 저녁')
  await logIn('u2')
  expect(box()).toBeInTheDocument()
  expect(mine()).toEqual([])
})

it('로그인이 풀리면(401) 지운다', async () => {
  await sendInVain('민수랑 저녁')
  routes['GET /persons'] = refused(401, 'unauthenticated')
  await act(async () => window.dispatchEvent(new HashChangeEvent('hashchange')))
  await pass(0)
  expect(button(AUTH_NOTICE.submitLogin)).toBeInTheDocument()
  expect(kept()).not.toContain('민수랑 저녁')
})

it('다른 탭에서 계정이 바뀐 뒤 새로 고치면 앞 계정의 글이 보이지 않고 지워진다', async () => {
  const { unmount } = await sendInVain('민수랑 저녁')
  unmount()
  routes['GET /auth/me'] = me('u2')
  await open()
  expect(box()).toBeInTheDocument()
  expect(mine()).toEqual([])
  expect(kept()).not.toContain('민수랑 저녁')
})

it('탭을 닫아도 남는 곳(localStorage)에는 아무것도 쓰지 않는다', async () => {
  await sendInVain('민수랑 저녁')
  expect(window.localStorage).toHaveLength(0)
})

it('못 보낸 칩 답도 남고, 칩은 고른 채 잠겨 있으며, 누르면 같은 열쇠로 답한다', async () => {
  routes['GET /questions/pending'] = () => json([Q3])
  routes['POST /answers/3'] = cut
  const { unmount } = await open()
  await press('친구')
  await pass(8000)
  unmount()
  posts = posts.slice(0, 1)
  routes['POST /answers/3'] = done

  await open()
  expect(mine()).toEqual(['친구'])
  expect(button('친구')).toHaveAttribute('aria-pressed', 'true')
  for (const name of ['친구', '직장']) expect(button(name)).toBeDisabled()
  await press(NOTICE.resend)
  expect(screen.getByText('기억했어요')).toBeInTheDocument()
  expect(posts[1]).toEqual(posts[0])
})

it('그 사이 닫힌 질문의 칩 답은 남기지 않는다', async () => {
  routes['GET /questions/pending'] = () => json([Q3])
  routes['POST /answers/3'] = cut
  const { unmount } = await open()
  await press('친구')
  await pass(8000)
  unmount()
  routes['GET /questions/pending'] = () => json([])
  await open()
  expect(mine()).toEqual([])
  expect(kept()).not.toContain('친구')
})
