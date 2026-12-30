import { expect, test } from '@playwright/test'
import { freezeClock, installFakeApi } from './fixtures.ts'

const OPTIONS = [
  '민수 (친구 · 12월 28일 개인 이야기 · 1번째로 저장)',
  '김민수 부장님 (직장 · 2025년 12월 28일 개인 이야기 · 2번째로 저장)',
  '민수 (친구 · 12월 20일 식사)',
  '아니요, 다른 사람이에요',
]

for (const width of [320, 360, 390]) {
  test(`긴 칩이 ${width}px 화면 안에 들어온다`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 800 })
    await freezeClock(page)
    await installFakeApi(page, baseURL!, {
      'GET /api/persons': { json: [] },
      'GET /api/questions/pending': {
        json: [{ question_id: 7, status: 'pending', kind: 'identity', question: '누구인가요?', options: OPTIONS }],
      },
    })
    await page.goto('/#/chat')
    const chips = page.getByTestId('chips-7').getByRole('button')
    await expect(chips).toHaveText(OPTIONS)
    const rightEdges = await chips.evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().right)))
    expect(Math.max(...rightEdges)).toBeLessThanOrEqual(width)
  })
}
