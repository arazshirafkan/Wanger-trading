import { readdirSync } from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import { api, expect, instrument, register, test } from './helpers'

const PAGES = ['/', '/markets', '/market', '/charts', '/scanner', '/watchlists', '/alerts', '/decisions', '/decisions/new', '/risk', '/paper', '/portfolio', '/strategies', '/strategies/new', '/journal', '/journal/import', '/performance', '/replay', '/learning', '/learning/overfitting', '/research', '/reports', '/settings']

test.beforeEach(async ({ page }, info) => {
  if (info.title.startsWith('visitors')) return
  await register(page)
  const btc = await instrument(page, 'BTC-USD')
  await api(page, 'POST', '/risk/profiles', { name: 'Main', account_equity: '10000' })
  await api(page, 'POST', '/portfolios', { name: 'Core', currency: 'USD', cash: '100' })
  await api(page, 'POST', '/paper/accounts', { name: 'Practice', initial_balance: '10000' })
  for (const [i, exit] of ['110', '95', '104'].entries()) await api(page, 'POST', '/journal/trades', { instrument_id: btc, direction: 'long', quantity: '2', entry_price: '100', exit_price: exit, stop_loss: '96', opened_at: `2026-11-0${i + 2}T10:00:00Z`, closed_at: `2026-11-0${i + 3}T10:00:00Z` })
})

for (const [locale, theme] of [['en', 'light'], ['fa', 'dark']] as const) {
  test(`every page is accessible and complete (${locale}, ${theme})`, async ({ page }) => {
    test.setTimeout(150_000)
    await page.emulateMedia({ colorScheme: theme })
    await api(page, 'PATCH', '/me', { locale, calendar: locale === 'fa' ? 'persian' : 'gregorian' })
    for (const path of PAGES) {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await page.waitForLoadState('networkidle')
      await expect(page.locator('html')).toHaveAttribute('dir', locale === 'fa' ? 'rtl' : 'ltr')
      const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
      expect.soft(violations.map((v) => `${path} ${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([])
      const text = await page.locator('body').innerText()
      expect.soft(text.match(/\b(undefined|NaN|null)\b|\[object/), path).toBeNull()
      if (locale === 'fa') expect.soft(text.match(/\b(Save|Cancel|Loading|Create|Delete|Settings|Overview)\b/), path).toBeNull()
    }
  })
}

test('nothing overflows on a phone and the menu works', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  for (const path of PAGES) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.waitForLoadState('networkidle')
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), path).toBeLessThanOrEqual(0)
  }
  await page.goto('/')
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole('link', { name: 'Risk center' }).click()
  await expect(page.getByRole('heading', { name: 'Risk center', level: 1 })).toBeVisible()
})

test('language and theme switch in place and are remembered', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'فارسی' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('نمای کلی')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await page.getByRole('button', { name: 'تیره' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('نمای کلی')
})

test('the keyboard reaches the content first', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
})

test('an outage of the price source is said, not hidden', async ({ page }) => {
  await page.route('**/api/v1/market/*/quote', (r) => r.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ error: { code: 'market_data_unavailable', message: 'x', field: null, params: { symbol: 'BTC-USD' }, request_id: 'r1' } }) }))
  await page.goto('/market')
  await expect(page.getByRole('alert')).toContainText('The price source for BTC-USD is not answering', { timeout: 30_000 })
})

test('visitors meet a public page in both languages', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Decide the loss before the trade.')
  const demo = page.getByRole('region', { name: 'How large may this position be?' })
  await expect(demo.getByRole('status')).toContainText('25')
  await demo.getByLabel('Stop price').fill('98')
  await expect(demo.getByRole('status')).toContainText('50')
  await demo.getByLabel('Stop price').fill('100')
  await expect(demo.getByRole('status')).toContainText('Enter positive numbers')
  for (const dir of ['ltr', 'rtl']) {
    await expect(page.locator('html')).toHaveAttribute('dir', dir)
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
    expect.soft(violations.map((v) => `${dir} ${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([])
    if (dir === 'ltr') await page.getByRole('button', { name: 'فارسی' }).click()
  }
  await page.setViewportSize({ width: 360, height: 740 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.getByRole('link', { name: 'ورود' }).click()
  await expect(page.getByLabel('ایمیل')).toBeVisible()
})

test('the keyboard jumps to a page or an instrument', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.keyboard.press('Control+k')
  const box = page.getByRole('combobox', { name: 'Go to a page or instrument' })
  await expect(box).toBeFocused()
  await box.fill('eth-usd')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/market\?i=/)
  await expect(page.getByText('Ether / US dollar', { exact: true })).toBeVisible()
})

test('a tab left open during a release loads the new version, and a broken page says so', async ({ page, clean }) => {
  // The page of the previous release: its scanner has a name that the server no longer knows.
  const scanner = readdirSync('dist/assets').find((f) => /^Scanner-.*\.js$/.test(f))!
  const old = JSON.stringify({ imports: { [`/assets/${scanner}`]: '/assets/Scanner-old.js' } })
  await page.route((url) => url.pathname === '/', async (r) => {
    const body = (await (await r.fetch()).text()).replace('<head>', `<head><script type="importmap">${old}</script>`)
    await r.fulfill({ contentType: 'text/html', body })
  }, { times: 1 })
  await page.goto('/')
  const gone = page.waitForResponse('**/assets/Scanner-old.js')
  await page.getByRole('link', { name: 'Scanner', exact: true }).click()
  expect((await gone).status()).toBe(404)
  await expect(page.getByRole('heading', { name: 'Scanner', level: 1 })).toBeVisible()

  await page.route(/assets\/Journal-.*\.js/, (r) => r.fulfill({ status: 404, body: '', headers: { 'cache-control': 'no-store' } }))
  await page.getByRole('link', { name: 'Trading journal' }).click()
  await expect(page.getByRole('alert')).toContainText('This page stopped working')
  await page.getByRole('link', { name: 'Overview', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
  const missing = /dynamically imported module|Importing a module script failed|MIME type|^JSHandle@object$/ // the last is how Firefox logs an Error object
  expect(clean.filter((p) => !missing.test(p))).toEqual([])
  clean.length = 0
})
