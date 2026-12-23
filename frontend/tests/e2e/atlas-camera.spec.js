// Artificial coordinates and labels exercise projection only. No station assets are used.
import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const points = ['甲地', '乙地'].map((name, index) => ({
  code: `point-${index}`, name, full_name: `样本区${name}`,
  longitude: 5 + index * 0.15, latitude: 5,
  dialects: [{ id: index + 1, name }],
}));
const bounds = { west: 0, east: 10, north: 10, south: 0 };
const vp = '.dialect-map__viewport';
const stage = '.dialect-map__stage';
const scale = '.dialect-map__scale';
const pin = '.dialect-map__reading';

async function openAtlas(page, width, withMap) {
  await page.setViewportSize({ width, height: 844 });
  await installVisualFixture(page, { theme: withMap ? 'light' : 'dark' });
  await page.route('**/test-aspect.svg', (route) => route.fulfill({
    contentType: 'image/svg+xml',
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600"><rect width="900" height="600" fill="#ddeeed"/></svg>',
  }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({
    json: { bounds, points, basemap: withMap ? { light: '/test-aspect.svg' } : {} },
  }));
  await page.goto('/pages/concepts/atlas');
  await expect(page.locator(pin)).toHaveCount(1);
  await expect(page.locator(pin)).toContainText('+1点');
  await page.locator(vp).scrollIntoViewIfNeeded();
}

test('a wide atlas pans at 1× and zooms around the mouse without scrolling the page', async ({ page }, testInfo) => {
  await openAtlas(page, 1440, true);
  await expect(page.getByRole('button', { name: /^切换方言范围/ })).toHaveCount(1);
  await expect(page.locator('.dialect-map__basemap-status')).toHaveCount(0);
  const viewport = await page.locator(vp).boundingBox();
  expect(viewport.width).toBeGreaterThan(560);
  const before = await page.locator(stage).boundingBox();
  expect(before.width / before.height).toBeCloseTo(1.5);
  const x = Math.round(viewport.x + viewport.width * 0.4);
  const y = Math.round(viewport.y + viewport.height * 0.7);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 30, y + 17, { steps: 4 });
  await page.mouse.up();
  const moved = await page.locator(stage).boundingBox();
  expect(moved.x - before.x).toBeCloseTo(30, 0);
  expect(moved.y - before.y).toBeCloseTo(17, 0);
  await page.mouse.move(x, y);
  await page.mouse.wheel(0, -90);
  await expect(page.locator(scale)).toHaveText('1.2×');
  const zoomed = await page.locator(stage).boundingBox();
  expect((x - zoomed.x) / zoomed.width).toBeCloseTo((x - moved.x) / moved.width, 3);
  expect((y - zoomed.y) / zoomed.height).toBeCloseTo((y - moved.y) / moved.height, 3);
  expect((await page.locator(vp).boundingBox()).y).toBeCloseTo(viewport.y, 0);
  await page.locator(vp).press('Home');
  await expect(page.locator(scale)).toHaveText('1.0×');
  await page.locator(pin).press('Enter');
  await expect(page.locator(pin)).toHaveCount(2);
  await expect(page.locator(scale)).toHaveText('2.2×');
  await page.screenshot({ path: testInfo.outputPath('atlas-1440.png') });
});

test.describe('touch atlas', () => {
  test.use({ hasTouch: true });
  test('pinch, drag and tap work without a basemap', async ({ page, browserName }, testInfo) => {
    test.skip(browserName !== 'chromium', 'Multi-touch injection requires Chromium');
    await openAtlas(page, 375, false);
    await expect(page.locator('.dialect-map__basemap-status')).toContainText('底图暂不可用');
    const box = await page.locator(vp).boundingBox();
    const cx = Math.round(box.x + box.width / 2);
    const cy = Math.round(box.y + box.height / 2);
    const client = await page.context().newCDPSession(page);
    const touch = (type, offsets) => client.send('Input.dispatchTouchEvent', {
      type, touchPoints: offsets.map((offset, id) => ({ x: cx + offset, y: cy, id })),
    });
    await touch('touchStart', [-35, 35]);
    await touch('touchMove', [-70, 70]);
    await touch('touchEnd', []);
    await expect(page.locator(scale)).toHaveText('2.0×');
    await expect(page.locator(pin)).toHaveCount(2);
    const before = await page.locator(stage).boundingBox();
    await touch('touchStart', [-90]);
    await touch('touchMove', [-60]);
    await touch('touchEnd', []);
    await expect.poll(async () => (await page.locator(stage).boundingBox()).x)
      .toBeCloseTo(before.x + 30, 0);
    await page.screenshot({ path: testInfo.outputPath('atlas-375.png') });
    await page.locator(pin).first().tap();
    await expect(page.locator('.atlas-point-summary')).toContainText('甲地');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  });
});

test('a concept pin reveals its late page and keeps the tour separate from text', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 840, height: 844 });
  await installVisualFixture(page);
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: true } }));
  await page.route('**/lexicon/concepts/7/**', (route) => route.fulfill({ json: { id: 7, label: '例' } }));
  const requested = [];
  const region = points[0].dialects[0];
  await page.route('**/concepts/7/expressions/**', (route) => {
    const current = Number(new URL(route.request().url()).searchParams.get('page'));
    requested.push(current);
    const item = {
      id: 100 + current, entry_id: current, writing: current === 5 ? '末' : '前',
      region, pronunciations: [{ id: current, region, romanization: 'a', ipa: 'a˥' }],
    };
    return route.fulfill({ json: { results: [item], next: current < 5 ? current + 1 : null } });
  });
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({
    json: {
      bounds,
      points: [{
        ...points[0], entry_ids: [5],
        expressions: [{
          entry_id: 5, writing: '末', variant_id: 5, dialect: region, pinyin: 'a', ipa: 'a˥',
          recording_id: 11,
        }],
      }],
    },
  }));
  await page.goto('/pages/concepts/details?id=7');
  const map = page.locator('.dialect-map');
  await expect(page.locator('.matrix .matrix__more')).toContainText('加载更多地区说法');
  await expect(map.locator('.dialect-map__tour')).toContainText('巡音');
  const play = map.getByRole('button', { name: /播放真人录音/ });
  await expect(play).toBeVisible();
  await play.click();
  await expect(map.locator('.dialect-map__spot--playing')).toHaveCount(1);
  expect([...new Set(requested)]).toEqual([1]);
  await expect(map.locator(scale)).toHaveText('1.0×');
  await map.locator(pin).click();
  await expect(page.locator('.atlas-selection')).toContainText('末');
  expect(requested.slice(-5)).toEqual([1, 2, 3, 4, 5]);
  await expect(page.locator('.matrix__more')).toHaveCount(0);
  await expect(page.locator('.region-compare')).toHaveCount(1);
  await expect(page.locator('.matrix__row--selected .matrix__ipa')).toContainText('a˥');
  await page.screenshot({ path: testInfo.outputPath('concept-840.png') });
  await map.getByRole('button', { name: '巡音连播各地说法' }).click();
  await map.getByRole('button', { name: '停止巡音' }).click();
  await expect(map.locator('.dialect-map__spot--playing')).toHaveCount(0);

  await page.goto('/pages/concepts/details?id=7&place=point-0&layer=dialect');
  await expect(page.locator('.atlas-selection')).toContainText('末');
  await expect(page.locator('.matrix__row--selected')).toContainText('末');
  await expect(map.locator('.dialect-map__spot--playing')).toHaveCount(0);
  await map.locator(pin).press('Enter');
  await expect(map.locator('.dialect-map__spot--playing')).toHaveCount(1);
});

test('crowded phone markers do not obscure each other or lose the location chooser', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await installVisualFixture(page, { theme: 'light' });
  const dense = Array.from({ length: 11 }, (_, i) => ({
    ...points[0], code: 'q' + i, name: '点' + i, full_name: '邻区' + i + '点' + i,
    dialects: [{ id: i + 1, name: '示例' + i }],
  }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({
    json: { bounds, points: dense },
  }));
  await page.goto('/pages/concepts/atlas');
  const choices = page.getByRole('button', { name: /选择相邻地点/ }).first();
  await expect(choices).toBeVisible();
  const boxes = await page.locator('.dialect-map__bubble').evaluateAll(
    (els) => els.map((el) => el.getBoundingClientRect().toJSON()),
  );
  expect(boxes.length).toBeGreaterThan(1);
  boxes.forEach((a, i) => {
    expect(boxes.slice(i + 1).some((b) => a.left < b.right && a.right > b.left
      && a.top < b.bottom && a.bottom > b.top)).toBe(false);
  });
  expect((await page.locator(vp).boundingBox()).height).toBeLessThanOrEqual(350);
  await choices.click();
  const list = page.getByRole('group', { name: '相邻地点' });
  await expect(list).toBeVisible();
  expect(await list.getByRole('button').count()).toBeGreaterThan(1);
});
