import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

function shortWav() {
  const frames = 8000;
  const wav = Buffer.alloc(44 + frames * 2);
  wav.write('RIFF'); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVE', 8);
  wav.write('fmt ', 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(16000, 28);
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36);
  wav.writeUInt32LE(frames * 2, 40);
  return wav;
}

async function savedDraft(page) {
  return page.evaluate(() => {
    const raw = uni.getStorageSync('recording_drafts:v2:user:7');
    return JSON.parse(raw || '[]')[0];
  });
}

async function originalAudio(page, mediaId) {
  const bytes = await page.evaluate(async (id) => {
    const database = await new Promise((resolve, reject) => {
      const request = indexedDB.open('guantou-recording-drafts-v2', 1);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    try {
      const audio = await new Promise((resolve, reject) => {
        const request = database.transaction('audio').objectStore('audio').get(id);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      return Array.from(new Uint8Array(await audio.arrayBuffer()));
    } finally {
      database.close();
    }
  }, mediaId);
  return Buffer.from(bytes);
}

['light', 'dark'].forEach((theme) => {
  test(`confirm a missing dialect without losing audio in ${theme}`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme, preserveStorage: true });
    let uploads = 0;
    let submissions = 0;
    await page.route('**/files', async (route) => {
      uploads += 1;
      await route.fulfill({ status: 503, json: { message: '暂时无法上传' } });
    });
    await page.route('**/recordings/', async (route) => {
      if (route.request().method() === 'POST') submissions += 1;
      await route.fallback();
    });
    await openVisualRoute(page, '/pages/recordings/create?dialect_id=999', { persona: 'member' });
    const region = page.locator('#record-required-dialect');
    const useMine = region.getByText('使用我的口音 · 莆仙方言', { exact: true });
    await expect(region).toContainText('原口音不可用');
    await expect(useMine).toBeVisible();
    const meaning = page.locator('textarea:visible').first();
    await meaning.fill('保存的原声');
    const wav = shortWav();
    for (let i = 0; i < 8000; i += 1) {
      wav.writeInt16LE(Math.round(4096 * Math.sin(i * Math.PI / 20)), 44 + 2 * i);
    }
    const choose = page.waitForEvent('filechooser');
    await page.getByText('选择本地录音', { exact: true }).click();
    await (await choose).setFiles({ name: 'tone.wav', mimeType: 'audio/wav', buffer: wav });
    await expect.poll(async () => (await savedDraft(page))?.audio?.mediaId).toBeTruthy();
    const draft = await savedDraft(page);
    expect(draft.form.usage_dialect_id).toBe('');
    await region.getByRole('button', { name: '选择方言点' }).click();
    await page.getByRole('dialog', { name: '选择方言点' })
      .getByRole('button', { name: '关闭', exact: true }).click();
    await expect(useMine).toBeVisible();
    await expect(meaning).toHaveValue('保存的原声');
    expect((await originalAudio(page, draft.audio.mediaId)).equals(wav)).toBe(true);
    await region.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`confirm-${theme}.png`) });
    const submit = page.getByText('同意并提交审核', { exact: true });
    await page.getByRole('button', { name: '本人发声并同意' }).click();
    await submit.click();
    await expect(region.getByRole('alert')).toContainText('请选择这段话的使用地区');
    expect(uploads).toBe(0);
    await useMine.click();
    await expect(useMine).toBeHidden();
    await expect(region).toContainText('莆仙话');
    await expect.poll(async () => (await savedDraft(page)).form.usage_dialect_id).toBe(3);
    await submit.click();
    await expect(page.locator('.record-draft-message')).toContainText('草稿已保存');
    expect(uploads).toBe(1);
    expect(submissions).toBe(0);
    const restored = await savedDraft(page);
    expect(restored.id).toBe(draft.id);
    expect(restored.form.original_gloss).toBe('保存的原声');
    expect((await originalAudio(page, restored.audio.mediaId)).equals(wav)).toBe(true);
    await page.goto(`/pages/recordings/create?draft_id=${restored.id}`);
    await expect(page.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
    await expect(page.getByText(/^(可试听原音|1 秒)$/u)).toBeVisible();
    await expect(meaning).toHaveValue('保存的原声');
    await expect(region).toContainText('莆仙话');
    await expect(useMine).toBeHidden();
    await page.screenshot({ path: testInfo.outputPath(`restored-${theme}.png`) });
    expect(uploads).toBe(1);
    expect(submissions).toBe(0);
  });

  test(`upload error keeps its server reason and readable toast in ${theme} theme`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme });
    let recordingsCreated = 0;
    await page.route('**/recordings/', async (route) => {
      if (route.request().method() === 'POST') recordingsCreated += 1;
      await route.fallback();
    });
    await page.route('**/files', async (route) => {
      await route.fulfill({
        status: 503,
        json: {
          code: 503, message: '上传服务暂不可用，请稍后重试', data: {}, request_id: 'upload-e2e',
        },
      });
    });
    await openVisualRoute(page, '/pages/recordings/create', { persona: 'member' });
    await page.locator('textarea:visible').first().fill('上传错误回归测试');
    const chooser = page.waitForEvent('filechooser');
    await page.getByText('选择本地录音', { exact: true }).click();
    const firstChooser = await chooser;
    await expect(page.locator('.record-action')).toHaveAttribute('aria-disabled', 'true');
    await expect(page.locator('.record-primary')).toHaveAttribute('aria-disabled', 'true');
    await firstChooser.setFiles({ name: 'test.wav', mimeType: 'audio/wav', buffer: shortWav() });
    await expect(page.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
    await expect(page.locator('.record-action')).toHaveAttribute('aria-disabled', 'false');
    const replacement = page.waitForEvent('filechooser');
    await page.getByText('选择其他录音', { exact: true }).click();
    const replacementChooser = await replacement;
    await expect(page.locator('.record-ready-action--secondary')).toHaveAttribute('aria-disabled', 'true');
    await replacementChooser.setFiles({ name: 'replacement.wav', mimeType: 'audio/wav', buffer: shortWav() });
    await expect(page.locator('.record-action')).toHaveAttribute('aria-disabled', 'false');
    await expect(page.locator('.record-ready-action--secondary')).toHaveAttribute('aria-disabled', 'false');
    await expect(page.getByText('三项必要信息已齐，请确认发声人授权')).toBeVisible();
    await expect(page.getByText('保存草稿', { exact: true })).toBeEnabled();
    await page.getByRole('button', { name: '帮他人录，发声人已口头同意' }).click();
    await page.getByText('同意并提交审核', { exact: true }).click();
    const message = page.locator('.record-draft-message');
    await expect(message).toContainText('提交失败：上传服务暂不可用，请稍后重试');
    await expect(message).toContainText('尚未加入个人贡献');
    await expect(message).toContainText('草稿已保存，可从草稿箱重试');
    await expect(message).not.toContainText('uploadFile:ok');
    const toast = page.locator('.t-toast');
    await expect(toast).toContainText('提交失败，请查看页面说明');
    const contrast = await toast.evaluate((element) => {
      const style = getComputedStyle(element);
      const numbers = (color) => color.match(/[\d.]+/g).map(Number);
      const fg = numbers(style.color);
      const bg = numbers(style.backgroundColor);
      // Composite translucent backdrop over white, the worst case for white text.
      const alpha = bg[3] ?? 1;
      const luminance = (rgb) => rgb.slice(0, 3).map((v) => {
        const s = v / 255;
        return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
      const a = luminance(fg);
      const b = luminance(bg.slice(0, 3).map((v) => v * alpha + 255 * (1 - alpha)));
      return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    });
    expect(contrast).toBeGreaterThanOrEqual(4.5);
    expect(recordingsCreated).toBe(0);
    await expect(page.locator('.recording-submission-stamp')).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputPath(`feedback-${theme}.png`) });
  });
});


['light', 'dark'].forEach((theme) => {
  test(`returned submission keeps its reason private and can be revised in ${theme}`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme });
    const media = 'ee606ad5-f3de-4a59-9350-f1951b5e4dfa';
    let revised = false;
    await page.route('**/recordings/11/', (route) => route.fulfill({
      json: {
        id: 11, original_gloss: '待修订的大意', visibility: false, media_id: media,
        status: revised ? 'draft' : 'rejected', can_withdraw: true, can_resubmit: !revised,
        audio_url: `http://localhost:8000/files/recording-media/${media}/`,
        review_reason: revised ? '' : '请补充原话的大意', entry_links: [],
        speaker_role: 'other', speaker_consent_source: 'speaker_oral', speaker_label: '家中长辈',
      },
    }));
    await page.route('**/recordings/11/resubmit/', (route) => {
      const payload = route.request().postDataJSON();
      expect(payload.original_gloss).toBe('补充后的原话大意');
      expect(payload.publication_consent).toBe('public-display-v1');
      expect(payload.speaker_consent_source).toBe('speaker_written');
      expect(payload.speaker_label).toBe('家中长辈');
      revised = true;
      return route.fulfill({ json: { status: 'draft' } });
    });
    let preview = false;
    await page.route('**/files/recording-media/*/', (route) => {
      expect(route.request().headers().authorization).toBe('Bearer visual-review-token');
      preview = true;
      return route.fulfill({ contentType: 'audio/wav', body: shortWav() });
    });
    await openVisualRoute(page, '/pages/recordings/details?id=11', { persona: 'member' });
    await expect(page.getByText('处理说明 · 请补充原话的大意')).toBeVisible();
    await expect(page.getByText('发声人 · 他人发声，由投稿人代录')).toBeVisible();
    await expect(page.getByText(/投稿时的同意来源.*家中长辈/)).toBeVisible();
    await expect(page.getByRole('button', { name: /分享乡音|复制乡音链接/ })).toHaveCount(0);
    await page.getByRole('button', {
      name: '播放真人录音 · 其他录音 · 地区待补充', exact: true,
    }).click();
    await expect.poll(() => preview).toBe(true);
    await page.getByText('同意并重新提交审核', { exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`returned-${theme}.png`) });
    await page.locator('.box-panel textarea:visible').first().fill('补充后的原话大意');
    await page.getByRole('button', { name: '帮他人录，发声人已书面同意' }).click();
    await page.getByRole('button', { name: '同意并重新提交审核' }).click();
    await expect(page.getByText('待审核', { exact: true })).toBeVisible();
    expect(revised).toBe(true);
  });
});

['light', 'dark'].forEach((theme) => {
  test(`submits for an elder and shows the receipt in ${theme}`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme });
    const media = 'b4e46e29-3d56-4698-b281-353126ab4b29';
    const url = `http://localhost:8000/files/recording-media/${media}/`;
    let submitted;
    await page.route('**/files', (route) => route.fulfill({ json: { url, duration_ms: 500 } }));
    await page.route('**/recordings/', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      submitted = route.request().postDataJSON();
      return route.fulfill({ status: 201, json: { id: 11, visibility: false, status: 'draft' } });
    });
    await page.route('**/recordings/11/', (route) => route.fulfill({
      json: {
        id: 11, media_id: media, audio_url: url, original_gloss: '长辈讲的问候语',
        status: 'draft', visibility: false, can_withdraw: true, entry_links: [],
        usage_dialect: { name: '合成方言' },
        created_at: '2026-12-19T23:50:00+08:00',
        recorder: { id: 7, nickname: '登录投稿人' }, speaker_role: 'other',
        speaker_consent_source: 'speaker_oral', speaker_label: '',
      },
    }));
    await openVisualRoute(page, '/pages/recordings/create', { persona: 'member' });
    await page.locator('textarea:visible').first().fill('长辈讲的问候语');
    await page.getByRole('button', { name: '帮长辈代录', exact: true }).click();
    await expect(page.getByRole('button', { name: '本人发声并同意' })).toHaveCount(0);
    const region = page.locator('#record-required-dialect');
    await expect(region).toContainText('请确认长辈的口音');
    await expect(region.getByText(/使用我的口音/)).toHaveCount(0);
    await region.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`elder-${theme}.png`) });
    await page.getByRole('button', { name: '选择方言点', exact: true }).click();
    const dialect = page.getByRole('dialog', { name: '选择方言点' });
    await dialect.getByRole('textbox').fill('莆仙');
    await expect(dialect.getByText('莆仙话', { exact: true })).toBeVisible();
    await dialect.getByRole('button', { name: '就选这里', exact: true }).click();
    await expect(region).toContainText('莆仙');
    const chooser = page.waitForEvent('filechooser');
    await page.getByText('选择本地录音', { exact: true }).click();
    await (await chooser).setFiles({ name: 'elder.wav', mimeType: 'audio/wav', buffer: shortWav() });
    await page.getByRole('button', { name: '同意并提交审核', exact: true }).click();
    await expect(page.getByText('请选择发声人及其同意方式')).toBeVisible();
    expect(submitted).toBeUndefined();
    await page.getByRole('button', { name: '帮他人录，发声人已口头同意' }).click();
    await page.getByRole('button', { name: '同意并提交审核', exact: true }).click();
    await expect(page.getByText('发声人 · 他人发声，由投稿人代录')).toBeVisible();
    await expect(page.getByText('代录投稿 · 登录投稿人', { exact: true })).toBeVisible();
    expect(submitted).toMatchObject({
      audio_url: url, speaker_consent_source: 'speaker_oral', speaker_label: '',
      publication_consent: 'public-display-v1',
    });
    expect(submitted).not.toHaveProperty('recorder');
    expect(submitted).not.toHaveProperty('record_for_elder');
    const stamp = page.locator('.recording-submission-stamp');
    await expect(stamp).toContainText('合成方言');
    await expect(stamp).toContainText('提交日期 2026-12-19');
    await expect(stamp).toHaveCSS('animation-name', 'none');
    await stamp.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`submission-stamp-${theme}.png`) });
    await page.reload();
    await expect(page.getByText('发声人 · 他人发声，由投稿人代录')).toBeVisible();
    await expect(stamp).toHaveCount(0);
  });
});
