import { defineConfig } from '@playwright/test'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
if (existsSync('.local/browsers')) process.env.PLAYWRIGHT_BROWSERS_PATH = resolve('.local/browsers')
export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  timeout: 60000,
  workers: 1,
  expect: { timeout: 10000 },
  use: {
    baseURL: 'http://127.0.0.1:8031',
    viewport: { width: 1440, height: 900 },
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: '.venv\\Scripts\\python.exe -m tests_server',
    url: 'http://127.0.0.1:8031/api/catalog',
    timeout: 30000,
    reuseExistingServer: false,
  },
})
