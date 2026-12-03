import { expect, test } from '@playwright/test';
import {
  installVisualFixture, openVisualRoute, horizontalOverflow, observeRuntime,
} from './helpers/visualReviewFixture';
import { stableScreenshot } from './helpers/stableScreenshot';

const original = { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙', path_names: ['闽语', '莆仙方言'] };
const target = { id: 4, name: '莆田', qualified_code: '闽.莆仙.莆田', path_names: ['闽语', '莆仙方言', '莆田'] };
const source = { id: 91, source_type: 'book', original_text: '合成材料：该用法暂仅在莆田得到支持，其他地区待核实。', citation: '合成来源卡，第 2 页', created_at: '2026-10-17T00:00:00Z' };

async function setup(page, theme, evidence = source) {
  await installVisualFixture(page, { persona: 'member', theme });
  const state = { dialect: original, posts: [], action: null, denied: false, staff: false };
  await page.route('http://localhost:8000/**', async (route) => {
    const { pathname } = new URL(route.request().url());
    // Match the string ID seeded by installVisualFixture during cold-page startup.
    if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
    if (pathname === '/users/7') return route.fulfill({ json: { user: {
      id: 7, username: 'curation-reviewer', nickname: '合成整理员',
      has_password: true,
      primary_dialect: original, is_staff: state.staff,
    } } });
    if (pathname === '/dialects/') return route.fulfill({ json: { results: [original, target], next: null } });
    if (pathname === '/entries/21/') return route.fulfill({ json: {
      id: 21, display_writing: '落大雨', summary: '合成范围修正验收材料', status: 'reviewed',
      usage_dialect: state.dialect, evidence_count: 1,
    } });
    if (pathname === '/evidence-records/') return route.fulfill({ json: { results: [evidence], next: null } });
    if (pathname === '/evidence-records/91/') return route.fulfill({ json: evidence });
    if (pathname === '/curation/') return route.fulfill({ json: { grants: state.staff ? [] : [
      { id: 71, is_active: true, role: 'regional_curator', dialect: original },
    ] } });
    if (pathname === '/curation/actions/' && route.request().method() === 'POST') {
      state.posts.push(route.request().postDataJSON());
      state.dialect = target;
      state.action = {
        id: 92, target_type: 'entry', target_id: 21, target_label: '落大雨',
        action_type: 'narrow_scope', actor: { id: 7 }, grant: null,
        reason: state.posts[0].reason, evidence_ids: [91],
        before_snapshot: { usage_dialect: original }, after_snapshot: { usage_dialect: target },
        authority_snapshot: { status: 'captured', mode: 'grant', role: 'regional_curator', dialect: original,
          captured_at: '2026-10-17T00:00:00Z', valid_from: '2026-10-01', valid_until: '2026-11-01' },
        created_at: '2026-10-17T00:00:00Z',
      };
      return route.fulfill({ status: 201, json: state.action });
    }
    if (pathname === '/curation/actions/') return route.fulfill({ json: { results: state.action ? [state.action] : [], next: null } });
    if (pathname === '/curation/actions/92/') return route.fulfill(state.denied
      ? { status: 404, json: { detail: 'Not found' } } : { json: state.action });
    return route.fallback();
  });
  return state;
}

async function openReview(page) {
  const base = process.env.E2E_H5_BASE || '/';
  if (base === '/') {
    await openVisualRoute(page, '/pages/curation/entry-review?entry_id=21', { persona: 'member' });
    return;
  }
  await page.goto(base);
  await page.waitForFunction(() => typeof getApp === 'function'
    && Number(getApp()?.globalData?.userInfo?.id) === 7);
  await page.evaluate(() => new Promise((resolve, reject) => uni.navigateTo({
    url: '/pages/curation/entry-review?entry_id=21', success: resolve, fail: reject,
  })));
}

async function openScopeTools(page) {
  await page.getByRole('button', { name: '修正地区范围', exact: true }).click();
}

async function openSessionControlTab(page) {
  const tab = await page.context().newPage();
  // Only drive same-origin storage events. Loading the app here would send
  // synthetic credentials to the real CI backend because page routes are local.
  await tab.route('**/*', (route) => route.fulfill({
    contentType: 'text/html',
    body: '<!doctype html><title>Session control</title>',
  }));
  const base = process.env.E2E_H5_BASE || '/';
  await tab.goto(new URL(`${base}__e2e-session-control__`, page.url()).href);
  return tab;
}

test('guests read distinct original sources without loading or showing curator tools', async ({ page }, testInfo) => {
  const runtimeIssues = observeRuntime(page);
  const contextRequests = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (['/curation/', '/curation/actions/', '/dialects/'].includes(pathname)
      || /^\/users\/\d+$/.test(pathname)) contextRequests.push(pathname);
  });
  await installVisualFixture(page);
  const secondSource = {
    id: 93,
    source_type: 'oral',
    original_text: '合成口述：另一处记录了不同说法。',
    original_writing: '另一种写法',
    original_gloss: '合成大意',
    citation: '合成口述记录，第 5 段',
  };
  await page.route('http://localhost:8000/evidence-records/**', (route) => route.fulfill({
    json: { results: [source, secondSource], next: null },
  }));

  await page.goto(`${process.env.E2E_H5_BASE || '/'}pages/curation/entry-review?entry_id=21`);
  await expect(page.getByText('词条来源', { exact: true })).toBeVisible();
  const sources = page.locator('.source-card');
  await expect(sources).toHaveCount(2);
  await expect(sources.nth(0)).toContainText(source.original_text);
  await expect(sources.nth(0)).toContainText(source.citation);
  await expect(sources.nth(1)).toContainText(secondSource.original_text);
  await expect(sources.nth(1)).toContainText(`原写法：${secondSource.original_writing}`);
  await expect(sources.nth(1)).toContainText(`原大意：${secondSource.original_gloss}`);
  await expect(sources.nth(1)).toContainText(secondSource.citation);
  await expect(page.getByRole('button', { name: /修正地区范围|选为范围修正依据|选择更细地区/ })).toHaveCount(0);
  await expect(page.getByText('整理记录', { exact: true })).toHaveCount(0);
  expect(contextRequests).toEqual([]);
  expect(runtimeIssues).toEqual([]);
  await stableScreenshot(page, { path: testInfo.outputPath('guest-sources-390x844.png') });
});

for (const theme of ['light', 'dark']) {
  test(`pronunciation-only evidence and persisted history labels ${theme}`, async ({ page }, testInfo) => {
    const state = await setup(page, theme, {
      id: 91, source_type: 'user_statement', original_pronunciation: 'kiaⁿ2',
    });
    for (const [type, label] of [
      ['split_entry', '拆分'], ['merge_entries', '合并'], ['link_concept', '关联概念'],
    ]) {
      state.action = {
        id: 92, target_type: 'entry', target_id: 21, action_type: type,
        reason: '合成历史验证', evidence_ids: [91],
        authority_snapshot: { status: 'captured', mode: 'grant', role: 'lexical_curator', dialect: null },
      };
      await openReview(page);
      await expect(page.getByText('原读音：kiaⁿ2', { exact: true })).toBeVisible();
      await expect(page.locator('.history-row')).toContainText(label);
      await page.getByRole('button', { name: '查看决定与依据', exact: true }).click();
      await expect(page.locator('.eyebrow')).toHaveText(label);
      await expect(page.getByText('词条整理授权（不限定地区）', { exact: true })).toBeVisible();
      await expect(page.getByText('地区待补充', { exact: true })).toHaveCount(0);
      await expect(page.getByText('原读音：kiaⁿ2', { exact: true })).toBeVisible();
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(2);
    }
    await stableScreenshot(page, { path: testInfo.outputPath('pronunciation-history.png'), fullPage: true });
    await page.getByRole('button', { name: '返回词条来源与历史', exact: true }).click();
    await openScopeTools(page);
    await page.getByRole('button', { name: '选为范围修正依据', exact: true }).click();
    await page.getByRole('button', { name: '选择更细地区', exact: true }).click();
    await page.getByRole('button', { name: '莆田，选择这里', exact: true }).click();
    await page.locator('textarea').fill('按原读音证据确认地区范围');
    await page.getByRole('button', { name: '核对并提交范围修正', exact: true }).click();
    await expect(page.locator('.t-dialog')).toContainText('原读音：kiaⁿ2');
    await expect(page.locator('.t-dialog__button--cancel')).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath('pronunciation-confirmation.png'), animations: 'disabled' });
    await page.locator('.t-dialog__button--cancel').click();
    expect(state.posts).toHaveLength(0);
  });
}

test('retry after an account switch reads and writes only the new selector namespace', async ({ page }) => {
  const unmockedApiRequests = [];
  // Page fixtures take precedence. Any request leaking from another tab would
  // otherwise reach the real backend and reject these synthetic credentials.
  await page.context().route('http://localhost:8000/**', (route) => {
    unmockedApiRequests.push(route.request().url());
    return route.fulfill({ status: 401, json: { message: 'Unmocked synthetic session' } });
  });
  await setup(page, 'light');
  await openReview(page);
  await page.evaluate(() => {
    uni.setStorageSync('dialect-selector:recent:7', '[4,999]');
    uni.setStorageSync('dialect-selector:recent:8', '[]');
    uni.setStorageSync('dialect-selector:recent:guest', '[999]');
  });
  const secondTab = await openSessionControlTab(page);
  await secondTab.evaluate(() => {
    localStorage.setItem('token', 'visual-review-b'); localStorage.setItem('id', '8');
  });
  await expect(page.getByText('账号已变更，请重新加载', { exact: true })).toBeVisible();
  await expect.poll(() => page.evaluate(() => ({
    id: uni.getStorageSync('id'), token: uni.getStorageSync('token'),
  }))).toEqual({ id: '8', token: 'visual-review-b' });
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await openScopeTools(page);
  await page.getByRole('button', { name: '选择更细地区', exact: true }).click();
  await expect(page.getByRole('button', { name: /^最近 ·/ })).toHaveCount(0);
  await page.getByRole('button', { name: '莆田，选择这里', exact: true }).click();
  await expect.poll(() => page.evaluate(() => ({
    id: uni.getStorageSync('id'),
    token: uni.getStorageSync('token'),
    previous: uni.getStorageSync('dialect-selector:recent:7'),
    current: uni.getStorageSync('dialect-selector:recent:8'),
    guest: uni.getStorageSync('dialect-selector:recent:guest'),
  }))).toEqual({
    id: '8', token: 'visual-review-b', previous: '[4,999]', current: '[4]', guest: '[999]',
  });
  expect(unmockedApiRequests).toEqual([]);
  await secondTab.close();
});

test('sources stay readable while the entry is unavailable and scope tools wait for retry', async ({ page }) => {
  const state = await setup(page, 'light');
  let entryUnavailable = true;
  await page.route('http://localhost:8000/entries/21/', (route) => (
    entryUnavailable ? route.fulfill({ status: 503, json: { message: '词条读取暂时失败' } }) : route.fallback()
  ));
  await page.route('http://localhost:8000/evidence-records/**', (route) => {
    const url = new URL(route.request().url());
    if (url.pathname !== '/evidence-records/') return route.fallback();
    return route.fulfill({ json: url.searchParams.get('page') === '2'
      ? { results: [{ id: 93, original_text: '第二页合成证据' }], next: null }
      : { results: [source], next: '?page=2' } });
  });
  await openReview(page);
  await expect(page.getByText('词条读取暂时失败', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '加载更多来源', exact: true }).click();
  await expect(page.getByText('第二页合成证据', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '修正地区范围', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '选为范围修正依据', exact: true })).toHaveCount(0);
  entryUnavailable = false;
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await openScopeTools(page);
  await expect(page.getByText('已选 0 条依据', { exact: false })).toBeVisible();
  await expect(page.getByText('第二页合成证据', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '核对并提交范围修正', exact: true })).toBeDisabled();
  expect(state.posts).toHaveLength(0);
});

for (const theme of ['light', 'dark']) {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 1000 }]) {
    test(`scope correction and independent trace ${theme} ${viewport.width}`, async ({ page }, testInfo) => {
      test.setTimeout(60000);
      await page.setViewportSize(viewport);
      const state = await setup(page, theme);
      const runtimeErrors = [];
      page.on('pageerror', (error) => runtimeErrors.push(error.message));
      await openReview(page);
      await expect(page.getByText(source.original_text, { exact: true })).toBeVisible();
      await expect(page.getByRole('button', { name: '修正地区范围', exact: true })).toBeEnabled();
      await expect(page.getByRole('button', { name: '选择更细地区', exact: true })).toHaveCount(0);
      await expect(page.getByRole('button', { name: '选为范围修正依据', exact: true })).toHaveCount(0);
      await stableScreenshot(page, { path: testInfo.outputPath('entry-review.png'), fullPage: true });
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(2);
      await openScopeTools(page);
      await page.getByRole('button', { name: '选为范围修正依据', exact: true }).click();
      await page.getByRole('button', { name: '选择更细地区', exact: true }).click();
      await page.getByRole('button', { name: '莆田，选择这里', exact: true }).click();
      await page.locator('textarea').fill('依据合成来源卡缩小到莆田，其他地区尚待核实。');
      await stableScreenshot(page, { path: testInfo.outputPath('scope-form.png'), fullPage: true });
      await page.getByRole('button', { name: '核对并提交范围修正', exact: true }).click();
      await expect(page.getByText('确认缩小地区范围', { exact: true })).toBeVisible();
      await page.locator('.t-dialog__button--confirm').waitFor({ state: 'visible' });
      await stableScreenshot(page, { path: testInfo.outputPath('confirmation.png'), fullPage: true });
      await page.locator('.t-dialog__button--confirm').click();
      await expect(page).toHaveURL(/\/pages\/curation\/action-detail\?id=92/);
      await expect(page.getByText('操作时授权', { exact: true })).toBeVisible();
      await expect(page.getByText(source.citation, { exact: false })).toBeVisible();
      expect(state.posts).toEqual([{
        action_type: 'narrow_scope', target_type: 'entry', target_id: 21,
        reason: '依据合成来源卡缩小到莆田，其他地区尚待核实。', evidence_ids: [91],
        changes: { dialect_id: 4 },
      }]);
      await stableScreenshot(page, { path: testInfo.outputPath('action-detail.png'), fullPage: true });
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(2);
      await page.evaluate(() => {
        uni.setClipboardData = ({ data }) => { window.copiedActionUrl = data; };
      });
      await page.getByRole('button', { name: '复制此记录的站内链接', exact: true }).click();
      const copied = await page.evaluate(() => window.copiedActionUrl);
      const expected = new URL(`${process.env.E2E_H5_BASE || '/'}pages/curation/action-detail?id=92`, page.url()).href;
      expect(copied).toBe(expected);
      await page.goto(copied);
      await expect(page.getByText('操作时授权', { exact: true })).toBeVisible();
      // Re-enter via the handed-over entry link; no internal action ID is typed.
      await page.getByRole('button', { name: '返回词条来源与历史', exact: true }).click();
      await page.getByRole('button', { name: '查看决定与依据', exact: true }).click();
      await expect(page.getByText('操作时授权', { exact: true })).toBeVisible();
      expect(runtimeErrors).toEqual([]);
      // A second tab changes the same-origin session. Rendered private data must disappear.
      const secondTab = await openSessionControlTab(page);
      await secondTab.evaluate(() => {
        localStorage.setItem('token', 'visual-review-b'); localStorage.setItem('id', '8');
      });
      await expect(page.getByText('账号已变更，请重新加载', { exact: true })).toBeVisible();
      await expect(page.getByText(source.original_text, { exact: true })).toHaveCount(0);
      await secondTab.close();
    });
  }
}

test('session changes also remove evidence and draft text from the pending confirmation', async ({ page }) => {
  await setup(page, 'light');
  await openReview(page);
  await openScopeTools(page);
  await page.getByRole('button', { name: '选为范围修正依据', exact: true }).click();
  await page.getByRole('button', { name: '选择更细地区', exact: true }).click();
  await page.getByRole('button', { name: '莆田，选择这里', exact: true }).click();
  await page.locator('textarea').fill('需要随会话清理的私有草稿理由');
  await page.getByRole('button', { name: '核对并提交范围修正', exact: true }).click();
  await expect(page.getByText('确认缩小地区范围', { exact: true })).toBeVisible();
  const secondTab = await openSessionControlTab(page);
  await secondTab.evaluate(() => {
    localStorage.setItem('token', 'visual-review-b'); localStorage.setItem('id', '8');
  });
  await expect(page.getByText('账号已变更，请重新加载', { exact: true })).toBeVisible();
  await expect(page.getByText('确认缩小地区范围', { exact: true })).toHaveCount(0);
  await expect(page.getByText(/需要随会话清理的私有草稿理由/)).toHaveCount(0);
  await secondTab.close();
});

test('staff without any curator grant can submit a scope correction', async ({ page }) => {
  const state = await setup(page, 'light');
  state.staff = true;
  await openReview(page);
  await openScopeTools(page);
  await expect(page.getByRole('button', { name: '选择更细地区', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: '选为范围修正依据', exact: true }).click();
  await page.getByRole('button', { name: '选择更细地区', exact: true }).click();
  await page.getByRole('button', { name: '莆田，选择这里', exact: true }).click();
  await page.locator('textarea').fill('站点审核员引用合成来源修正地区');
  await page.getByRole('button', { name: '核对并提交范围修正', exact: true }).click();
  await page.locator('.t-dialog__button--confirm').click();
  await expect(page.getByText('操作时授权', { exact: true })).toBeVisible();
  expect(state.posts).toHaveLength(1);
});

test('unknown application routes still open the not-found page under the configured mount', async ({ page }) => {
  await setup(page, 'light');
  await page.goto(`${process.env.E2E_H5_BASE || '/'}pages/not-a-real-curation-route`);
  await expect(page.getByText('这条路没有找到页面', { exact: true })).toBeVisible();
});
