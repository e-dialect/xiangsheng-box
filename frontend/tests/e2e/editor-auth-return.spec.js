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

for (const recipient of ['member', 'administrator']) {
  test(`a direct guest message survives sign-in and requires a manual send (${recipient})`, async ({ page }) => {
    await installVisualFixture(page);
    const sent = [];
    const searches = [];
    const title = '询问词条的读法';
    const content = '我在乡音采集中听到两种读法，想请教您。';
    await page.route('**/users?*', (route) => {
      const request = route.request();
      if (request.headers().authorization !== 'Bearer restored-account-7') {
        return route.fulfill({ status: 401, json: { message: '请登录' } });
      }
      const query = new URL(request.url()).searchParams.get('search');
      searches.push(query);
      return route.fulfill({ json: { users: query === '阿林'
        ? [{ id: 12, username: 'lin-local', nickname: '阿林' }] : [] } });
    });
    await page.route('**/notifications', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      expect(route.request().headers().authorization).toBe('Bearer restored-account-7');
      sent.push(route.request().postDataJSON());
      return route.fulfill({ status: 201, json: { id: 45 } });
    });
    await page.goto('/pages/mails/send');
    const subject = page.locator('.t-input input');
    const body = page.locator('textarea');
    const search = page.locator('.t-search input');
    const submit = page.getByRole('button', { name: '提交', exact: true });
    const selected = page.locator('.recipient-card');
    await subject.fill(title);
    await body.fill(content);
    if (recipient === 'member') {
      await search.fill('阿林');
      await search.press('Enter');
    } else {
      await page.getByRole('button', { name: '选择平台管理员作为收件人' }).click();
      await expect(selected).toContainText('平台管理员');
      await submit.click();
    }
    await expect(page).toHaveURL(/\/pages\/login\/login$/);
    expect(sent).toHaveLength(0);
    await signIn(page);
    await expect(page).toHaveURL(/\/pages\/mails\/send(?:\?|$)/);
    await expect(subject).toHaveValue(title);
    await expect(body).toHaveValue(content);
    if (recipient === 'member') {
      await expect(search).toHaveValue('阿林');
      const result = page.getByRole('button', { name: /选择收件人 阿林/ });
      await expect(result).toBeVisible();
      expect(searches).toEqual(['阿林']);
      await result.click();
      await expect(selected).toContainText('@lin-local · 用户 #12');
    } else {
      await expect(selected).toContainText('平台管理员');
    }
    expect(sent).toHaveLength(0);
    await submit.click();
    await expect.poll(() => sent).toEqual([{
      recipients: [recipient === 'member' ? '12' : '-1'], title, content,
    }]);
    await expect(page).toHaveURL(/\/pages\/mails\/index$/);
  });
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
  await page.locator('#comment-43').getByRole('button', { name: '回复', exact: true }).click();
  await page.locator('#reply-44').getByRole('button', { name: '回复', exact: true }).click();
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
  const more = page.getByRole('button', { name: '更多：落大雨', exact: true });
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await more.click();
  await expect(page.getByRole('button', { name: '收起：落大雨' })).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('button', { name: '录下我这边的说法', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/login\/login/);
  await signIn(page);
  await expect(page).toHaveURL(/\/pages\/recordings\/create\?/);
  const params = new URL(page.url()).searchParams;
  expect(Object.fromEntries(params)).toMatchObject({ entry_id: '21', dialect_id: '1', circle_id: '13' });
  await expect(page.getByRole('group', { name: '落大雨 loh dua ho', exact: true })).toBeVisible();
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
