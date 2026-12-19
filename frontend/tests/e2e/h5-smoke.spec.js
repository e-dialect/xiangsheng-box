import { expect, test } from '@playwright/test';

test('H5 app renders home page', async ({ page }) => {
  const consoleErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });

  await page.goto('/');
  await expect(page).toHaveTitle('乡声集盒');
  const channels = page.getByRole('tablist', { name: '听音频道' });
  await expect(channels.getByRole('tab', { name: '推荐乡音', selected: true })).toBeVisible();
  const navigation = page.getByRole('navigation', { name: '主要入口' });
  await Promise.all(['听乡音', '查词条', '录语料', '我的账户'].map(
    (name) => expect(navigation.getByRole('button', { name, exact: true })).toBeVisible(),
  ));

  expect(consoleErrors).toEqual([]);
});

const backendURL = process.env.E2E_BACKEND_URL || 'http://localhost:8000';

test('backend site settings API is reachable', async ({ request }) => {
  const response = await request.get(`${backendURL}/site-settings/carousel`);
  expect(response.status()).toBe(200);
  const body = await response.json();
  expect(Array.isArray(body.carousel)).toBe(true);
});

test('protected backend APIs remain protected', async ({ request }) => {
  const files = await request.get(`${backendURL}/files`);
  expect(files.status()).toBe(401);

  const notifications = await request.get(`${backendURL}/notifications`);
  expect(notifications.status()).toBe(401);
});

test('main navigation pages are reachable', async ({ page }) => {
  await page.goto('/');
  const navigation = page.getByRole('navigation', { name: '主要入口' });
  await navigation.getByRole('button', { name: '查词条' }).click();
  await expect(page).toHaveURL(/\/pages\/search$/);
  await expect(page.getByRole('searchbox', { name: '写法、意思或读音' })).toBeVisible();

  await navigation.getByRole('button', { name: '我的账户' }).click();
  await expect(page).toHaveURL(/\/pages\/users\/me$/);
  await expect(page.getByRole('button', { name: '登录或创建账户' })).toBeVisible();

  await page.goto('/pages/recordings/create');
  await expect(page).toHaveURL(/\/pages\/login\/login/);
  await expect(page.locator('body')).toContainText('你刚才想录制乡音，验证身份后会回到原来的位置。');
});
