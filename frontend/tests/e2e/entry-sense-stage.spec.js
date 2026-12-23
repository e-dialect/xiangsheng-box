import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

// Synthetic speech transcriptions, not dictionary extracts or recordings.
const areas = ['东岸', '西岸'].map((name, i) => ({ id: 7 + i, name, path_names: [name] }));
const entry = {
  id: 404, status: 'reviewed', visibility: true, publication_state: 'public',
  display_writing: '落雨', summary: '下雨', usage_dialect: areas[0],
  recording_count: 0, writings: [], concepts: [], in_writing_index: true,
  senses: [
    {
      id: 51, sense_number: 1, status: 'reviewed', gloss: '下雨。',
      bound_pronunciation_id: null,
      evidence_summary: {
        supports: [
          { id: 81, source_type: 'book', citation: '示例资料 · 第 8 页', original_text: '天空降下雨水。' },
          { id: 82, source_type: 'oral', original_text: '雨从天落下来。' },
        ],
        disputes: [{ id: 83, source_type: 'fieldwork', original_text: '有些地方特指阵雨。' }],
      },
      examples: [{ content: '外头落雨了。', explain: '外面下雨了。' }],
    },
    {
      id: 52, sense_number: 2, status: 'reviewed', gloss: '雨季到来。',
      usage_note: '多见于西岸', bound_pronunciation_id: 32,
    },
  ],
  pronunciation_variants: areas.map((dialect, index) => ({
    id: 31 + index, dialect, status: 'reviewed', plan_version: 'v1',
    plan_romanization: index ? 'la2 ho3' : 'lo2 ho3',
    ipa_context: 'connected', ipa: index ? 'la²¹ ho³⁵' : 'lo³⁴ ho²⁴',
  })),
};

for (const theme of ['light', 'dark']) {
  test('entry sound and evidence stay independent in ' + theme, async ({ page }, info) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme });
    await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
    await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
    await page.goto('/pages/entries/details?id=404&reading=31');
    const stage = page.locator('.stage');
    const first = page.locator('#entry-sense-51');
    const other = page.locator('#entry-sense-52');
    await expect(first).toContainText('下雨。');
    await expect(first).toBeInViewport();
    await expect(stage).not.toContainText('下雨。');
    await expect(other).toContainText('雨季到来。');
    await expect(first).not.toContainText('天空降下');
    await expect(first).not.toContainText('仅限');
    await page.screenshot({ path: info.outputPath('entry-' + theme + '.png') });
    await other.locator('.sense-row__binding').click();
    await expect(stage.locator('[role="tab"][aria-selected="true"]')).toContainText('西岸');
    await expect(first).toContainText('下雨。');
    await first.locator('.proof__toggle').click();
    await expect(first).toContainText('天空降下雨水。');
    await expect(first.locator('.proof__differences')).toContainText('特指阵雨');
    await expect(other).not.toContainText('阵雨');
    await page.screenshot({ path: info.outputPath('proof-' + theme + '.png') });
    await page.locator('.shell-scroll').last().evaluate((el) => { el.scrollTop = 190; });
    await expect(stage.locator('.stage__mini')).toBeVisible();
    expect((await stage.locator('.stage__mini').boundingBox()).height).toBe(56);
    await page.screenshot({ path: info.outputPath('mini-' + theme + '.png') });
    await stage.getByRole('button', { name: '展开读音', exact: true }).click();
    await expect(stage.locator('.stage__mini')).toHaveCount(0);
    await expect(first).toBeInViewport();
    for (const width of [712, 1440, 390]) {
      await page.setViewportSize({ width, height: 844 });
      await expect(stage).toBeVisible();
      await expect(first).toContainText('阵雨');
      await expect(stage.locator('[role="tab"][aria-selected="true"]')).toContainText('西岸');
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    }
    await stage.locator('[data-sheet="regions"]').click();
    await expect(first).not.toBeVisible();
    await stage.locator('[data-sheet="senses"]').click();
    await expect(first).toBeVisible();
    await expect(first).toContainText('阵雨');
  });
}
