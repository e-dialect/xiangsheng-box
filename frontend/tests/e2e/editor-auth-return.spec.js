import { test, expect } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

async function signIn(page, id = 7) {
  await page.route('**/login', (route) => route.fulfill({
    json: { token: `restored-account-${id}`, id },
  }));
  const fields = page.locator('.password-form input');
  await fields.first().fill('test-user');
  await fields.last().fill('example-password');
  await page.getByText('账号密码登录', { exact: true }).click();
}

test('guest reply returns to its author and text, and sends only on a second tap', async ({ page }) => {
  await installVisualFixture(page);
  const root = { id: 43, author_name: '甲', body: '录音的读法', reply_count: 1 };
  const reply = { id: 44, author_name: '乙', body: '另一个读法', parent_id: 43 };
  const sent = [];
  await page.route('**/entry-comments/**', (route) => {
    if (route.request().method() === 'POST') {
      const data = route.request().postDataJSON();
      sent.push(data);
      return route.fulfill({ status: 201, json: { ...data, id: 45, author_name: '我' } });
    }
    const results = new URL(route.request().url()).searchParams.has('parent_id') ? [reply] : [root];
    return route.fulfill({ json: { results, count: results.length, next: null } });
  });
  await openVisualRoute(page, '/pages/entries/details?id=21');
  await page.locator('#comment-43').getByText('回复', { exact: true }).click();
  await page.locator('#reply-44').getByText('回复', { exact: true }).click();
  const editor = page.locator('.reply-sheet textarea');
  await editor.fill('我家乡也读这个音');
  await page.getByText('发送回复', { exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/login\/login/);
  await signIn(page);
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
  await expect(editor).toHaveValue('我家乡也读这个音');
  await expect(page.locator('.reply-target')).toContainText('乙');
  expect(sent).toEqual([]);
  await page.getByText('发送回复', { exact: true }).click();
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({
    entry_id: 21, parent_id: 43, reply_to_id: 44, body: '我家乡也读这个音',
  });
});

test('recording from a circle restores that area and the selected entry before submission', async ({ page }) => {
  await installVisualFixture(page);
  await page.route('**/circles/13/', (route) => route.fulfill({
    json: { id: 13, name: '方言圈', dialect: { id: 1, name: '闽语' } },
  }));
  const writes = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/recordings/') {
      writes.push(request);
    }
  });
  await openVisualRoute(page, '/pages/circles/details?id=13');
  await page.getByText('录下我这边的说法', { exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/login\/login/);
  await signIn(page);
  await expect(page).toHaveURL(/\/pages\/recordings\/create\?/);
  const params = new URL(page.url()).searchParams;
  expect(Object.fromEntries(params)).toMatchObject({ entry_id: '21', dialect_id: '1', circle_id: '13' });
  await expect(page.getByText('落大雨', { exact: true })).toBeVisible();
  await expect(page.locator('#record-required-dialect')).toContainText('闽语');
  expect(writes).toHaveLength(0);
});

for (const id of [7, 8]) {
  test(`feedback interrupted by expiry returns only to its own account (login ${id})`, async ({ page }) => {
    await installVisualFixture(page, { persona: 'member' });
    if (id === 8) {
      await page.route('**/users/8', (route) => route.fulfill({
        json: { user: { id: 8, username: 'second', has_password: true, primary_dialect: { id: 1, name: '莆仙话' } } },
      }));
    }
    const sends = [];
    await page.route('**/notifications', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      sends.push(route.request().postDataJSON());
      if (sends.length === 1) return route.fulfill({ status: 401, json: { message: '登录过期' } });
      return route.fulfill({ status: 201, json: { id: 1 } });
    });
    await openVisualRoute(page, '/pages/mails/send?id=-1&object_type=entry&object_id=21', { persona: 'member' });
    const body = page.locator('textarea');
    await body.fill('我想私下补充这个词条的材料');
    await page.getByRole('button', { name: '提交' }).click();
    await expect(page).toHaveURL(/\/pages\/login\/login/);
    await signIn(page, id);
    if (id === 7) {
      await expect(body).toHaveValue('我想私下补充这个词条的材料');
      await expect(page.getByText('平台管理员', { exact: true })).toBeVisible();
      expect(sends).toHaveLength(1);
      await page.getByRole('button', { name: '提交' }).click();
      await expect.poll(() => sends.length).toBe(2);
      expect(sends[1]).toEqual(sends[0]);
    } else {
      await expect(page).toHaveURL(/\/pages\/search$/);
      await expect(page.getByText('我想私下补充这个词条的材料')).toHaveCount(0);
      expect(sends).toHaveLength(1);
    }
  });
}
