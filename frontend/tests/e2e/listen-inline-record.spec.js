import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test.use({
  permissions: ['microphone'],
  launchOptions: {
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
      ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  },
});

const dialect = { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' };
const entry = { id: 21, display_writing: '夜雨', status: 'reviewed' };
const recording = {
  id: 11,
  original_writing: '夜雨',
  original_gloss: '夜间的雨。',
  original_pronunciation: 'ia7 ho6',
  audio_url: '/test-audio/fixture.wav',
  recording_type: 'word',
  duration_ms: 3200,
  status: 'published',
  visibility: true,
  usage_dialect: dialect,
  entry_links: [{
    id: 61, role: 'primary', status: 'accepted', is_current: true, entry,
  }],
};

async function openListen(page, options = {}) {
  const persona = options.persona || 'member';
  await installVisualFixture(page, { persona, theme: options.theme || 'light', preserveStorage: true });
  const writes = { uploads: 0, posts: [], anonymousChecks: [] };
  await page.route('**/recordings/**', (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path !== '/recordings/') return route.fallback();
    if (request.method() === 'POST') {
      writes.posts.push(request.postDataJSON());
      return route.fulfill({ status: 201, json: { id: 93, visibility: false, status: 'draft' } });
    }
    const row = options.reviewed === false ? {
      ...recording,
      entry_links: [{ ...recording.entry_links[0], entry: { ...entry, status: 'draft' } }],
    } : recording;
    return route.fulfill({ json: { results: [row], next: null } });
  });
  await page.route('**/recordings/11/', async (route) => {
    const { authorization } = route.request().headers();
    writes.anonymousChecks.push(!authorization);
    const response = options.verifyClip ? await options.verifyClip() : { json: recording };
    await route.fulfill(response);
  });
  await page.route('**/entries/21/', (route) => route.fulfill({
    json: { ...entry, visibility: true, usage_dialect: dialect, senses: [], pronunciation_variants: [] },
  }));
  await page.route('**/files', (route) => {
    writes.uploads += 1;
    if (options.failFirst && writes.uploads === 1) {
      return route.fulfill({ status: 503, json: { message: '本机夹具：上传暂时失败' } });
    }
    return route.fulfill({
      json: { url: 'http://localhost:8000/files/recording-media/test-fixture/', duration_ms: 800 },
    });
  });
  await openVisualRoute(page, '/', { persona });
  return writes;
}

function readDraft(page) {
  return page.evaluate(() => JSON.parse(uni.getStorageSync('recording_drafts:v2:user:7') || '[]')[0]);
}

async function readDraftBytes(page, mediaId) {
  const original = await page.evaluate(async (id) => {
    const get = (request) => new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    const database = await get(indexedDB.open('guantou-recording-drafts-v2', 1));
    try {
      const blob = await get(database.transaction('audio').objectStore('audio').get(id));
      return Array.from(new Uint8Array(await blob.arrayBuffer()));
    } finally {
      database.close();
    }
  }, mediaId);
  return Buffer.from(original);
}

test('the listen sheet keeps the original draft after failure and returns to the feed on submission', async ({ page }, testInfo) => {
  const writes = await openListen(page, { failFirst: true });
  const listenUrl = page.url();
  const trigger = page.getByRole('button', { name: /^录下我这边的说法/ });
  await trigger.press('Enter');
  const sheet = page.getByRole('dialog', { name: '录下我这边的说法' });
  await expect(sheet).toBeVisible();
  expect(writes.anonymousChecks).toEqual([true]);
  await expect(sheet.locator('.record-entry-context')).toContainText('夜雨');
  await expect(sheet.locator('#record-required-dialect')).toContainText('莆仙');
  await expect(page).toHaveURL(listenUrl);
  // TPopup becomes visible before its slide-in transition has settled.
  await expect.poll(() => sheet.evaluate((el) => el.getBoundingClientRect().bottom))
    .toBeCloseTo(844, 0);
  expect((await sheet.boundingBox()).height).toBeLessThan(844 * 0.7);
  await page.screenshot({ path: testInfo.outputPath('listen-inline-light-390.png') });

  const chooser = page.waitForEvent('filechooser');
  await sheet.getByRole('button', { name: '选择本地录音', exact: true }).click();
  const audio = fixtureWav();
  await (await chooser).setFiles({ name: 'synthetic.wav', mimeType: 'audio/wav', buffer: audio });
  const meaning = sheet.getByRole('textbox', { name: '大意', exact: true });
  await meaning.fill('本机合成音的原始草稿');
  const submit = sheet.getByRole('button', { name: '同意并提交审核', exact: true });
  await submit.click();
  await expect(sheet.getByText('请选择发声人及其同意方式')).toBeVisible();
  expect(writes.uploads).toBe(0);
  await sheet.getByRole('button', { name: '本人发声并同意' }).click();
  await submit.click();
  await expect(sheet.locator('.record-draft-message')).toContainText('草稿已保存');
  expect(writes.uploads).toBe(1);
  expect(writes.posts).toHaveLength(0);
  const prior = await readDraft(page);
  expect(String(prior.entryId)).toBe('21');
  expect(prior.form.usage_dialect_id).toBe(3);
  expect(await readDraftBytes(page, prior.audio.mediaId)).toEqual(audio);

  await sheet.getByRole('button', { name: '关闭补录' }).click();
  await expect(sheet).toHaveCount(0);
  await expect(page).toHaveURL(listenUrl);
  await expect(trigger).toBeFocused();
  await trigger.press('Enter');
  await expect(meaning).toHaveValue('本机合成音的原始草稿');
  await expect(sheet.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  expect((await readDraft(page)).id).toBe(prior.id);
  await sheet.getByRole('button', { name: '本人发声并同意' }).click();
  await submit.click();
  await expect(sheet).toHaveCount(0);
  await expect(page).toHaveURL(listenUrl);
  expect(writes.uploads).toBe(2);
  expect(writes.posts).toHaveLength(1);
  expect(String(writes.posts[0].primary_entry_id)).toBe('21');
  expect(writes.posts[0]).toMatchObject({
    usage_dialect_id: 3, speaker_consent_source: 'self',
    publication_consent: 'public-display-v1',
  });
  expect(await readDraft(page)).toBeUndefined();
});

test('an incomplete word uses the existing recording route', async ({ page }) => {
  await openListen(page, { reviewed: false });
  await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/create\?entry_id=21$/u);
  await expect(page.getByRole('dialog', { name: '录下我这边的说法' })).toHaveCount(0);
});

const downgraded = [
  ['anonymous word access revoked', {
    json: { ...recording, entry_links: [] },
  }],
  ['an explicit private link', {
    json: { ...recording, entry_links: [{ ...recording.entry_links[0], publication_state: 'private' }] },
  }],
  ['verification service unavailable', {
    status: 503, json: { message: 'Synthetic verification failure' },
  }],
];
downgraded.forEach(([reason, response]) => {
  test(`a feed hint with ${reason} keeps the existing recording route`, async ({ page }) => {
    const writes = await openListen(page, { verifyClip: () => response });
    await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
    await expect(page).toHaveURL(/\/pages\/recordings\/create\?entry_id=21$/u);
    await expect(page.getByRole('dialog', { name: '录下我这边的说法' })).toHaveCount(0);
    expect(writes.anonymousChecks).toEqual([true]);
    expect(writes.posts).toHaveLength(0);
  });
});

test('a completed anonymous check cannot open an editor after a session change', async ({ page }) => {
  let releaseCheck;
  const check = new Promise((resolve) => { releaseCheck = resolve; });
  const writes = await openListen(page, { verifyClip: () => check });
  const listenUrl = page.url();
  const response = page.waitForResponse(/\/recordings\/11\/$/u);
  try {
    await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
    await expect.poll(() => writes.anonymousChecks).toEqual([true]);
    await page.evaluate(() => {
      uni.setStorageSync('id', '8');
      uni.setStorageSync('token', 'synthetic-replacement-token');
    });
  } finally {
    releaseCheck({ json: recording });
  }
  await (await response).finished();
  await page.evaluate(() => new Promise((resolve) => { requestAnimationFrame(resolve); }));
  await expect(page).toHaveURL(listenUrl);
  await expect(page.getByRole('dialog', { name: '录下我这边的说法' })).toHaveCount(0);
  expect(writes.posts).toHaveLength(0);
});

test('browser Back cannot discard an active microphone capture in the dark sheet', async ({ page, browserName }, testInfo) => {
  test.skip(browserName !== 'chromium', 'Chromium supplies the synthetic microphone');
  const writes = await openListen(page, { theme: 'dark' });
  const listenUrl = page.url();
  await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
  const sheet = page.getByRole('dialog', { name: '录下我这边的说法' });
  await sheet.getByRole('button', { name: '开始录音', exact: true }).click();
  await expect(sheet.locator('.audio-capture--recording')).toBeVisible();
  await page.evaluate(() => history.back());
  await expect(page.getByText('请先结束录音或完成文件选择')).toBeVisible();
  await expect(sheet.locator('.audio-capture--recording .record-subtitle')).toContainText(/^2(?:\.\d)? 秒/u);
  await page.screenshot({ path: testInfo.outputPath('listen-inline-dark-mic-390.png') });
  await sheet.getByRole('button', { name: '完成录音', exact: true }).click();
  await expect(sheet.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  await page.evaluate(() => history.back());
  await expect(sheet).toHaveCount(0);
  await expect(page).toHaveURL(listenUrl);
  await expect.poll(async () => (await readDraft(page))?.audio?.mediaId).toBeTruthy();
  expect(writes.uploads).toBe(0);
  expect(writes.posts).toHaveLength(0);
});

test('a local draft follows the same recorder between the sheet and the right pane', async ({ page }, testInfo) => {
  const writes = await openListen(page);
  const opener = page.getByRole('button', { name: /^录下我这边的说法/ });
  await opener.click();
  const editor = page.getByRole('dialog', { name: '录下我这边的说法' });
  const field = editor.getByRole('textbox', { name: '大意', exact: true });
  const file = page.waitForEvent('filechooser');
  await editor.getByRole('button', { name: '选择本地录音', exact: true }).click();
  const bytes = fixtureWav();
  await (await file).setFiles({ name: 'local.wav', mimeType: 'audio/wav', buffer: bytes });
  await expect(editor.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  await field.fill('折叠前的草稿');
  const original = await field.elementHandle();
  for (const width of [712, 1440, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(editor).toHaveAttribute('aria-modal', String(width === 390));
    await expect(field).toHaveValue('折叠前的草稿');
    expect(await original.evaluate((node) => node.isConnected)).toBe(true);
    await expect(editor.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
    if (width > 390) {
      await expect(opener).toBeEnabled();
      await expect(page.getByRole('navigation', { name: '主要入口' })).toBeVisible();
      const master = await page.locator('.split__master:visible').first().boundingBox();
      const card = await editor.boundingBox();
      expect(card.x).toBeGreaterThanOrEqual(master.x + master.width);
      expect(card.x + card.width).toBeLessThanOrEqual(width + 1);
    }
    await page.screenshot({ path: testInfo.outputPath(`recording-${width}.png`) });
  }
  await editor.getByRole('button', { name: '关闭补录' }).click();
  await expect(editor).toHaveCount(0);
  const draft = await readDraft(page);
  expect(draft.form.original_gloss).toBe('折叠前的草稿');
  expect(await readDraftBytes(page, draft.audio.mediaId)).toEqual(bytes);

  await page.setViewportSize({ width: 712, height: 844 });
  await page.getByRole('navigation', { name: '主要入口' }).getByRole('button', { name: '录语料' }).click();
  const drafts = page.locator('.split__detail .contribution-companion');
  await expect(drafts).toBeVisible();
  await drafts.getByRole('button', { name: '继续编辑：折叠前的草稿' }).click();
  await expect(page.getByRole('textbox', { name: '大意', exact: true })).toHaveValue('折叠前的草稿');
  await expect(page.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  expect(writes.uploads).toBe(0);
  expect(writes.posts).toHaveLength(0);
});

test('the microphone is reachable before scrolling on a short screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const writes = await openListen(page);
  const sheet = page.getByRole('dialog', { name: '录下我这边的说法' });
  const mic = sheet.getByRole('button', { name: '开始录音', exact: true });
  for (const [width, height] of [[320, 568], [360, 640], [390, 530]]) {
    await page.setViewportSize({ width, height });
    await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
    await expect.poll(() => sheet.evaluate((el) => el.getBoundingClientRect().bottom)).toBeCloseTo(height, 0);
    const reachable = () => mic.evaluate((el) => {
      const box = el.getBoundingClientRect();
      const pageRoot = el.closest('.record-page');
      return box.bottom <= pageRoot.querySelector('.record-submit__actions').getBoundingClientRect().top
        && box.top >= pageRoot.querySelector('.record-tools').getBoundingClientRect().bottom
        && el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    });
    await expect.poll(reachable).toBe(true);
    await sheet.getByRole('button', { name: '同意并提交审核' }).click();
    await expect(sheet.getByText('请先录音或选择一段音频', { exact: true }).first()).toBeVisible();
    await expect.poll(reachable).toBe(true);
    await sheet.getByRole('button', { name: '关闭补录' }).click();
    await expect(sheet).toHaveCount(0);
  }
  expect(writes.uploads).toBe(0);
});

test('starting a take stops the sample and prevents file replacement until preview', async ({ page }) => {
  await page.setViewportSize({ width: 712, height: 844 });
  await page.addInitScript(() => {
    const devices = navigator.mediaDevices;
    const openMic = devices.getUserMedia.bind(devices);
    devices.getUserMedia = (...args) => {
      window.pausedAtOpen = window.sampleAudio?.paused;
      return openMic(...args);
    };
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function trackPlay(...args) {
      // Only extend the feed sample. A processed take can auto-preview once.
      if (this.src.endsWith('/test-audio/fixture.wav')) {
        window.sampleAudio = this;
        this.loop = true;
      }
      return play.apply(this, args);
    };
  });
  const writes = await openListen(page);
  await page.getByRole('button', { name: /^录下我这边的说法/ }).click();
  const sheet = page.getByRole('dialog', { name: '录下我这边的说法' });
  const master = page.locator('.split__master:visible').first();
  await sheet.getByRole('button', { name: '开始录音', exact: true }).waitFor();
  await page.getByRole('button', { name: /^播放真人录音/ }).click();
  await expect.poll(() => page.evaluate(() => window.sampleAudio?.paused)).toBe(false);
  await sheet.getByRole('button', { name: '开始录音', exact: true }).click();
  await expect(master).toHaveAttribute('inert', '');
  await expect.poll(() => page.evaluate(() => window.pausedAtOpen)).toBe(true);
  expect(await page.evaluate(() => window.sampleAudio.paused)).toBe(true);
  await expect(sheet.getByRole('button', { name: '选择本地录音' })).toBeDisabled();
  await expect(sheet.locator('.record-subtitle')).toContainText(/^2(?:\.\d)? 秒/u);
  await sheet.getByRole('button', { name: '完成录音', exact: true }).click();
  await expect(sheet.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  await expect(sheet.getByRole('button', { name: '选择其他录音' })).toBeEnabled();
  await expect(master).not.toHaveAttribute('inert');
  expect(writes.uploads).toBe(0);
});
