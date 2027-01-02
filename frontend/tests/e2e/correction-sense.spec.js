import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('a reader can cite a source without replacing the selected meaning', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasCorrections: true, hasHeritage: true },
  }));
  await page.route('**/entries/21/**', (route) => route.fulfill({ json: {
    id: 21, display_writing: '落大雨', visibility: true, status: 'reviewed',
    usage_dialect: { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' },
    senses: [{ id: 41, status: 'reviewed', sense_number: 1, gloss: '阵雨突然变得猛烈', concepts: [] }],
    writings: [], concepts: [], pronunciation_variants: [],
  } }));
  const submissions = [];
  await page.route('**/heritage/corrections/**', (route) => {
    if (route.request().method() === 'GET') return route.fulfill({ json: { results: [] } });
    submissions.push(route.request().postDataJSON());
    return route.fulfill({ status: 201, json: { id: 8 } });
  });
  await page.goto('/pages/entries/details?id=21');
  await page.getByRole('button', { name: '为第 1 义补充例句或出处' }).click();
  await expect(page.locator('.correction-target')).toContainText('第 1 义');
  const source = page.locator('input:visible').last();
  await expect(source).toHaveValue('');
  await page.locator('textarea:visible').fill('例句：外面落大雨了。');
  await source.fill('合成资料第2页');
  expect(submissions).toEqual([]);
  await page.getByText('提交给词典编辑', { exact: true }).click();
  await expect(page).toHaveURL(/records\?tab=corrections/);
  expect(submissions).toEqual([{
    entry_id: '21', writing: '', body: '例句：外面落大雨了。', reason: '第 1 义（义项 41）\n合成资料第2页',
  }]);
});
