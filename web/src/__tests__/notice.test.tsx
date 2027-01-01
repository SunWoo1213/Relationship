// P9d U9a — 가입 전송 고지 체크 · 재고지 안내 영역(전송 자리 세 곳 잠금) · 403 notice_required 처리 (D20 확정 문구 ④⑤, 결정 27·28·29).
// 실제 네트워크 없음: fetch 는 가짜. 문구는 D20 결정 카드의 글자를 이 파일에 그대로 옮겨 적은 리터럴로 단언한다
// (구현 상수를 import 해 비교하지 않는다 — 상수가 틀리면 같이 틀려 통과하는 것을 막는다).
//
// 이 파일이 보장하는 것의 범위(jsdom): "잠금 속성(disabled·aria)이 붙는다" 와 "처리 함수 가드가 직접 불려도 호출 0" 까지다.
// jsdom 은 브라우저가 지키는 잠금을 지키지 않으므로 "사용자 조작으로 실제 전송이 나가지 않는다" 는 이 파일이 아니라
// E2E(web/e2e/notice.spec.ts)가 판정한다. 시험 이름도 그 범위만 말한다.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '@/App'
import { AUTH_NOTICE } from '@/screens/AuthScreen'
import { installFakeMatchMedia } from './helpers'

// D20 ④ — 가입 고지 문단(= ⑤ 안내 영역 문단)
const PARAGRAPH =
  '이 서비스는 입력한 대화를 분석하고 기억하기 위해 그 문장을 OpenAI API로 전송합니다. 대화에 나오는 다른 사람에 관한 내용도 함께 전송·저장될 수 있습니다. 저장된 내용은 브리핑을 만들거나 질문에 답하거나 기억을 정리하는 과정에서 다시 OpenAI API로 전송될 수 있습니다. 동의를 거쳐 저장한 민감한 기록은 다시 전송하지 않습니다. 주민등록번호·여권번호·운전면허번호·계좌번호·카드번호·비밀번호로 보이는 부분은 전송 전에 가리고, 민감할 수 있는 내용은 보내기 전에 한 번 더 묻습니다. 다만 모든 경우를 찾아내지는 못합니다.'
const CHECK_LABEL = '위 안내를 확인했고 동의합니다(필수)'
// D20 ⑤ — 재고지 안내 영역
const PANEL_TITLE = '대화 전송 안내'
const PANEL_LOCK = '동의하기 전에는 대화를 보낼 수 없어요.'
const PANEL_BUTTON = '동의하고 계속하기'
// 결정 28 — 동의 실패 안내(기존 문구 그대로. 새 문구가 아니다)
const FAILED = '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.'
// 브리핑 화면의 기존 실패 문구(결정 29: 403 은 이 문구를 띄우지 않는다)
const RUN_FAILED = '브리핑을 만들지 못했어요. 잠시 후 다시 시도해 주세요.'

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const UNAUTH = () => json({ detail: { code: 'unauthenticated' } }, 401)
const ME = { id: 'u1', username: 'minji_01', nickname: '민지' }
const ME_NOTICE = { ...ME, notice_required: true }
const ME_OK = { ...ME, notice_required: false }
const NOTICE_403 = () => json({ detail: { code: 'notice_required' } }, 403)
const NO_CONTENT = () => new Response(null, { status: 204 })

function install(table: Record<string, Handler>) {
  const defaults: Record<string, Handler> = {
    'GET /api/chat/history?limit=50': () => json([]),
    'GET /api/questions/pending': () => json([]),
    'GET /api/persons': () => json([]),
    'GET /api/briefings': () => json([]),
  }
  const merged = { ...defaults, ...table }
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`
    if (!merged[key]) throw new Error(`예상하지 못한 요청: ${key}`)
    return Promise.resolve(merged[key](String(input), init ?? {}))
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function callsTo(fn: ReturnType<typeof install>, key: string) {
  return fn.mock.calls.filter(([url, init]) => `${(init as RequestInit)?.method ?? 'GET'} ${String(url)}` === key)
}

const panel = () => screen.queryByTestId('notice-panel')
const input = () => screen.getByRole('textbox', { name: '메시지 입력' }) as HTMLTextAreaElement
const acceptButton = () => screen.getByRole('button', { name: PANEL_BUTTON })
const QUESTION = { question_id: 3, status: 'pending', kind: 'identity', question: '질문', options: ['가', '나'] }
const RECORD = {
  schedule: { id: 2, title: '저녁 약속', scheduled_at: '2026-10-13T06:00:00Z' },
  person: { id: 102, display_name: '철수' },
  generated_at: '2026-10-13T00:00:00Z',
  composer: 'template',
  pattern_sentences: [],
  lines: [],
  suggestion: null,
  push: '철수 브리핑',
  trace_id: 20,
}

beforeEach(() => {
  installFakeMatchMedia(1280)
  window.localStorage.clear()
  window.history.replaceState(null, '', '#/chat')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.history.replaceState(null, '', '#/chat')
})

describe('가입 화면 — 고지 문단·필수 체크', () => {
  async function openSignup(table: Record<string, Handler> = {}) {
    const fetchFn = install({ 'GET /api/auth/me': UNAUTH, ...table })
    render(<App />)
    await screen.findByRole('heading', { name: AUTH_NOTICE.titleLogin })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: AUTH_NOTICE.toSignup }))
    await screen.findByRole('heading', { name: AUTH_NOTICE.titleSignup })
    return { fetchFn, user }
  }

  async function fillSignup(user: ReturnType<typeof userEvent.setup>) {
    await user.type(screen.getByLabelText(AUTH_NOTICE.username, { exact: true }), 'minji_01')
    await user.type(screen.getByLabelText(AUTH_NOTICE.nickname, { exact: true }), '민지')
    await user.type(screen.getByLabelText(AUTH_NOTICE.password, { exact: true }), 'password-1')
    await user.type(screen.getByLabelText(AUTH_NOTICE.confirm), 'password-1')
  }

  it('가입 화면에 D20 ④ 고지 문단과 체크 문구가 글자 그대로 있다', async () => {
    await openSignup()
    expect(screen.getByTestId('privacy-notice').textContent).toBe(PARAGRAPH)
    expect(screen.getByLabelText(CHECK_LABEL)).toHaveAttribute('type', 'checkbox')
    expect(screen.getByLabelText(CHECK_LABEL)).not.toBeChecked()
  })

  it('가입 체크 상자에 aria-required="true" 가 붙고 네이티브 required 는 없다', async () => {
    await openSignup()
    const box = screen.getByLabelText(CHECK_LABEL)
    expect(box).toHaveAttribute('aria-required', 'true')
    expect(box).not.toHaveAttribute('required')
  })

  it('로그인 화면에는 고지 문단·체크가 없다', async () => {
    install({ 'GET /api/auth/me': UNAUTH })
    render(<App />)
    await screen.findByRole('heading', { name: AUTH_NOTICE.titleLogin })
    expect(screen.queryByTestId('privacy-notice')).toBeNull()
    expect(screen.queryByLabelText(CHECK_LABEL)).toBeNull()
  })

  it('체크 없이는 가입 버튼이 비활성이고, 체크하면 활성, 체크를 풀면 다시 비활성', async () => {
    const { fetchFn, user } = await openSignup({ 'POST /api/auth/signup': () => json(ME, 201) })
    await fillSignup(user)
    const submit = screen.getByRole('button', { name: AUTH_NOTICE.submitSignup })
    expect(submit).toBeDisabled()
    await user.click(submit)
    expect(callsTo(fetchFn, 'POST /api/auth/signup')).toHaveLength(0)
    await user.click(screen.getByLabelText(CHECK_LABEL))
    expect(submit).toBeEnabled()
    await user.click(screen.getByLabelText(CHECK_LABEL))
    expect(submit).toBeDisabled()
  })

  it('체크 없이 폼 submit 이벤트가 와도 POST /auth/signup 은 0 이다 (onSubmit 이 체크를 다시 확인)', async () => {
    const { fetchFn, user } = await openSignup({ 'POST /api/auth/signup': () => json(ME, 201) })
    await fillSignup(user)
    fireEvent.submit(document.getElementById('auth-form') as HTMLFormElement)
    // 가입 요청이 나갔다면 이 사이에 호출이 잡힌다 — 비동기 한 바퀴를 기다린 뒤 0 을 확인한다.
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/auth/signup')).toHaveLength(0)
    // 같은 submit 이벤트도 체크한 뒤에는 가입 1회로 이어진다(가드가 체크 여부만 본다).
    await user.click(screen.getByLabelText(CHECK_LABEL))
    fireEvent.submit(document.getElementById('auth-form') as HTMLFormElement)
    await waitFor(() => expect(callsTo(fetchFn, 'POST /api/auth/signup')).toHaveLength(1))
  })

  it('가입 본문의 privacy_notice_accepted 는 JSON 불리언 true 다(문자열·숫자 아님)', async () => {
    const { fetchFn, user } = await openSignup({ 'POST /api/auth/signup': () => json(ME, 201) })
    await fillSignup(user)
    await user.click(screen.getByLabelText(CHECK_LABEL))
    await user.click(screen.getByRole('button', { name: AUTH_NOTICE.submitSignup }))
    await screen.findByRole('textbox', { name: '메시지 입력' })
    const raw = String((callsTo(fetchFn, 'POST /api/auth/signup')[0][1] as RequestInit).body)
    expect(JSON.parse(raw).privacy_notice_accepted).toBe(true)
    expect(raw).toContain('"privacy_notice_accepted":true')
  })

  it('가입 ↔ 로그인 전환을 하면 체크가 풀린다', async () => {
    const { user } = await openSignup()
    await user.click(screen.getByLabelText(CHECK_LABEL))
    await user.click(screen.getByRole('button', { name: AUTH_NOTICE.toLogin }))
    await user.click(screen.getByRole('button', { name: AUTH_NOTICE.toSignup }))
    expect(screen.getByLabelText(CHECK_LABEL)).not.toBeChecked()
    expect(screen.getByRole('button', { name: AUTH_NOTICE.submitSignup })).toBeDisabled()
  })

  it('새 라우트(화면)가 생기지 않는다 — 가입 화면에서도 해시는 그대로', async () => {
    await openSignup()
    expect(window.location.hash).toBe('#/chat')
  })
})

describe('재고지 안내 영역 — notice_required 가 true 일 때만', () => {
  it('GET /auth/me 가 notice_required:true 면 채팅 화면에 안내 영역이 바로 뜨고 글자가 D20 ⑤ 와 같다', async () => {
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    const region = await screen.findByRole('region', { name: PANEL_TITLE })
    expect(region.querySelector('h2')?.textContent).toBe(PANEL_TITLE)
    expect(Array.from(region.querySelectorAll('p')).map((p) => p.textContent)).toEqual([PARAGRAPH, PANEL_LOCK])
    expect(acceptButton()).toBeEnabled()
    // 영역 안 버튼은 동의 하나뿐이다 — 닫기 버튼이 없다
    expect(region.querySelectorAll('button')).toHaveLength(1)
    expect(region.getAttribute('aria-describedby')).toBe(region.querySelector('p')?.id)
    // 대화 목록(빈 상태 안내)은 그대로 보인다
    expect(screen.getByTestId('message-list')).toBeVisible()
  })

  it('안내 영역은 대화 목록과 입력 칸 사이에 놓인다', async () => {
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    const list = screen.getByTestId('message-list')
    const follows = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    expect(follows(list, panel() as Node)).toBe(true)
    expect(follows(panel() as Node, input())).toBe(true)
  })

  it('안내 영역에는 모달·inert 가 없다(role=dialog·aria-modal·inert 속성 0)', async () => {
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.querySelector('[aria-modal],[inert],[role="dialog"]')).toBeNull()
  })

  it('로그인 응답이 notice_required:true 면 로그인 직후 채팅 화면에 안내 영역이 뜬다', async () => {
    install({
      'GET /api/auth/me': UNAUTH,
      'POST /api/auth/login': () => json(ME_NOTICE),
    })
    render(<App />)
    await screen.findByRole('heading', { name: AUTH_NOTICE.titleLogin })
    const user = userEvent.setup()
    await user.type(screen.getByLabelText(AUTH_NOTICE.username), 'minji_01')
    await user.type(screen.getByLabelText(AUTH_NOTICE.password, { exact: true }), 'password-1')
    await user.click(screen.getByRole('button', { name: AUTH_NOTICE.submitLogin }))
    expect(await screen.findByRole('region', { name: PANEL_TITLE })).toBeInTheDocument()
  })

  it.each([
    ['필드가 없다', ME],
    ['false 다', ME_OK],
  ])('notice_required 가 %s 면 안내 영역이 없고 입력 칸이 잠기지 않는다', async (_name, me) => {
    install({ 'GET /api/auth/me': () => json(me) })
    render(<App />)
    await screen.findByRole('textbox', { name: '메시지 입력' })
    expect(panel()).toBeNull()
    expect(screen.queryByText(PANEL_TITLE)).toBeNull()
    expect(input()).toBeEnabled()
    expect(input()).not.toHaveAttribute('aria-describedby')
  })

  it('다른 화면(인물·브리핑)에는 안내 영역이 그려지지 않는다', async () => {
    window.history.replaceState(null, '', '#/persons')
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    await screen.findByTestId('sidebar-nickname')
    expect(panel()).toBeNull()
    expect(screen.queryByText(PANEL_TITLE)).toBeNull()
  })

  it('안내 영역이 처음 그려질 때 포커스가 제목에 있고 동의 버튼에는 없다', async () => {
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    expect(screen.getByRole('heading', { name: PANEL_TITLE })).toHaveFocus()
    expect(acceptButton()).not.toHaveFocus()
  })

  it('처음부터 안내 영역이 떠 있을 때 Enter·Space 를 눌러도 동의 POST 는 0 이고 안내 영역이 그대로다', async () => {
    const fetchFn = install({ 'GET /api/auth/me': () => json(ME_NOTICE), 'POST /api/auth/privacy-notice': NO_CONTENT })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    await userEvent.setup().keyboard('{Enter} ')
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/auth/privacy-notice')).toHaveLength(0)
    expect(panel()).not.toBeNull()
  })
})

describe('잠금 속성 — 채팅 입력·칩 답변 (jsdom 이 보장하는 범위: 속성과 처리 함수 가드)', () => {
  it('잠기면 입력 칸·보내기 버튼에 disabled 가 붙고 입력 칸의 aria-describedby 가 잠금 안내 문장을 가리킨다', async () => {
    install({ 'GET /api/auth/me': () => json(ME_NOTICE) })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    expect(input()).toBeDisabled()
    expect(screen.getByRole('button', { name: '보내기' })).toBeDisabled()
    const describedBy = input().getAttribute('aria-describedby')
    expect(describedBy).toBeTruthy()
    expect(document.getElementById(describedBy as string)?.textContent).toBe(PANEL_LOCK)
  })

  it('잠기면 미답 질문의 칩 전부에 disabled 가 붙는다', async () => {
    install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'GET /api/questions/pending': () => json([QUESTION]),
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    const chips = await screen.findByTestId('chips-3')
    const buttons = Array.from(chips.querySelectorAll('button'))
    expect(buttons.map((b) => b.textContent)).toEqual(['가', '나'])
    buttons.forEach((b) => expect(b).toBeDisabled())
  })

  it('처리 함수 가드: 잠긴 채 입력 칸에 글자가 있고 Enter 처리기가 직접 불려도 POST /chat 호출은 0 이다', async () => {
    const fetchFn = install({ 'GET /api/auth/me': () => json(ME_NOTICE), 'POST /api/chat': () => json({}) })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    fireEvent.change(input(), { target: { value: '안녕' } })
    fireEvent.keyDown(input(), { key: 'Enter' })
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/chat')).toHaveLength(0)
    expect(screen.queryByText('안녕', { selector: '[data-role="user"]' })).toBeNull()
    expect(input().value).toBe('안녕') // 입력 중이던 글자는 지우지 않는다
  })

  it('잠긴 동안에는 답하지 못한 말의 "다시 시도" 도 누를 수 없다', async () => {
    const failed = { key: 'k1', status: 'failed', error: 'busy', retry_until: '2999-01-01T00:00:00Z' }
    install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'GET /api/chat/history?limit=50': () =>
        json([{ id: 1, role: 'user', content: '안녕', question_id: null, created_at: '2026-12-30T09:00:00Z', turn: failed }]),
    })
    render(<App />)
    expect(await screen.findByRole('button', { name: '다시 시도' })).toBeDisabled()
  })

  it('잠금이 없으면 같은 Enter 처리기가 POST /chat 을 1번 보낸다 (가드가 잠금 값만 본다)', async () => {
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_OK),
      'POST /api/chat': () =>
        json({ turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null, retry_until: null }, reply: '응답', session_id: 's', stored: { persons: 0, events: 0, schedules: 0 }, pending_question: null, stop_reason: null, trace_ids: [] }),
    })
    render(<App />)
    await screen.findByRole('textbox', { name: '메시지 입력' })
    fireEvent.change(input(), { target: { value: '안녕' } })
    fireEvent.keyDown(input(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetchFn, 'POST /api/chat')).toHaveLength(1))
  })

  it('브리핑 화면: 잠기면 "지금 브리핑" 에 disabled 가 붙고, 잠긴 이유 안내(안내 영역·잠금 문장)는 그려지지 않는다', async () => {
    window.history.replaceState(null, '', '#/briefings')
    install({ 'GET /api/auth/me': () => json(ME_NOTICE), 'GET /api/briefings': () => json([RECORD]) })
    render(<App />)
    const item = await screen.findByTestId('briefing-2')
    const run = item.querySelector('button') as HTMLButtonElement
    expect(run.textContent).toBe('지금 브리핑')
    expect(run).toBeDisabled()
    expect(panel()).toBeNull()
    expect(screen.queryByText(PANEL_LOCK)).toBeNull()
    expect(screen.queryByText(PANEL_TITLE)).toBeNull()
  })

  it('잠금이 없으면 브리핑 화면의 "지금 브리핑" 은 활성이다', async () => {
    window.history.replaceState(null, '', '#/briefings')
    install({ 'GET /api/auth/me': () => json(ME_OK), 'GET /api/briefings': () => json([RECORD]) })
    render(<App />)
    const item = await screen.findByTestId('briefing-2')
    expect(item.querySelector('button')).toBeEnabled()
  })
})

describe('잠금 중에도 열려 있는 자리 — 속성 수준', () => {
  it('이동 링크·"AI 연결"·로그아웃에 disabled·inert 가 없고, 인물 카드 화면이 열린다', async () => {
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'GET /api/persons': () => json([]),
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    const nav = screen.getByRole('navigation', { name: '주 메뉴' })
    for (const name of ['채팅', '인물', '브리핑']) {
      expect(screen.getByRole('link', { name })).not.toHaveAttribute('inert')
    }
    expect(screen.getByTestId('sidebar-connect')).toBeEnabled()
    expect(screen.getByRole('button', { name: '로그아웃' })).toBeEnabled()
    expect(nav.closest('[inert]')).toBeNull()
    await userEvent.setup().click(screen.getByRole('link', { name: '인물' }))
    await waitFor(() => expect(window.location.hash).toBe('#/persons'))
    expect(callsTo(fetchFn, 'GET /api/persons').length).toBeGreaterThan(0)
  })
})

describe('동의 — 버튼을 눌러야만, 1회', () => {
  it('동의하고 계속하기 → POST /auth/privacy-notice 1회(본문 없음) 뒤에 안내 영역이 걷히고 잠금이 풀린다. 입력 중이던 글자는 그대로이고 자동 재전송은 0', async () => {
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'POST /api/auth/privacy-notice': NO_CONTENT,
      'POST /api/chat': () => json({}),
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    fireEvent.change(input(), { target: { value: '남은 글자' } })
    expect(callsTo(fetchFn, 'POST /api/auth/privacy-notice')).toHaveLength(0) // 누르기 전에는 0
    await userEvent.setup().click(acceptButton())
    await waitFor(() => expect(panel()).toBeNull())
    const calls = callsTo(fetchFn, 'POST /api/auth/privacy-notice')
    expect(calls).toHaveLength(1)
    expect((calls[0][1] as RequestInit).body).toBeUndefined()
    expect(input()).toBeEnabled()
    expect(input().value).toBe('남은 글자')
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/chat')).toHaveLength(0) // 동의가 대화를 대신 보내지 않는다
  })

  it('동의에 성공하면 포커스가 채팅 입력 칸으로 가고(BODY 아님) 자동 전송은 0 이다 (R2-2)', async () => {
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'POST /api/auth/privacy-notice': NO_CONTENT,
      'POST /api/chat': () => json({}),
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    await userEvent.setup().click(acceptButton())
    await waitFor(() => expect(panel()).toBeNull())
    await waitFor(() => expect(input()).toHaveFocus())
    expect(document.body).not.toHaveFocus()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/chat')).toHaveLength(0)
  })

  it('요청이 끝나기 전에 동의 버튼을 다시 눌러도 요청은 1회다', async () => {
    let release: (r: Response) => void = () => {}
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'POST /api/auth/privacy-notice': () => new Promise<Response>((resolve) => (release = resolve)),
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    const user = userEvent.setup()
    await user.click(acceptButton())
    await user.click(acceptButton())
    expect(callsTo(fetchFn, 'POST /api/auth/privacy-notice')).toHaveLength(1)
    release(NO_CONTENT())
    await waitFor(() => expect(panel()).toBeNull())
  })

  it('동의가 풀리면 답하지 않은 칩이 다시 활성이다', async () => {
    install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'GET /api/questions/pending': () => json([QUESTION]),
      'POST /api/auth/privacy-notice': NO_CONTENT,
    })
    render(<App />)
    await screen.findByRole('region', { name: PANEL_TITLE })
    expect(await screen.findByRole('button', { name: '가' })).toBeDisabled()
    await userEvent.setup().click(acceptButton())
    await waitFor(() => expect(screen.getByRole('button', { name: '가' })).toBeEnabled())
  })
})

describe('동의 실패 (결정 28) — 기존 문구 재사용', () => {
  it('실패하면 안내 영역이 그대로 남고 버튼 위에 role=alert 로 기존 실패 문구가 보이며, 다시 누르면 그 줄이 지워진 채 요청한다', async () => {
    let n = 0
    let release: (r: Response) => void = () => {}
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME_NOTICE),
      'POST /api/auth/privacy-notice': () =>
        n++ === 0 ? json({ detail: { code: 'internal_error' } }, 500) : new Promise<Response>((resolve) => (release = resolve)),
    })
    render(<App />)
    const user = userEvent.setup()
    await screen.findByRole('region', { name: PANEL_TITLE })
    await user.click(acceptButton())
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toBe(FAILED)
    expect(alert.textContent).toBe(AUTH_NOTICE.failed)
    expect(panel()).not.toBeNull()
    // 버튼 위(문서 순서상 앞)에 있다
    expect(Boolean(alert.compareDocumentPosition(acceptButton()) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true)
    expect(acceptButton()).toBeEnabled()
    // 다시 누르면 줄이 지워진 채 요청이 나간다(두 번째 응답은 아직 대기 중)
    await user.click(acceptButton())
    await waitFor(() => expect(callsTo(fetchFn, 'POST /api/auth/privacy-notice')).toHaveLength(2))
    expect(screen.queryByRole('alert')).toBeNull()
    release(NO_CONTENT())
    await waitFor(() => expect(panel()).toBeNull())
  })
})

describe('403 notice_required 신호 (R-2) — 일반 실패와 다르게 처리', () => {
  it('POST /chat 403 → 안내 영역·일반 실패 문구 0·화면 사용자 줄 걷음·문장이 입력 칸으로 돌아옴·재전송 0·포커스가 제목(동의 버튼 아님)·이어진 Enter 로 동의 0', async () => {
    const fetchFn = install({ 'GET /api/auth/me': () => json(ME), 'POST /api/chat': NOTICE_403 })
    render(<App />)
    const user = userEvent.setup()
    await user.type(await screen.findByRole('textbox', { name: '메시지 입력' }), '안녕{Enter}')
    expect(await screen.findByRole('region', { name: PANEL_TITLE })).toBeInTheDocument()
    await waitFor(() => expect(input().value).toBe('안녕'))
    expect(screen.queryByText(FAILED)).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(document.querySelector('[data-role="user"]')).toBeNull()
    expect(screen.getByRole('heading', { name: PANEL_TITLE })).toHaveFocus()
    expect(acceptButton()).not.toHaveFocus()
    await user.keyboard('{Enter}') // 연달아 누른 Enter
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(callsTo(fetchFn, 'POST /api/auth/privacy-notice')).toHaveLength(0)
    expect(callsTo(fetchFn, 'POST /api/chat')).toHaveLength(1) // 자동 재전송 0
  })

  it('POST /chat 응답을 기다리는 사이 새로 친 글자가 있으면 403 뒤에도 덮지 않고, 보낸 문장을 그 앞에 돌려준다 (R2-3)', async () => {
    let release: (r: Response) => void = () => {}
    install({
      'GET /api/auth/me': () => json(ME),
      'POST /api/chat': () => new Promise<Response>((resolve) => (release = resolve)),
    })
    render(<App />)
    const user = userEvent.setup()
    await user.type(await screen.findByRole('textbox', { name: '메시지 입력' }), '첫 문장{Enter}')
    await waitFor(() => expect(input().value).toBe('')) // 보낸 뒤 입력 칸이 비워졌다
    fireEvent.change(input(), { target: { value: '새로 치는 중' } })
    release(NOTICE_403())
    expect(await screen.findByRole('region', { name: PANEL_TITLE })).toBeInTheDocument()
    expect(input().value).toBe('첫 문장\n새로 치는 중')
  })

  it('POST /answers/{id} 403 → 안내 영역·일반 실패 문구 0·칩은 선택이 풀리고 잠금 상태로 남는다', async () => {
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME),
      'GET /api/questions/pending': () => json([QUESTION]),
      'POST /api/answers/3': NOTICE_403,
    })
    render(<App />)
    await userEvent.setup().click(await screen.findByRole('button', { name: '가' }))
    expect(await screen.findByRole('region', { name: PANEL_TITLE })).toBeInTheDocument()
    expect(callsTo(fetchFn, 'POST /api/answers/3')).toHaveLength(1)
    expect(screen.queryByText(FAILED)).toBeNull()
    expect(screen.getByRole('button', { name: '가' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: '가' })).toBeDisabled()
  })

  it('POST /briefings/run 403 → 일반 실패 문구(runFailed) 0, 안내 영역 0, 버튼은 비활성', async () => {
    window.history.replaceState(null, '', '#/briefings')
    const fetchFn = install({
      'GET /api/auth/me': () => json(ME),
      'GET /api/briefings': () => json([RECORD]),
      'POST /api/briefings/run': NOTICE_403,
    })
    render(<App />)
    const item = await screen.findByTestId('briefing-2')
    const run = item.querySelector('button') as HTMLButtonElement
    await userEvent.setup().click(run)
    await waitFor(() => expect(run).toBeDisabled())
    expect(callsTo(fetchFn, 'POST /api/briefings/run')).toHaveLength(1)
    expect(screen.queryByText(RUN_FAILED)).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(run.textContent).toBe('지금 브리핑') // '브리핑 만드는 중' 에 머물지 않는다
    expect(panel()).toBeNull()
  })

  it('403 이어도 코드가 notice_required 가 아니면 잠기지 않고 일반 실패 문구가 뜬다', async () => {
    install({ 'GET /api/auth/me': () => json(ME), 'POST /api/chat': () => json({ detail: { code: 'forbidden' } }, 403) })
    render(<App />)
    const user = userEvent.setup()
    await user.type(await screen.findByRole('textbox', { name: '메시지 입력' }), '안녕{Enter}')
    expect((await screen.findByRole('alert')).textContent).toBe(FAILED)
    expect(panel()).toBeNull()
    expect(input()).toBeEnabled()
  })
})
