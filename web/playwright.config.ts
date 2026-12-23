import { defineConfig, devices } from '@playwright/test'

const port = 4173

/**
 * Smoke tests against a production build served by `vite preview`. The serving layer is
 * $WORLDVISION_DATA_DIR/serving (CI points it at the fixture export) and the basemap is
 * off, so nothing reaches the network. The phone tests also run in WebKit, Safari's engine,
 * in CI or with E2E_WEBKIT=1: it needs libraries that not every Linux has (Playwright's
 * Docker image does).
 */
const webkit = Boolean(process.env.CI ?? process.env.E2E_WEBKIT)

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: { baseURL: `http://localhost:${String(port)}`, trace: 'retain-on-failure' },
  projects: [
    {
      name: 'chromium',
      testIgnore: 'mobile.spec.ts',
      use: { ...devices['Desktop Chrome'] },
    },
    { name: 'android', testMatch: 'mobile.spec.ts', use: { ...devices['Pixel 7'] } },
    ...(webkit
      ? [{ name: 'iphone', testMatch: 'mobile.spec.ts', use: { ...devices['iPhone 15'] } }]
      : []),
  ],
  webServer: {
    command: `vite build --outDir dist-e2e && vite preview --outDir dist-e2e --port ${String(port)} --strictPort`,
    url: `http://localhost:${String(port)}`,
    reuseExistingServer: !process.env.CI,
    env: { VITE_BASEMAP: 'none' },
    timeout: 120_000,
  },
})
