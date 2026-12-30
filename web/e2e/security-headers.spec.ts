import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { installFakeApi } from './fixtures.ts'

const caddyfile = readFileSync(new URL('../../Caddyfile', import.meta.url), 'utf8')
const policy = caddyfile.match(/Content-Security-Policy "([^"]+)"/)?.[1]

test.use({ serviceWorkers: 'allow', viewport: { width: 390, height: 844 } })

test('the policy in Caddyfile lets the app, its drawer and its service worker run without a violation', async ({ page, baseURL }) => {
  expect(policy).toBeDefined()
  const blocked: string[] = []
  page.on('console', (message) => {
    if (message.text().includes('Content Security Policy')) blocked.push(message.text())
  })
  await page.route(`${baseURL}/`, async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': policy! } })
  })
  await installFakeApi(page, baseURL!, {
    'GET /api/persons': { json: [] },
    'GET /api/questions/pending': { json: [] },
  })

  await page.goto('/#/chat')
  await page.getByRole('button', { name: '메뉴 열기' }).click()
  await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeVisible()
  const scope = await page.evaluate(async () => (await navigator.serviceWorker.register('/sw.js')).scope)

  expect(scope).toBe(`${baseURL}/`)
  expect(blocked).toEqual([])
})
