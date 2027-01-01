import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChatOut, ChatPendingQuestionOut, TurnOut } from '@/api/types'
import ChatScreen, { NOTICE } from '@/screens/ChatScreen'

type Reply = () => Response | Promise<Response>

interface Call {
  to: string
  key: string
  body: unknown
  at: number
}

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers })

const turnOut = (key: string, turn: Partial<TurnOut>, patch: Partial<ChatOut>): ChatOut => ({
  turn: { key, status: 'done', error: null, retry_until: null, ...turn },
  reply: null,
  session_id: 's',
  stored: null,
  pending_question: null,
  stop_reason: null,
  trace_ids: [],
  ...patch,
})
const done = (reply: string, patch: Partial<ChatOut> = {}): Reply => () =>
  json(turnOut('k', {}, { reply, stored: { persons: 0, events: 0, schedules: 0 }, ...patch }))
const running = (wait = '1'): Reply => () => json(turnOut('k', { status: 'running' }, {}), 202, { 'Retry-After': wait })
const notAnswered: Reply = () =>
  json(turnOut('k', { status: 'failed', error: 'ai_unavailable', retry_until: '2027-01-02T12:00:00Z' }, {}))
const refused = (status: number, code: string): Reply => () => json({ detail: { code } }, status)
const noBody = (status: number): Reply => () => new Response(null, { status })
const cut: Reply = () => {
  throw new TypeError('Failed to fetch')
}
const cutInTheMiddle: Reply = () => new Response('{"turn": {"key"', { status: 200 })

const question = (id: number, options: string[], status = 'pending'): ChatPendingQuestionOut => ({
  question_id: id,
  status,
  kind: 'identity',
  question: `질문 ${id}`,
  options,
})

const row = (id: number, role: 'user' | 'assistant', content: string, patch: object = {}) => ({
  id,
  role,
  content,
  question_id: null,
  created_at: '2027-01-01T00:00:00Z',
  turn: null,
  ...patch,
})
const said = (id: number, content: string, turn: Partial<TurnOut>, patch: object = {}) =>
  row(id, 'user', content, { turn: { key: `k${id}`, status: 'done', error: null, retry_until: null, ...turn }, ...patch })

let calls: Call[]

function server(script: Record<string, Reply | Reply[]>) {
  calls = []
  const answered: Record<string, number> = {}
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const key = /\/turns\/([^/]+)/.exec(String(input))?.[1]
      const to = `${init.method} ${String(input).replace('/api', '').replace(`/${key}`, '')}`
      const sentKey = (init.headers as Record<string, string>)['Idempotency-Key']
      calls.push({ to, key: sentKey ?? key ?? '', body: init.body && JSON.parse(String(init.body)), at: Date.now() })
      const replies = script[to] ?? { 'GET /questions/pending': () => json([]), 'GET /chat/history?limit=50': () => json([]) }[to]
      if (!replies) throw new Error(`예상하지 못한 요청: ${to}`)
      const n = (answered[to] = (answered[to] ?? 0) + 1)
      return Array.isArray(replies) ? replies[Math.min(n, replies.length) - 1]() : replies()
    }),
  )
}

const callsTo = (to: string) => calls.filter((call) => call.to === to)
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const box = () => screen.getByRole('textbox', { name: '메시지 입력' })
const button = (name: string) => screen.getByRole('button', { name })

async function open() {
  const shown = render(<ChatScreen />)
  await pass(0)
  return shown
}

async function say(text: string) {
  fireEvent.change(box(), { target: { value: text } })
  fireEvent.click(button('보내기'))
  await pass(0)
}

async function press(name: string) {
  fireEvent.click(button(name))
  await pass(0)
}

const bubbles = () =>
  Array.from(screen.getByTestId('message-list').querySelectorAll('[data-role]')).map((el) => [
    el.getAttribute('data-role'),
    el.querySelector('p')?.textContent ?? el.textContent,
  ])

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'], now: new Date('2027-01-01T12:00:00Z') })
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('답이 늦는 말', () => {
  it('202 를 받으면 서버가 말한 시간 뒤부터 물어보고, 답을 한 번만 보여 준다', async () => {
    server({ 'POST /chat': running('2'), 'GET /chat/turns': [running('3'), done('기억했어요')] })
    await open()
    await say('민수랑 저녁')
    expect(screen.getByRole('status')).toHaveTextContent(NOTICE.answering)

    await pass(1900)
    expect(callsTo('GET /chat/turns')).toHaveLength(0)
    await pass(100)
    expect(callsTo('GET /chat/turns')).toHaveLength(1)
    await pass(2900)
    expect(callsTo('GET /chat/turns')).toHaveLength(1)
    await pass(100)
    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', '기억했어요'],
    ])
    expect(screen.queryByRole('status')).toBeNull()

    await pass(60_000)
    expect(callsTo('GET /chat/turns').map((call) => call.key)).toEqual(Array(2).fill(callsTo('POST /chat')[0].key))
    expect(callsTo('POST /chat')).toHaveLength(1)
  })

  it('202 를 받으면 답이 오기 전에도 다음 말을 보낼 수 있고, 늦은 답은 제 말 아래에 온다', async () => {
    server({ 'POST /chat': [running('2'), done('둘째 답')], 'GET /chat/turns': done('첫 답') })
    await open()
    await say('첫 말')
    await say('둘째 말')
    await pass(2000)

    expect(bubbles()).toEqual([
      ['user', '첫 말'],
      ['bot', '첫 답'],
      ['user', '둘째 말'],
      ['bot', '둘째 답'],
    ])
  })

  it('묻다가 연결이 끊기거나 서버가 넘어져도 실패로 보이지 않고 1·2·5·5초 뒤에 다시 묻는다', async () => {
    server({ 'POST /chat': running(), 'GET /chat/turns': [cut, noBody(502), refused(503, 'busy'), noBody(500), done('기억했어요')] })
    await open()
    await say('민수랑 저녁')
    await pass(1000 + 1000 + 2000 + 5000)
    expect(screen.getByRole('status')).toHaveTextContent(NOTICE.answering)
    expect(screen.queryByRole('alert')).toBeNull()
    await pass(5000)

    expect(bubbles().at(-1)).toEqual(['bot', '기억했어요'])
    const at = callsTo('GET /chat/turns').map((call) => call.at)
    expect(at.slice(1).map((time, i) => time - at[i])).toEqual([1000, 2000, 5000, 5000])
    expect(callsTo('POST /chat')).toHaveLength(1)
  })

  it('묻다가 로그인이 풀리면 더 묻지 않는다', async () => {
    server({ 'POST /chat': running(), 'GET /chat/turns': refused(401, 'unauthenticated') })
    await open()
    await say('민수랑 저녁')
    await pass(60_000)
    expect(callsTo('GET /chat/turns')).toHaveLength(1)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('서버가 그 말을 모른다고 하면 같은 열쇠로 다시 보낸다', async () => {
    server({ 'POST /chat': [running(), done('기억했어요')], 'GET /chat/turns': refused(404, 'not_found') })
    await open()
    await say('민수랑 저녁')
    await pass(1000)
    expect(bubbles().at(-1)).toEqual(['bot', '기억했어요'])
    const [first, second] = callsTo('POST /chat')
    expect([second.key, second.body]).toEqual([first.key, first.body])
  })

  it('화면을 떠나면 묻기도 다시 보내기도 멈춘다', async () => {
    server({ 'POST /chat': [running(), cut], 'GET /chat/turns': running() })
    const { unmount } = await open()
    await say('첫 말')
    await say('둘째 말')
    unmount()
    const before = calls.length
    await pass(60_000)
    expect(calls).toHaveLength(before)
  })
})

describe('보냈는지 모르는 말', () => {
  it.each([
    ['연결이 끊김', cut],
    ['답이 오다가 잘림', cutInTheMiddle],
    ['500', noBody(500)],
    ['502', noBody(502)],
    ['503', refused(503, 'busy')],
    ['504', noBody(504)],
  ])('%s: 1초 뒤 같은 열쇠로 다시 보내고 답을 한 번 보여 준다', async (_name, unknown) => {
    server({ 'POST /chat': [unknown, done('기억했어요')] })
    await open()
    await say('민수랑 저녁')
    expect(screen.queryByRole('alert')).toBeNull()
    await pass(1000)

    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', '기억했어요'],
    ])
    const [first, second] = callsTo('POST /chat')
    expect([second.key, second.body]).toEqual([first.key, { utterance: '민수랑 저녁' }])
    expect(box()).toHaveValue('')
  })

  it('1·2·5초 뒤에도 안 되면 멈추고 말을 남겨 둔다. 다시 보내기는 같은 열쇠다', async () => {
    server({ 'POST /chat': [cut, cut, cut, cut, done('기억했어요')] })
    await open()
    await say('민수랑 저녁')
    await pass(7999)
    expect(screen.queryByText(NOTICE.unsent)).toBeNull()
    await pass(1)
    expect(screen.getByText(NOTICE.unsent)).toBeInTheDocument()
    await pass(60_000)
    const sent = callsTo('POST /chat')
    expect(sent.map((call) => call.at - sent[0].at)).toEqual([0, 1000, 3000, 8000])
    expect(bubbles()).toEqual([['user', '민수랑 저녁']])
    expect(button(NOTICE.resend)).toHaveAccessibleDescription('민수랑 저녁')

    await press(NOTICE.resend)
    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', '기억했어요'],
    ])
    expect(screen.queryByText(NOTICE.unsent)).toBeNull()
    expect(new Set(callsTo('POST /chat').map((call) => call.key)).size).toBe(1)
  })

  it('멈춘 뒤에는 다른 말을 보낼 수 있고, 새 말은 새 열쇠다', async () => {
    server({ 'POST /chat': [cut, cut, cut, cut, done('둘째 답')] })
    await open()
    await say('첫 말')
    await pass(8000)
    await say('둘째 말')
    expect(bubbles()).toEqual([
      ['user', '첫 말'],
      ['user', '둘째 말'],
      ['bot', '둘째 답'],
    ])
    const sent = callsTo('POST /chat')
    expect(sent[4].key).not.toBe(sent[0].key)
  })
})

describe('서버가 받지 않은 말', () => {
  it.each([
    ['403', refused(403, 'forbidden'), NOTICE.failed],
    ['422', refused(422, 'invalid_value'), NOTICE.failed],
    ['429', refused(429, 'too_many_waiting'), NOTICE.tooMany],
  ])('%s: 다시 보내지 않고, 글을 입력 칸에 돌려주며 새로 치던 글도 남긴다', async (_name, refusal, notice) => {
    let release: (reply: Response) => void = () => {}
    server({ 'POST /chat': () => new Promise<Response>((resolve) => (release = resolve)) })
    await open()
    await say('민수랑 저녁')
    fireEvent.change(box(), { target: { value: '새 글' } })
    release(await refusal())
    await pass(60_000)

    expect(box()).toHaveValue('민수랑 저녁\n새 글')
    expect(screen.getByRole('alert')).toHaveTextContent(notice)
    expect(bubbles()).toEqual([])
    expect(callsTo('POST /chat')).toHaveLength(1)
  })
})

describe('칩 답', () => {
  const asked = { 'GET /questions/pending': () => json([question(3, ['가', '나'])]) }

  it('누르면 내 말풍선이 생기고, 202 뒤에 온 답이 그 아래에 온다', async () => {
    server({ ...asked, 'POST /answers/3': running(), 'GET /chat/turns': done('기억했어요') })
    await open()
    await press('가')
    expect(bubbles()).toEqual([
      ['bot', '질문 3'],
      ['user', '가'],
    ])
    await pass(1000)
    expect(bubbles().at(-1)).toEqual(['bot', '기억했어요'])
    expect(button('가')).toHaveAttribute('aria-pressed', 'true')
    expect(callsTo('GET /chat/turns')[0].key).toBe(callsTo('POST /answers/3')[0].key)
  })

  it('보냈는지 모르면 같은 열쇠로 다시 보내고, 끝내 안 되면 칩을 잠근 채 다시 보내기를 보인다', async () => {
    server({ ...asked, 'POST /answers/3': [cut, noBody(502), noBody(500), cut, done('기억했어요')] })
    await open()
    await press('가')
    await pass(8000)
    for (const name of ['가', '나']) expect(button(name)).toBeDisabled()
    await press(NOTICE.resend)

    expect(bubbles().at(-1)).toEqual(['bot', '기억했어요'])
    const sent = callsTo('POST /answers/3')
    expect(sent.map((call) => call.body)).toEqual(Array(5).fill({ answer: '가' }))
    expect(new Set(sent.map((call) => call.key)).size).toBe(1)
  })

  it('답을 만들지 못하면 내 말풍선 아래에 알리고 칩은 잠가 둔다', async () => {
    server({ ...asked, 'POST /answers/3': notAnswered })
    await open()
    await press('가')
    expect(screen.getByText(NOTICE.notAnswered)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    for (const name of ['가', '나']) expect(button(name)).toBeDisabled()
  })

  it.each([
    ['404', refused(404, 'not_found')],
    ['409', refused(409, 'already_answered')],
    ['422', refused(422, 'invalid_value')],
  ])('%s: 말풍선을 거두고 질문을 닫는다', async (_name, refusal) => {
    server({ ...asked, 'POST /answers/3': refusal })
    await open()
    await press('가')
    expect(within(screen.getByTestId('chips-3')).getByRole('status')).toHaveTextContent(NOTICE.questionClosed)
    expect(bubbles()).toEqual([['bot', '질문 3']])
    for (const name of ['가', '나']) expect(button(name)).toBeDisabled()
  })

  it('429: 말풍선을 거두고 칩을 다시 누를 수 있게 한다', async () => {
    server({ ...asked, 'POST /answers/3': refused(429, 'too_many_waiting') })
    await open()
    await press('가')
    expect(screen.getByRole('alert')).toHaveTextContent(NOTICE.tooMany)
    expect(bubbles()).toEqual([['bot', '질문 3']])
    for (const name of ['가', '나']) {
      expect(button(name)).toBeEnabled()
      expect(button(name)).toHaveAttribute('aria-pressed', 'false')
    }
  })

  it('답에 실려 온 질문이 이미 닫혔으면 칩을 열지 않는다', async () => {
    server({ 'POST /chat': done('누구인가요?', { pending_question: question(5, ['다'], 'answered') }) })
    await open()
    await say('민수')
    expect(bubbles().at(-1)).toEqual(['bot', '누구인가요?'])
    expect(screen.queryByRole('button', { name: '다' })).toBeNull()
  })
})

describe('답하지 못한 말', () => {
  const retries = () => callsTo('POST /chat/turns/retry')

  it('다시 시도는 같은 열쇠로 /retry 만 한 번 부르고, 답은 그 말 아래에 온다', async () => {
    server({ 'POST /chat': [notAnswered, done('둘째 답')], 'POST /chat/turns/retry': done('첫 답') })
    await open()
    await say('첫 말')
    await say('둘째 말')
    expect(button(NOTICE.retry)).toHaveAccessibleDescription('첫 말')
    await press(NOTICE.retry)
    await pass(60_000)

    expect(bubbles()).toEqual([
      ['user', '첫 말'],
      ['bot', '첫 답'],
      ['user', '둘째 말'],
      ['bot', '둘째 답'],
    ])
    expect(retries().map((call) => call.key)).toEqual([callsTo('POST /chat')[0].key])
    expect(callsTo('POST /chat')).toHaveLength(2)
    expect(screen.queryByText(NOTICE.notAnswered)).toBeNull()
  })

  it('다시 시도가 202 면 단추 없이 물어보고, 또 실패하면 단추가 돌아온다', async () => {
    server({ 'POST /chat': notAnswered, 'POST /chat/turns/retry': running(), 'GET /chat/turns': [running(), notAnswered] })
    await open()
    await say('민수랑 저녁')
    await press(NOTICE.retry)
    expect(screen.queryByRole('button', { name: NOTICE.retry })).toBeNull()
    expect(screen.getByRole('status')).toHaveTextContent(NOTICE.answering)
    await pass(2000)
    expect(button(NOTICE.retry)).toBeEnabled()
    expect(retries()).toHaveLength(1)
  })

  it.each([
    ['연결이 끊김', cut],
    ['502', noBody(502)],
    ['503', refused(503, 'busy')],
  ])('다시 시도가 닿았는지 모르면(%s) 또 시키지 않고 물어본다', async (_name, unknown) => {
    server({ 'POST /chat': notAnswered, 'POST /chat/turns/retry': unknown, 'GET /chat/turns': [cut, done('기억했어요')] })
    await open()
    await say('민수랑 저녁')
    await press(NOTICE.retry)
    await pass(2000)
    expect(bubbles().at(-1)).toEqual(['bot', '기억했어요'])
    expect(retries()).toHaveLength(1)
    expect(callsTo('POST /chat')).toHaveLength(1)
  })

  it('하루가 지났다고 하면 단추를 거두고 새로 보내라고 알린다', async () => {
    server({ 'POST /chat': notAnswered, 'POST /chat/turns/retry': refused(409, 'retry_expired') })
    await open()
    await say('민수랑 저녁')
    await press(NOTICE.retry)
    expect(screen.getByText(NOTICE.retryExpired)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: NOTICE.retry })).toBeNull()
    expect(bubbles()).toEqual([['user', '민수랑 저녁']])
  })

  it('다시 시도가 그 밖의 까닭으로 거절되면 말과 단추가 그대로 남는다', async () => {
    server({ 'POST /chat': notAnswered, 'POST /chat/turns/retry': refused(403, 'forbidden') })
    await open()
    await say('민수랑 저녁')
    await press(NOTICE.retry)
    expect(screen.getByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(button(NOTICE.retry)).toBeEnabled()
    expect(box()).toHaveValue('')
    expect(bubbles()).toEqual([['user', '민수랑 저녁']])
  })

  it('다시 연 화면에서 기한이 남은 말에만 단추가 있다', async () => {
    server({
      'GET /chat/history?limit=50': () =>
        json([
          said(1, '어제 말', { status: 'failed', retry_until: '2027-01-01T11:59:59Z' }),
          said(2, '오늘 말', { status: 'failed', retry_until: '2027-01-01T12:00:01Z' }),
        ]),
      'POST /chat/turns/retry': done('기억했어요'),
    })
    await open()
    expect(screen.getByText(NOTICE.retryExpired)).toBeInTheDocument()
    await press(NOTICE.retry)
    expect(bubbles()).toEqual([
      ['user', '어제 말'],
      ['user', '오늘 말'],
      ['bot', '기억했어요'],
    ])
    expect(retries().map((call) => call.key)).toEqual(['k2'])
  })

  it('칩 답도 같은 열쇠로 /retry 만 부른다', async () => {
    server({
      'GET /questions/pending': () => json([question(3, ['가', '나'])]),
      'POST /answers/3': notAnswered,
      'POST /chat/turns/retry': done('기억했어요'),
    })
    await open()
    await press('가')
    await press(NOTICE.retry)
    expect(bubbles()).toEqual([
      ['bot', '질문 3'],
      ['user', '가'],
      ['bot', '기억했어요'],
    ])
    expect(callsTo('POST /answers/3')).toHaveLength(1)
    expect(retries().map((call) => call.key)).toEqual([callsTo('POST /answers/3')[0].key])
    for (const name of ['가', '나']) expect(button(name)).toBeDisabled()
  })
})

describe('다시 연 화면', () => {
  const asked = (key: string) => callsTo('GET /chat/turns').filter((call) => call.key === key).length

  it('아직 도는 말마다 물어보고, 답은 저마다 제 말 아래에 온다', async () => {
    server({
      'GET /chat/history?limit=50': () =>
        json([
          row(1, 'user', '옛 말'),
          row(2, 'assistant', '옛 답'),
          said(3, '실패한 말', { status: 'failed', retry_until: '2027-01-02T00:00:00Z' }),
          said(4, '도는 말', { status: 'running' }),
          said(5, '저장된 말', {}),
          row(6, 'assistant', '저장된 답'),
          said(7, '기다리는 말', { status: 'queued' }),
        ]),
      'GET /chat/turns': [running(), running(), done('도는 말의 답'), done('기다리는 말의 답')],
    })
    await open()
    expect(screen.getAllByText(NOTICE.answering)).toHaveLength(2)
    await pass(1000)

    expect(bubbles()).toEqual([
      ['user', '옛 말'],
      ['bot', '옛 답'],
      ['user', '실패한 말'],
      ['user', '도는 말'],
      ['bot', '도는 말의 답'],
      ['user', '저장된 말'],
      ['bot', '저장된 답'],
      ['user', '기다리는 말'],
      ['bot', '기다리는 말의 답'],
    ])
    await pass(60_000)
    expect(['k3', 'k4', 'k5', 'k7'].map(asked)).toEqual([0, 2, 0, 2])
    expect(calls.filter((call) => call.to.startsWith('POST'))).toEqual([])
  })

  it('도는 칩 답도 이어서 물어보고, 모르는 열쇠라면 그 질문에 다시 답한다', async () => {
    server({
      'GET /chat/history?limit=50': () =>
        json([row(1, 'assistant', '질문 3', { question_id: 3 }), said(2, '가', { status: 'running' }, { question_id: 3 })]),
      'GET /chat/turns': refused(404, 'not_found'),
      'POST /answers/3': done('기억했어요'),
    })
    await open()
    expect(bubbles()).toEqual([
      ['bot', '질문 3'],
      ['user', '가'],
      ['bot', '기억했어요'],
    ])
    expect(callsTo('POST /answers/3').map((call) => [call.key, call.body])).toEqual([['k2', { answer: '가' }]])
  })

  it('답에 실려 온 질문을 이미 보이고 있었으면 답 아래로 옮기고 두 번 보이지 않는다', async () => {
    server({
      'GET /chat/history?limit=50': () => json([said(1, '민수랑 저녁', { status: 'running' })]),
      'GET /questions/pending': () => json([question(9, ['친구', '직장'])]),
      'GET /chat/turns': [running(), done('질문 9', { pending_question: question(9, ['친구', '직장']) })],
    })
    await open()
    expect(screen.getByTestId('chips-9')).toBeInTheDocument()
    await pass(1000)
    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', '질문 9'],
    ])
    expect(screen.getAllByTestId('chips-9')).toHaveLength(1)
  })

  it.each([
    ['도는 중', running(), { status: 'running' }, []],
    ['끝남', done('기억했어요'), {}, [row(2, 'assistant', '기억했어요')]],
  ] as const)('기록이 오기 전에 보낸 말(%s)이 기록에도 있으면 한 번만 보인다', async (_name, reply, status, rest) => {
    let release: (rows: unknown[]) => void = () => {}
    server({
      'GET /chat/history?limit=50': () => new Promise<Response>((resolve) => (release = (rows) => resolve(json(rows)))),
      'POST /chat': reply,
      'GET /chat/turns': done('기억했어요'),
    })
    await open()
    await say('민수랑 저녁')
    const { key } = callsTo('POST /chat')[0]
    release([row(0, 'user', '옛 말'), said(1, '민수랑 저녁', { key, ...status }), ...rest])
    await pass(1000)
    expect(bubbles()).toEqual([
      ['user', '옛 말'],
      ['user', '민수랑 저녁'],
      ['bot', '기억했어요'],
    ])
  })
})
