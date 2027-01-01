// U5 채팅 화면 + 확인 칩. 실제 네트워크 없음 — fetch 는 테스트마다 vi.stubGlobal 로 가짜를 건다 (결정 J).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ChatScreen, { NOTICE } from '@/screens/ChatScreen'
import { SESSION_STORAGE_KEY } from '@/session'
import type { ChatOut, ChatPendingQuestionOut } from '@/api/types'

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function install(handler: Handler) {
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    return Promise.resolve(handler(String(input), init ?? {}))
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function callsTo(fn: ReturnType<typeof install>, path: string) {
  return fn.mock.calls.filter(([url]) => String(url) === path)
}

function headersOf(call: unknown[]): Record<string, string> {
  return (call[1] as RequestInit).headers as Record<string, string>
}

const NO_STORE = { persons: 0, events: 0, schedules: 0 }

function chatOut(patch: Partial<ChatOut> = {}): ChatOut {
  return {
    turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null },
    reply: '응답입니다',
    session_id: 'sess-1',
    stored: NO_STORE,
    pending_question: null,
    stop_reason: null,
    trace_ids: [],
    ...patch,
  }
}

function pq(id: number, options: string[], question = `질문 ${id}`): ChatPendingQuestionOut {
  return { question_id: id, status: 'pending', kind: 'identity', question, options }
}

/** 기본 라우터: 진입 시 복원은 빈 목록. */
function routerWith(overrides: Record<string, Handler>): Handler {
  return (url, init) => {
    if (overrides[url]) return overrides[url](url, init)
    if (url === '/api/questions/pending') return json([])
    if (url === '/api/chat/history?limit=50') return json([])
    throw new Error(`예상하지 못한 요청: ${url}`)
  }
}

async function type(text: string) {
  const user = userEvent.setup()
  await user.type(screen.getByRole('textbox', { name: '메시지 입력' }), text)
  return user
}

async function sendText(text: string) {
  const user = await type(text)
  await user.click(screen.getByRole('button', { name: '보내기' }))
  return user
}

beforeEach(() => {
  window.localStorage.clear()
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('전송과 세션 (결정 D)', () => {
  it('발화를 POST /api/chat 으로 보내고 내 말풍선과 reply 를 보여 준다', async () => {
    const fetchFn = install(routerWith({ '/api/chat': () => json(chatOut({ reply: '서버가 준 응답' })) }))
    render(<ChatScreen />)
    await sendText('민수랑 점심 먹었어')

    expect(await screen.findByText('서버가 준 응답')).toBeInTheDocument()
    expect(screen.getByText('민수랑 점심 먹었어')).toHaveAttribute('data-role', 'user')
    const [call] = callsTo(fetchFn, '/api/chat')
    expect((call[1] as RequestInit).method).toBe('POST')
    expect(JSON.parse((call[1] as RequestInit).body as string)).toEqual({ utterance: '민수랑 점심 먹었어' })
  })

  it('두 요청 모두 X-Session-Id 가 없고, 응답 session_id 도 저장하지 않는다 (P9b U6)', async () => {
    const fetchFn = install(routerWith({ '/api/chat': () => json(chatOut({ session_id: 'sess-abc' })) }))
    render(<ChatScreen />)
    await sendText('첫째')
    await screen.findAllByText('응답입니다')

    const first = callsTo(fetchFn, '/api/chat')[0]
    expect(headersOf(first)['X-Session-Id']).toBeUndefined()
    expect(window.localStorage.getItem(SESSION_STORAGE_KEY)).toBeNull()

    const user = await type('둘째')
    await user.click(screen.getByRole('button', { name: '보내기' }))
    await waitFor(() => expect(callsTo(fetchFn, '/api/chat')).toHaveLength(2))
    expect(headersOf(callsTo(fetchFn, '/api/chat')[1])['X-Session-Id']).toBeUndefined()
  })

  it('예전 세션 키가 남아 있어도 진입 시 복원·기록 요청에 헤더를 보내지 않는다', async () => {
    window.localStorage.setItem(SESSION_STORAGE_KEY, 'sess-old')
    const fetchFn = install(routerWith({}))
    render(<ChatScreen />)
    await waitFor(() => expect(callsTo(fetchFn, '/api/questions/pending')).toHaveLength(1))
    expect(headersOf(callsTo(fetchFn, '/api/questions/pending')[0])['X-Session-Id']).toBeUndefined()
    expect(headersOf(callsTo(fetchFn, '/api/chat/history?limit=50')[0])['X-Session-Id']).toBeUndefined()
  })
})

describe('대화 기록 불러오기 (P9b U6, 결정 I)', () => {
  const H = (id: number, role: 'user' | 'assistant', content: string, question_id: number | null = null) => ({
    id,
    role,
    content,
    question_id,
    created_at: '2026-11-15T09:00:00Z',
  })

  it('마운트 때 GET /api/chat/history?limit=50 한 번 — 서버 순서(오래된 것 → 최근) 그대로, 역할대로 그린다', async () => {
    const fetchFn = install(
      routerWith({
        '/api/chat/history?limit=50': () =>
          json([H(1, 'user', '첫째 발화'), H(2, 'assistant', '첫째 응답'), H(3, 'user', '둘째 발화'), H(4, 'assistant', '둘째 응답')]),
      }),
    )
    render(<ChatScreen />)
    await screen.findByText('둘째 응답')
    expect(callsTo(fetchFn, '/api/chat/history?limit=50')).toHaveLength(1)
    const list = screen.getByTestId('message-list')
    const rows = Array.from(list.querySelectorAll('[data-role]')).map((el) => [el.getAttribute('data-role'), el.textContent])
    expect(rows).toEqual([
      ['user', '첫째 발화'],
      ['bot', '첫째 응답'],
      ['user', '둘째 발화'],
      ['bot', '둘째 응답'],
    ])
    expect(screen.queryByText(NOTICE.empty)).toBeNull()
  })

  it('기록의 질문 줄에 같은 번호의 미답변 칩이 붙고, 질문 문장은 한 번만 보인다', async () => {
    install(
      routerWith({
        '/api/chat/history?limit=50': () =>
          json([H(1, 'user', '민지 만났어'), H(2, 'assistant', '민지가 누구죠?', 7), H(3, 'assistant', '이미 답한 질문', 6)]),
        '/api/questions/pending': () => json([pq(7, ['직장', '친구'], '민지가 누구죠?')]),
      }),
    )
    render(<ChatScreen />)
    const group = await screen.findByTestId('chips-7')
    expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['직장', '친구'])
    expect(screen.getAllByText('민지가 누구죠?')).toHaveLength(1)
    const bot = screen.getByText('민지가 누구죠?').closest('[data-role="bot"]') as HTMLElement
    expect(bot).toContainElement(group)
    // 이미 답한 질문(미답변 목록에 없음)은 칩 없이 문장만
    expect(screen.queryByTestId('chips-6')).toBeNull()
    expect(screen.getByText('이미 답한 질문')).toBeInTheDocument()
  })

  it('기록 개수 밖의 미답변 질문은 맨 앞에 복원된다', async () => {
    install(
      routerWith({
        '/api/chat/history?limit=50': () => json([H(10, 'user', '최근 발화')]),
        '/api/questions/pending': () => json([pq(2, ['가', '나'], '오래된 질문')]),
      }),
    )
    render(<ChatScreen />)
    await screen.findByTestId('chips-2')
    const rows = Array.from(screen.getByTestId('message-list').querySelectorAll('[data-role]')).map((el) => el.getAttribute('data-role'))
    expect(rows).toEqual(['bot', 'user'])
  })

  it('기록 조회가 실패하면 한 줄 안내 후 빈 채팅 — 입력은 막지 않고 미답변 칩은 복원된다', async () => {
    install(
      routerWith({
        '/api/chat/history?limit=50': () => json({ detail: { code: 'internal_error' } }, 500),
        '/api/questions/pending': () => json([pq(3, ['가', '나'], '남은 질문')]),
      }),
    )
    render(<ChatScreen />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.historyFailed)
    expect(screen.getByTestId('chips-3')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '메시지 입력' })).toBeEnabled()
  })

  it('대화 목록은 처음 기록을 받은 뒤에야 이름이 "대화"인 log 가 된다', async () => {
    let release: (r: Response) => void = () => {}
    const fetchFn = install(
      routerWith({
        '/api/chat/history?limit=50': () => new Promise<Response>((resolve) => (release = resolve)),
      }),
    )
    render(<ChatScreen />)
    await waitFor(() => expect(callsTo(fetchFn, '/api/chat/history?limit=50')).toHaveLength(1))
    expect(screen.queryByRole('log')).toBeNull()

    release(json([H(1, 'user', '지난 발화'), H(2, 'assistant', '지난 응답')]))
    const log = await screen.findByRole('log', { name: '대화' })
    expect(within(log).getByText('지난 발화')).toBeInTheDocument()
    expect(within(log).getByText('지난 응답')).toBeInTheDocument()
  })

  it('기록 조회가 실패해도 그 뒤에 대화 목록은 log 가 된다', async () => {
    install(
      routerWith({
        '/api/chat/history?limit=50': () => json({ detail: { code: 'internal_error' } }, 500),
      }),
    )
    render(<ChatScreen />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.historyFailed)
    expect(screen.getByRole('log', { name: '대화' })).toBeInTheDocument()
  })
})

describe('입력창', () => {
  it('Enter 는 전송, Shift+Enter 는 줄바꿈', async () => {
    const fetchFn = install(routerWith({ '/api/chat': () => json(chatOut()) }))
    render(<ChatScreen />)
    const user = userEvent.setup()
    const box = screen.getByRole('textbox', { name: '메시지 입력' })
    await user.type(box, '한 줄{Shift>}{Enter}{/Shift}두 줄')
    expect(callsTo(fetchFn, '/api/chat')).toHaveLength(0)
    expect(box).toHaveValue('한 줄\n두 줄')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(callsTo(fetchFn, '/api/chat')).toHaveLength(1))
    expect(JSON.parse((callsTo(fetchFn, '/api/chat')[0][1] as RequestInit).body as string)).toEqual({
      utterance: '한 줄\n두 줄',
    })
  })

  it('빈 입력은 보낼 수 없다', async () => {
    install(routerWith({}))
    render(<ChatScreen />)
    expect(screen.getByRole('button', { name: '보내기' })).toBeDisabled()
    await type('   ')
    expect(screen.getByRole('button', { name: '보내기' })).toBeDisabled()
  })

  it('응답을 기다리는 동안 타이핑 점이 보이고 끝나면 사라진다', async () => {
    let release: (r: Response) => void = () => {}
    install(
      routerWith({
        '/api/chat': () => new Promise<Response>((resolve) => (release = resolve)) as unknown as Response,
      }),
    )
    render(<ChatScreen />)
    const user = await sendText('기다려')
    expect(await screen.findByTestId('typing')).toBeInTheDocument()
    // R-U5-4: 보내는 중에는 새 글자를 써 넣어도 보내기 버튼이 비활성이다.
    await user.type(screen.getByRole('textbox', { name: '메시지 입력' }), '다음 말')
    expect(screen.getByRole('button', { name: '보내기' })).toBeDisabled()
    release(json(chatOut()))
    await screen.findByText('응답입니다')
    expect(screen.queryByTestId('typing')).toBeNull()
    expect(screen.getByRole('button', { name: '보내기' })).toBeEnabled()
  })

  it('한글 조합 중(isComposing) Enter 는 전송이 아니다 (R-U5-4)', async () => {
    const fetchFn = install(routerWith({ '/api/chat': () => json(chatOut()) }))
    render(<ChatScreen />)
    await type('안녕')
    fireEvent.keyDown(screen.getByRole('textbox', { name: '메시지 입력' }), { key: 'Enter', isComposing: true })
    expect(callsTo(fetchFn, '/api/chat')).toHaveLength(0)
  })

  it('확인 칩이 떠 있어도 입력은 막히지 않는다 (결정 E)', async () => {
    install(
      routerWith({ '/api/chat': () => json(chatOut({ pending_question: pq(7, ['네', '다른 사람이에요']) })) }),
    )
    render(<ChatScreen />)
    await sendText('민수 만났어')
    await screen.findByRole('button', { name: '네' })
    const box = screen.getByRole('textbox', { name: '메시지 입력' })
    expect(box).toBeEnabled()
    await userEvent.setup().type(box, '계속 말해도 돼')
    expect(box).toHaveValue('계속 말해도 돼')
  })
})

describe('확인 칩 (결정 E)', () => {
  // R-U5-1: 일부러 가나다 순이 아니고 앞뒤·연속 공백을 가진 문자열 — 정렬·trim·공백 정리 변이를 잡는다 (원칙7).
  const OPTIONS = ['  잘 모르겠어요', '아니요,   다른 사람이에요 ', '네, 같은 사람이에요  ']

  it('칩 글자와 순서가 options 와 같다 (reply 바로 아래)', async () => {
    install(routerWith({ '/api/chat': () => json(chatOut({ reply: '확인 부탁', pending_question: pq(7, OPTIONS) })) }))
    render(<ChatScreen />)
    await sendText('민수')
    const group = await screen.findByTestId('chips-7')
    const labels = within(group)
      .getAllByRole('button')
      .map((b) => b.textContent)
    expect(labels).toEqual(OPTIONS)
    const bot = screen.getByText('확인 부탁').closest('[data-role="bot"]') as HTMLElement
    expect(bot).toContainElement(group)
  })

  it('칩을 누르면 POST /api/answers/{id} 에 그 문자열이 {answer} 로 가고, 선택 고정·나머지 비활성', async () => {
    const fetchFn = install(
      routerWith({
        '/api/chat': () => json(chatOut({ pending_question: pq(7, OPTIONS) })),
        '/api/answers/7': () => json(chatOut()),
      }),
    )
    render(<ChatScreen />)
    await sendText('민수')
    const user = userEvent.setup()
    const group = await screen.findByTestId('chips-7')
    // 접근 이름은 공백을 정리하므로 이름이 아니라 순서(서버가 준 순서)로 집는다.
    const chips = () => within(group).getAllByRole('button')
    await user.click(chips()[1])

    await waitFor(() => expect(callsTo(fetchFn, '/api/answers/7')).toHaveLength(1))
    const [call] = callsTo(fetchFn, '/api/answers/7')
    expect((call[1] as RequestInit).method).toBe('POST')
    expect(JSON.parse((call[1] as RequestInit).body as string)).toEqual({ answer: OPTIONS[1] })

    const chosen = chips()[1]
    expect(chosen.textContent).toBe(OPTIONS[1])
    expect(chosen).toHaveAttribute('aria-pressed', 'true')
    for (const i of [0, 2]) {
      const b = chips()[i]
      expect(b.textContent).toBe(OPTIONS[i])
      expect(b).toHaveAttribute('aria-pressed', 'false')
      expect(b).toBeDisabled()
    }
    expect(chosen).toBeDisabled()
  })

  it('답 응답의 reply 가 이어 붙고, 새 pending_question 이면 그 아래 새 칩', async () => {
    install(
      routerWith({
        '/api/chat': () => json(chatOut({ reply: '첫 질문', pending_question: pq(7, ['예', '아니오']) })),
        '/api/answers/7': () =>
          json(chatOut({ reply: '이어지는 응답', pending_question: pq(8, ['오늘', '내일', '모레'], '언제인가요') })),
      }),
    )
    render(<ChatScreen />)
    await sendText('x')
    await userEvent.setup().click(await screen.findByRole('button', { name: '예' }))

    const next = await screen.findByText('이어지는 응답')
    const group = await screen.findByTestId('chips-8')
    expect(
      within(group)
        .getAllByRole('button')
        .map((b) => b.textContent),
    ).toEqual(['오늘', '내일', '모레'])
    // 새 칩은 이어 붙은 reply 의 말풍선 안에 있고, 앞 질문 칩은 그대로 고정돼 있다.
    expect(next.closest('[data-role="bot"]')).toContainElement(group)
    expect(screen.getByRole('button', { name: '예' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('첫 질문')).toBeInTheDocument()
  })

  it('진입 시 GET /api/questions/pending 으로 미답변 전부를 질문별로 복원한다', async () => {
    const fetchFn = install(
      routerWith({
        '/api/questions/pending': () => json([pq(3, ['가', '나'], '첫째 질문'), pq(4, ['다', '라', '마'], '둘째 질문')]),
      }),
    )
    render(<ChatScreen />)
    const g3 = await screen.findByTestId('chips-3')
    const g4 = await screen.findByTestId('chips-4')
    expect(within(g3).getAllByRole('button').map((b) => b.textContent)).toEqual(['가', '나'])
    expect(within(g4).getAllByRole('button').map((b) => b.textContent)).toEqual(['다', '라', '마'])
    expect(screen.getByText('첫째 질문')).toBeInTheDocument()
    expect(screen.getByText('둘째 질문')).toBeInTheDocument()
    expect(callsTo(fetchFn, '/api/questions/pending')).toHaveLength(1)
  })

  it.each(['already_answered', 'expired'])('답할 때 409 %s 면 그 질문 칩을 모두 비활성으로 두고 한 줄 안내', async (code) => {
    const fetchFn = install(
      routerWith({
        '/api/questions/pending': () => json([pq(3, ['가', '나']), pq(4, ['다', '라'])]),
        '/api/answers/3': () => json({ detail: { code } }, 409),
      }),
    )
    render(<ChatScreen />)
    await userEvent.setup().click(await screen.findByRole('button', { name: '가' }))
    expect(await screen.findByText(NOTICE.questionClosed)).toBeInTheDocument()

    const g3 = screen.getByTestId('chips-3')
    for (const b of within(g3).getAllByRole('button')) {
      expect(b).toBeDisabled()
      expect(b).toHaveAttribute('aria-pressed', 'false')
    }
    // 다른 질문의 칩은 영향이 없다. 재시도도 없다.
    for (const b of within(screen.getByTestId('chips-4')).getAllByRole('button')) expect(b).toBeEnabled()
    expect(callsTo(fetchFn, '/api/answers/3')).toHaveLength(1)
  })

  it('답 전송이 5xx 로 실패하면 안내 한 줄을 띄우고 칩은 다시 누를 수 있다', async () => {
    install(
      routerWith({
        '/api/questions/pending': () => json([pq(3, ['가', '나'])]),
        '/api/answers/3': () => json({ detail: { code: 'internal_error' } }, 500),
      }),
    )
    render(<ChatScreen />)
    await userEvent.setup().click(await screen.findByRole('button', { name: '가' }))
    expect(await screen.findByText(NOTICE.failed)).toBeInTheDocument()
    for (const b of within(screen.getByTestId('chips-3')).getAllByRole('button')) expect(b).toBeEnabled()
  })
})

describe('오류 안내', () => {
  it('POST /api/chat 이 5xx 면 안내 한 줄', async () => {
    install(routerWith({ '/api/chat': () => json({ detail: { code: 'internal_error' } }, 500) }))
    render(<ChatScreen />)
    await sendText('안녕')
    expect(await screen.findByText(NOTICE.failed)).toBeInTheDocument()
    expect(screen.getByText('안녕')).toBeInTheDocument()
  })

  it('네트워크 실패(fetch 거부)면 안내 한 줄', async () => {
    install(
      routerWith({
        '/api/chat': () => {
          throw new TypeError('Failed to fetch')
        },
      }),
    )
    render(<ChatScreen />)
    await sendText('안녕')
    expect(await screen.findByText(NOTICE.failed)).toBeInTheDocument()
  })

  it('진입 시 복원 요청만 실패하면 한 줄 안내가 뜨고 빈 상태 안내도 남는다 (R-U5-2)', async () => {
    install((url) => {
      if (url === '/api/chat/history?limit=50') return json([])
      throw new TypeError('Failed to fetch')
    })
    render(<ChatScreen />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.restoreFailed)
    expect(screen.getByText(NOTICE.empty)).toBeInTheDocument()
  })

  it('기록·복원 요청이 모두 실패하면 기록 실패 안내 한 줄과 빈 상태 안내가 남는다', async () => {
    install(() => {
      throw new TypeError('Failed to fetch')
    })
    render(<ChatScreen />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.historyFailed)
    expect(screen.getByText(NOTICE.empty)).toBeInTheDocument()
  })
})

describe('보낸 말마다 번호를 붙이고, 답하지 못한 말을 알려 준다', () => {
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
  const turn = (status: 'running' | 'done' | 'failed', error: 'ai_unavailable' | null = null) => ({
    key: '3f2b8c1e-0000-4000-8000-000000000001',
    status,
    error,
  })
  const bubbles = () =>
    Array.from(screen.getByTestId('message-list').querySelectorAll('[data-role]')).map((el) => [
      el.getAttribute('data-role'),
      el.querySelector('p')?.textContent ?? el.textContent,
    ])

  it('말 하나에 UUID 하나를 보내고, 다음 말에는 새 것을 보낸다', async () => {
    const fetchFn = install(routerWith({ '/api/chat': () => json(chatOut()) }))
    render(<ChatScreen />)
    await sendText('안녕')
    await screen.findByText('응답입니다')
    await sendText('또 안녕')
    await waitFor(() => expect(screen.getAllByText('응답입니다')).toHaveLength(2))

    const keys = callsTo(fetchFn, '/api/chat').map((call) => headersOf(call)['Idempotency-Key'])
    expect(keys).toEqual([expect.stringMatching(UUID), expect.stringMatching(UUID)])
    expect(keys[0]).not.toBe(keys[1])
  })

  it('답하지 못한 말은 그대로 두고 아래에 알린 뒤, 다음 말을 보낼 수 있다', async () => {
    const replies = [
      chatOut({ turn: turn('failed', 'ai_unavailable'), reply: null, stored: null }),
      chatOut({ reply: '이제 됩니다' }),
    ]
    install(routerWith({ '/api/chat': () => json(replies.shift()) }))
    render(<ChatScreen />)
    await sendText('민수랑 저녁')
    await screen.findByText(NOTICE.turnFailed)
    expect(screen.queryByRole('link', { name: NOTICE.personsLink })).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    await sendText('다시 민수랑 저녁')
    await screen.findByText('이제 됩니다')

    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', NOTICE.turnFailed],
      ['user', '다시 민수랑 저녁'],
      ['bot', '이제 됩니다'],
    ])
  })

  it('칩 하나에도 UUID 하나를 보낸다', async () => {
    const fetchFn = install(
      routerWith({
        '/api/questions/pending': () => json([pq(3, ['가', '나']), pq(4, ['다', '라'])]),
        '/api/answers/3': () => json(chatOut()),
        '/api/answers/4': () => json(chatOut()),
      }),
    )
    render(<ChatScreen />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: '가' }))
    await user.click(screen.getByRole('button', { name: '다' }))
    await waitFor(() => expect(screen.getAllByText('응답입니다')).toHaveLength(2))

    const keys = ['/api/answers/3', '/api/answers/4'].flatMap((path) =>
      callsTo(fetchFn, path).map((call) => headersOf(call)['Idempotency-Key']),
    )
    expect(keys).toEqual([expect.stringMatching(UUID), expect.stringMatching(UUID)])
    expect(keys[0]).not.toBe(keys[1])
  })

  it('칩 답을 처리하지 못하면 알리고, 고른 칩은 잠긴 채 남아 다시 보내지 않는다', async () => {
    const fetchFn = install(
      routerWith({
        '/api/questions/pending': () => json([pq(3, ['가', '나'])]),
        '/api/answers/3': () =>
          json(chatOut({ turn: turn('failed', 'ai_unavailable'), reply: null, stored: null })),
      }),
    )
    render(<ChatScreen />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: '가' }))
    await screen.findByText(NOTICE.turnFailed)
    await user.click(screen.getByRole('button', { name: '가' }))

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByRole('link', { name: NOTICE.personsLink })).toBeNull()
    expect(screen.getByRole('button', { name: '가' })).toHaveAttribute('aria-pressed', 'true')
    for (const name of ['가', '나']) expect(screen.getByRole('button', { name })).toBeDisabled()
    expect(callsTo(fetchFn, '/api/answers/3')).toHaveLength(1)
  })

  it('다시 열어도 답하지 못한 말 아래에만 알림이 보인다', async () => {
    const row = (id: number, role: string, content: string, of: unknown) => ({
      id,
      role,
      content,
      question_id: null,
      created_at: '2026-12-30T09:00:00Z',
      turn: of,
    })
    install(
      routerWith({
        '/api/chat/history?limit=50': () =>
          json([
            row(1, 'user', '옛 말', null),
            row(2, 'assistant', '옛 답', null),
            row(3, 'user', '실패한 말', turn('failed', 'ai_unavailable')),
            row(4, 'user', '저장된 말', turn('done')),
            row(5, 'assistant', '저장된 답', null),
            row(6, 'user', '도는 중인 말', turn('running')),
          ]),
      }),
    )
    render(<ChatScreen />)
    await screen.findByText('도는 중인 말')
    expect(bubbles()).toEqual([
      ['user', '옛 말'],
      ['bot', '옛 답'],
      ['user', '실패한 말'],
      ['bot', NOTICE.turnFailed],
      ['user', '저장된 말'],
      ['bot', '저장된 답'],
      ['user', '도는 중인 말'],
    ])
  })
})

describe('5xx 뒤에 저장됐는지 확인한다', () => {
  const HISTORY = '/api/chat/history?limit=50'
  const row = (id: number, role: 'user' | 'assistant', content: string, question_id: number | null = null) => ({
    id,
    role,
    content,
    question_id,
    created_at: '2026-12-30T09:00:00Z',
  })
  const failed = () => json({ detail: { code: 'internal_error' } }, 500)
  const inOrder = (...replies: (() => Response)[]): Handler => {
    let n = 0
    return () => replies[Math.min(n++, replies.length - 1)]()
  }
  const box = () => screen.getByRole('textbox', { name: '메시지 입력' })
  const bubbles = () =>
    Array.from(screen.getByTestId('message-list').querySelectorAll('[data-role]')).map((el) => [
      el.getAttribute('data-role'),
      el.querySelector('p')?.textContent ?? el.textContent,
    ])

  it('채팅이 이미 저장됐으면 그 답과 칩을 보여 주고 다시 보내라고 하지 않는다', async () => {
    const fetchFn = install(
      routerWith({
        '/api/chat': failed,
        [HISTORY]: inOrder(
          () => json([row(1, 'user', '지난 말'), row(2, 'assistant', '지난 답')]),
          () =>
            json([
              row(1, 'user', '지난 말'),
              row(2, 'assistant', '지난 답'),
              row(3, 'user', '민수랑 저녁'),
              row(4, 'assistant', '어느 민수인가요?', 9),
            ]),
        ),
        '/api/questions/pending': inOrder(
          () => json([]),
          () => json([pq(9, ['민수 (친구)', '민수 (직장)'], '어느 민수인가요?')]),
        ),
      }),
    )
    render(<ChatScreen />)
    await screen.findByText('지난 답')
    await sendText('민수랑 저녁')

    const chips = await screen.findByTestId('chips-9')
    expect(within(chips).getAllByRole('button').map((b) => b.textContent)).toEqual(['민수 (친구)', '민수 (직장)'])
    expect(bubbles()).toEqual([
      ['user', '지난 말'],
      ['bot', '지난 답'],
      ['user', '민수랑 저녁'],
      ['bot', '어느 민수인가요?'],
    ])
    expect(screen.queryByRole('alert')).toBeNull()
    expect(box()).toHaveValue('')
    expect(callsTo(fetchFn, '/api/chat')).toHaveLength(1)
  })

  it('저장되지 않았으면 쓴 글을 입력 칸에 돌려준다 — 예전에 쓴 같은 글에 속지 않는다', async () => {
    install(
      routerWith({
        '/api/chat': failed,
        [HISTORY]: () => json([row(1, 'user', '민수랑 저녁'), row(2, 'assistant', '지난 답')]),
      }),
    )
    render(<ChatScreen />)
    await screen.findByText('지난 답')
    await sendText('민수랑 저녁')

    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(box()).toHaveValue('민수랑 저녁')
    expect(bubbles()).toEqual([
      ['user', '민수랑 저녁'],
      ['bot', '지난 답'],
    ])
  })

  it('방금 성공한 같은 글이 기록에 있어도 두 번째 글이 저장된 것으로 보지 않는다', async () => {
    install(
      routerWith({
        '/api/chat': inOrder(() => json(chatOut({ reply: '첫 답' })), failed),
        [HISTORY]: inOrder(
          () => json([]),
          () => json([row(1, 'user', '안녕'), row(2, 'assistant', '첫 답')]),
        ),
      }),
    )
    render(<ChatScreen />)
    await sendText('안녕')
    await screen.findByText('첫 답')
    await sendText('안녕')

    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(box()).toHaveValue('안녕')
    expect(screen.getAllByText('첫 답')).toHaveLength(1)
  })

  it('기록을 다시 읽지 못해도 쓴 글은 남는다', async () => {
    install(routerWith({ '/api/chat': failed, [HISTORY]: inOrder(() => json([]), failed) }))
    render(<ChatScreen />)
    await sendText('민수랑 저녁')
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(box()).toHaveValue('민수랑 저녁')
  })

  it('처음 기록을 못 읽은 화면은 같은 글이 있어도 저장됐다고 단정하지 않는다', async () => {
    install(
      routerWith({
        '/api/chat': failed,
        [HISTORY]: inOrder(failed, () => json([row(1, 'user', '민수랑 저녁'), row(2, 'assistant', '지난 답')])),
      }),
    )
    render(<ChatScreen />)
    await screen.findByText(NOTICE.historyFailed)
    await sendText('민수랑 저녁')
    expect(await screen.findByText(NOTICE.failed)).toBeInTheDocument()
    expect(box()).toHaveValue('민수랑 저녁')
  })

  it('기다리는 동안 새로 친 글과 돌려받은 글이 둘 다 남는다', async () => {
    let release: (r: Response) => void = () => {}
    install(routerWith({ '/api/chat': () => new Promise<Response>((resolve) => (release = resolve)) }))
    render(<ChatScreen />)
    const user = await sendText('첫 글')
    await user.type(box(), '새 글')
    release(failed())
    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(box()).toHaveValue('첫 글\n새 글')
  })

  it('칩 답이 이미 저장됐으면 그 답을 보여 주고 칩은 고른 채로 둔다', async () => {
    install(
      routerWith({
        '/api/answers/3': failed,
        [HISTORY]: inOrder(
          () => json([row(1, 'assistant', '질문 3', 3)]),
          () => json([row(1, 'assistant', '질문 3', 3), row(2, 'user', '가', 3), row(3, 'assistant', '저장했어요')]),
        ),
        '/api/questions/pending': inOrder(
          () => json([pq(3, ['가', '나'])]),
          () => json([]),
        ),
      }),
    )
    render(<ChatScreen />)
    await userEvent.setup().click(await screen.findByRole('button', { name: '가' }))

    expect(await screen.findByText('저장했어요')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: '가' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: '나' })).toBeDisabled()
  })

  const busy = () => json({ detail: { code: 'busy' } }, 503)

  it('서버가 바빠서 돌려보낸 글은 기록을 다시 묻지 않고 바로 입력 칸에 돌려준다', async () => {
    const fetchFn = install(routerWith({ '/api/chat': busy }))
    render(<ChatScreen />)
    await sendText('민수랑 저녁')

    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(box()).toHaveValue('민수랑 저녁')
    expect(callsTo(fetchFn, HISTORY)).toHaveLength(1)
  })

  it('서버가 바빠서 돌려보낸 칩은 기록을 다시 묻지 않고 바로 다시 고를 수 있다', async () => {
    const fetchFn = install(
      routerWith({ '/api/answers/3': busy, '/api/questions/pending': () => json([pq(3, ['가', '나'])]) }),
    )
    render(<ChatScreen />)
    await userEvent.setup().click(await screen.findByRole('button', { name: '가' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(NOTICE.failed)
    expect(screen.getByRole('button', { name: '가' })).toBeEnabled()
    expect(callsTo(fetchFn, HISTORY)).toHaveLength(1)
  })
})

describe('인물 카드 링크', () => {
  it('stored.persons > 0 이면 #/persons 링크가 붙는다', async () => {
    install(routerWith({ '/api/chat': () => json(chatOut({ stored: { persons: 1, events: 0, schedules: 0 } })) }))
    render(<ChatScreen />)
    await sendText('x')
    expect(await screen.findByRole('link', { name: NOTICE.personsLink })).toHaveAttribute('href', '#/persons')
  })

  it('stored.events > 0 이어도 링크가 붙는다', async () => {
    install(routerWith({ '/api/chat': () => json(chatOut({ stored: { persons: 0, events: 2, schedules: 0 } })) }))
    render(<ChatScreen />)
    await sendText('x')
    expect(await screen.findByRole('link', { name: NOTICE.personsLink })).toBeInTheDocument()
  })

  it('저장된 인물·사건이 없으면(일정만 있어도) 링크가 없다', async () => {
    install(routerWith({ '/api/chat': () => json(chatOut({ stored: { persons: 0, events: 0, schedules: 3 } })) }))
    render(<ChatScreen />)
    await sendText('x')
    await screen.findByText('응답입니다')
    expect(screen.queryByRole('link')).toBeNull()
  })
})
