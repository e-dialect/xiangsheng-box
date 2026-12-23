import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture } from './helpers/visualReviewFixture';

const conceptPath = '/pages/concepts/details?id=91';
const concept = { id: 91, label: '月亮', definition: '从地球上可见的天然卫星。' };
const region = (id, name) => ({
  id, name, qualified_code: `闽.莆仙.${name}`, sort_order: id,
  path_names: ['闽语', '莆仙方言', name],
});
const chengxiang = region(31, '城厢');
const xianyou = region(32, '仙游');
const missingRegion = region(33, '涵江');
const expression = (id, writing, place, romanization, ipa, recordingId) => ({
  id,
  entry_id: id,
  writing,
  region: place,
  pronunciations: [{ id: id + 40, region: place, romanization, ipa, ipa_context: 'connected', status: 'reviewed' }],
  recordings: [{
    id: recordingId,
    region: place,
    status: 'published',
    visibility: true,
    recording_type: 'word',
    pronunciation_id: id + 40,
    link_role: 'primary',
  }],
});
const first = expression(21, '月娘', chengxiang, 'goeh8 niu2', 'ɡœʔ˥ niu˧', 81);
const second = expression(22, '月光', chengxiang, 'goeh8 guang1', 'ɡœʔ˥ kuaŋ˩', 82);
const third = expression(23, '月娘', xianyou, 'gueh8 niu5', 'ɡuɛʔ˥ niu˥', 83);
const unavailable = expression(24, '月姬', missingRegion, 'goeh8 gi1', 'ɡœʔ˥ ki˩', 84);
const privateClip = expression(25, '月影', missingRegion, 'goeh8 ing2', 'ɡœʔ˥ iŋ˧', 85);
privateClip.recordings[0].visibility = false;

async function openConcept(page, { width, theme = 'light', expressions }) {
  await page.setViewportSize({ width, height: 844 });
  await installVisualFixture(page, { theme });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: false } }));
  await page.route('**/lexicon/concepts/91/**', (route) => route.fulfill({ json: concept }));
  await page.route('**/concepts/91/expressions/**', (route) => route.fulfill({
    json: {
      results: expressions || [first, second, third, unavailable, privateClip, { ...first, id: 99 }],
      next: null,
    },
  }));
  const requests = { checks: [], detail: [], media: [] };
  await page.route('**/recordings/playable/**', (route) => {
    const ids = new URL(route.request().url()).searchParams.get('ids').split(',').map(Number);
    requests.checks.push(...ids);
    return route.fulfill({ json: { ids: ids.filter((id) => id <= 83) } });
  });
  await page.route(/\/recordings\/8[1-5]\//u, (route) => {
    const id = Number(new URL(route.request().url()).pathname.split('/').at(-2));
    requests.detail.push(id);
    return route.fulfill({
      json: {
        id, status: id === 83 ? 'withdrawn' : 'published', visibility: id !== 83,
        audio_url: `/concept-fixture-${id}.wav`,
      },
    });
  });
  await page.route(/\/concept-fixture-8[1-5]\.wav$/u, (route) => {
    requests.media.push(new URL(route.request().url()).pathname);
    return route.fulfill({ contentType: 'audio/wav', body: fixtureWav() });
  });
  await page.goto(conceptPath);
  return requests;
}

test('concept details expose each reading, play in place and tour every available row', async ({ page }, testInfo) => {
  const requests = await openConcept(page, { width: 390 });
  const rows = page.locator('.matrix__row');
  const chengxiangMoon = rows.filter({ hasText: 'goeh8' })
    .filter({ has: page.getByText('niu2', { exact: true }) });
  const xianyouMoon = rows.filter({ has: page.getByText('niu5', { exact: true }) });
  const controls = page.getByRole('group', { name: '按地区筛选读音' });
  const tour = page.getByRole('button', { name: '巡音连播各地说法' });

  await expect(rows).toHaveCount(5);
  await expect(chengxiangMoon).toContainText('城厢');
  await expect(chengxiangMoon).toContainText('/ɡœʔ˥ niu˧/');
  await expect(xianyouMoon).toContainText('仙游');
  await expect(xianyouMoon).toContainText('/ɡuɛʔ˥ niu˥/');
  await expect(rows.filter({ hasText: '涵江' }).locator('.phonetic__icon')).toHaveCount(0);
  await expect(rows.filter({ hasText: '涵江' }).getByRole('button', { name: /补录/ })).toHaveCount(2);
  expect(new Set(requests.checks)).toEqual(new Set([81, 82, 83, 84]));
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('concept-listening-390-light.png') });

  await chengxiangMoon.getByRole('button', { name: /播放真人录音/ }).press('Enter');
  await expect(chengxiangMoon.getByRole('button', { name: /停止真人录音/ })).toBeVisible();
  await expect(chengxiangMoon.locator('.matrix__wave')).toBeVisible();
  await expect(page.locator('.matrix__contour .pitch')).toHaveAttribute('aria-label', '月实读5，娘实读3');
  await expect.poll(() => requests.media).toContain('/concept-fixture-81.wav');
  await expect(page).toHaveURL(/\/pages\/concepts\/details\?id=91$/u);
  await controls.getByRole('button', { name: '闽语 · 莆仙方言 · 城厢', exact: true }).click();
  await expect(rows).toHaveCount(2);
  await expect(page.locator('.matrix__row--playing')).toHaveCount(0);

  const beforeTour = requests.detail.length;
  await tour.click();
  await expect.poll(() => requests.detail.slice(beforeTour)).toEqual([81, 82]);
  await expect.poll(() => requests.media).toContain('/concept-fixture-82.wav');
  await page.getByRole('button', { name: '停止巡音' }).click();
  await expect(tour).toBeVisible();
  await expect(page.locator('.matrix__row--playing')).toHaveCount(0);

  await controls.getByRole('button', { name: '闽语 · 莆仙方言 · 仙游', exact: true }).click();
  await expect(rows).toHaveCount(1);
  await xianyouMoon.getByRole('button', { name: /播放真人录音/ }).click();
  await expect(xianyouMoon.getByRole('button', { name: /播放真人录音/ })).toHaveCount(0);
  expect(requests.detail).toContain(83);
  expect(requests.media).not.toContain('/concept-fixture-83.wav');
});

test('a dark concept fits a phone without hiding readings', async ({ page }, testInfo) => {
  await openConcept(page, { width: 390, theme: 'dark' });
  await expect(page.locator('.matrix__row')).toHaveCount(5);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.getByRole('button', { name: '巡音连播各地说法' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('concept-listening-390-dark.png') });
});

test('a wide dark concept preserves keyboard navigation to the exact reading', async ({ page }, testInfo) => {
  await openConcept(page, { width: 840, theme: 'dark' });
  const rows = page.locator('.matrix__row');
  await expect(rows).toHaveCount(5);
  await expect(page.getByRole('heading', { name: '月亮' })).toBeVisible();
  await expect(page.getByRole('button', { name: '巡音连播各地说法' })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('concept-listening-840-dark.png') });
  const link = page.getByRole('link', { name: /查看仙游 月娘 gueh8 niu5词条/ });
  await link.press('Enter');
  await expect(page).toHaveURL(/\/pages\/search\?detail=word&/u);
  const target = new URL(page.url()).searchParams;
  expect(target.get('detail_entry')).toBe('23');
  expect(target.get('detail_reading')).toBe('63');
  expect(target.get('detail_point')).toBe('32');
  expect(target.get('detail_from_concept')).toBe('91');
});

test('concept diagram and star reuse the public clip and keep keyboard controls reachable', async ({ page }, testInfo) => {
  const requests = await openConcept(page, { width: 390, theme: 'dark' });
  await page.route('**/entries/21/relations/**', (route) => route.fulfill({
    json: { concepts: [{ concept: { id: 91, label: '月亮' } }], results: [] },
  }));
  await expect(page.locator('.dialect-map__basemap-status')).toContainText('口音关系示意');
  const chart = page.locator('.star');
  await chart.getByRole('button', { name: '字族与星盘' }).click();
  const node = chart.getByRole('button', { name: /月娘.*城厢/ });
  await node.press('Enter');
  await expect.poll(() => requests.media).toContain('/concept-fixture-81.wav');
  await expect(chart).toContainText('真人实录');
  await chart.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('concept-star-390.png') });
  await chart.getByRole('button', { name: '换到这里' }).press('Enter');
  await expect(chart.locator('.star__center')).toHaveText('月娘');
  await chart.getByRole('button', { name: '返回原词' }).click();
  await expect(chart.locator('.star__center')).toHaveText('月亮');
  expect(requests.detail).not.toContain(85);
});

test('a complete matching pair opens its two original rows and separate voice controls', async ({ page }, testInfo) => {
  const same = expression(22, '月娘', xianyou, 'goeh8 niu2', 'ɡœʔ˥ niu˧', 82);
  await openConcept(page, { width: 390, expressions: [first, same] });
  const summary = page.locator('.matrix__summary');
  await expect(summary).toContainText('城厢、仙游同音');
  await expect(page.locator('.matrix__row')).toHaveCount(0);
  await summary.click();
  await expect(page.locator('.matrix__row')).toHaveCount(2);
  await expect(page.locator('.matrix__row').getByRole('button', { name: /播放真人录音/ })).toHaveCount(2);
  await page.screenshot({ path: testInfo.outputPath('verified-voices-390.png') });
  await summary.click();
  await expect(page.locator('.matrix__row')).toHaveCount(0);
});
