import { expect, test } from '@playwright/test';
import { installVisualFixture, horizontalOverflow } from './helpers/visualReviewFixture';

const dialect = { id: 8, name: '东岸', code: 'east', qualified_code: 'east', path_names: ['东岸'] };
const entry = {
  id: 404, status: 'reviewed', visibility: true, publication_state: 'public',
  display_writing: '落雨', summary: '下雨', usage_dialect: dialect,
  updated_at: '2026-12-20T12:01:02.123456Z',
  recording_count: 0, writings: [], concepts: [], senses: [], pronunciation_variants: [],
};
for (const theme of ['light', 'dark']) {
  test('submit and review a suggestion from entry detail · ' + theme, async ({ page }, info) => {
    await installVisualFixture(page, { persona: 'member', theme });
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
      if (route.request().method() === 'POST') {
        decision = route.request().postDataJSON();
        await route.fulfill({ json: { id: 6, status: decision.status } });
      } else await route.fulfill({
        json: { page: 1, has_next: false, results: decision ? [] : [{ ...suggestion, entry_id: 404, dialect: '东岸' }] },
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
