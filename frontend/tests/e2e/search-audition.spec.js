import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture } from './helpers/visualReviewFixture';

const region = { id: 3, name: '甲地', qualified_code: '示例.甲' };
const variant = {
  id: 21, dialect: region, base_romanization: 'aa1', ipa: 'a55', status: 'reviewed',
};
const expression = {
  id: 1,
  entry_id: 11,
  writing: '例',
  gloss: '示例释义',
  region,
  pronunciations: [{ ...variant, region }],
  recordings: [],
};

test('ordinary search plays and stops in place, rechecks availability and explains missing sound', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  let published = true;
  const media = [];
  await page.route(/\/entries\/(?:\?.*)?$/u, (route) => {
    const writing = new URL(route.request().url()).searchParams.get('search');
    const single = writing === '例';
    const entry = {
      id: single ? 11 : 12,
      display_writing: writing,
      summary: '示例释义',
      status: 'reviewed',
      usage_dialect: region,
      in_writing_index: single,
      pronunciation_variants: [variant],
      public_recordings: single ? [{
        id: 81,
        usage_dialect: { id: 3 },
        entry_links: [
          {
            entry_id: 11, sense_id: 1, role: 'primary', status: 'accepted', is_current: true,
          },
        ],
      }] : [],
    };
    return route.fulfill({ json: { count: 1, next: null, results: [entry] } });
  });
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({
    json: { writing: '例', results: [expression], senses: [] },
  }));
  await page.route('**/recordings/playable/?*', (route) => route.fulfill({ json: { ids: published ? [81] : [] } }));
  await page.route('**/recordings/81/**', (route) => route.fulfill({
    json: {
      id: 81, status: published ? 'published' : 'withdrawn', visibility: published, audio_url: '/example-81.wav',
    },
  }));
  await page.route('**/example-81.wav', (route) => {
    media.push(route.request().url());
    return route.fulfill({ contentType: 'audio/wav', body: fixtureWav() });
  });

  await page.goto('/pages/search');
  const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
  await input.fill('例');
  await input.press('Enter');
  const card = page.locator('.reading-index__item');
  await expect(card).toContainText('示例释义');
  const play = card.getByRole('button', { name: /播放真人录音/ });
  await expect(play).toBeVisible();
  const searchUrl = page.url();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('search-character-390.png') });
  await play.click();
  await expect.poll(() => media.length).toBeGreaterThan(0);
  await card.getByRole('button', { name: /停止真人录音/ }).click();
  await expect(play).toBeVisible();
  await expect(page).toHaveURL(searchUrl);

  published = false;
  const count = media.length;
  await play.press('Enter');
  await expect(card).toContainText('试听暂不可用');
  expect(media).toHaveLength(count);
  await expect(page).toHaveURL(searchUrl);

  await card.locator('.reading-index__row').click();
  await expect(page).toHaveURL(/\/pages\/concepts\/word\?/);
  await page.goBack();
  await expect(input).toHaveValue('例');
  await expect(page).toHaveURL(searchUrl);
  await expect(card.locator('.reading-index__row')).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await expect(input).toHaveValue('例');
  await expect(card).toContainText('示例释义');

  await page.setViewportSize({ width: 712, height: 870 });
  await input.fill('例字');
  await input.press('Enter');
  const word = page.locator('.entry-result');
  await expect(word).toContainText('例字');
  await expect(word).toContainText('暂无试听');
  await expect(word.getByRole('button', { name: /播放真人录音/ })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('search-word-712.png') });
});
