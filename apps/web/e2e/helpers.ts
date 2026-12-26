import { errors, expect, test as base, type Page } from '@playwright/test'

/** Fails a test when the page logs an error, throws, or breaks the content security policy. */
export const test = base.extend<{ clean: string[] }>({
  clean: [
    async ({ page, browserName }, use) => {
      if (browserName === 'firefox') {
        // Firefox's test driver now and then never reports "load", although the trace shows every response
        // arrived within milliseconds. Only that navigation is repeated, once; a test itself never is.
        const goto = page.goto.bind(page)
        page.goto = (url, options) =>
          goto(url, { timeout: 20_000, ...options }).catch((e: unknown) => {
            if (e instanceof errors.TimeoutError) return goto(url, options)
            throw e
          })
      }
      const problems: string[] = []
      // WebKit blames "access control" for its own requests that were cut off by leaving a page. To the application's own
      // address that cannot be the reason, and the other engines would report a real one.
      const left = (text: string) => browserName === 'webkit' && /cannot load http[: /]+localhost:8100\/.* due to access control checks\.$/.test(text)
      page.on('pageerror', (e) => { if (!left(String(e))) problems.push(String(e)) })
      page.on('console', (m) => {
        // A browser logs every 4xx response; those the app handles are asserted in the tests.
        // Firefox also reports fonts whose download was cancelled by leaving the page (NS_BINDING_ABORTED).
        if (m.type() === 'error' && !left(m.text()) && !/Failed to load resource|downloadable font: .*status=2152398850/.test(m.text())) problems.push(m.text())
      })
      await use(problems) // a test that causes an error on purpose checks it and takes it out
      expect(problems).toEqual([])
    },
    { auto: true },
  ],
})
export { expect }

export const PASSWORD = 'correct-horse-9'
let n = 0
export const newEmail = () => `e2e-${Date.now()}-${process.pid}-${n++}@example.com`

export async function register(page: Page, email = newEmail()) {
  await page.goto('/register')
  await page.getByLabel('Your name').fill('E2E Trader')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
  return email
}

/** Calls the API with the browser's own session, for set-up that a test is not about. */
export async function api<T>(page: Page, method: string, path: string, body?: unknown): Promise<T> {
  return page.evaluate(
    async ([m, p, b]) => {
      const session = await (await fetch('/api/v1/auth/session')).json()
      const r = await fetch(`/api/v1${p}`, { method: m as string, headers: { 'content-type': 'application/json', 'x-csrf-token': session.csrf_token }, body: b === undefined ? undefined : JSON.stringify(b) })
      if (!r.ok) throw new Error(`${m} ${p} -> ${r.status} ${await r.text()}`)
      return r.status === 204 ? null : r.json()
    },
    [method, path, body] as const,
  )
}

export async function instrument(page: Page, symbol: string) {
  const list = await api<{ id: string; symbol: string }[]>(page, 'GET', '/instruments')
  return list.find((i) => i.symbol === symbol)!.id
}
