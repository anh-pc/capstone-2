import crypto from 'node:crypto';
import { defineConfig } from '@playwright/test';

const e2ePassword =
  process.env.E2E_PASSWORD || `E2ePass!${crypto.randomBytes(6).toString('hex')}`;
process.env.E2E_PASSWORD = e2ePassword;

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 12_000 },
  retries: 0,
  workers: 1,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:8011',
    viewport: { width: 1366, height: 768 },
    acceptDownloads: true,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'powershell -NoProfile -ExecutionPolicy Bypass -File ../scripts/e2e-server.ps1',
    url: 'http://127.0.0.1:8011/ready',
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      E2E_PASSWORD: e2ePassword,
    },
  },
  reporter: [['list']],
});
