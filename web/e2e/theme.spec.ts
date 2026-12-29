import { expect, test, type Page } from '@playwright/test'
import { expectNoStrayRequests, freezeClock, installFakeApi } from './fixtures.ts'

const PAPER = 'rgb(253, 243, 236)'

async function openChat(page: Page, baseURL: string) {
  await freezeClock(page)
  const api = await installFakeApi(page, baseURL, {
    'GET /api/persons': { json: [] },
    'GET /api/questions/pending': { json: [] },
  })
  await page.goto('/#/chat')
  await expect(page.locator('[data-screen="chat"]')).toBeVisible()
  return api
}

async function showTypingDots(page: Page) {
  await page.route('**/api/chat', () => {})
  const input = page.getByRole('textbox', { name: '메시지 입력' })
  await input.fill('어제 민수랑 점심 먹었어')
  await input.press('Enter')
  const dot = page.getByTestId('typing').locator('span').first()
  await expect(dot).toBeVisible()
  return dot
}

test('the stylesheet the app serves has no dark-mode media query', async ({ page, baseURL }) => {
  const api = await openChat(page, baseURL!)
  const hrefs = await page.locator('link[rel="stylesheet"]').evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? ''))
  expect(hrefs.length).toBeGreaterThan(0)
  for (const href of hrefs) {
    const css = await (await page.request.get(new URL(href, baseURL).href)).text()
    expect(css.length, href).toBeGreaterThan(1000)
    expect(css.match(/prefers-color-scheme\s*:\s*dark/g) ?? [], href).toEqual([])
  }
  expectNoStrayRequests(api, baseURL!)
})

test('a device in dark mode still gets the paper background', async ({ page, baseURL }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  const api = await openChat(page, baseURL!)
  await expect(page.locator('body')).toHaveCSS('background-color', PAPER)
  await expect(page.locator('body')).toHaveCSS('color-scheme', 'light')
  expectNoStrayRequests(api, baseURL!)
})

test('Korean text wraps between words, not inside them', async ({ page, baseURL }) => {
  const api = await openChat(page, baseURL!)
  await expect(page.locator('body')).toHaveCSS('word-break', 'keep-all')
  await expect(page.locator('body')).toHaveCSS('overflow-wrap', 'break-word')
  expectNoStrayRequests(api, baseURL!)
})

test('the typing dots bounce by default', async ({ page, baseURL }) => {
  await openChat(page, baseURL!)
  const dot = await showTypingDots(page)
  await expect(dot).not.toHaveCSS('animation-name', 'none')
})

test('with reduced motion the typing dots do not animate', async ({ page, baseURL }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openChat(page, baseURL!)
  const dot = await showTypingDots(page)
  await expect(dot).toHaveCSS('animation-name', 'none')
})
