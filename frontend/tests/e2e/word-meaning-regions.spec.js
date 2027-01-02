import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const writing = '例字';
const region = (id, name) => ({ id, name, qualified_code: `示例.${name}` });
const east = region(1, '东岸');
const west = region(2, '西岸');
const row = (id, point, gloss, spelling, concept) => ({
  id,
  entry_id: id + 10,
  writing,
  region: point,
  gloss,
  concepts: [{ id: concept, relation_type: 'exact', label: '示例' }],
  recordings: [],
  pronunciations: [{
    id: id + 20,
    region: point,
    status: 'reviewed',
    plan_romanization: spelling,
    plan_version: 'fixture-1',
  }],
});

test('a word opens on meaning, compares only that meaning and keeps all original glosses', async ({ page }) => {
  await installVisualFixture(page);
  const results = [
    row(1, east, '上菜。又称捧盘。', 'aa1 ba2', 1),
    row(2, east, '端菜。', 'aa1 ba2', 1),
    row(3, west, '呈菜。', 'oo1 ba2', 1),
    row(4, east, '顺序。', 'aa1 ba2', 2),
  ];
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({ json: { writing, results } }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({ json: { points: [] } }));
  await page.goto(`/pages/concepts/word?writing=${encodeURIComponent(writing)}&reading=21`);
  const meanings = page.getByRole('tablist', { name: '选择释义与读音' });
  const points = page.getByRole('tablist', { name: '各地原读' });
  const panel = page.locator('#word-reading-panel');
  await expect(meanings.getByRole('tab')).toHaveCount(2);
  await expect(meanings).not.toContainText('东岸');
  await expect(panel).toContainText('又称捧盘');
  await expect(panel).not.toContainText('端菜');
  await expect(panel).toContainText('暂无此读音的真人录音');
  await expect(points).toHaveCount(0);
  await expect(page.locator('.family-atlas')).toHaveCount(0);
  await page.getByRole('button', { name: '查看其他原释与例句' }).click();
  await expect(panel).toContainText('端菜');
  await page.getByRole('button', { name: '各地读音', exact: true }).click();
  await expect(points.getByRole('tab')).toHaveCount(2);
  await points.getByRole('tab', { name: /西岸/u }).click();
  await expect(panel).toContainText('呈菜');
  await expect(page).toHaveURL(/reading=23/u);
  const checkWidth = async (width) => {
    await page.setViewportSize({ width, height: 844 });
    await expect(panel).toContainText('呈菜');
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  };
  await checkWidth(712);
  await checkWidth(1440);
  await checkWidth(390);
  await meanings.getByRole('tab', { name: /顺序/u }).click();
  await expect(points).toHaveCount(0);
  await expect(panel).toContainText('顺序');
  await expect(panel).not.toContainText('上菜');
  await page.getByRole('button', { name: '各地读音', exact: true }).click();
  await expect(page.locator('.word-page')).not.toContainText('西岸');
});

test('refresh keeps the selected meaning and switching replaces the old sense', async ({ page }) => {
  await installVisualFixture(page);
  const first = row(1, east, '步行。', 'aa1 ba2', 1);
  const other = row(2, east, '行次。', 'aa1 ba2', 2);
  const results = [
    first, { ...other, entry_id: first.entry_id, pronunciations: first.pronunciations },
  ];
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({ json: { writing, results } }));
  await page.goto(`/pages/concepts/word?writing=${encodeURIComponent(writing)}&entry=11&reading=21&sense=1`);
  const meanings = page.getByRole('tablist', { name: '选择释义与读音' });
  const panel = page.locator('#word-reading-panel');
  await expect(panel).toContainText('步行');
  await meanings.getByRole('tab', { name: /行次/u }).click();
  await expect(panel).toContainText('行次');
  await expect(page).toHaveURL(/[?&]sense=2(?:&|$)/u);
  await page.reload();
  await expect(panel).toContainText('行次');
  await meanings.getByRole('tab', { name: /步行/u }).click();
  await expect(page).toHaveURL(/[?&]sense=1(?:&|$)/u);
});

test('a verified reading has a single tab with a reversible sense directory', async ({ page }) => {
  await installVisualFixture(page);
  const results = ['向前', '次序', '行业', '商店', '另读'].map((text, i) => {
    const item = row(i + 1, east, text, i === 4 ? 'oo1 ba2' : 'aa1 ba2', i + 1);
    Object.assign(item.pronunciations[0], {
      ipa_context: 'citation', ipa: i === 4 ? 'o33 pa13' : 'a33 pa13',
    });
    return item;
  });
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({ json: { writing, results } }));
  await page.goto(`/pages/concepts/word?writing=${encodeURIComponent(writing)}&reading=21`);
  const tabs = page.getByRole('tablist', { name: '选择释义与读音' });
  await expect(tabs.getByRole('tab')).toHaveCount(2);
  const directory = page.locator('.word-directory');
  await directory.getByText('全部 4 个义项').click();
  await directory.getByRole('button', { name: /商店/u }).click();
  await expect(page.locator('#word-reading-panel')).toContainText('商店');
  await expect(page).toHaveURL(/[?&]sense=4(?:&|$)/u);
  await page.reload();
  await expect(page.locator('#word-reading-panel')).toContainText('商店');
  await expect(directory.getByRole('button', { name: /商店/u })).toBeVisible();
  await directory.getByRole('button', { name: /向前/u }).click();
  await expect(page.locator('#word-reading-panel')).toContainText('向前');
  await expect(page).toHaveURL(/[?&]sense=1(?:&|$)/u);
});

test('a lone meaning can return to its reviewed witness from a duplicate source', async ({ page }) => {
  await installVisualFixture(page);
  const results = [1, 2].map((id) => {
    const item = row(id, east, '向前', 'aa1 ba2', id);
    Object.assign(item.pronunciations[0], {
      status: id === 1 ? 'reviewed' : 'draft', ipa_context: 'citation', ipa: 'a33 pa13',
    });
    return item;
  });
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({ json: { writing, results } }));
  await page.goto(`/pages/concepts/word?writing=${encodeURIComponent(writing)}&reading=21`);
  await page.getByRole('button', { name: /同释原文/u }).click();
  await expect(page).toHaveURL(/[?&]sense=2(?:&|$)/u);
  await page.reload();
  const primary = page.getByRole('button', { name: /返回主释义/u });
  await expect(primary).toBeVisible();
  await primary.press('Enter');
  await expect(page).toHaveURL(/[?&]sense=1(?:&|$)/u);
  await expect(page.getByRole('button', { name: /同释原文/u })).toBeVisible();
  await expect(primary).toHaveCount(0);
});
