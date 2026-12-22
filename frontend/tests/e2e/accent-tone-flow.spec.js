import { test, expect } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const dialects = ['甲地', '乙地'].map((label, index) => ({
  label, id: index + 201, code: `闽.莆仙.${label}`,
}));
const catalog = {
  dialects, branches: [], places: [],
  phonology: {
    source: '合成采点表',
    points: dialects.map(({ label, code }, i) => ({ sample: label, code, key: String(i) })),
    pairs: [{ a: '0', b: '1', common: 4, segmental: 3, identical: 1 }],
  },
};
const rows = ['甲', '乙'].map((character, i) => ({
  character,
  character_readings: dialects.map(({ code, id }, index) => ({
    dialect: { id, qualified_code: code },
    ipa_context: 'citation',
    plan_romanization: ['ma1', 'ka2', 'tu3', 'go4'][i * 2 + index],
  })),
  entries: [],
}));

test('two-place comparison keeps survey denominators apart from user examples', async ({ page }) => {
  await installVisualFixture(page);
  await page.route('**/lexicon/accents/**', (route) => route.fulfill({ json: catalog }));
  await page.route('**/entries/character-readings/**', (route) => route.fulfill({ json: rows }));
  await page.goto('/pages/phonology/accents');
  const panel = page.locator('.flow');
  await expect(panel).toContainText('声韵相同 3/4');
  await expect(panel).toContainText('声韵与调类都相同 1/4');
  await panel.getByRole('button', { name: '自选例字' }).click();
  await panel.locator('input').fill('甲乙');
  await panel.getByRole('button', { name: '查两地本调' }).click();
  await expect(panel.locator('.flow-link')).toHaveCount(2);
  await expect(panel.locator('.flow-example')).toContainText('甲');
  await panel.getByRole('button', { name: '3 → 4 · 1 字' }).press('Enter');
  await expect(panel.locator('.flow-example')).toContainText('乙');
  const line = panel.locator('.flow-link:not(.flow-selected) path').last();
  expect(await line.evaluate((node) => node.getTotalLength())).toBeGreaterThan(200);
  // A horizontal SVG path has a zero-height bounding box. Click the painted
  // stroke in the canvas instead of treating the path as a rectangular control.
  const graph = panel.locator('.flow-graph');
  const { width, height } = await graph.boundingBox();
  await graph.click({ position: { x: width / 2, y: height / 4 } });
  await expect(panel.locator('.flow-example')).toContainText('甲');
  await expect(panel).toContainText('暂无可成对播放的词条实录');
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
});
