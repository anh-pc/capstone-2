import { expect, test, type Page } from '@playwright/test';

const PASSWORD = process.env.E2E_PASSWORD || 'E2eTestPass!2026';

async function loginAs(page: Page, username: string) {
  await page.goto('/login');
  await page.getByLabel('Tên đăng nhập').fill(username);
  await page.getByLabel('Mật khẩu').fill(PASSWORD);
  await page.getByRole('button', { name: 'Đăng nhập' }).click();
  await expect(page.getByTestId('mode-label')).toContainText('Simulation');
}

async function logout(page: Page) {
  await page.getByRole('button', { name: 'Đăng xuất' }).click();
  await expect(page).toHaveURL(/\/login/);
}

test('CyberImmune E2E: login, layer workflow, simulation, approvals, replay, export, rollback, RBAC', async ({
  page,
  request,
}) => {
  // 1. Login as analyst & verify Vietnamese overview + Simulation badge
  await loginAs(page, 'e2e_analyst');
  await expect(page.getByText('Tổng quan vận hành SOC')).toBeVisible();

  // 2. Edit System Layers (L3 threshold -> 0.55), save Draft -> Validate
  await page.getByRole('link', { name: 'Cấu hình layer', exact: true }).click();
  await expect(page.getByText('Sơ đồ luồng xử lý 8 lớp')).toBeVisible();

  const l3Input = page.locator('label', { hasText: 'L3 Ngưỡng bất thường' }).locator('..').locator('input');
  await l3Input.fill('0.55');
  await page.getByLabel('Lý do thay đổi:').fill('E2E giảm ngưỡng L3 xuống 0.55');
  await page.getByRole('button', { name: 'Lưu bản nháp (Draft)' }).click();
  await expect(page.getByText(/Đã tạo bản nháp v2/)).toBeVisible();

  await page.getByRole('button', { name: 'Validate' }).first().click();
  await expect(page.getByText(/chuyển sang trạng thái 'validated'/)).toBeVisible();

  // Also verify Model Layers Preview on real PyTorch model
  await page.getByRole('tab', { name: /Model Layers/ }).click();
  await page.getByRole('button', { name: 'Preview Model thật (PyTorch)' }).click();
  await expect(page.getByTestId('model-preview-card')).toBeVisible();
  await expect(page.getByTestId('total-params')).toContainText('khớp công thức: Đúng');

  // 3. Switch to admin to Approve & Activate v2
  await logout(page);
  await loginAs(page, 'e2e_admin');
  await page.getByRole('link', { name: 'Cấu hình layer', exact: true }).click();
  await page.getByRole('button', { name: 'Approve' }).first().click();
  await expect(page.getByText(/trạng thái 'approved'/)).toBeVisible();
  await page.getByRole('button', { name: 'Activate' }).first().click();
  await expect(page.getByText(/trạng thái 'active'/)).toBeVisible();

  // 4. Switch to analyst, create a run in UI and step it, then ensure >= 2 pending approvals via API
  await logout(page);
  await loginAs(page, 'e2e_analyst');
  await page.getByRole('link', { name: 'Mô phỏng', exact: true }).click();
  await page.getByLabel('Tên phiên').fill('Phiên E2E Seed 42');
  await page.getByLabel('Seed cố định').fill('42');
  await page.getByLabel('Số tick').fill('35');
  await page.getByRole('button', { name: 'Khởi tạo phiên mô phỏng' }).click();

  // Click +1 Tick a few times in UI
  const stepBtn = page.getByRole('button', { name: '+1 Tick' });
  await expect(stepBtn).toBeVisible();
  for (let i = 0; i < 4; i++) {
    await stepBtn.click();
    await page.waitForTimeout(150);
  }

  // Use API with analyst token to step across seeds 42, 7, 123 until >= 2 pending approvals exist
  const loginRes = await request.post('/api/v1/auth/login', {
    data: { username: 'e2e_analyst', password: PASSWORD },
  });
  const analystToken = (await loginRes.json()).access_token as string;
  const authH = { Authorization: `Bearer ${analystToken}` };

  let pendingCount = 0;
  for (const seed of [42, 7, 123]) {
    const appCheck = await request.get('/api/v1/approvals?status=pending', { headers: authH });
    pendingCount = (await appCheck.json()).total;
    if (pendingCount >= 2) break;

    const rCreate = await request.post('/api/v1/runs', {
      headers: authH,
      data: { name: `Approval Seed ${seed}`, seed, max_ticks: 40, shared: true },
    });
    const runId = (await rCreate.json()).id as string;
    for (let t = 0; t < 25; t++) {
      await request.post(`/api/v1/runs/${runId}/step`, { headers: authH });
      const check = await request.get('/api/v1/approvals?status=pending', { headers: authH });
      pendingCount = (await check.json()).total;
      if (pendingCount >= 2) break;
    }
  }
  expect(pendingCount).toBeGreaterThanOrEqual(2);

  // 5. Replay shows "Phát lại" badge
  await page.getByRole('button', { name: 'Phát lại (Replay)' }).click();
  await expect(page.getByTestId('replay-badge')).toContainText('Phát lại');
  await expect(page.getByRole('region', { name: 'Luồng quyết định Blue' })).toBeVisible();
  await expect(page.getByRole('slider', { name: 'Chọn bước quan sát' })).toBeVisible();

  // 6. Switch to admin -> Approvals: reject first pending request (verify asset state unchanged) & approve second
  await logout(page);
  await loginAs(page, 'e2e_admin');

  const adminLoginRes = await request.post('/api/v1/auth/login', {
    data: { username: 'e2e_admin', password: PASSWORD },
  });
  const adminToken = (await adminLoginRes.json()).access_token as string;
  const adminAuthH = { Authorization: `Bearer ${adminToken}` };

  const pendingList = (
    await (await request.get('/api/v1/approvals?status=pending', { headers: adminAuthH })).json()
  ).items;
  const firstReq = pendingList[0];
  const assetsBefore = await (await request.get('/api/v1/assets', { headers: adminAuthH })).json();
  const targetBefore = assetsBefore.find((a: any) => a.id === firstReq.asset_id);

  await page.getByRole('link', { name: 'Phê duyệt', exact: true }).click();
  await expect(page.getByText('Hàng đợi Phê duyệt Con người')).toBeVisible();

  // Reject first
  await page.getByRole('button', { name: 'Từ chối' }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Từ chối' }).click();
  await expect(page.getByText(/trạng thái 'rejected'/)).toBeVisible();

  // Verify rejected asset state did NOT mutate
  const assetsAfterReject = await (await request.get('/api/v1/assets', { headers: adminAuthH })).json();
  const targetAfterReject = assetsAfterReject.find((a: any) => a.id === firstReq.asset_id);
  expect(targetAfterReject.version).toBe(targetBefore.version);
  expect(targetAfterReject.status).toBe(targetBefore.status);

  // Approve next pending
  await page.getByRole('button', { name: 'Duyệt' }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Phê duyệt' }).click();
  await expect(page.getByText(/trạng thái 'approved'/)).toBeVisible();

  // 7. Export Markdown report from Overview (download event)
  await page.getByRole('link', { name: 'Tổng quan', exact: true }).click();
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Xuất báo cáo Markdown' }).click(),
  ]);
  expect(download.suggestedFilename()).toBe('cyberimmune_report.md');

  // 8. Rollback system_layers config to v1 -> creates v3
  await page.getByRole('link', { name: 'Cấu hình layer', exact: true }).click();
  await page.getByRole('button', { name: 'Rollback về v1' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Khôi phục ngay' }).click();
  await expect(page.getByText(/Đã khôi phục về v1 bằng phiên bản mới v3/)).toBeVisible();

  // 9. Viewer RBAC check: cannot see simulation create/control buttons
  await logout(page);
  await loginAs(page, 'e2e_viewer');
  await page.getByRole('link', { name: 'Mô phỏng', exact: true }).click();
  await expect(page.getByText(/Vai trò Viewer chỉ có quyền quan sát/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Start' })).toHaveCount(0);
});

test('Analyst compares memory and reviews offline learning checkpoints', async ({ page }) => {
  await loginAs(page, 'e2e_analyst');
  await page.getByRole('link', { name: 'Thí nghiệm', exact: true }).click();
  const run = page.getByRole('button', { name: /Chạy Smoke Experiment/ });
  await run.click();
  const comparison = page.getByRole('region', { name: 'Đối chứng bộ nhớ' });
  await expect(comparison).toBeVisible({ timeout: 45000 });
  await expect(comparison.getByText('Đổi khi khớp')).toBeVisible();
  await comparison.getByLabel('Chọn nhóm đối chứng').selectOption('3');
  await expect(comparison.getByText(/Không có sự kiện/)).toBeVisible();
  await page.getByLabel('Loại thí nghiệm').selectOption('forgetting');
  await page.getByLabel('Phạt cooldown').selectOption('0.15');
  await run.click();
  const learning = page.getByRole('region', { name: 'Kết quả học tiếp' });
  await expect(learning).toBeVisible({ timeout: 45000 });
  await expect(learning.getByRole('row')).toHaveCount(4);
  await expect(learning.getByText(/Phạt cooldown khi học 0.15/)).toBeVisible();
  await learning.getByLabel('Chọn checkpoint').selectOption('2');
  await expect(learning.getByRole('link', { name: 'Tải CSV' })).toBeVisible();
  await learning.getByText(/Giới hạn truy xuất bộ nhớ/).click();
  const budgets = learning.getByRole('table', { name: 'So sánh giới hạn truy xuất' });
  await expect(budgets.getByRole('row')).toHaveCount(5);
  await expect(learning.getByRole('link', { name: 'Tải CSV bộ nhớ' })).toBeVisible();
  await expect(learning.getByText(/Giữ mốc [012]/)).toBeVisible();
  await expect(page.getByTestId('mode-label')).toContainText('Simulation');
});

test('Analyst reviews simulated memory offline without applying changes', async ({ page }) => {
  await loginAs(page, 'e2e_analyst');
  await page.getByRole('link', { name: 'Trợ lý AI', exact: true }).click();
  const area = page.getByRole('region', { name: 'Phân tích nghiên cứu' });
  await area.getByRole('button', { name: 'Kho bộ nhớ' }).click();
  await area.getByRole('button', { name: 'Phân tích ngay' }).click();
  const answer = area.getByRole('article', { name: 'Kết quả tư vấn' });
  await expect(answer).toContainText('Offline');
  await expect(answer).toContainText('Mâu thuẫn');
  await expect(answer).toContainText('Chưa áp dụng thay đổi nào');
  const download = page.waitForEvent('download');
  await answer.getByRole('button', { name: 'Tải báo cáo TXT' }).click();
  expect((await download).suggestedFilename()).toBe('cyberimmune-review.txt');
  await area.getByRole('button', { name: 'Huấn luyện PPO' }).click();
  await expect(answer).toHaveCount(0);
  await logout(page);
  await loginAs(page, 'e2e_viewer');
  await page.goto('/ai');
  await expect(page.getByRole('heading', { name: 'Trợ lý nghiên cứu AI' })).toBeVisible();
  await expect(area).toHaveCount(0);
});

test('Analyst selects the selective memory strategy for a simulation', async ({ page }) => {
  await loginAs(page, 'e2e_analyst');
  await page.getByRole('link', { name: 'Mô phỏng', exact: true }).click();
  await page.getByLabel('Tên phiên').fill('E2E Memory chọn lọc');
  await page.getByLabel('Chiến lược Blue').selectOption('selective');
  await page.getByRole('button', { name: 'Khởi tạo phiên mô phỏng' }).click();
  await expect(page.getByTestId('run-strategy')).toContainText('Memory chọn lọc');
  const response = page.waitForResponse(r => r.url().endsWith('/step') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '+1 Tick' }).click();
  const step = await response;
  expect(step.ok()).toBeTruthy();
  expect(await step.text()).toContain('selective');
});

test('Keyboard accessibility and multi-viewport responsive layout (desktop, tablet, mobile)', async ({
  page,
}) => {
  // 1. Keyboard-only login & skip-link verification
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/login');
  await page.getByLabel('Tên đăng nhập').focus();
  await page.keyboard.type('e2e_admin');
  await page.keyboard.press('Tab');
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('mode-label')).toContainText('Simulation');

  // Press Tab on authenticated shell to reveal and trigger the skip link to #main-content
  await page.keyboard.press('Tab');
  const skipLink = page.getByRole('link', { name: 'Chuyển tới nội dung chính' });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#main-content')).toBeFocused();

  // Open Rollback ConfirmDialog via keyboard Enter and dismiss via Escape
  await page.getByRole('link', { name: 'Cấu hình layer', exact: true }).click();
  const rbBtn = page.getByRole('button', { name: /Rollback về v1/ }).first();
  await expect(rbBtn).toBeVisible();
  await rbBtn.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  // 2. Verify zero horizontal overflow & visible core landmarks across 4 viewports
  const viewports = [
    { width: 1920, height: 1080 },
    { width: 1366, height: 768 },
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ];
  const routes = ['/', '/simulation', '/layers', '/training', '/experiments'];

  for (const vp of viewports) {
    await page.setViewportSize(vp);
    for (const route of routes) {
      await page.goto(route);
      await expect(page.getByTestId('mode-label')).toBeVisible();
      const overflow = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(
        overflow.scrollWidth,
        `Horizontal overflow on ${route} at ${vp.width}x${vp.height}`,
      ).toBeLessThanOrEqual(overflow.innerWidth + 1);
    }
  }
});
