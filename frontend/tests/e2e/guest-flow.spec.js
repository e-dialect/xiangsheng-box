import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

function testRecording() {
  const sampleRate = 8000;
  const audioBytes = 4 * sampleRate * 2;
  const wav = Buffer.alloc(44 + audioBytes);
  wav.write('RIFF');
  wav.writeUInt32LE(wav.length - 8, 4);
  wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(sampleRate, 24);
  wav.writeUInt32LE(sampleRate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write('data', 36);
  wav.writeUInt32LE(audioBytes, 40);
  return wav;
}

const dialect = { id: 3, name: '四川话' };
const primaryLink = { role: 'primary', status: 'accepted', is_current: true };
const entry = {
  id: 21,
  display_writing: '巴适',
  summary: '安逸、舒服',
  status: 'reviewed',
  recording_count: 2,
  needs_audio: false,
  usage_dialect: dialect,
  writings: [{ id: 31, writing: { text: '巴适', form_type: 'orthographic' } }],
  senses: [{ id: 41, sense_number: 1, gloss: '安逸、舒服' }],
  concepts: [],
  pronunciation_variants: [{
    id: 51, dialect, ipa: 'pa˥ sɿ˥', status: 'reviewed',
  }],
  // The first clip belongs to a different accent and must not be played.
  public_recordings: [
    { id: 12, usage_dialect: { id: 4 }, entry_links: [{ ...primaryLink, entry_id: 21 }] },
    { id: 11, usage_dialect: { id: dialect.id }, entry_links: [{ ...primaryLink, entry_id: 21 }] },
  ],
};

const recording = {
  id: 11,
  audio_url: '/test-audio/11.wav',
  original_gloss: '表示安逸、舒服',
  recording_type: 'word',
  visibility: true,
  status: 'published',
  usage_dialect: dialect,
  recorder: { id: 2, username: 'speaker', nickname: '录音人' },
  entry_links: [{ id: 61, ...primaryLink, entry }],
};

test('guest listens to the Recording stream, opens an Entry, and searches entries', async ({ page }) => {
  await installVisualFixture(page);
  await page.route('**/test-audio/11.wav', (route) => route.fulfill({
    contentType: 'audio/wav', body: testRecording(),
  }));
  await page.route('**/recordings/playable/**', (route) => {
    const ids = new URL(route.request().url()).searchParams.get('ids');
    return route.fulfill({ json: { ids: ids === '11' ? [11] : [] } });
  });
  await page.route('**/recordings/11/', (route) => route.fulfill({ json: recording }));
  await page.route(/\/recordings\/(?:\?.*)?$/, async (route) => {
    await route.fulfill({
      json: {
        count: 1, next: null, previous: null, results: [recording],
      },
    });
  });
  await page.route('**/entries/21/**', async (route) => {
    await route.fulfill({ json: entry });
  });
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const results = url.searchParams.get('search') === '巴适' ? [entry] : [];
    await route.fulfill({
      json: {
        count: results.length, next: null, previous: null, results,
      },
    });
  });
  await page.route('**/dialects/**', async (route) => {
    await route.fulfill({
      json: {
        count: 0, next: null, previous: null, results: [],
      },
    });
  });

  await page.goto('/');
  await expect(page.getByRole('tab', { name: '推荐乡音', selected: true })).toBeVisible();
  const title = page.locator('.recording-card__title')
    .and(page.getByRole('link', { name: '查看词条 巴适', exact: true }));
  await expect(title).toHaveText('巴适');
  await expect(page.getByText('表示安逸、舒服', { exact: true })).toBeVisible();
  const play = page.getByRole('button', { name: '播放真人录音 巴适 · 四川话', exact: true });
  await play.click();
  const stop = page.getByRole('button', { name: '停止真人录音 巴适 · 四川话', exact: true });
  await expect(stop).toHaveAttribute('aria-pressed', 'true');
  await stop.click();
  await expect(play).toHaveAttribute('aria-pressed', 'false');

  await title.click();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21/);
  const reading = page.getByRole('group', { name: '巴适读音' });
  const sense = page.locator('#entry-sense-41');
  await expect(sense.getByText('安逸、舒服', { exact: true })).toBeVisible();
  await expect(reading.getByText('安逸、舒服', { exact: true })).toHaveCount(0);
  await expect(reading.getByText('/pa˥ sɿ˥/', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: '返回', exact: true }).click();
  await expect(page.getByRole('tab', { name: '推荐乡音', selected: true })).toBeVisible();
  await page.getByRole('navigation', { name: '主要入口' }).getByRole('button', { name: '查词条' }).click();
  await expect(page).toHaveURL(/\/pages\/search$/);
  const searchbox = page.getByRole('searchbox', { name: '写法、意思或读音' });
  await searchbox.fill('巴适');
  await page.getByRole('button', { name: '搜索', exact: true }).click();
  await expect(page.locator('[data-search-state="summary"]').getByText('找到 1 个结果', { exact: true })).toBeVisible();
  const results = page.locator('[data-search-state="results"]');
  await expect(results.getByRole('link', { name: '查看词条：巴适' })).toBeVisible();
  // Search supplies a clip reference. Playback rechecks that exact public recording.
  const playResult = results.getByRole('button', { name: '播放真人录音 巴适', exact: true });
  await expect(playResult).toHaveAttribute('aria-pressed', 'false');
  await Promise.all([
    page.waitForRequest('**/recordings/11/'),
    playResult.click(),
  ]);
  const stopResult = results.getByRole('button', { name: '停止真人录音 巴适', exact: true });
  await expect(stopResult).toBeVisible();
  await expect(stopResult).toHaveAttribute('aria-pressed', 'true');
  await expect(page).toHaveURL((url) => (
    url.pathname === '/pages/search' && url.searchParams.get('key') === '巴适'
  ));
});
