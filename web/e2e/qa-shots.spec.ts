import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Browser, type Page } from '@playwright/test'
import { expectNoStrayRequests, freezeClock, installFakeApi, type ApiTable } from './fixtures.ts'

const OUT_DIR = process.env.QA_SHOTS_DIR

const WIDTHS = [
  { width: 390, height: 844 },
  { width: 700, height: 1000 },
  { width: 1200, height: 860 },
] as const

const ME = { id: 'u-qa', username: 'qa_user', nickname: '봄날' }
const UNAUTHENTICATED = { status: 401, json: { detail: { code: 'unauthenticated' } } }

const PERSONS = [
  { id: 3, display_name: '김민수', relation_tag: '직장', hierarchy: '상', last_contact_at: '2026-10-14T09:00:00+09:00', aliases: ['팀장님', '김 부장'] },
  { id: 8, display_name: '최지우', relation_tag: '친구', hierarchy: '동', last_contact_at: '2026-10-12T19:00:00+09:00', aliases: [] },
  { id: 4, display_name: '이서준', relation_tag: '친구', hierarchy: '동', last_contact_at: null, aliases: ['서준이'] },
  { id: 12, display_name: '남궁하늘빛나래', relation_tag: '지인', hierarchy: '동', last_contact_at: '2026-09-01T09:00:00+09:00', aliases: [] },
  { id: 6, display_name: '정하늘', relation_tag: '가족', hierarchy: '하', last_contact_at: null, aliases: ['하늘이'] },
  { id: 9, display_name: '강다온', relation_tag: '직장', hierarchy: '하', last_contact_at: '2026-08-01T09:00:00+09:00', aliases: ['막내'] },
]

const CARD_3 = {
  person: { id: 3, display_name: '김민수', relation_tag: '직장', hierarchy: '상' },
  aliases: ['팀장님', '김 부장'],
  last_contact_at: '2026-10-14T09:00:00+09:00',
  facts: [
    { id: 11, key: 'likes', value: '아침에는 꼭 따뜻한 아메리카노를 마신다', updated_at: '2026-10-14T09:00:00+09:00', source_count: 1 },
    { id: 12, key: 'job', value: '다음 달에 다른 회사로 옮길 예정이다', updated_at: '2026-10-10T09:00:00+09:00', source_count: 0 },
  ],
  patterns: [{ id: 21, key: 'pattern:conflict', value: '일정 이야기로 두 번 부딪혔다', source_count: 2 }],
  timeline: [
    { id: 31, type: 'praise', content: '보고서를 칭찬해 주셨다', occurred_at: '2026-10-14T09:00:00+09:00' },
    { id: 32, type: 'meal', content: '팀 점심 식사', occurred_at: '2026-10-10T12:00:00+09:00' },
    { id: 33, type: 'conflict', content: '일정 문제로 말다툼이 있었다', occurred_at: '2026-10-02T15:00:00+09:00' },
  ],
  upcoming_schedules: [
    { id: 7, title: '분기 계획 회의', scheduled_at: '2026-10-16T10:00:00+09:00', briefed_at: null },
    { id: 9, title: '송별회 저녁', scheduled_at: '2026-10-30T19:00:00+09:00', briefed_at: null },
  ],
}

const RAW_31 = '어제 김팀장님이\n내 보고서를 칭찬해 주셨다 😀'
const FACT_SOURCES_11 = {
  fact: { id: 11, key: 'likes', value: '아침에는 꼭 따뜻한 아메리카노를 마신다' },
  sources: [
    { event_id: 34, type: 'other', content: '커피 이야기', occurred_at: '2026-10-13T08:30:00+09:00', raw_utterance: '민수 팀장님은 아침마다 따뜻한 아메리카노만 드시더라' },
  ],
}

const Q5 = { question_id: 5, status: 'pending', kind: 'identity', question: '말씀하신 민수가 이 사람인가요?', options: ['김민수 (직장)', '새로운 사람', '아니요'] }

const HISTORY = [
  { id: 1, role: 'user', content: '어제 민수 팀장님이랑 점심 먹었는데 다음 달에 회사를 옮긴대', question_id: null, created_at: '2026-10-15T08:40:00+09:00' },
  { id: 2, role: 'assistant', content: '점심 식사와 이직 소식을 기록했어요. 다음 달에 회사를 옮긴다는 것도 알아 둘게요.', question_id: null, created_at: '2026-10-15T08:40:05+09:00' },
  { id: 3, role: 'user', content: '민수랑 금요일 저녁에 송별회 하기로 했어', question_id: null, created_at: '2026-10-15T08:45:00+09:00' },
  { id: 4, role: 'assistant', content: '말씀하신 민수가 이 사람인가요?', question_id: 5, created_at: '2026-10-15T08:45:04+09:00' },
]

function record(scheduleId: number, personId: number, name: string, title: string, scheduledAt: string, lines: string[], suggestion: string | null, patterns: string[] = []) {
  return {
    schedule: { id: scheduleId, title, scheduled_at: scheduledAt },
    person: { id: personId, display_name: name },
    generated_at: '2026-10-15T08:00:00+09:00',
    composer: 'llm',
    pattern_sentences: patterns.map((sentence) => ({ key: 'pattern:conflict', sentence })),
    lines: lines.map((text) => ({ text, basis: { fact_keys: [], event_ids: [] } })),
    suggestion: suggestion === null ? null : { text: suggestion, basis: { fact_keys: [], event_ids: [] } },
    push: `${name} 브리핑`,
    trace_id: scheduleId * 10,
  }
}

const BRIEFINGS = [
  record(9, 8, '최지우', '저녁 약속', '2026-10-16T19:00:00+09:00', ['지우는 매운 음식을 잘 못 먹어요', '지난달에 새 집으로 이사했어요'], '이사한 집은 어떤지 먼저 물어보기'),
  record(7, 3, '김민수', '분기 계획 회의', '2026-10-16T10:00:00+09:00', ['다음 달에 다른 회사로 옮길 예정이에요', '지난주에 보고서를 칭찬해 주셨어요', '아침에는 따뜻한 아메리카노를 마셔요'], '이직 준비는 어떤지 가볍게 여쭤보기', ['일정 이야기로 두 번 부딪혔어요']),
  record(4, 4, '이서준', '동아리 모임', '2026-10-13T18:00:00+09:00', ['서준이는 요즘 사진 동아리에 빠져 있어요'], null),
]

const BASE_TABLE: ApiTable = {
  'GET /api/auth/me': { json: ME },
  'GET /api/persons': { json: PERSONS },
  'GET /api/persons/3': { json: CARD_3 },
  'GET /api/events/31/raw': { json: { event_id: 31, person_id: 3, type: 'praise', content: '보고서를 칭찬해 주셨다', occurred_at: '2026-10-14T09:00:00+09:00', raw_utterance: RAW_31 } },
  'GET /api/persons/3/facts/11/sources': { json: FACT_SOURCES_11 },
  'GET /api/chat/history?limit=50': { json: HISTORY },
  'GET /api/questions/pending': { json: [Q5] },
  'GET /api/briefings': { json: BRIEFINGS },
  'GET /api/auth/mcp-token': { json: { active: true, created_at: '2026-10-14T09:00:00+09:00', expires_at: '2026-10-21T09:00:00+09:00', last_used_at: '2026-10-15T08:00:00+09:00' } },
  'POST /api/chat': {
    json: { turn: { key: '3f2b8c1e-0000-4000-8000-000000000001', status: 'done', error: null, retry_until: null }, reply: '송별회 일정을 기록했어요. 금요일 저녁 전에 브리핑을 보내 드릴게요.', session_id: 's-qa', stored: { persons: 0, events: 1, schedules: 1 }, pending_question: null, stop_reason: null, trace_ids: [9] },
  },
}

interface Screen {
  name: string
  url: string
  table?: ApiTable
  onlyBelowDesktop?: boolean
  prepare: (page: Page) => Promise<void>
  extra?: { name: string; prepare: (page: Page) => Promise<void> }
}

const SCREENS: Screen[] = [
  {
    name: 'login',
    url: '/#/chat',
    table: { 'GET /api/auth/me': UNAUTHENTICATED },
    prepare: async (page) => {
      await expect(page.locator('[data-screen="auth"]')).toBeVisible()
    },
  },
  {
    name: 'signup',
    url: '/#/chat',
    table: { 'GET /api/auth/me': UNAUTHENTICATED },
    prepare: async (page) => {
      await page.getByRole('button', { name: '계정 만들기' }).click()
      await expect(page.getByRole('button', { name: '가입하기' })).toBeVisible()
    },
  },
  {
    name: 'chat',
    url: '/#/chat',
    prepare: async (page) => {
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
      await page.getByRole('textbox', { name: '메시지 입력' }).fill('김민수 팀장님 송별회는 금요일 저녁 7시야')
      await page.getByRole('textbox', { name: '메시지 입력' }).press('Enter')
      await expect(page.getByRole('link', { name: '인물 카드 보기' })).toBeVisible()
    },
  },
  {
    name: 'chat-locked',
    url: '/#/chat',
    table: { 'GET /api/auth/me': { json: { ...ME, notice_required: true } } },
    prepare: async (page) => {
      await expect(page.getByRole('region', { name: '대화 전송 안내' })).toBeVisible()
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
    },
  },
  {
    name: 'persons',
    url: '/#/persons',
    prepare: async (page) => {
      await expect(page.getByTestId('person-tile')).toHaveCount(PERSONS.length)
    },
  },
  {
    name: 'person-card',
    url: '/#/persons/3',
    prepare: async (page) => {
      const card = page.getByTestId('person-card')
      await expect(card.getByRole('heading', { name: '김민수' })).toBeVisible()
      await card.getByRole('button', { name: '근거 보기' }).first().click()
      await expect(card.getByText(FACT_SOURCES_11.sources[0].raw_utterance)).toBeVisible()
      const event = card.getByTestId('timeline-31')
      await event.getByRole('button', { name: '원문 펼치기' }).click()
      await expect(event.getByTestId('raw-utterance')).toBeVisible()
    },
    extra: {
      name: 'person-card-end',
      prepare: async (page) => {
        await page.locator('main').evaluate((main) => main.scrollTo(0, main.scrollHeight))
      },
    },
  },
  {
    name: 'briefings',
    url: '/#/briefings?schedule_id=7',
    prepare: async (page) => {
      await expect(page.getByTestId('briefing-7')).toHaveAttribute('data-highlight', 'true')
    },
  },
  {
    name: 'connect',
    url: '/#/connect',
    prepare: async (page) => {
      await expect(page.getByTestId('mcp-status')).toBeVisible()
    },
  },
  {
    name: 'drawer',
    url: '/#/chat',
    onlyBelowDesktop: true,
    prepare: async (page) => {
      await expect(page.getByTestId('chips-5').getByRole('button')).toHaveCount(3)
      await page.getByRole('button', { name: '메뉴 열기' }).click()
      await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeVisible()
    },
  },
]

async function shoot(browser: Browser, baseURL: string, screen: Screen, viewport: (typeof WIDTHS)[number]) {
  const context = await browser.newContext({ baseURL, viewport, serviceWorkers: 'block' })
  try {
    const page = await context.newPage()
    await freezeClock(page)
    const api = await installFakeApi(page, baseURL, { ...BASE_TABLE, ...screen.table })
    await page.goto(screen.url)
    if (screen.onlyBelowDesktop) {
      await expect(page.locator('main')).toBeVisible()
      if (!(await page.getByRole('button', { name: '메뉴 열기' }).isVisible())) return
    }
    await screen.prepare(page)
    await page.screenshot({ path: path.join(OUT_DIR!, `${screen.name}-${viewport.width}.png`), animations: 'disabled' })
    if (screen.extra) {
      await screen.extra.prepare(page)
      await page.screenshot({ path: path.join(OUT_DIR!, `${screen.extra.name}-${viewport.width}.png`), animations: 'disabled' })
    }
    expectNoStrayRequests(api, baseURL)
  } finally {
    await context.close()
  }
}

test.describe('QA screenshots', () => {
  test.skip(!OUT_DIR, 'set QA_SHOTS_DIR to write QA screenshots')
  test.beforeAll(() => {
    mkdirSync(OUT_DIR!, { recursive: true })
  })

  for (const screen of SCREENS) {
    test(screen.name, async ({ browser, baseURL }) => {
      for (const viewport of WIDTHS) await shoot(browser, baseURL!, screen, viewport)
    })
  }
})
