import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute, horizontalOverflow } from './helpers/visualReviewFixture';

const dialect = { id: 8, name: '东岸', code: 'east', qualified_code: 'east', path_names: ['东岸'] };
const entry = {
  id: 404, status: 'reviewed', visibility: true, publication_state: 'public',
  display_writing: '落雨', summary: '下雨', usage_dialect: dialect,
  updated_at: '2026-12-20T12:01:02.123456Z',
  recording_count: 0, writings: [], concepts: [], senses: [], pronunciation_variants: [],
};
// Fixed stations need an explicit action snapshot before showing the form.
async function allowCorrections(page) {
  await page.route('**/site-settings/capabilities*', (route) => route.fulfill({
    json: { version: 1, actions: { correction: true } },
  }));
}

for (const theme of ['light', 'dark']) {
  test('submit and review a suggestion from entry detail · ' + theme, async ({ page }, info) => {
    await installVisualFixture(page, { persona: 'member', theme });
    await allowCorrections(page);
    await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
    await page.route(/\/dialects\/(?:\?.*)?$/, (route) => route.fulfill({
      json: { results: [dialect], count: 1, next: null },
    }));
    let suggestion;
    let decision;
    await page.route('**/entries/404/suggestions/**', async (route) => {
      if (route.request().method() === 'POST') {
        suggestion = { ...route.request().postDataJSON(), status: 'pending', id: 6 };
        await route.fulfill({ status: 201, json: { id: 6, status: 'pending' } });
      } else await route.fulfill({ json: { results: suggestion ? [suggestion] : [] } });
    });
    await page.route('**/curation/suggestions/**', async (route) => {
      const params = new URL(route.request().url()).searchParams;
      if (params.get('access_only') === '1') return route.fulfill({ json: { allowed: true } });
      if (route.request().method() === 'GET') expect(params.get('entry_id')).toBe('404');
      if (route.request().method() === 'POST') {
        decision = route.request().postDataJSON();
        await route.fulfill({ json: { id: 6, status: decision.status } });
      } else await route.fulfill({
        json: { page: 1, has_next: false, results: decision ? [] : [{ ...suggestion, entry_id: 404, dialect: '东岸', writing: '落雨' }] },
      });
    });
    await page.goto('/pages/entries/details?id=404');
    const click = (text) => page.getByText(text, { exact: true }).last().click();
    await click('补充或纠正这个词条');
    const sheet = page.locator('.suggestion__panel');
    await expect(sheet).toContainText('下雨');
    await click('请选择方言点（必填）');
    await page.locator('.dialect-selector input').first().fill('东岸');
    await click('就选这里');
    await sheet.locator('textarea').first().fill('下起雨来');
    await sheet.locator('textarea').last().fill('补充说法');
    await sheet.locator('input').last().fill('本地口述');
    await page.screenshot({ path: info.outputPath('suggestion-' + theme + '.png') });
    await click('提交修订建议');
    await expect(sheet).toContainText('待审核');
    expect(suggestion).toMatchObject({
      entry_version: entry.updated_at, original_value: '下雨', field: 'summary',
      dialect_id: 8, proposed_value: '下起雨来', explanation: '补充说法', source: '本地口述',
    });
    await sheet.getByText('关闭', { exact: true }).click();
    await click('查依据');
    await click('查看整理记录');
    await click('审核词条与文白读建议');
    await expect(page).toHaveURL(/entry_id=404/);
    await expect(page.locator('.proposal')).toContainText('落雨 · 东岸 · 词条大意');
    await expect(page.locator('body')).not.toContainText('#404');
    await expect(page.locator('.proposal')).toContainText('本地口述');
    await click('填写审核意见');
    await page.locator('.proposal textarea').fill('请补充出处');
    await page.screenshot({ path: info.outputPath('review-' + theme + '.png') });
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await click('退回');
    const confirm = page.locator('uni-button[data-type="confirm"]:visible').last();
    await expect(confirm).toContainText('确认');
    await confirm.click();
    await expect(page.getByText('没有待审核的建议')).toBeVisible();
    expect(decision).toEqual({ status: 'returned', reason: '请补充出处' });
  });
}

test('guest sign-in resumes only the original suggestion without submitting', async ({ page }) => {
  await installVisualFixture(page);
  await allowCorrections(page);
  await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
  await page.route('**/login', (route) => route.fulfill({ json: { token: 'fixture-reader', id: 7 } }));
  const writes = [];
  await page.route('**/entries/404/suggestions/**', (route) => {
    if (route.request().method() === 'POST') writes.push(route.request().url());
    return route.fulfill({ json: { results: [] } });
  });
  await page.goto('/pages/entries/details?id=404');
  await page.getByText('补充或纠正这个词条', { exact: true }).last().click();
  await expect(page).toHaveURL(/pages\/login\/login/);
  const fields = page.locator('.password-form input');
  await fields.first().fill('test-reader');
  await fields.last().fill('fixture-password');
  await page.getByText('账号密码登录', { exact: true }).click();
  await expect(page).toHaveURL(/pages\/entries\/details\?id=404/);
  await expect(page.locator('.suggestion__panel')).toContainText('下雨');
  expect(writes).toEqual([]);
});

test('a conflict keeps the reason only after a fresh read of the same proposal', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  let writes = 0;
  await page.route('**/curation/suggestions/**', (route) => {
    if (route.request().method() === 'POST') {
      writes += 1;
      return route.fulfill({ status: 409, json: { detail: '原文已变化' } });
    }
    return route.fulfill({ json: { page: 1, has_next: false, results: [{
      id: 6, entry_id: 404, dialect: '东岸', field: 'summary', original_value: '下雨',
      proposed_value: '下起雨来', source: '口述', version_changed: writes > 0,
    }] } });
  });
  await openVisualRoute(page, '/pages/curation/suggestions?entry_id=404', { persona: 'member' });
  const click = (text) => page.getByText(text, { exact: true }).last().click();
  await click('填写审核意见');
  const reason = page.locator('.proposal textarea');
  await reason.fill('已核对过来源');
  await click('采纳并公开修改');
  await page.locator('uni-button[data-type="confirm"]:visible').last().click();
  await click('刷新待办');
  await expect(reason).toHaveValue('已核对过来源');
  await expect(page.locator('.proposal')).toContainText('词条原文或版本已有更新');
  expect(writes).toBe(1);
});

test('a staff flag alone does not open the suggestions queue', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.route('**/users/7', (route) => route.fulfill({
    json: { user: { id: 7, is_staff: true, has_password: true, primary_dialect: dialect } },
  }));
  await page.route('**/curation/', (route) => route.fulfill({ json: { grants: [] } }));
  await page.route('**/curation/suggestions/**', (route) => route.fulfill({ json: { allowed: false } }));
  const access = page.waitForResponse((r) => r.url().includes('/curation/suggestions/?access_only=1'));
  await openVisualRoute(page, '/pages/curation/entry-review?entry_id=21', { persona: 'member' });
  await access;
  await expect(page.getByText('返回词条', { exact: true })).toBeVisible();
  await expect(page.getByText('审核词条与文白读建议', { exact: true })).toHaveCount(0);
});

test('stale reading explains why only return is available', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await installVisualFixture(page, { persona: 'member' });
  const writes = [];
  await page.route('**/curation/suggestions/**', (route) => {
    const req = route.request();
    if (req.method() === 'POST') writes.push(req.postDataJSON());
    const register = new URL(req.url()).searchParams.get('kind') === 'register';
    return route.fulfill({ json: { page: 1, has_next: false, results: register ? [{
      id: 7, entry_id: 404, dialect: '东岸', writing: '落雨', sound: 'loh ho',
      units: [{ character: '落', stratum: 'colloquial' }], version_changed: true,
    }] : [] } });
  });
  await openVisualRoute(page, '/pages/curation/suggestions?entry_id=404', { persona: 'member' });
  await page.getByText('文白读', { exact: true }).click();
  const card = page.locator('.proposal');
  await expect(card).toContainText('落雨 · 东岸 · 逐字文白读');
  await expect(card).toContainText('写法或读音已有更新，无法直接采纳');
  await card.getByText('填写审核意见').click();
  await expect(card.getByRole('button', { name: '采纳并公开修改' })).toBeDisabled();
  await expect(card.getByRole('button', { name: '退回' })).toBeEnabled();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  expect(writes).toEqual([]);
});
