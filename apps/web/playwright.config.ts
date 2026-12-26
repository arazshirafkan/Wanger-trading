import { defineConfig, devices } from '@playwright/test'

const PORT = process.env.WANGER_E2E_PORT ?? '8100'
// Drives the built application served by the API itself, so the production security headers apply.
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: true,
  workers: 3,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: { actionTimeout: 10_000, baseURL: `http://localhost:${PORT}`, trace: 'retain-on-failure', locale: 'en-US', timezoneId: 'UTC' },
  // Local runs use Chromium; CI also runs the engines of Firefox and Safari.
  projects: (process.env.WANGER_E2E_BROWSERS ?? 'chromium').split(',').map((name) => ({ name, use: { ...devices[{ firefox: 'Desktop Firefox', webkit: 'Desktop Safari' }[name] ?? 'Desktop Chrome'] } })),
  webServer: {
    command: `${process.env.WANGER_PYTHON ?? '.venv/bin/python'} -m tests.e2e_server`,
    cwd: '../..',
    url: `http://localhost:${PORT}/ready`,
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
})
