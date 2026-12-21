// Synthetic coordinates used by a stubbed device, never sampled from a person.
import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

const PLACE = {
  id: 25, code: '350322103', name: '游洋镇', full_name: '莆田市仙游县游洋镇', level: 'town',
};

['light', 'dark'].forEach((theme) => {
  test(`recording keeps selected place and explicitly authorized position separate in ${theme}`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme });
    await page.addInitScript(() => {
      window.recordingGeolocationReads = 0;
      Object.defineProperty(navigator.geolocation, 'getCurrentPosition', {
        value(callback) {
          window.recordingGeolocationReads += 1;
          callback({ coords: { latitude: -0.5, longitude: -0.25, accuracy: 23 } });
        },
      });
    });
    await page.route('**/lexicon/places/', (route) => route.fulfill({ json: { results: [PLACE] } }));
    await openVisualRoute(page, '/pages/recordings/create', { persona: 'member' });
    await expect(page.getByRole('button', { name: '选择方言点' })).toContainText('方言点（口音）');
    await expect(page.getByRole('button', { name: '选择录制地点', exact: true })).toBeHidden();
    await page.getByText('补充专业田野备注（选填）', { exact: true }).click();
    await expect(page.getByText('录制地点（选填）', { exact: true })).toBeVisible();
    expect(await page.evaluate(() => window.recordingGeolocationReads)).toBe(0);
    await page.getByRole('button', { name: '选择录制地点', exact: true }).click();
    await page.getByRole('textbox', { name: '搜索行政地名' }).fill('游洋');
    await page.getByRole('button', { name: PLACE.full_name }).click();
    await page.getByRole('button', { name: '授权获取一次位置' }).click();
    await expect(page.getByText('位置已获取，将随本次投稿提交。')).toBeVisible();
    expect(await page.evaluate(() => window.recordingGeolocationReads)).toBe(1);
    await page.screenshot({ path: testInfo.outputPath(`recording-location-${theme}.png`) });
    await page.getByRole('button', { name: '清除精确位置' }).click();
    await expect(page.getByRole('button', { name: PLACE.full_name })).toBeVisible();
    await expect(page.getByText('位置已获取，将随本次投稿提交。')).toHaveCount(0);
    await page.getByRole('button', { name: '清空录制地点' }).click();
    await expect(page.getByRole('button', { name: '选择录制地点', exact: true })).toBeVisible();
  });
});

test('recording detail shows public place independently and fetches precise coordinates only on demand', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  const publicRequests = [];
  await page.route(/\/recordings\/11\/(?:\?.*)?$/, (route) => {
    const includePlace = new URL(route.request().url()).searchParams.get('include_place');
    publicRequests.push(includePlace);
    return route.fulfill({
      json: {
        id: 11,
        original_gloss: '测试乡音',
        visibility: true,
        recorder: { id: 7 },
        usage_dialect: { id: 3, name: '莆田城里话' },
        entry_links: [],
        has_recorded_place: true,
        recorded_place: includePlace === 'true' ? PLACE : null,
      },
    });
  });
  const methods = [];
  await page.route('**/recordings/11/private-location/', (route) => {
    methods.push(route.request().method());
    if (route.request().method() === 'DELETE') return route.fulfill({ status: 204 });
    return route.fulfill({ json: { latitude: -0.5, longitude: -0.25, crs: 'WGS84' } });
  });
  await openVisualRoute(page, '/pages/recordings/details?id=11', { persona: 'member' });
  const showPlace = page.getByRole('button', { name: '查看录音地点', exact: true });
  const publicPlace = page.getByText(`录音地点 · ${PLACE.full_name}`, { exact: true });
  await expect(showPlace).toBeVisible();
  await expect(publicPlace).toHaveCount(0);
  expect(publicRequests).toEqual([null]);
  await showPlace.click();
  await expect(publicPlace).toBeVisible();
  expect(publicRequests).toEqual([null, 'true']);
  expect(methods).toEqual([]);
  await page.getByRole('button', { name: '查看精确位置' }).click();
  await expect(page.getByText('纬度 -0.5', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '撤销精确位置' }).click();
  await page.locator('[data-type="confirm"]').filter({ hasText: '确认撤销' }).click();
  await expect(page.getByText('精确位置已撤销。')).toBeVisible();
  expect(methods).toEqual(['GET', 'DELETE']);
  await expect(publicPlace).toBeVisible();
  await page.getByRole('button', { name: '隐藏录音地点', exact: true }).click();
  await expect(publicPlace).toHaveCount(0);
});
