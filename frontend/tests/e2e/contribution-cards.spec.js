import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

const dialect = { id: 3, name: '合成口音' };
const entry = {
  id: 21,
  display_writing: '示例词甲',
  summary: '测试释义',
  usage_dialect: dialect,
  recording_count: 0,
  needs_audio: true,
  status: 'reviewed',
};
const clip = {
  id: 11,
  original_writing: '核音示例',
  original_gloss: '测试释义',
  usage_dialect: dialect,
  status: 'published',
  visibility: true,
  audio_url: '/test-audio/fixture.wav',
  entry_links: [{
    role: 'primary', status: 'accepted', is_current: true, entry,
  }],
};

async function hub(page, configure = async () => {}) {
  await installVisualFixture(page, { persona: 'member', preserveStorage: true });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasArticleWrite: true } }));
  await configure();
  await openVisualRoute(page, '/', { persona: 'member' });
  await page.getByRole('navigation', { name: '主要入口' }).getByRole('button', { name: '录语料' }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
}

test('prompt stays through cancellation and failed upload, and advances after a confirmed submission', async ({ page }, testInfo) => {
  let offline = true;
  await hub(page, () => page.route(/\/entries\/\?/, (route) => (offline ? route.abort('internetdisconnected')
    : route.fulfill({ json: { results: [entry, { ...entry, id: 22, display_writing: '示例词乙' }] } }))));
  await expect(page.getByText('题卡未能读取，请检查网络。')).toBeVisible();
  offline = false;
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await expect(page.getByText('示例词甲')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('prompt.png') });
  await page.getByRole('button', { name: '录下这个词' }).click();
  await expect(page).toHaveURL(/entry_id=21.*dialect_id=3/);
  await page.goBack();
  const receipt = page.getByRole('button', { name: '查看这条投稿' });
  await expect(receipt).toHaveCount(0);
  await expect(page.getByText('示例词甲')).toBeVisible();
  await page.getByRole('button', { name: '录下这个词' }).click();

  const chooser = page.waitForEvent('filechooser');
  await page.getByText('选择本地录音', { exact: true }).click();
  await (await chooser).setFiles({ name: 'test.wav', mimeType: 'audio/wav', buffer: fixtureWav() });
  await page.locator('textarea:visible').first().fill('合成释义');
  await page.getByRole('button', { name: '本人发声并同意' }).click();
  let failed = true;
  await page.route('**/files', (route) => (failed ? route.fulfill({ status: 503, json: { message: '离线' } })
    : route.fulfill({ json: { url: 'http://localhost:8000/files/recording-media/b4e46e29-3d56-4698-b281-353126ab4b29/' } })));
  let count = 0;
  await page.route('**/recordings/', (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    count += 1;
    return route.fulfill({ status: 201, json: { id: 11 } });
  });
  const submit = page.getByRole('button', { name: '同意并提交，继续下一题' });
  await submit.click();
  await expect(page.locator('.record-draft-message')).toContainText('草稿已保存');
  expect(count).toBe(0);
  failed = false;
  await submit.click();
  await expect(page).toHaveURL(/recordings\/index$/);
  expect(count).toBe(1);
  await expect(page.getByText('示例词乙')).toBeVisible();
  await expect(receipt).toBeVisible();
  await expect(page.getByText(/上一题已提交/)).toBeVisible();
  await expect(page.locator('.cards__receipt .recording-submission-stamp')).toContainText('莆仙方言');
  await page.screenshot({ path: testInfo.outputPath('prompt-receipt.png') });
  await page.route('**/recordings/11/', (route) => route.fulfill({
    json: {
      id: 11, status: 'draft', visibility: false, original_gloss: '合成释义',
      media_id: 'b4e46e29-3d56-4698-b281-353126ab4b29', recorder: { id: 7 },
      usage_dialect: dialect, can_withdraw: true, entry_links: [],
    },
  }));
  await receipt.click();
  await expect(page).toHaveURL(/recordings\/details\?id=11$/);
  await expect(page.getByText('待审核', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /生成有声卡片|分享乡音|复制乡音链接/ })).toHaveCount(0);
  await page.goBack();
  await expect(page.getByText('示例词乙')).toBeVisible();
  await expect(receipt).toHaveCount(0);
  expect(count).toBe(1);
});

test('peer feedback requires a played public matched clip and a successful server receipt', async ({ page }) => {
  await hub(page);
  await page.route(/\/recordings\/\?/, (route) => route.fulfill({
    json: { results: [{ ...clip, id: 90, usage_dialect: { id: 4 } }, clip] },
  }));
  await page.route('**/recordings/11/', (route) => route.fulfill({ json: clip }));
  let failWrite = true;
  let failLookup = true;
  let writes = 0;
  const row = {
    entry_id: entry.id, recording_id: clip.id, mine: null, public_count: 0,
  };
  await page.route('**/usage-signals/**', (route) => {
    if (route.request().method() === 'GET') {
      return failLookup ? route.fulfill({ status: 503, json: {} })
        : route.fulfill({ json: { primary_dialect: dialect, results: [row] } });
    }
    writes += 1;
    const payload = route.request().postDataJSON();
    expect(payload).toEqual({
      entry_id: 21, recording_id: 11, dialect_id: 3, kind: 'same_word_diff_sound',
    });
    return failWrite ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({ json: { ...row, mine: { kind: payload.kind, dialect_id: 3 } } });
  });
  await page.getByRole('button', { name: '同乡核音' }).click();
  const vote = page.getByRole('button', { name: '我的读音略不同' });
  await expect(vote).toHaveAttribute('aria-disabled', 'true');
  await expect(page.getByText('暂时无法读取反馈状态，请联网后重试。')).toBeVisible();
  failLookup = false;
  await page.getByRole('button', { name: '重新读取反馈状态' }).click();
  await expect(page.getByText('暂时无法读取反馈状态，请联网后重试。')).toHaveCount(0);
  await page.getByRole('button', { name: '听这段录音' }).click();
  await expect(vote).toHaveAttribute('aria-disabled', 'false');
  failLookup = true;
  await vote.click();
  await expect(vote).toHaveAttribute('aria-disabled', 'true');
  const retry = page.getByRole('button', { name: '重新读取反馈状态' });
  await expect(retry).toBeVisible();
  expect(writes).toBe(1);
  failLookup = false;
  await retry.click();
  await expect(retry).toHaveCount(0);
  await expect(vote).toHaveAttribute('aria-disabled', 'false');
  expect(writes).toBe(1);
  await vote.click();
  await expect(page.getByText('未能确认反馈结果，请联网后重试。')).toBeVisible();
  expect(writes).toBe(2);
  failWrite = false;
  await vote.click();
  await expect(page.getByText('当前口音暂无可核对的公开录音')).toBeVisible();
  expect(writes).toBe(3);
});

test('preserves the standalone recorder, article editor and draft box destinations', async ({ page }) => {
  await hub(page);
  await page.getByRole('button', { name: '自由随手录' }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/create$/);
  await page.goBack();
  await page.getByRole('button', { name: '写词与专栏' }).click();
  await expect(page.getByRole('textbox', { name: '标题' })).toBeVisible();
  await page.goBack();
  await page.getByRole('button', { name: '草稿箱（0）' }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/drafts$/);
});

async function installSyntheticMicrophone(page) {
  await page.addInitScript((data) => {
    const metrics = { starts: 0, stops: 0, released: 0 };
    window.promptMicrophone = metrics;
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: async () => ({
          getTracks: () => [{
            stop: () => { metrics.released += 1; },
          }],
        }),
      },
    });
    window.MediaRecorder = class SyntheticRecorder {
      mimeType = 'audio/wav';

      start() {
        this.state = 'recording';
        metrics.starts += 1;
      }

      stop() {
        this.state = 'inactive';
        metrics.stops += 1;
        this.ondataavailable?.({ data: new Blob([new Uint8Array(data)], { type: 'audio/wav' }) });
        this.onstop?.();
      }
    };
  }, Array.from(fixtureWav()));
}

test('quick prompt holds a microphone then opens a distinct editable draft without consent', async ({ page }, testInfo) => {
  await installSyntheticMicrophone(page);
  await hub(page, () => page.route(/\/entries\/\?/, (route) => (
    route.fulfill({ json: { results: [entry] } })
  )));
  await page.getByRole('button', { name: '录下这个词' }).click();
  await page.getByRole('textbox', { name: '大意', exact: true }).fill('原手动草稿的释义');
  await page.getByRole('button', { name: '保存草稿', exact: true }).click();
  await expect(page.getByRole('button', { name: '草稿箱（1）' })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('button', { name: '草稿箱（1）' })).toBeVisible();

  const hold = page.getByRole('button', { name: '本人按住录音' });
  await hold.focus();
  await page.keyboard.down('Space');
  await expect(hold).toHaveAttribute('aria-pressed', 'true');
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.starts)).toBe(1);
  await page.keyboard.press('Escape');
  await page.keyboard.up('Space');
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.released)).toBe(1);
  await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
  await expect(page.getByRole('button', { name: '草稿箱（1）' })).toBeVisible();

  await hold.scrollIntoViewIfNeeded();
  const bounds = await hold.boundingBox();
  await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
  await page.mouse.down();
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.starts)).toBe(2);
  await page.mouse.up();
  await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
  await expect(page.getByRole('button', { name: '草稿箱（1）' })).toBeVisible();

  await hold.focus();
  await page.keyboard.down('Space');
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.starts)).toBe(3);
  await page.screenshot({ path: testInfo.outputPath('quick-held.png') });
  await page.waitForTimeout(1100);
  await page.keyboard.up('Space');
  await expect(page).toHaveURL(/\/pages\/recordings\/create\?.*draft_id=/);
  await expect(page.getByRole('textbox', { name: '大意', exact: true })).toHaveValue(entry.summary);
  await expect(page.getByRole('button', { name: '试听录音', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '本人发声并同意' })).toHaveAttribute('aria-pressed', 'false');

  let uploads = 0;
  await page.route('**/files', (route) => {
    uploads += 1;
    return route.fulfill({ status: 503, json: { message: '合成上传失败' } });
  });
  const submit = page.getByRole('button', { name: '同意并提交，继续下一题' });
  await submit.click();
  await expect(page.getByText('请选择发声人及其同意方式')).toBeVisible();
  expect(uploads).toBe(0);
  await page.getByRole('textbox', { name: '大意', exact: true }).fill('手动改写的合成释义');
  await page.getByRole('button', { name: '本人发声并同意' }).click();
  await submit.click();
  await expect.poll(() => uploads).toBe(1);
  await expect(page.locator('.record-draft-message')).toContainText('草稿已保存');
  await expect(page.getByRole('textbox', { name: '大意', exact: true })).toHaveValue('手动改写的合成释义');
  await page.goBack();
  await expect(page.getByRole('button', { name: '草稿箱（2）' })).toBeVisible();
  await page.getByRole('button', { name: '草稿箱（2）' }).click();
  await expect(page.getByText('原手动草稿的释义')).toBeVisible();
  await expect(page.getByText('手动改写的合成释义')).toBeVisible();
});

test('leaving the hub while holding releases the microphone without a draft', async ({ page }) => {
  await installSyntheticMicrophone(page);
  await hub(page, () => page.route(/\/entries\/\?/, (route) => (
    route.fulfill({ json: { results: [entry, { ...entry, id: 22, display_writing: '示例词乙' }] } })
  )));
  const hold = page.getByRole('button', { name: '本人按住录音' });
  await hold.focus();
  await page.keyboard.down('Space');
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.starts)).toBe(1);
  await page.getByRole('navigation', { name: '主要入口' }).getByRole('button', { name: '查词条' }).click();
  await page.keyboard.up('Space');
  await expect(page).toHaveURL(/\/pages\/search$/);
  await expect.poll(() => page.evaluate(() => window.promptMicrophone.released)).toBe(1);
  await page.getByRole('navigation', { name: '主要入口' }).getByRole('button', { name: '录语料' }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
  await expect(page.getByText('示例词甲')).toBeVisible();
  await expect(page.getByRole('button', { name: '草稿箱（0）' })).toBeVisible();
});
