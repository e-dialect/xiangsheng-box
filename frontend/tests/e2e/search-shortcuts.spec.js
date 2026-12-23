import { expect, test } from '@playwright/test';
import kinshipFixture from '../fixtures/kinship';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const topic = {
  id: 87, title: '亲属关系', concept_count: 1, presentation: { kind: 'kinship', dialect: 'sample' },
};

async function fixture(page, theme, enabled) {
  await installVisualFixture(page, { theme });
  const shelves = [];
  await page.route('**/site-settings/product-profile', (route) => route.fulfill({
    json: { profile: { key: 'general', name: '测试站', enabled_tools: enabled ? ['kinship'] : [] } },
  }));
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: {
      hasAtlas: true, hasVoiceLookup: true, hasSelfTest: true, hasCharacterReadings: true,
    },
  }));
  await page.route(/\/lexicon\/topics\/\?/, (route) => {
    shelves.push(route.request().url());
    return route.fulfill({ json: { results: [topic] } });
  });
  await page.route('**/lexicon/topics/87/**', (route) => route.fulfill({
    json: { topic, results: [] },
  }));
  await page.route('**/local-tools/**', (route) => route.fulfill({
    json: {
      dialect: { name: '示例方言', qualified_code: 'sample' },
      packs: { kinship: { official_topic: { id: 87 }, content: kinshipFixture() } },
    },
  }));
  return shelves;
}

[[390, 'light'], [840, 'dark'], [1440, 'light']].forEach(([width, theme]) => {
  test(`search opens the official kinship calculator directly at ${width}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    const shelves = await fixture(page, theme, true);
    await page.goto('/pages/search');
    const grid = page.getByRole('group', { name: '查词工具' });
    const first = grid.getByRole('button').first();
    await expect(first).toHaveText('亲属称谓计算器');
    await expect(first).toBeInViewport();
    const card = await grid.locator('.shortcut').first().boundingBox();
    const action = await first.boundingBox();
    expect(action.width).toBeGreaterThanOrEqual(card.width - 3);
    expect(action.height).toBeGreaterThanOrEqual(card.height - 3);
    await Promise.all(['各地说法', '各地读音 & 有声地图', '主题集盒', '听音找字', '方言自测'].map(
      (name) => expect(grid.getByRole('button', { name, exact: true })).toBeVisible(),
    ));
    expect(await horizontalOverflow(page)).toBe(0);
    expect(shelves).toHaveLength(1);
    await page.screenshot({ path: testInfo.outputPath(`search-shortcuts-${width}.png`) });
    await first.press('Enter');
    const calculator = page.locator('.kinship');
    await calculator.getByRole('button', { name: '父亲', exact: true }).click();
    await expect(calculator.locator('.kinship-reverse')).toContainText('女儿');
  });
});

test('a station can withhold the calculator shortcut even with an official collection', async ({ page }) => {
  await fixture(page, 'light', false);
  await page.goto('/pages/search');
  await expect(page.locator('.shelf__grid')).toContainText('亲属关系');
  await expect(page.getByRole('group', { name: '查词工具' })
    .getByRole('button', { name: '亲属称谓计算器' })).toHaveCount(0);
});

test('the second shortcut opens a selectable accent diagram without a basemap', async ({ page }, testInfo) => {
  await fixture(page, 'dark', false);
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: false } }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({
    json: { points: [{ code: 'zone-1', name: '甲地', dialects: [{ id: 8, name: '甲地' }] }] },
  }));
  await page.goto('/pages/search');
  const grid = page.getByRole('group', { name: '查词工具' });
  const atlas = grid.getByRole('button', { name: '各地读音 & 有声地图', exact: true });
  await expect(atlas).toBeInViewport();
  await atlas.press('Enter');
  await expect(page.getByText(/口音关系示意/)).toBeVisible();
  await page.locator('.dialect-map__reading').press('Enter');
  await expect(page.locator('.atlas-point-summary')).toContainText('甲地');
  expect(await horizontalOverflow(page)).toBe(0);
  await page.screenshot({ path: testInfo.outputPath('atlas-directory-390.png') });
});
