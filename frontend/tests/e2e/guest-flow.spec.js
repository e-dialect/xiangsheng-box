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
  return `data:audio/wav;base64,${wav.toString('base64')}`;
}

const entry = {
  id: 21,
  display_writing: '巴适',
  summary: '安逸、舒服',
  status: 'verified',
  recording_count: 1,
  needs_audio: false,
  usage_dialect: { id: 3, name: '四川话' },
  writings: [{ id: 31, text: '巴适', writing_type: 'hanzi', is_preferred: true }],
  senses: [{ id: 41, order: 1, gloss: '安逸、舒服' }],
  concepts: [],
  pronunciation_variants: [{ id: 51, ipa: 'pa˥ sɿ˥' }],
};

const recording = {
  id: 11,
  audio_url: testRecording(),
  original_gloss: '表示安逸、舒服',
  recording_type: 'word',
  visibility: true,
  status: 'published',
  usage_dialect: { id: 3, name: '四川话' },
  recorder: { id: 2, username: 'speaker', nickname: '录音人' },
  entry_links: [{ id: 61, role: 'primary', status: 'accepted', entry }],
};

test('guest listens to the Recording stream, opens an Entry, and searches entries', async ({ page }) => {
  await installVisualFixture(page);
  await page.route(/\/recordings\/(?:\?.*)?$/, async (route) => {
    await route.fulfill({
      json: { count: 1, next: null, previous: null, results: [recording] },
    });
  });
  await page.route('**/entries/21/**', async (route) => {
    await route.fulfill({ json: entry });
  });
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const results = url.searchParams.get('search') === '巴适' ? [entry] : [];
    await route.fulfill({
      json: { count: results.length, next: null, previous: null, results },
    });
  });
  await page.route('**/dialects/**', async (route) => {
    await route.fulfill({ json: { count: 0, next: null, previous: null, results: [] } });
  });

  await page.goto('/');
  await expect(page.getByRole('tab', { name: '最新', selected: true })).toBeVisible();
  await expect(page.getByText('巴适', { exact: true })).toBeVisible();
  await expect(page.getByText('表示安逸、舒服', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '听录音' }).click();
  const stop = page.getByRole('button', { name: '停止播放', exact: true });
  await expect(stop).toBeVisible();
  await stop.click();
  await expect(page.getByRole('button', { name: '听录音', exact: true })).toBeVisible();

  await page.getByRole('button', { name: '看词条' }).click();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21/);
  await expect(page.getByText('安逸、舒服', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('pa˥ sɿ˥', { exact: true }).first()).toBeVisible();

  await page.getByRole('button', { name: '返回', exact: true }).click();
  await expect(page.getByRole('tab', { name: '最新', selected: true })).toBeVisible();
  await page.locator('.home-tab-bar').getByRole('button', { name: '查找词条', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/search$/);
  const searchbox = page.locator('.entry-search__bar input');
  await searchbox.fill('巴适');
  await page.getByRole('button', { name: '搜索', exact: true }).click();
  await expect(page.locator('[data-search-state="summary"]').getByText('找到 1 个结果', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '查看词条：巴适' })).toBeVisible();
  const lookup = page.waitForRequest((request) => {
    const { pathname, searchParams } = new URL(request.url());
    return pathname === '/recordings/' && searchParams.get('entry_id') === '21'
      && searchParams.get('dialect_id') === '3' && searchParams.get('dialect_scope') === 'exact';
  });
  await page.getByRole('button', { name: '听录音 · 巴适', exact: true }).click();
  await lookup;
  await expect(page.locator('[data-search-state="results"]').getByRole('status')).toHaveText('正在播放：四川话');
  await expect(page.getByRole('button', { name: '停止 · 巴适', exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/pages\/search$/);
});
