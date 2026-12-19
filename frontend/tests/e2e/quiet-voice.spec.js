import { expect, test } from '@playwright/test';
import { encodeWave } from '../../src/pages/recordings/services/audioPreparationSignal';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

const rate = 8000;
const samples = Float32Array.from({ length: rate * 2 }, (_, index) => (
  index > rate * 0.6 && index < rate * 1.4 ? 0.032 * Math.sin((index * Math.PI * 360) / rate) : 0
));

async function choose(page, label, buffer) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByText(label, { exact: true }).click();
  await (await chooser).setFiles({ name: 'sample.wav', mimeType: 'audio/wav', buffer });
}

test('a local volume preview keeps the source draft and never forces an upload', async ({ page }, testInfo) => {
  await installVisualFixture(page, { persona: 'member', preserveStorage: true });
  let uploads = 0;
  page.on('request', (request) => {
    if (request.method() === 'POST' && /\/(files|recordings)\/?$/.test(request.url())) uploads += 1;
  });
  await openVisualRoute(page, '/pages/recordings/create', { persona: 'member' });
  const original = Buffer.from(encodeWave([samples], rate));
  await choose(page, '选择本地录音', original);
  const versions = page.locator('.record-audio-versions');
  await expect(versions).toContainText('已调高音量');
  await versions.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('quiet.png') });
  await versions.getByText('试听处理版', { exact: true }).click();
  await versions.getByText('试听原音', { exact: true }).click();
  await versions.getByText('投稿用处理版', { exact: true }).click();
  const draft = () => page.evaluate(() => JSON.parse(uni.getStorageSync('recording_drafts:v2:user:7') || '[]')[0]);
  await expect.poll(async () => (await draft())?.form.audio_selection).toBe('prepared');
  const saved = await draft();
  const bytes = await page.evaluate(async (id) => {
    const get = (request) => new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    const db = await get(indexedDB.open('guantou-recording-drafts-v2', 1));
    try {
      const blob = await get(db.transaction('audio').objectStore('audio').get(id));
      return Array.from(new Uint8Array(await blob.arrayBuffer()));
    } finally {
      db.close();
    }
  }, saved.audio.mediaId);
  expect(Buffer.from(bytes).equals(original)).toBe(true);
  await page.goto(`/pages/recordings/create?draft_id=${saved.id}`);
  await expect(versions).toContainText('已调高音量');
  await versions.getByText('投稿用原音', { exact: true }).click();
  await expect.poll(async () => (await draft())?.form.audio_selection).toBe('');
  await choose(page, '选择其他录音', Buffer.from(encodeWave([new Float32Array(rate)], rate)));
  await expect(versions).toContainText('清晰人声可能偏短');
  await expect(versions).not.toContainText('已调高音量');
  await expect(page.getByRole('button', { name: '试听录音', exact: true })).toBeEnabled();
  await versions.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('empty-hint.png') });
  expect(uploads).toBe(0);
});
