/// <reference lib="dom" />
import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectNoStrayRequests, freezeClock, installFakeApi, type ApiTable } from './fixtures.ts'

const CAMELLIA = 'rgb(168, 50, 63)'
const MIN_TARGET = 44

const ME = { id: 'u-ctl', username: 'ctl_user', nickname: '봄날' }
const UNAUTHENTICATED = { status: 401, json: { detail: { code: 'unauthenticated' } } }
const PERSONS = [
  { id: 3, display_name: '김민수', relation_tag: '직장', hierarchy: '상', last_contact_at: '2026-10-14T09:00:00+09:00', aliases: ['팀장님'] },
  { id: 8, display_name: '최지우', relation_tag: '친구', hierarchy: '동', last_contact_at: null, aliases: [] },
]
const CARD_3 = {
  person: { id: 3, display_name: '김민수', relation_tag: '직장', hierarchy: '상' },
  aliases: ['팀장님'],
  last_contact_at: '2026-10-14T09:00:00+09:00',
  facts: [{ id: 11, key: 'likes', value: '따뜻한 아메리카노', updated_at: '2026-10-14T09:00:00+09:00', source_count: 1 }],
  patterns: [],
  timeline: [{ id: 31, type: 'praise', content: '보고서를 칭찬해 주셨다', occurred_at: '2026-10-14T09:00:00+09:00' }],
  upcoming_schedules: [{ id: 7, title: '분기 계획 회의', scheduled_at: '2026-10-16T10:00:00+09:00', briefed_at: null }],
}
const Q5 = { question_id: 5, status: 'pending', kind: 'identity', question: '말씀하신 민수가 이 사람인가요?', options: ['김민수 (직장)', '새로운 사람', '아니요'] }
const BRIEFING_7 = {
  schedule: { id: 7, title: '분기 계획 회의', scheduled_at: '2026-10-16T10:00:00+09:00' },
  person: { id: 3, display_name: '김민수' },
  generated_at: '2026-10-15T08:00:00+09:00',
  composer: 'llm',
  pattern_sentences: [],
  lines: [{ text: '다음 달에 회사를 옮겨요', basis: { fact_keys: [], event_ids: [] } }],
  suggestion: null,
  push: '김민수 브리핑',
  trace_id: 70,
}

const SIGNED_IN: ApiTable = {
  'GET /api/auth/me': { json: ME },
  'GET /api/persons': { json: PERSONS },
  'GET /api/persons/3': { json: CARD_3 },
  'GET /api/events/31/raw': { json: { event_id: 31, person_id: 3, type: 'praise', content: '보고서를 칭찬해 주셨다', occurred_at: '2026-10-14T09:00:00+09:00', raw_utterance: '김팀장님이 보고서를 칭찬해 주셨다' } },
  'GET /api/persons/3/facts/11/sources': { json: { fact: { id: 11, key: 'likes', value: '따뜻한 아메리카노' }, sources: [{ event_id: 34, type: 'other', content: '커피', occurred_at: '2026-10-13T08:30:00+09:00', raw_utterance: '아메리카노만 드시더라' }] } },
  'GET /api/questions/pending': { json: [Q5] },
  'GET /api/briefings': { json: [BRIEFING_7] },
  'GET /api/auth/mcp-token': { json: { active: true, created_at: '2026-10-14T09:00:00+09:00', expires_at: '2026-10-21T09:00:00+09:00', last_used_at: null } },
  'POST /api/chat': { json: { turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null, retry_until: null }, reply: '기록했어요.', session_id: 's', stored: { persons: 0, events: 1, schedules: 0 }, pending_question: null, stop_reason: null, trace_ids: [1] } },
}

interface Screen {
  name: string
  url: string
  table?: ApiTable
  ready: (page: Page) => Promise<void>
}

const SCREENS: Screen[] = [
  {
    name: 'login',
    url: '/#/chat',
    table: { 'GET /api/auth/me': UNAUTHENTICATED },
    ready: async (page) => {
      await expect(page.getByRole('button', { name: '로그인' })).toBeVisible()
    },
  },
  {
    name: 'signup',
    url: '/#/chat',
    table: { 'GET /api/auth/me': UNAUTHENTICATED },
    ready: async (page) => {
      await page.getByRole('button', { name: '계정 만들기' }).click()
      await expect(page.getByRole('button', { name: '가입하기' })).toBeVisible()
      await page.getByLabel('아이디', { exact: true }).fill('ctl_user')
      await page.getByLabel('닉네임', { exact: true }).fill('봄날')
    },
  },
  {
    name: 'chat',
    url: '/#/chat',
    ready: async (page) => {
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
      const input = page.getByRole('textbox', { name: '메시지 입력' })
      await input.fill('민수랑 점심 먹었어')
      await input.press('Enter')
      await expect(page.getByText('기록했어요.')).toBeVisible()
    },
  },
  {
    name: 'chat-locked',
    url: '/#/chat',
    table: { 'GET /api/auth/me': { json: { ...ME, notice_required: true } } },
    ready: async (page) => {
      await expect(page.getByTestId('notice-panel')).toBeVisible()
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
    },
  },
  {
    name: 'persons',
    url: '/#/persons',
    ready: async (page) => {
      await expect(page.getByTestId('person-tile')).toHaveCount(PERSONS.length)
    },
  },
  {
    name: 'person-card',
    url: '/#/persons/3',
    ready: async (page) => {
      const card = page.getByTestId('person-card')
      await card.getByRole('button', { name: '근거 보기' }).click()
      await expect(card.getByText('아메리카노만 드시더라')).toBeVisible()
      const event = card.getByTestId('timeline-31')
      await event.getByRole('button', { name: '원문 펼치기' }).click()
      await expect(event.getByTestId('raw-utterance')).toBeVisible()
    },
  },
  {
    name: 'briefings',
    url: '/#/briefings',
    ready: async (page) => {
      await expect(page.getByTestId('briefing-7')).toBeVisible()
    },
  },
  {
    name: 'connect',
    url: '/#/connect',
    ready: async (page) => {
      await expect(page.getByTestId('mcp-status')).toBeVisible()
    },
  },
  {
    name: 'drawer',
    url: '/#/chat',
    ready: async (page) => {
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
      const menu = page.getByRole('button', { name: '메뉴 열기' })
      if (await menu.isVisible()) {
        await menu.click()
        await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeVisible()
      }
    },
  },
]

const VIEWPORTS = [
  { width: 390, height: 844 },
  { width: 1280, height: 900 },
] as const

async function open(page: Page, baseURL: string, screen: Screen) {
  await freezeClock(page)
  const api = await installFakeApi(page, baseURL, { ...SIGNED_IN, ...screen.table })
  await page.goto(screen.url)
  await screen.ready(page)
  return api
}

async function targetBoxes(page: Page) {
  return page.evaluate(() => {
    const controls = document.querySelectorAll<HTMLElement>('button, a[href], input, textarea, select')
    const out: { control: string; width: number; height: number }[] = []
    for (const el of controls) {
      const target = el instanceof HTMLInputElement && el.type === 'checkbox' ? (el.closest('label') ?? el) : el
      const rect = target.getBoundingClientRect()
      const style = getComputedStyle(el)
      if (rect.width === 0 || rect.height === 0 || style.visibility === 'hidden') continue
      const name = el.getAttribute('aria-label') ?? (el.textContent ?? '').trim().slice(0, 20)
      out.push({ control: `${el.tagName.toLowerCase()} "${name}"`, width: Math.round(rect.width), height: Math.round(rect.height) })
    }
    return out
  })
}

for (const viewport of VIEWPORTS) {
  for (const screen of SCREENS) {
    test(`every control on ${screen.name} at ${viewport.width}px is at least 44x44`, async ({ page, baseURL }) => {
      await page.setViewportSize(viewport)
      const api = await open(page, baseURL!, screen)
      const boxes = await targetBoxes(page)
      expect(boxes.length).toBeGreaterThan(0)
      const small = boxes.filter((b) => b.width < MIN_TARGET || b.height < MIN_TARGET)
      expect(small, 'controls under 44x44 CSS px').toEqual([])
      expectNoStrayRequests(api, baseURL!)
    })
  }
}

interface FocusMark {
  control: string
  style: string
  color: string
  width: number
}

async function focusMark(page: Page): Promise<FocusMark | null> {
  return page.evaluate(() => {
    const active = document.activeElement as HTMLElement | null
    if (!active || active === document.body) return null
    const name = active.getAttribute('aria-label') ?? (active.textContent ?? '').trim().slice(0, 20)
    let el: HTMLElement | null = active
    for (let depth = 0; el && depth < 3; depth++, el = el.parentElement) {
      const style = getComputedStyle(el)
      if (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) {
        return { control: `${active.tagName.toLowerCase()} "${name}"`, style: style.outlineStyle, color: style.outlineColor, width: parseFloat(style.outlineWidth) }
      }
    }
    return { control: `${active.tagName.toLowerCase()} "${name}"`, style: 'none', color: '', width: 0 }
  })
}

async function tabThrough(page: Page, limit = 40) {
  const marks: FocusMark[] = []
  const seen = new Set<string>()
  for (let i = 0; i < limit; i++) {
    await page.keyboard.press('Tab')
    const id = await page.evaluate(() => {
      const el = document.activeElement as (HTMLElement & { __tabId?: number }) | null
      if (!el || el === document.body) return 'body'
      const w = window as unknown as { __nextTabId?: number }
      if (el.__tabId === undefined) el.__tabId = w.__nextTabId = (w.__nextTabId ?? 0) + 1
      return String(el.__tabId)
    })
    if (id === 'body' || seen.has(id)) break
    seen.add(id)
    const mark = await focusMark(page)
    if (mark) marks.push(mark)
  }
  return marks
}

for (const screen of SCREENS.filter((s) => s.name !== 'drawer')) {
  test(`keyboard focus on ${screen.name} shows a solid camellia outline on every stop`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    const api = await open(page, baseURL!, screen)
    await page.locator('body').click({ position: { x: 1, y: 1 } })
    const marks = await tabThrough(page)
    expect(marks.length).toBeGreaterThan(1)
    const weak = marks.filter((m) => m.style !== 'solid' || m.color !== CAMELLIA || m.width < 2)
    expect(weak, 'focus stops without a solid camellia outline of at least 2px').toEqual([])
    expectNoStrayRequests(api, baseURL!)
  })
}

test('the chat input box shows a solid camellia outline while the message field has focus', async ({ page, baseURL }) => {
  const api = await open(page, baseURL!, SCREENS.find((s) => s.name === 'chat')!)
  const field = page.getByRole('textbox', { name: '메시지 입력' })
  await field.focus()
  const box = field.locator('..')
  await expect(box).toHaveCSS('outline-style', 'solid')
  await expect(box).toHaveCSS('outline-color', CAMELLIA)
  await field.blur()
  await expect(box).toHaveCSS('outline-style', 'none')
  expectNoStrayRequests(api, baseURL!)
})

async function inputColour(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probe = document.createElement('div')
    probe.style.color = 'var(--input)'
    document.body.append(probe)
    const rgb = getComputedStyle(probe).color
    probe.remove()
    return rgb
  })
}

async function boundary(control: Locator) {
  return control.evaluate((el) => {
    for (let node: HTMLElement | null = el as HTMLElement, depth = 0; node && depth < 2; depth++, node = node.parentElement) {
      const style = getComputedStyle(node)
      if (parseFloat(style.borderTopWidth) > 0) return { color: style.borderTopColor, width: parseFloat(style.borderTopWidth) }
    }
    return { color: 'none', width: 0 }
  })
}

const BOUNDED: { screen: string; controls: (page: Page) => Locator[] }[] = [
  { screen: 'login', controls: (page) => [page.getByLabel('아이디', { exact: true }), page.getByLabel('비밀번호', { exact: true })] },
  {
    screen: 'signup',
    controls: (page) => [
      page.getByLabel('아이디', { exact: true }),
      page.getByLabel('닉네임', { exact: true }),
      page.getByLabel('비밀번호', { exact: true }),
      page.getByLabel('비밀번호 확인'),
      page.getByRole('button', { name: '아이디 중복 확인' }),
      page.getByRole('checkbox'),
    ],
  },
  { screen: 'chat', controls: (page) => [page.getByRole('textbox', { name: '메시지 입력' }), ...[0, 1, 2].map((i) => page.getByTestId('chips-5').getByRole('button').nth(i))] },
  { screen: 'persons', controls: (page) => [page.getByTestId('person-search')] },
  { screen: 'briefings', controls: (page) => [page.getByRole('button', { name: '지금 브리핑' })] },
]

for (const { screen: name, controls } of BOUNDED) {
  test(`fields, chips and outline buttons on ${name} are edged in the --input colour`, async ({ page, baseURL }) => {
    const api = await open(page, baseURL!, SCREENS.find((s) => s.name === name)!)
    const expected = await inputColour(page)
    expect(expected).toBe('rgb(154, 129, 112)')
    for (const control of controls(page)) {
      await expect(control).toBeVisible()
      const what = await control.evaluate((el) => el.outerHTML.slice(0, 80))
      await expect.poll(() => boundary(control), what).toEqual({ color: expected, width: expect.any(Number) })
      expect((await boundary(control)).width, what).toBeGreaterThanOrEqual(1)
    }
    expectNoStrayRequests(api, baseURL!)
  })
}
