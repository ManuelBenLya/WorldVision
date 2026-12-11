import { defineConfig, devices } from '@playwright/test'

const port = 4173

/**
 * Smoke tests against a production build served by `vite preview`. The serving layer is
 * $WORLDVISION_DATA_DIR/serving (CI points it at the fixture export) and the basemap is
 * off, so nothing reaches the network.
 */
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: { baseURL: `http://localhost:${String(port)}`, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `vite build --outDir dist-e2e && vite preview --outDir dist-e2e --port ${String(port)} --strictPort`,
    url: `http://localhost:${String(port)}`,
    reuseExistingServer: !process.env.CI,
    env: { VITE_BASEMAP: 'none' },
    timeout: 120_000,
  },
})
