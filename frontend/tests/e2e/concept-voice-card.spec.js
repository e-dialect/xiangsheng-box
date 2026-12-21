import { expect, test } from '@playwright/test';
import decode from './helpers/decodePoster';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const location = {
  id: 31, name: '城厢', qualified_code: '闽.莆仙.城厢', path_names: ['闽语', '莆仙话', '城厢'],
};
const expression = (id, writing, clip, visible) => ({
  id,
  entry_id: id,
  writing,
  region: location,
  pronunciations: [{
    id: id + 10, region: location, romanization: 'lo dua ho', status: 'reviewed',
  }],
  recordings: [{
    id: clip,
    region: location,
    status: 'published',
    visibility: visible,
    recording_type: 'word',
    pronunciation_id: id + 10,
    link_role: 'primary',
  }],
});

async function concept(page, width) {
  await page.setViewportSize({ width, height: 844 });
  await installVisualFixture(page, { theme: width === 390 ? 'dark' : 'light' });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: false } }));
  await page.route('**/lexicon/concepts/91/**', (route) => route.fulfill({
    json: { id: 91, label: '大雨' },
  }));
  await page.route('**/concepts/91/expressions/**', (route) => route.fulfill({
    json: {
      results: [
        expression(21, '雨真大', 19, false),
        expression(22, '落大雨', 11, true),
        expression(23, '落大水', 12, true),
      ],
      next: null,
    },
  }));
  await page.goto('/pages/concepts/details?id=91');
  const button = page.getByRole('button', { name: /生成有声卡片 .*落大雨/ });
  await expect(button).toBeVisible();
  await expect(page.getByRole('button', { name: /生成有声卡片/ })).toHaveCount(1);
  expect(await horizontalOverflow(page)).toBe(0);
  return button;
}

test('concept poster selects the exact playable clip and does not start a download', async ({ page, baseURL }, testInfo) => {
  const button = await concept(page, 390);
  let downloads = 0;
  page.on('download', () => { downloads += 1; });
  await page.screenshot({ path: testInfo.outputPath('concept-card-390.png') });
  await button.press('Enter');
  await expect(page.locator('.voice-poster__image')).toBeVisible();
  expect(downloads).toBe(0);
  const saved = page.waitForEvent('download');
  await page.getByText('保存图片', { exact: true }).click();
  const file = testInfo.outputPath('concept-voice.png');
  await (await saved).saveAs(file);
  expect(decode(file)).toBe(new URL('/pages/recordings/details?id=11&share_kind=recording', baseURL).href);
});

test('a withdrawn concept clip cannot open a poster from a previous playback check', async ({ page }) => {
  const button = await concept(page, 1366);
  await page.route('**/recordings/playable/**', (route) => {
    expect(route.request().headers()).not.toHaveProperty('authorization');
    return route.fulfill({ json: { ids: [] } });
  });
  await button.click();
  await expect(page.getByText(/已停止分享/).first()).toBeVisible();
  await expect(page.locator('.voice-poster__image')).toHaveCount(0);
});
