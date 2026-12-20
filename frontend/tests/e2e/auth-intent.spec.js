import { expect, test } from '@playwright/test';
import { stableScreenshot } from './helpers/stableScreenshot';
import { installVisualFixture, observeRuntime, openVisualRoute } from './helpers/visualReviewFixture';

// Entry details may request the writing index. Keep bookmark requests on their own route.
const isEntryDetail = (url) => url.pathname === '/entries/21/';

test('cancelling direct login returns to its public collection without submitting', async ({ page }) => {
  await installVisualFixture(page);
  await page.route('**/collections/1/', (route) => route.fulfill({
    json: {
      id: 1,
      title: '合成公开集盒',
      description: '',
      is_public: true,
      editable: false,
      entry_count: 1,
      recording_count: 0,
      pending: [],
      sections: [{
        id: 1,
        entry: {
          id: 21, display_writing: '拜年', summary: '问候', recording_count: 0,
        },
        recording_count: 0,
        recordings: [],
      }],
    },
  }));
  let submissions = 0;
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/recordings/') {
      submissions += 1;
    }
  });
  await openVisualRoute(page, '/pages/collections/details?id=1');
  await page.evaluate(() => new Promise((resolve, reject) => {
    uni.setStorageSync('auth_intercept_intent', JSON.stringify({
      version: 1,
      action: 'record_recording',
      context: { entryId: 21 },
      createdAt: Date.now(),
      voluntary: false,
    }));
    uni.navigateTo({ url: '/pages/login/login', success: resolve, fail: reject });
  }));
  await expect(page).toHaveURL(/\/pages\/login\/login$/);
  await page.getByRole('button', { name: '暂不登录，返回浏览', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/collections\/details\?id=1$/);
  expect(await page.evaluate(() => localStorage.getItem('auth_intercept_intent'))).toBeNull();
  expect(submissions).toBe(0);
});

async function openColdRecordingLogin(page, context) {
  await installVisualFixture(page, { preserveStorage: true });
  await page.goto('/');
  await page.evaluate((savedContext) => {
    localStorage.setItem('auth_intercept_intent', JSON.stringify({
      version: 1,
      action: 'record_recording',
      context: savedContext,
      createdAt: Date.now(),
      voluntary: false,
    }));
  }, context);
  await page.goto('/pages/login/login');
  await expect(page.getByText('你刚才想录制乡音，验证身份后会回到原来的位置。')).toBeVisible();
}

test('cold cancellation restores the entry saved in a legacy recording intent', async ({ page }) => {
  await openColdRecordingLogin(page, { entryId: 21, page: 'entry_detail' });
  if (process.env.E2E_SCREENSHOT_DIR) {
    await page.screenshot({
      path: `${process.env.E2E_SCREENSHOT_DIR}/auth-intent.png`,
      fullPage: true,
    });
  }

  await page.getByRole('button', { name: '暂不登录，返回浏览', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
  expect(await page.evaluate(() => localStorage.getItem('auth_intercept_intent'))).toBeNull();
});

test('cold cancellation without a recoverable public object falls back to search', async ({ page }) => {
  await openColdRecordingLogin(page, { page: 'record' });

  await page.getByRole('button', { name: '暂不登录，先去查词', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/search$/);
  await expect(page.locator('.entry-search__bar input')).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('auth_intercept_intent'))).toBeNull();
});

test('cancelling a guest bookmark returns to the same entry without bookmarking', async ({ page }) => {
  const runtimeIssues = observeRuntime(page);
  const bookmarkRequests = [];
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/entries/21/bookmark/') {
      bookmarkRequests.push(request.method());
    }
  });
  await installVisualFixture(page);
  const entryUrl = '/pages/entries/details?id=21';
  await openVisualRoute(page, entryUrl);
  const bookmark = page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ });
  await bookmark.click();
  await expect(page).toHaveURL(/\/pages\/login\/login$/);
  await expect(page.getByText('登录后将这个词条加入收藏。')).toBeVisible();

  const browseFirst = page.getByRole('button', { name: '暂不登录，返回浏览' });
  await browseFirst.scrollIntoViewIfNeeded();
  await stableScreenshot(page, { path: 'test-results/guest-return-to-entry-390x844.png' });
  await browseFirst.click();

  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
  await expect(bookmark).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('auth_intercept_intent'))).toBeNull();
  expect(bookmarkRequests).toEqual([]);
  expect(runtimeIssues).toEqual([]);
});
for (const control of ['toolbar', 'browser', 'browser after reload']) {
  test(`onboarding cancellation returns a guest to the bookmarked entry using ${control}`, async ({ page }) => {
    await installVisualFixture(page, { preserveStorage: true });
    const writes = [];
    await page.route(isEntryDetail, (route) => route.fulfill({ json: {
      id: 21,
      display_writing: '落大雨',
      is_bookmarked: false,
      writings: [],
      senses: [],
    } }));
    await page.route('**/entries/21/bookmark/', (route) => {
      writes.push(route.request().method());
      return route.fulfill({ json: { bookmarked: true } });
    });
    await page.route('**/login', (route) => route.fulfill({ json: { id: 7, token: 'fixture-token' } }));
    await page.route('**/users/7', (route) => {
      if (route.request().method() === 'PUT') writes.push('profile');
      return route.fulfill({ json: {
        user: { id: 7, username: 'collector', nickname: '采集者', has_password: true, primary_dialect: null },
        contribution: {},
      } });
    });
    await page.goto('/pages/entries/details?id=21');
    const bookmark = page.getByRole('button', { name: '收藏词条', exact: true });
    await bookmark.click();
    const fields = page.locator('.password-form input');
    await fields.first().fill('collector');
    await fields.last().fill('samplepass123');
    await page.getByRole('button', { name: '账号密码登录', exact: true }).click();
    await expect(page).toHaveURL(/onboarding/);
    if (control === 'browser after reload') await page.reload();
    const nickname = page.locator('.nickname-input input');
    await nickname.fill('我的昵称');
    await page.getByRole('button', { name: '继续选择主方言', exact: true }).click();
    await expect(page.getByRole('button', { name: '保存并收藏词条', exact: true })).toBeVisible();
    const back = () => (control === 'toolbar'
      ? page.getByRole('button', { name: '返回', exact: true }).click()
      : page.goBack({ waitUntil: 'commit' }));
    await back();
    await expect(nickname).toBeVisible();
    await expect(nickname).toHaveValue('我的昵称');
    expect(await page.evaluate(() => Boolean(uni.getStorageSync('token')))).toBe(true);
    await back();
    await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
    await expect(bookmark).toBeVisible();
    expect(await page.evaluate(() => ({
      token: uni.getStorageSync('token'), id: uni.getStorageSync('id'),
      intent: sessionStorage.getItem('auth_intercept_intent'),
      resumed: sessionStorage.getItem('auth_resumed_task'),
    }))).toEqual({ token: '', id: '', intent: null, resumed: null });
    expect(writes).toEqual([]);
  });
}

test.describe('WeChat sign-in cold return', () => {
  for (const outcome of ['cancel', 'confirm']) {
    test(`same-origin ${outcome} restores the initiating entry after a full reload`, async ({ page }) => {
      await installVisualFixture(page, { preserveStorage: true });
      let confirmed = false;
      let cancellations = 0;
      const endpoint = '**/login/wechat/bridge';
      const response = (json, status = 200) => ({
        json, status, headers: { 'access-control-allow-origin': '*' },
      });
      await page.route(`${endpoint}/availability`, (route) => route.fulfill(response({ web: true, app: false })));
      await page.route(`${endpoint}/start`, (route) => route.fulfill(response({
        request_id: 'a'.repeat(32),
        exchange_key: 'b'.repeat(43),
        expires_at: new Date(Date.now() + 300000).toISOString(),
        reference: '432100',
        qr_image: 'data:image/png;base64,AA==',
      }, 201)));
      await page.route(`${endpoint}/exchange`, (route) => route.fulfill(confirmed
        ? response({ id: 7, token: 'visual-review-token', isNew: false })
        : response({ status: 'pending' }, 202)));
      await page.route(`${endpoint}/cancel`, (route) => {
        cancellations += 1;
        return route.fulfill(response({ status: 'cancelled' }));
      });

      const entryUrl = '/pages/entries/details?id=21';
      await openVisualRoute(page, entryUrl);
      const entry = new URL(page.url());
      await page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ }).click();
      await page.getByRole('button', { name: '微信登录', exact: true }).click();
      await expect(page.getByText('核对编号 432100')).toBeVisible();
      await page.reload();
      await expect(page.getByText('核对编号 432100')).toBeVisible();
      await page.evaluate(() => {
        const value = JSON.parse(sessionStorage.getItem('auth_intercept_intent'));
        value.context.entryId = 99;
        sessionStorage.setItem('auth_intercept_intent', JSON.stringify(value));
      });

      if (outcome === 'cancel') {
        await page.getByRole('button', { name: '取消微信登录', exact: true }).click();
        await expect.poll(() => cancellations).toBe(1);
      } else {
        confirmed = true;
      }
      await expect(page).toHaveURL(entry.href);
      await expect.poll(() => page.evaluate(() => ({
        loggedIn: Boolean(localStorage.getItem('token')),
        pending: Boolean(sessionStorage.getItem('wechat_login_request')),
        intent: Boolean(sessionStorage.getItem('auth_intercept_intent')),
      }))).toEqual({ loggedIn: outcome === 'confirm', pending: false, intent: false });
    });
  }
});

test('a guest registers, selects a dialect, bookmarks once and returns to the filtered search', async ({ page }) => {
  await installVisualFixture(page, { preserveStorage: true });
  const dialect = {
    id: 3, name: '示例口音', qualified_code: '示例', parent_id: null,
  };
  const user = { id: 7, username: 'collector', nickname: '采集者', has_password: true, primary_dialect: null };
  let registered = false;
  let bookmarked = false;
  let writes = 0;
  await page.route('**/users', async (route) => {
    if (route.request().method() !== 'POST') { await route.fallback(); return; }
    registered = true;
    await route.fulfill({ status: 201, json: { id: 7 } });
  });
  await page.route('**/login', async (route) => {
    if (!['POST', 'PUT'].includes(route.request().method())) { await route.fallback(); return; }
    expect(registered).toBe(true);
    await route.fulfill({ json: { id: 7, token: 'fixture-token' } });
  });
  await page.route('**/users/7', async (route) => {
    if (route.request().method() === 'PUT') {
      expect(route.request().postDataJSON().user.primary_dialect_id).toBe(dialect.id);
      user.primary_dialect = dialect;
    }
    await route.fulfill({ json: { user, contribution: {} } });
  });
  await page.route('**/dialects/?*', (route) => route.fulfill({ json: { count: 1, next: null, results: [dialect] } }));
  await page.route(isEntryDetail, (route) => route.fulfill({ json: {
    id: 21,
    display_writing: '落大雨',
    writings: [],
    senses: [],
    is_bookmarked: bookmarked,
  } }));
  await page.route('**/entries/21/bookmark/', async (route) => {
    expect(user.primary_dialect?.id).toBe(3);
    bookmarked = route.request().method() === 'PUT';
    writes += 1;
    await route.fulfill({ json: { bookmarked } });
  });
  await page.route('**/entries/?*', (route) => {
    const results = Array.from({ length: 20 }, (_, i) => ({
      id: i + 2, display_writing: i === 19 ? '落大雨' : `雨词条${i}`, status: 'reviewed',
    }));
    return route.fulfill({ json: { count: results.length, results, next: null } });
  });
  const filters = encodeURIComponent(JSON.stringify({ status: 'reviewed' }));
  await page.goto('/pages/search?key=落大雨&filters=' + filters);
  const result = page.getByRole('link', { name: '查看词条：落大雨', exact: true });
  const scroll = page.locator('.app-shell__scroll:visible');
  await result.scrollIntoViewIfNeeded();
  const scrollTop = await scroll.evaluate((el) => el.scrollTop);
  expect(scrollTop).toBeGreaterThan(200);
  await result.click();
  await page.getByRole('button', { name: '收藏词条', exact: true }).click();
  const originalSearch = await page.evaluate(() => JSON.parse(sessionStorage.getItem('auth_intercept_intent')).trail.find((row) => row.path === '/pages/search'));
  expect(originalSearch.scrollTop).toBeGreaterThan(200);
  await page.getByRole('button', { name: /^(用户注册|邮箱注册)$/ }).click();
  await expect(page).toHaveURL(/login\/register$/);
  const form = page.locator('.auth-form:visible');
  await form.locator('input').nth(0).fill('collector');
  await form.locator('input').nth(1).fill('samplepass123');
  await form.locator('input').nth(2).fill('samplepass123');
  await page.getByText('继续验证邮箱', { exact: true }).click();
  await form.locator('input').nth(0).fill('test@example.org');
  await form.locator('input').nth(1).fill('123456');
  await page.getByText('创建账户并继续', { exact: true }).click();
  await expect(page).toHaveURL(/onboarding/);
  expect(writes).toBe(0);
  await page.locator('.nickname-input input').fill('采集者');
  await page.getByText('继续选择主方言', { exact: true }).click();
  await page.getByText('逐级选择主方言', { exact: true }).click();
  await page.locator('.dialect-selector__node').filter({ hasText: dialect.name }).click();
  await page.getByRole('button', { name: '保存并收藏词条', exact: true }).click();
  await expect(page.getByRole('button', { name: '取消收藏', exact: true, pressed: true })).toBeVisible();
  expect(writes).toBe(1);
  await page.getByRole('button', { name: '取消收藏', exact: true, pressed: true }).click();
  await expect(page.getByRole('button', { name: '收藏词条', exact: true })).toBeVisible();
  expect(writes).toBe(2);
  await page.getByRole('button', { name: '返回', exact: true }).click();
  await expect(page).toHaveURL(/pages\/search/);
  await expect(page.locator('.entry-search__bar input')).toHaveValue('落大雨');
  expect(new URL(page.url()).searchParams.get('filters')).toContain('reviewed');
  await expect.poll(() => scroll.evaluate((el, y) => Math.abs(el.scrollTop - y), scrollTop)).toBeLessThan(3);
});

for (const result of ['temporarily unavailable', 'removed']) {
  test(`returns to a usable page when the bookmarked entry is ${result}`, async ({ page }) => {
    await installVisualFixture(page, { preserveStorage: true });
    let signedIn = false;
    let writes = 0;
    await page.route(isEntryDetail, (route) => {
      if (signedIn && result === 'removed') return route.fulfill({ status: 404, json: {} });
      return route.fulfill({ json: {
        id: 21, display_writing: '落大雨', writings: [], senses: [], is_bookmarked: false,
      } });
    });
    await page.route('**/entries/21/bookmark/', (route) => {
      writes += 1;
      return writes === 1
        ? route.fulfill({ status: 503, json: {} })
        : route.fulfill({ json: { bookmarked: true } });
    });
    await page.route('**/login', (route) => {
      signedIn = true;
      return route.fulfill({ json: { token: 'fixture-token', id: 7 } });
    });
    await page.goto('/pages/search?key=落大雨');
    await page.getByRole('link', { name: '查看词条：落大雨', exact: true }).click();
    await page.getByRole('button', { name: '收藏词条', exact: true }).click();
    const fields = page.locator('.password-form input');
    await fields.first().fill('collector');
    await fields.last().fill('samplepass123');
    await page.getByText('账号密码登录', { exact: true }).click();
    if (result === 'removed') {
      await expect(page.locator('.entry-search__bar input')).toHaveValue('落大雨');
      expect(writes).toBe(0);
    } else {
      await page.getByRole('button', { name: '重试收藏', exact: true }).click();
      await expect(page.getByRole('button', { name: '取消收藏', exact: true, pressed: true })).toBeVisible();
      expect(writes).toBe(2);
    }
  });
}
