import { createHmac } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, newEmail, PASSWORD, register, test } from './helpers'

const MAIL = join(tmpdir(), `wanger-e2e-mail-${process.env.WANGER_E2E_PORT ?? '8100'}`)
const NEW = 'battery-staple-7'

/** The link from the newest email to this address. */
async function link(email: string, purpose: 'reset' | 'verify') {
  let found = ''
  await expect.poll(() => {
    for (const f of readdirSync(MAIL).filter((x) => x.startsWith(email)).sort())
      found = readFileSync(join(MAIL, f), 'utf8').match(new RegExp(`http\\S+/${purpose}#\\S+`))?.[0] ?? found
    return found
  }).not.toBe('')
  return found
}

function totp(secret: string, step: number) {
  const bits = [...secret].map((c) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0')).join('')
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(step))
  const h = createHmac('sha1', Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)))).update(counter).digest()
  return String((h.readUInt32BE(h[19]! & 15) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}

test('an address is confirmed and a forgotten password replaced by email', async ({ page }) => {
  const email = await register(page, newEmail())
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Security' }).click()
  await expect(page.getByText('Not confirmed')).toBeVisible()
  await page.goto(await link(email, 'verify'))
  await page.getByRole('button', { name: 'Confirm this address' }).click()
  await expect(page.getByText('Your address is confirmed.')).toBeVisible()
  await page.getByRole('link', { name: 'Continue' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()

  await page.getByRole('button', { name: 'Forgot your password?' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByRole('button', { name: 'Send a link' }).click()
  await expect(page.getByText('If this address has an account')).toBeVisible()
  await page.goto(await link(email, 'reset'))
  await page.getByLabel('New password').fill(NEW)
  await page.getByRole('button', { name: 'Save the new password' }).click()
  await expect(page.getByText('Your password is changed')).toBeVisible()
  await page.getByRole('link', { name: 'Sign in' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(NEW)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
})

test('two-step sign-in is set up, asked for and turned off', async ({ page }) => {
  const email = await register(page)
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Security' }).click()
  const card = page.locator('section', { has: page.getByRole('heading', { name: 'Two-step sign-in' }) })
  await card.getByLabel('Current password').fill(PASSWORD)
  await card.getByRole('button', { name: 'Set up' }).click()
  await expect(card.getByRole('img')).toBeVisible()
  const secret = (await card.locator('code').textContent())!
  const step = Math.floor(Date.now() / 30_000)
  await card.getByRole('textbox', { name: 'Code' }).fill(totp(secret, step))
  await card.getByRole('button', { name: 'Turn on' }).click()
  await expect(card.getByRole('heading', { name: 'Save your recovery codes' })).toBeVisible()
  const recovery = await card.getByRole('listitem').first().textContent()
  await card.getByRole('button', { name: 'I have saved them' }).click()
  await expect(card.getByText('Recovery codes left: 10')).toBeVisible()

  await page.getByRole('button', { name: 'Sign out' }).first().click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByLabel('Code from your authenticator app').fill('000000')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('already used')
  // The next step is accepted early, which saves waiting for the clock.
  await page.getByLabel('Code from your authenticator app').fill(totp(secret, step + 1))
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible()

  await page.getByRole('button', { name: 'Security' }).click()
  await card.getByLabel('Current password').fill(PASSWORD)
  await card.getByRole('textbox', { name: 'Code' }).fill(recovery!)
  await card.getByRole('button', { name: 'Turn off' }).click()
  await expect(card.getByRole('button', { name: 'Set up' })).toBeVisible()
})

test('the sign-in form does not move once it is shown', async ({ page }) => {
  let answer = () => {}
  await page.route('**/auth/providers', async (route) => {
    await new Promise<void>((resolve) => (answer = resolve))
    await route.continue()
  })
  await page.goto('/login')
  await expect(page.getByRole('main').getByRole('status')).toBeVisible()
  await expect(page.getByLabel('Email')).toHaveCount(0)
  answer()
  await expect(page.getByRole('button', { name: 'Forgot your password?' })).toBeVisible()
  await expect(page.getByLabel('Email')).toBeVisible()
})
