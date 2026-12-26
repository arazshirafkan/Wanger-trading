import { readFile } from 'node:fs/promises'
import { api, expect, instrument, PASSWORD, register, test } from './helpers'

test('the whole path from sign-up to export', async ({ page }) => {
  const email = await test.step('1. register and sign in again', async () => {
    const address = await register(page)
    await page.getByRole('button', { name: 'Sign out' }).click()
    await page.getByLabel('Email').fill(address)
    await page.getByLabel('Password').fill('not-the-password')
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('email or password is wrong')
    await page.getByLabel('Password').fill(PASSWORD)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
    return address
  })

  await test.step('set risk limits', async () => {
    await page.getByRole('link', { name: 'Set your risk limits' }).click()
    await page.getByRole('button', { name: 'Create risk profile' }).first().click()
    await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
    await expect(page.getByText('0.00% / 3.00%')).toBeVisible()
  })

  await test.step('2. create a portfolio and 3. add an instrument', async () => {
    await page.getByRole('link', { name: 'Portfolio', exact: true }).click()
    await page.getByRole('button', { name: 'New portfolio' }).first().click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Name').fill('Long term')
    await dialog.getByRole('button', { name: 'New portfolio' }).click()
    await page.getByRole('button', { name: 'Add holding' }).first().click()
    await dialog.getByLabel('Instrument').selectOption({ label: 'BTC-USD — Bitcoin / US dollar' })
    await dialog.getByLabel('Quantity').fill('0.5')
    await dialog.getByLabel('Average cost').fill('40000')
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('region', { name: 'Holdings' }).getByText('BTC-USD')).toBeVisible()
    await expect(page.getByText('20,000.00 USD')).toBeVisible()
  })

  const planUrl = await test.step('4. write a decision and 5. validate its risk', async () => {
    await page.getByRole('link', { name: 'Decision guardian' }).click()
    await page.getByRole('link', { name: 'New plan' }).first().click()
    await page.getByLabel('Instrument').selectOption({ label: 'BTC-USD — Bitcoin / US dollar' })
    await page.getByRole('button', { name: /Use market price/ }).click()
    const entry = Number(await page.getByLabel('Entry price').inputValue())
    expect(entry).toBeGreaterThan(0)
    // First without a stop: the plan must be stopped.
    await page.getByLabel('Quantity').fill('0.01')
    await page.getByRole('button', { name: 'Save and check' }).click()
    await expect(page.getByText('Without a stop the loss has no limit.')).toBeVisible()
    await expect(page.getByText(/\d blocking/)).toBeVisible()
    // Then complete it and size it from the risk.
    await page.getByLabel('Stop loss').fill((entry * 0.97).toFixed(2))
    await page.getByLabel('Target 1').fill((entry * 1.08).toFixed(2))
    await page.getByLabel('Risk (% of equity)').fill('0.9')
    await page.getByRole('button', { name: 'Calculate' }).click()
    await expect(page.getByText(/^Risks 9\d\.\d\d USD|^Risks 8\d\.\d\d USD/)).toBeVisible()
    await page.getByLabel('Thesis').fill('Trend continuation after a long consolidation')
    await page.getByLabel('What proves it wrong').fill('A close back below the range low')
    await page.getByLabel('Why this entry').fill('Break of the range high')
    await page.getByLabel('Evidence').fill('4h structure\nRising volume')
    await page.getByLabel('Planned holding time (hours)').fill('48')
    await page.getByRole('button', { name: 'Save and check again' }).click()
    await expect(page.getByText('Nothing blocking')).toBeVisible()
    await page.getByRole('button', { name: 'Commit to this plan' }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Commit', exact: true }).click()
    await expect(page.getByText(/Locked on/)).toBeVisible()
    return page.url()
  })

  await test.step('6. place a paper order and 7. simulate its execution', async () => {
    await page.getByRole('link', { name: 'Open paper account' }).click()
    await page.getByRole('button', { name: 'Open paper account' }).first().click()
    await page.getByRole('dialog').getByRole('button', { name: 'Open paper account' }).click()
    await expect(page.getByRole('heading', { name: 'Practice account' })).toBeVisible()
    await page.goto(planUrl)
    await page.getByRole('button', { name: 'Place simulated order' }).click()
    await expect(page).toHaveURL(/\/paper/)
    await expect(page.getByRole('region', { name: 'Open positions' }).getByText('BTC-USD')).toBeVisible()
  })

  await test.step('8. close the position', async () => {
    await page.getByRole('region', { name: 'Open positions' }).getByRole('button', { name: 'Close' }).click()
    await expect(page.getByText('No open positions.')).toBeVisible()
    await page.getByRole('button', { name: 'Reconciliation' }).click()
    await expect(page.getByText('match all 2 executions')).toBeVisible()
  })

  await test.step('9. inspect the journal', async () => {
    await page.getByRole('link', { name: 'Trading journal' }).click()
    await page.getByRole('region', { name: 'Trading journal' }).getByRole('link', { name: 'BTC-USD' }).click()
    await expect(page.getByRole('heading', { name: 'BTC-USD trade' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Executions' }).getByRole('row')).toHaveCount(3)
  })

  await test.step('10. inspect performance', async () => {
    await page.getByRole('link', { name: 'Performance lab' }).click()
    await expect(page.getByRole('heading', { name: '1 closed trades' })).toBeVisible()
    await expect(page.getByText(/Only 1 closed trades/)).toBeVisible()
  })

  await test.step('11. replay the decision', async () => {
    await page.getByRole('link', { name: 'Decision replay' }).click()
    await page.getByRole('region', { name: 'Decision replay' }).getByRole('link').first().click()
    await expect(page.getByText('Nothing was changed after the decision')).toBeVisible()
    await expect(page.getByText('Three separate judgements')).toHaveCount(0)
    await page.getByRole('button', { name: 'Show what happened' }).click()
    await expect(page.getByText('Three separate judgements')).toBeVisible()
    await page.getByLabel('The decision').selectOption('4')
    await page.getByLabel('What you take from it').fill('Followed the plan')
    await page.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByText('Saved')).toBeVisible()
    await page.setViewportSize({ width: 360, height: 740 })
    // Charts redraw to the new width a moment later.
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
    await page.setViewportSize({ width: 1280, height: 720 })
  })

  await test.step('12. export everything', async () => {
    await page.getByRole('link', { name: 'Settings' }).click()
    await page.getByRole('button', { name: 'Data and privacy' }).click()
    const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download my data' }).click()])
    const data = JSON.parse(await readFile(await download.path(), 'utf8'))
    const text = JSON.stringify(data)
    expect(text).toContain(email)
    expect(text).toContain('Trend continuation after a long consolidation')
    expect(text).toContain('Followed the plan')
    expect(text).not.toMatch(/argon2|token_hash/)
  })
})

test('a CSV file is checked before anything is saved', async ({ page }) => {
  await register(page)
  await page.goto('/journal/import')
  const csv = 'symbol,side,qty,entry price,exit price,open time,close time\nBTC-USD,long,0.1,50000,51000,2026-11-02 10:00,2026-11-03 10:00\nBTC-USD,sideways,0.1,50000,51000,2026-11-04 10:00,2026-11-05 10:00\n'
  await page.getByLabel('CSV file').setInputFiles({ name: 'trades.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: 'Check the file' }).click()
  await expect(page.getByText('must be long or short')).toBeVisible()
  const commit = page.getByRole('button', { name: 'Import 1 trades' })
  await expect(commit).toBeDisabled()
  await page.getByLabel('Import the good rows and leave these out').check()
  await commit.click()
  await expect(page).toHaveURL(/\/journal$/)
  await expect(page.getByRole('region', { name: 'Trading journal' }).getByRole('link', { name: 'BTC-USD' })).toHaveCount(1)
})

test('a strategy is built from rules, tested and doubted', async ({ page }) => {
  await register(page)
  await page.goto('/strategies/new')
  await page.getByLabel('Name', { exact: true }).first().fill('Crossover')
  await page.getByRole('button', { name: 'Check logic' }).click()
  await expect(page.getByText('The logic is valid')).toBeVisible()
  await page.getByRole('button', { name: 'Create strategy' }).click()
  await page.getByLabel('Instrument').selectOption({ label: 'BTC-USD — Bitcoin / US dollar' })
  await page.getByRole('button', { name: 'Run backtest' }).click()
  await expect(page.getByRole('heading', { name: 'Reasons for doubt' })).toBeVisible({ timeout: 45_000 })
  await expect(page.getByText('Simulated on past data')).toBeVisible()
  await expect(page.getByText('Too few trades.')).toBeVisible()
})

test('Python that reaches for the system is refused with its line', async ({ page }) => {
  await register(page)
  await page.goto('/strategies/new')
  await page.getByRole('button', { name: 'Python' }).click()
  await page.getByLabel('Python code').fill('import os\nfrom wanger_sdk import Strategy\n\nclass A(Strategy):\n    def on_bar(self, ctx):\n        return None\n')
  await page.getByRole('button', { name: 'Check logic' }).click()
  await expect(page.getByRole('alert')).toContainText('Line 1: importing “os” is not allowed.')
})

test('text a user typed is never run as markup', async ({ page }) => {
  await register(page)
  const attack = '<img src=x onerror="window.__xss=1"><script>window.__xss=1</script>'
  await api(page, 'POST', '/journal/trades', { instrument_id: await instrument(page, 'BTC-USD'), direction: 'long', quantity: '1', entry_price: '100', opened_at: '2026-11-02T10:00:00Z', notes: attack, setup: attack.slice(0, 60), tags: ['<b>x</b>'] })
  await page.goto('/journal')
  await page.getByRole('region', { name: 'Trading journal' }).getByRole('link', { name: 'BTC-USD' }).click()
  await expect(page.getByText(attack)).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined()
})

test('one user cannot open another user\'s trade', async ({ page, browser }) => {
  await register(page)
  const trade = await api<{ id: string }>(page, 'POST', '/journal/trades', { instrument_id: await instrument(page, 'BTC-USD'), direction: 'long', quantity: '1', entry_price: '100', opened_at: '2026-11-02T10:00:00Z' })
  const other = await (await browser.newContext()).newPage()
  await register(other)
  await other.goto(`/journal/${trade.id}`)
  await expect(other.getByRole('alert')).toContainText('This was not found.')
  await other.context().close()
})
