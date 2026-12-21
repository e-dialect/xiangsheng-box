import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture } from './helpers/visualReviewFixture';

const sample = (id, place, headword, pinyin, ipa) => ({
  featured_recording_id: id, place_label: place, headword, pinyin, ipa,
});
const city = sample(81, '城厢', '月娘', 'goeh8 niu2', 'ɡœʔ˥ niu˧');
const county = sample(82, '仙游', '月光', 'gueh8 guang1', 'ɡuɛʔ˥ kuaŋ˩');
const moon = {
  id: 91,
  code: 'preview-test-moon',
  label: '月亮',
  definition: '地球的天然卫星。',
  preview_variants: [city, county],
};
const sky = {
  id: 89,
  title: '夜空词盒',
  concept_count: 2,
  recorded_concept_count: 1,
  preview_labels: ['月亮', '月色'],
  preview_variants: [city],
  children: [],
};

async function installPreviews(page, theme) {
  await installVisualFixture(page, { theme });
  const calls = {
    concept: [], shelf: [], detail: [], playable: [], media: [],
  };
  const available = new Set([81, 82]);
  await page.route('**/lexicon/concepts/?*', (route) => {
    calls.concept.push(new URL(route.request().url()));
    return route.fulfill({ json: { results: [moon, { id: 92, label: '月色' }], next: null } });
  });
  await page.route('**/lexicon/topics/?*', (route) => {
    calls.shelf.push(new URL(route.request().url()));
    return route.fulfill({ json: { results: [sky], next: null } });
  });
  await page.route('**/recordings/playable/?*', (route) => {
    const ids = new URL(route.request().url()).searchParams.get('ids').split(',').map(Number);
    calls.playable.push(ids);
    return route.fulfill({ json: { ids: ids.filter((id) => available.has(id)) } });
  });
  await page.route(/\/recordings\/8[12]\//u, (route) => {
    const id = Number(new URL(route.request().url()).pathname.split('/').at(-2));
    calls.detail.push(id);
    return route.fulfill({
      json: {
        id,
        status: available.has(id) ? 'published' : 'withdrawn',
        visibility: available.has(id),
        audio_url: `/regional-preview-${id}.wav`,
      },
    });
  });
  await page.route(/\/regional-preview-8[12]\.wav$/u, (route) => {
    calls.media.push(new URL(route.request().url()).pathname);
    return route.fulfill({ contentType: 'audio/wav', body: fixtureWav() });
  });
  return { calls, available };
}

test('concept search rows receive page previews and keep playback separate from navigation', async ({ page }, testInfo) => {
  const { calls, available } = await installPreviews(page, 'light');
  await page.goto('/pages/concepts/index?q=月');
  const result = page.locator('.lexicon-browser__result').filter({ hasText: '月亮' });
  const sampleList = result.getByRole('group', { name: '公开读音试听' });
  const firstPair = sampleList.locator('.headword__pair').first();
  await expect(firstPair.locator('.headword__writing')).toHaveText('月');
  await expect(firstPair.locator('.headword__syllable')).toHaveText('goeh8');
  await expect(sampleList).toContainText('/ɡœʔ˥ niu˧/');
  await expect(sampleList.getByRole('button', { name: /^播放真人录音/ })).toHaveCount(2);
  await expect(page.locator('.lexicon-browser__result').filter({ hasText: '月色' })
    .locator('.regional-previews')).toHaveCount(0);
  expect(calls.concept.map((url) => url.searchParams.get('audio_previews'))).toEqual(['1']);
  expect(calls.detail).toEqual([]);
  expect(calls.playable).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('concept-list-previews-light-390.png') });

  await sampleList.getByRole('button', { name: /播放真人录音 城厢/ }).press('Enter');
  await expect(sampleList.getByRole('button', { name: /停止真人录音 城厢/ })).toBeVisible();
  await expect.poll(() => calls.media).toContain('/regional-preview-81.wav');
  await expect(page).toHaveURL(/\/pages\/concepts\/index\?/u);
  expect(calls.playable).toContainEqual([81]);

  available.delete(82);
  await sampleList.getByRole('button', { name: /播放真人录音 仙游/ }).click();
  await expect(sampleList.getByRole('button', { name: /播放真人录音 仙游/ })).toHaveCount(0);
  expect(calls.playable).toContainEqual([82]);
  expect(calls.media).not.toContain('/regional-preview-82.wav');
  await result.getByRole('button', { name: /月亮/ }).filter({ hasText: '月亮' }).click();
  await expect(page).toHaveURL(/\/pages\/concepts\/details\?code=preview-test-moon/u);
});

test('official shelf samples play inside their cards with independent keyboard navigation', async ({ page }, testInfo) => {
  const { calls } = await installPreviews(page, 'dark');
  await page.goto('/pages/collections/index?shelf=official');
  const card = page.locator('.case').filter({ hasText: '夜空词盒' });
  const play = card.getByRole('button', { name: /播放真人录音 城厢/ });
  await expect(play).toBeVisible();
  await expect(card.locator('.case__slot--covered')).toHaveCount(1);
  expect(calls.shelf.map((url) => url.searchParams.get('audio_previews'))).toEqual(['1']);
  expect(calls.detail).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('official-shelf-previews-dark-390.png') });

  await play.click();
  await expect(card.getByRole('button', { name: /停止真人录音 城厢/ })).toBeVisible();
  await expect.poll(() => calls.media).toContain('/regional-preview-81.wav');
  await expect(page).toHaveURL(/\/pages\/collections\/index\?shelf=official/u);
  await card.getByRole('button', { name: /^夜空词盒/ }).press('Enter');
  await expect(page).toHaveURL(/\/pages\/collections\/details\?.*topic_id=89/u);
});
