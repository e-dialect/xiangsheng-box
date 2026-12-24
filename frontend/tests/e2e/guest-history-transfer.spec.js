import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test('guest activity requires opt-in, remains private and can be detached', async ({ page }, testInfo) => {
  await installVisualFixture(page, { preserveStorage: true });
  const visit = { visitor_id: 'sample-guest', proof: 'test-receipt', version: 'visit-history-v1',
    expires_at: new Date(Date.now() + 86400000).toISOString() };
  let issued = 0;
  let linked = false;
  const claims = [];
  const protectedGuestPaths = [];
  page.on('request', (request) => {
    expect(request.url()).not.toContain(visit.proof);
    if (request.headers()['x-visitor-proof']) {
      expect(request.headers()['x-visitor-id']).toBe(visit.visitor_id);
      protectedGuestPaths.push(new URL(request.url()).pathname);
    }
  });
  await page.route('**/visitor-sessions/', (route) => {
    issued += 1;
    return route.fulfill({ status: 201, json: visit });
  });
  await page.route('**/visitor-sessions/claim/', (route) => {
    claims.push([route.request().postDataJSON(), route.request().headers().authorization]);
    linked = true;
    return route.fulfill({ json: { visitor_id: visit.visitor_id, status: 'linked' } });
  });
  await page.route('**/activity/me/*', (route) => {
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toEqual({ visitor_id: visit.visitor_id });
      linked = false;
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: {
      next: null,
      visits: linked ? [{ visitor_id: visit.visitor_id, claimed_at: '2026-01-01T04:05:00Z' }] : [],
      results: linked ? [{ id: 3, from_guest: true, activity: 'search', created_at: '2026-01-01T04:04:00Z' }] : [],
    } });
  });
  await page.route('**/login', (route) => route.fulfill({ json: { id: 7, token: 'example-login' } }));
  await page.route('**/users/7', (route) => route.fulfill({ json: {
    user: { id: 7, username: 'synthetic', name: '合成用户', has_password: true,
      primary_dialect: { id: 3, name: '样本方言' } },
    contribution: {},
  } }));
  await openVisualRoute(page, '/pages/login/login');
  const choose = page.getByRole('button', { name: '登录时带入这次游客足迹' });
  await expect(choose).toBeVisible();
  expect(claims).toHaveLength(0);
  await choose.click();
  await expect(page.getByText('已选带入本次足迹，点按取消')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('guest-transfer.png'), fullPage: true });
  const inputs = page.locator('.password-form input');
  await inputs.first().fill('synthetic');
  await inputs.last().fill('synthetic-password');
  await page.getByRole('button', { name: '账号密码登录', exact: true }).click();
  await expect.poll(() => claims.length).toBe(1);
  expect(issued).toBe(1);
  expect(claims[0]).toEqual([visit, 'Bearer example-login']);
  expect(protectedGuestPaths.length).toBeGreaterThan(0);
  expect(protectedGuestPaths).not.toContain('/product-events/');
  // Claim is sent before login finishes hydrating the member profile.
  await page.waitForFunction(() => !uni.getStorageSync('auth_pending_profile')
    && Number(getApp()?.globalData?.userInfo?.id) === 7);
  await openVisualRoute(page, '/pages/users/me', { persona: 'member' });
  await page.getByRole('button', { name: '我的足迹与游客关联' }).click();
  await expect(page.getByText('查词 · 游客')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('visit-history.png') });
  await page.getByRole('button', { name: '解除关联', exact: true }).click();
  await page.locator('[data-type="confirm"]').click();
  await expect(page.getByText('暂无可显示的活动')).toBeVisible();
  expect(linked).toBe(false);
  expect(issued).toBe(1);
});

test('purpose selection is separate from public access and supports partial withdrawal', async ({ page }, testInfo) => {
  await installVisualFixture(page, { persona: 'member', theme: 'dark' });
  const receipt = {
    version: 'recording-purposes-v1', revision: 1, offered: ['research', 'training'], selected: [], effective: [],
  };
  await page.route('**/recordings/11/', (route) => route.fulfill({ json: {
    id: 11, original_gloss: '合成问候语', recorder: { id: 7 }, status: 'published',
    visibility: true, entry_links: [], media_id: 'b4e46e29-3d56-4698-b281-353126ab4b29',
    publication_consent_version: 'public-display-v1', speaker_consent_source: 'self',
    can_withdraw: true, purpose_receipt: receipt,
  } }));
  await page.route('**/recordings/11/purposes/', (route) => {
    const body = route.request().postDataJSON();
    expect(body.version).toBe(receipt.version);
    expect(body.revision).toBe(receipt.revision);
    receipt.selected = body.selected;
    if (body.selected.includes('training')) receipt.offered = ['research'];
    receipt.effective = body.selected.filter((key) => receipt.offered.includes(key));
    receipt.revision += 1;
    return route.fulfill({ json: receipt });
  });
  await openVisualRoute(page, '/pages/recordings/details?id=11', { persona: 'member' });
  const click = async (name) => {
    await page.getByRole('button', { name, exact: true }).click();
    await expect(page.getByText(name + '？', { exact: true })).toBeVisible();
    await page.locator('[data-type="confirm"]').click();
  };
  await click('同意内部研究');
  await expect(page.getByText('内部研究 · 已同意')).toBeVisible();
  await expect(page.getByText('模型训练 · 未同意')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('purposes.png') });
  await click('同意模型训练');
  await expect(page.getByText('模型训练 · 已选择，当前停用')).toBeVisible();
  await click('撤回内部研究');
  await expect(page.getByText('内部研究 · 未同意')).toBeVisible();
  expect(receipt.selected).toEqual(['training']);
  expect(receipt.effective).toEqual([]);
  await click('撤回模型训练');
  await expect(page.getByText('模型训练 · 未开放')).toBeVisible();
  expect(receipt.selected).toEqual([]);
  expect(receipt.revision).toBe(5);
});
