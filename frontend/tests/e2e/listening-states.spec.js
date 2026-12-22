import { expect, test } from '@playwright/test';
import { fixtureWav, installVisualFixture } from './helpers/visualReviewFixture';

const enabledCapabilities = {
  listen_feed: true,
  entry_search: true,
  recording: true,
  usage_attestation: true,
  curation_workbench: true,
  wechat_auth: true,
};

const recording = {
  id: 11,
  audio_url: '/test-audio/fixture.wav',
  duration_ms: 3200,
  recorder: { nickname: '乡音记录者' },
  pronunciation: { pinyin: 'ba1-shi4', ipa: 'pa˥ sɿ˥' },
  original_gloss: '表示安逸、舒服，也可以形容日子过得称心',
  recording_type: 'word',
  status: 'published',
  visibility: true,
  rights_statement: '公开引用需另外征得同意',
  usage_dialect: { id: 3, name: '四川话' },
  entry_links: [{
    id: 61,
    role: 'primary',
    status: 'accepted',
    is_current: true,
    entry: {
      id: 21,
      display_writing: '巴适',
      pronunciation_variants: [{ id: 51, ipa: 'pa˥ sɿ˥' }],
    },
  }],
};

async function routeCapabilities(page, overrides = {}, theme = 'light', persona = 'guest', accent = 'pine') {
  await installVisualFixture(page, { theme, persona, accent });
  await page.route('**/usage-signals/**', (route) => route.fulfill({
    json: {
      primary_dialect: null,
      results: [{
        entry_id: 21, recording_id: 11, mine: null, public_count: 0,
      }],
    },
  }));
  await page.route('**/site-settings/capabilities', async (route) => {
    await route.fulfill({
      json: {
        version: 1,
        capabilities: { ...enabledCapabilities, ...overrides },
        updated_at: '2026-09-05T00:00:00Z',
        cache_seconds: 300,
      },
    });
  });
}

async function routeRecordings(page, response, detail = recording) {
  await page.route('**/recordings/**', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/recordings/11/') {
      await route.fulfill({ json: detail });
      return;
    }
    if (pathname === '/recordings/playable/') {
      await route.fulfill({ json: { ids: [recording.id] } });
      return;
    }
    await route.fulfill(response);
  });
}

test('the active card draws peaks decoded from the public clip and clears them on stop', async ({ page }) => {
  await routeCapabilities(page);
  const clip = { ...recording, audio_url: '', media_id: '12345678-1234-4123-8123-123456789012' };
  await routeRecordings(page, { json: { count: 1, next: null, results: [clip] } }, clip);
  const wav = fixtureWav();
  for (let i = 44; i < wav.length; i += 2) {
    const amplitude = i < wav.length / 2 ? 1000 : 4000;
    wav.writeInt16LE(Math.round(amplitude * Math.sin(i * Math.PI / 40)), i);
  }
  let downloads = 0;
  await page.route(`**/files/recording-media/${clip.media_id}/`, (route) => {
    downloads += 1;
    return route.fulfill({ contentType: 'audio/wav', body: wav });
  });
  await page.goto('/');
  const controls = page.locator('[data-feed-state="normal"] .recording-card__console');
  const bars = controls.locator('.recording-timeline__bar');
  await expect(controls.getByRole('button', { name: /^播放真人录音/ })).toBeVisible();
  await expect(bars).toHaveCount(0);
  await controls.getByRole('button', { name: /^播放真人录音/ }).click();
  await expect(bars).toHaveCount(48);
  const heights = await bars.evaluateAll((nodes) => nodes.map((node) => parseFloat(node.style.height)));
  expect(heights[36]).toBeGreaterThan(heights[12] * 2);
  await controls.getByRole('button', { name: /^停止真人录音/ }).click();
  await expect(bars).toHaveCount(0);
  expect(downloads).toBe(1);
});

test('shows the reading, context and rights above a separate playable console', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await routeCapabilities(page);
  await routeRecordings(page, {
    json: {
      count: 1,
      next: null,
      previous: null,
      results: [recording],
    },
  });

  await page.goto('/');
  const normalState = page.locator('[data-feed-state="normal"]');
  await expect(normalState).toBeVisible();
  await expect(page.getByRole('tab', { name: '推荐乡音', selected: true })).toBeVisible();
  const pairs = normalState.locator('.headword__pair');
  await expect(pairs.locator('.headword__writing')).toHaveText(['巴', '适']);
  await expect(pairs.locator('.headword__syllable')).toHaveText(['ba1', 'shi4']);
  const writingSize = await pairs.locator('.headword__writing').first()
    .evaluate((node) => parseFloat(getComputedStyle(node).fontSize));
  expect(writingSize).toBeGreaterThanOrEqual(30);
  const headline = normalState.locator('.recording-card__headline');
  const poster = headline.getByRole('button', { name: '生成有声卡片' });
  await expect(poster).toBeVisible();
  await expect(poster).toHaveText('');
  const hit = await poster.boundingBox();
  expect(hit.width).toBeGreaterThanOrEqual(44);
  expect(hit.height).toBeGreaterThanOrEqual(44);
  await expect(normalState.locator('.recording-card__pronunciation')).toHaveCount(0);
  await expect(normalState.getByText('四川话', { exact: true })).toBeVisible();
  await expect(normalState.locator('.recording-context')).toHaveCount(0);
  await expect(normalState.locator('.recording-card__rights'))
    .toHaveAttribute('title', '公开引用需另外征得同意');
  await expect(normalState.getByRole('button', { name: '我也这么说' })).toBeVisible();
  const controls = normalState.locator('.recording-card__console');
  const play = controls.getByRole('button', { name: '播放真人录音 巴适 · 四川话', exact: true });
  await expect(play).toBeVisible();
  await expect(play).toHaveText('');
  await expect(controls.locator('.recording-timeline__time')).toHaveText('0:03');
  await expect(controls.locator('.recording-card__ipa')).toHaveCount(0);
  const ipa = headline.getByRole('button', { name: '复制音标 /pa˥ sɿ˥/' });
  await expect(ipa).toHaveText('/pa˥ sɿ˥/');
  await expect(normalState.getByRole('button', { name: /查看录音详情$/ })).toBeVisible();

  const positions = await normalState.evaluate((root) => {
    const top = (selector) => root.querySelector(selector).getBoundingClientRect().top;
    return {
      headline: top('.recording-card__headline'),
      entry: top('.recording-card__title'),
      region: top('.recording-card__meta'),
      gloss: top('.recording-card__gloss'),
      rights: top('.recording-card__rights'),
      console: top('.recording-card__console'),
      actions: top('.recording-card__actions'),
      clipped: [...root.querySelectorAll('.recording-card, .recording-card__console, .headword__pairs')]
        .some((node) => node.scrollWidth > node.clientWidth + 1),
    };
  });
  expect(positions.headline).toBeLessThanOrEqual(positions.entry);
  expect(positions.entry).toBeLessThan(positions.region);
  expect(positions.entry).toBeLessThan(positions.gloss);
  expect(positions.gloss).toBeLessThan(positions.region);
  expect(positions.region).toBeLessThan(positions.console);
  expect(positions.rights).toBeLessThan(positions.console);
  expect(positions.console).toBeLessThan(positions.actions);
  expect(positions.clipped).toBe(false);
  await page.screenshot({ path: testInfo.outputPath('listen-375.png') });

  // Avoid touching the operator's clipboard and verify the unformatted value.
  await page.evaluate(() => {
    uni.setClipboardData = ({ data }) => { window.copiedReading = data; };
  });
  await ipa.click();
  expect(await page.evaluate(() => window.copiedReading)).toBe('pa˥ sɿ˥');
  await expect(play).toHaveAttribute('aria-pressed', 'false');
  const progress = controls.getByRole('slider');
  await progress.click();
  await expect(progress).toHaveAttribute('aria-valuetext', '0:01 / 0:03');
  await expect(play).toHaveAttribute('aria-pressed', 'false');
  await play.click();
  const stop = controls.getByRole('button', { name: /^停止真人录音/ });
  await expect(stop).toBeVisible();
  await expect(progress).toHaveAttribute('aria-valuetext', '0:02 / 0:03');
  await stop.click();
  await expect(play).toBeVisible();
  await expect(progress).toHaveAttribute('aria-valuenow', '0');
});

test('wraps a free recording in dark mode and hides transport for unavailable audio', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await routeCapabilities(page, {}, 'dark');
  const phrase = {
    ...recording,
    id: 12,
    recording_type: 'phrase',
    entry_links: [],
    original_writing: '天光，天光了！快来听乡音。',
    original_gloss: '天亮了，快来听听家乡的声音。',
    pronunciation: { pinyin: 'tian1-guang1 tian1 guang1 le kuai4 lai2 ting1 xiang1 yin1', ipa: 'tʰjɛn˥' },
  };
  await routeRecordings(page, { json: { count: 1, next: null, results: [phrase] } });
  await page.goto('/');
  const card = page.locator('[data-feed-state="normal"] .recording-card');
  await expect(card.locator('.recording-card__console').getByRole('status'))
    .toContainText('暂无可播放的录音');
  await expect(card.locator('.phonetic__icon')).toHaveCount(0);
  await expect(card.getByRole('slider')).toHaveCount(0);
  await expect(card.locator('.recording-card__ipa')).toHaveText('/tʰjɛn˥/');
  const rendered = await card.locator('.headword__pairs').evaluate((root) => {
    const units = [...root.querySelectorAll('.headword__pair')];
    return {
      writing: units.map((node) => node.querySelector('.headword__writing').innerText.trim()).join(''),
      lines: new Set(units.map((node) => node.getBoundingClientRect().top)).size,
      clipped: root.scrollWidth > root.clientWidth + 1,
    };
  });
  expect(rendered.writing).toBe(phrase.original_writing);
  expect(rendered.lines).toBeGreaterThan(1);
  expect(rendered.clipped).toBe(false);
  await page.screenshot({ path: testInfo.outputPath('listen-dark-390.png') });
});

test('confirms, refines and withdraws using the listener’s own dialect', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await routeCapabilities(page, {}, 'light', 'member');
  const clip = {
    ...recording,
    pronunciation: { ...recording.pronunciation, ipa: '/pa˥ sɿ˥ tʰjɛn˥ ɕy˥ xʊŋ˧˩/' },
  };
  await routeRecordings(page, { json: { count: 1, next: null, results: [clip] } });
  const writes = [];
  let signal = {
    entry_id: 21, recording_id: 11, mine: null, public_count: 0,
  };
  await page.route('**/usage-signals/**', async (route) => {
    const request = route.request();
    if (request.method() === 'GET') {
      expect(new URL(request.url()).searchParams.get('recording_ids')).toBe('11');
      await route.fulfill({
        json: {
          primary_dialect: { id: 87, name: '富顺' },
          results: [signal],
        },
      });
      return;
    }
    const data = request.postDataJSON();
    writes.push(data);
    signal = {
      ...signal,
      public_count: data.kind === 'same_word_and_sound' ? 3 : 0,
      mine: data.kind === 'withdraw' ? null : { kind: data.kind, dialect_id: data.dialect_id },
    };
    await route.fulfill({ json: signal });
  });
  await page.goto('/');
  const card = page.locator('[data-feed-state="normal"] .recording-card');
  const action = card.locator('.usage-signal__toggle');
  await expect(action).toContainText('我也这么说');
  const ipa = card.locator('.recording-card__headline .recording-card__ipa');
  await expect(ipa).toHaveText(clip.pronunciation.ipa);
  const layout = await card.evaluate((root) => {
    const label = root.querySelector('.recording-card__ipa');
    const track = root.querySelector('.recording-timeline__track');
    const controls = root.querySelector('.recording-card__console');
    return {
      track: track.clientWidth,
      clipped: [root, label, controls].some((node) => node.scrollWidth > node.clientWidth + 1
        || node.scrollHeight > node.clientHeight + 1),
      ellipsis: getComputedStyle(label).textOverflow === 'ellipsis',
      separate: label.getBoundingClientRect().bottom <= controls.getBoundingClientRect().top,
    };
  });
  expect(layout.track).toBeGreaterThanOrEqual(160);
  expect(layout.clipped).toBe(false);
  expect(layout.ellipsis).toBe(false);
  expect(layout.separate).toBe(true);
  await action.click();
  await expect(action).toContainText('我在富顺也这么说 · 3 人认可这段录音');
  await expect(card.getByText('我们换个词？')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('usage-signal-375.png') });
  await card.getByText('读音略不同？').click();
  await expect(card.locator('.usage-signal__record')).toContainText('方便时录 3 秒真声');
  await action.click();
  await expect(action).toHaveAttribute('aria-pressed', 'false');
  expect(writes).toEqual([
    {
      recording_id: 11, entry_id: 21, dialect_id: 87, kind: 'same_word_and_sound',
    },
    {
      recording_id: 11, entry_id: 21, dialect_id: 87, kind: 'same_word_diff_sound',
    },
    { recording_id: 11, entry_id: 21, kind: 'withdraw' },
  ]);
});

test('saves an explicitly chosen primary dialect only after the user agrees', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await routeCapabilities(page, {}, 'light', 'member');
  await routeRecordings(page, { json: { count: 1, next: null, results: [recording] } });
  const dialect = {
    id: 87, name: '富顺', qualified_code: '富顺', parent_id: null,
  };
  const saved = [];
  const signals = [];
  let mine = null;
  await page.route('**/dialects/**', (route) => route.fulfill({
    json: { count: 1, next: null, results: [dialect] },
  }));
  await page.route('**/users/7', (route) => {
    if (route.request().method() === 'PUT') saved.push(route.request().postDataJSON());
    return route.fulfill({
      // Legacy accounts can listen before selecting a primary dialect in their profile.
      json: {
        user: {
          id: 7,
          has_password: true,
          original_account: true,
          primary_dialect: saved.length ? dialect : null,
        },
      },
    });
  });
  await page.route('**/usage-signals/**', async (route) => {
    const row = { entry_id: 21, recording_id: 11, public_count: 0 };
    if (route.request().method() === 'GET') {
      await route.fulfill({
        json: { primary_dialect: saved.length ? dialect : null, results: [{ ...row, mine }] },
      });
      return;
    }
    const data = route.request().postDataJSON();
    signals.push(data);
    mine = { kind: data.kind, dialect_id: data.dialect_id };
    await route.fulfill({ json: { ...row, mine } });
  });
  await page.goto('/');
  const action = page.locator('[data-feed-state="normal"] .usage-signal__toggle');
  await action.click();
  const picker = page.getByRole('dialog', { name: '选一下你的主方言' });
  await picker.locator('.dialect-selector__node').filter({ hasText: '富顺' }).click();
  const consent = page.locator('[data-type="confirm"]').filter({ hasText: '保存并确认' });
  await expect(consent).toBeVisible();
  expect(saved).toEqual([]);
  expect(signals).toEqual([]);
  await consent.click();
  await expect(action).toContainText('我在富顺也这么说');
  expect(saved).toEqual([{ user: { primary_dialect_id: 87 } }]);
  expect(signals).toEqual([{
    entry_id: 21, recording_id: 11, kind: 'same_word_and_sound', dialect_id: 87,
  }]);
});

test('empty and error states always provide a working next step', async ({ page }) => {
  await routeCapabilities(page);
  let attempts = 0;
  await page.route('**/recordings/**', async (route) => {
    attempts += 1;
    if (attempts === 1) {
      await route.fulfill({ status: 503, json: { detail: 'temporary' } });
      return;
    }
    await route.fulfill({
      json: {
        count: 0,
        next: null,
        previous: null,
        results: [],
      },
    });
  });

  await page.goto('/');
  await expect(page.locator('[data-feed-state="error"]')).toBeVisible();
  await page.getByRole('button', { name: '重新加载' }).click();
  await expect(page.locator('[data-feed-state="empty"]')).toBeVisible();
  await expect(page.getByRole('button', { name: '录下第一段' })).toBeVisible();
});

test('maintenance state routes people to an available primary task', async ({ page }) => {
  await routeCapabilities(page, { listen_feed: false });

  await page.goto('/');
  await expect(page.locator('[data-feed-state="maintenance"]')).toBeVisible();
  await page.getByRole('button', { name: '先去查词条' }).click();

  await expect(page).toHaveURL(/\/pages\/search$/);
});

test('loading skeleton is stable and stops looping for reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await routeCapabilities(page);
  let releaseResponse;
  const responseReady = new Promise((resolve) => {
    releaseResponse = resolve;
  });
  await page.route('**/recordings/**', async (route) => {
    await responseReady;
    await route.fulfill({
      json: {
        count: 0,
        next: null,
        previous: null,
        results: [],
      },
    });
  });

  await page.goto('/');
  const loadingState = page.locator('[data-feed-state="loading"]');
  await expect(loadingState).toBeVisible();
  await expect(loadingState.locator('.recording-feed__skeleton-button')).toHaveCount(2);
  await expect(loadingState.locator('.recording-feed__skeleton-line').first()).toHaveCSS(
    'animation-name',
    'none',
  );

  releaseResponse();
  await expect(page.locator('[data-feed-state="empty"]')).toBeVisible();
});


for (const theme of ['light', 'dark']) {
  test(`390px ${theme} preserves per-character speech labels and the original IPA`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await routeCapabilities(page, {}, theme, 'guest', 'vermilion');
    const clip = {
      ...recording,
      original_gloss: '舒服。',
      rights_statement: '',
      pronunciation: {
        source: 'entry', pinyin: 'ba1shi4', ipa: 'pa21sɿ53',
        register_annotation: {
          writing: '巴适',
          units: [{ character: '巴', stratum: 'colloquial' }, { character: '适', stratum: 'literary' }],
        },
      },
    };
    await routeRecordings(page, { json: { count: 1, next: null, results: [clip] } });
    await page.goto('/');
    const card = page.locator('[data-feed-state="normal"] .recording-card');
    const marks = card.locator('.headword__pair .reading-stratum');
    await expect(marks).toHaveText(['白', '文']);
    await expect(marks.first()).toHaveAttribute('aria-label', '白读');
    await expect(marks.last()).toHaveAttribute('aria-label', '文读');
    await expect(card.getByRole('link', { name: '查看词条 巴适', exact: true }).first())
      .toHaveAccessibleDescription(/ba1 shi4.*巴白读.*适文读/u);
    for (const node of [marks.first(), marks.last()]) {
      await expect(node).toHaveCSS('width', '14px');
      await expect(node).toHaveCSS('height', '14px');
    }
    await expect(card).not.toContainText(/词语实录|授权未注明|投稿/u);
    await expect(card.getByRole('slider')).toBeVisible();
    await expect(card.getByRole('link', { name: '查看词条 巴适' }).last()).toBeVisible();
    const size = await card.boundingBox();
    expect(size.height).toBeLessThanOrEqual(240);
    await page.evaluate(() => {
      uni.setClipboardData = ({ data }) => { window.copiedReading = data; };
    });
    await card.getByRole('button', { name: '复制音标 /pa²¹ sɿ⁵³/' }).press('Enter');
    expect(await page.evaluate(() => window.copiedReading)).toBe(clip.pronunciation.ipa);
    await page.screenshot({ path: testInfo.outputPath(`card-${theme}-390.png`) });
  });
}
