import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

// Synthetic speech transcriptions, not dictionary extracts or recordings.
const areas = ['东岸', '西岸'].map((name, i) => ({ id: 7 + i, name, path_names: [name] }));
const entry = {
  id: 404, status: 'reviewed', visibility: true, publication_state: 'public',
  display_writing: '落雨', summary: '下雨', usage_dialect: areas[0],
  recording_count: 0, writings: [], concepts: [], in_writing_index: true,
  senses: [
    {
      id: 51, sense_number: 1, status: 'reviewed', gloss: '下雨。',
      bound_pronunciation_id: null,
      evidence_summary: {
        supports: [
          { id: 81, source_type: 'book', citation: '示例资料 · 第 8 页', original_text: '天空降下雨水。' },
          { id: 82, source_type: 'oral', original_text: '雨从天落下来。' },
        ],
        disputes: [{ id: 83, source_type: 'fieldwork', original_text: '有些地方特指阵雨。' }],
      },
      examples: [{ content: '外头落雨了。', explain: '外面下雨了。' }],
    },
    {
      id: 52, sense_number: 2, status: 'reviewed', gloss: '雨季到来。',
      usage_note: '多见于西岸', bound_pronunciation_id: 32,
    },
  ],
  pronunciation_variants: areas.map((dialect, index) => ({
    id: 31 + index, dialect, status: 'reviewed', plan_version: 'v1',
    plan_romanization: index ? 'la2 ho3' : 'lo2 ho3',
    ipa_context: 'connected', ipa: index ? 'la²¹ ho³⁵' : 'lo³⁴ ho²⁴',
  })),
};

for (const theme of ['light', 'dark']) {
  test('entry sound and evidence stay independent in ' + theme, async ({ page }, info) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme });
    await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
    await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
    await page.goto('/pages/entries/details?id=404&reading=31');
    const stage = page.locator('.stage');
    const first = page.locator('#entry-sense-51');
    const other = page.locator('#entry-sense-52');
    await expect(first).toContainText('下雨。');
    await expect(first).toBeInViewport();
    await expect(stage).not.toContainText('下雨。');
    await expect(other).toContainText('雨季到来。');
    await expect(first).not.toContainText('天空降下');
    await expect(first).not.toContainText('仅限');
    await page.screenshot({ path: info.outputPath('entry-' + theme + '.png') });
    await other.locator('.sense-row__binding').click();
    await expect(page.locator('#entry-reading-panel')).toHaveAccessibleName(/西岸/u);
    await expect(first).toContainText('下雨。');
    await first.locator('.proof__toggle').click();
    await expect(first).toContainText('天空降下雨水。');
    await expect(first.locator('.proof__differences')).toContainText('特指阵雨');
    await expect(other).not.toContainText('阵雨');
    await page.screenshot({ path: info.outputPath('proof-' + theme + '.png') });
    await page.locator('.shell-scroll').last().evaluate((el) => { el.scrollTop = 190; });
    await expect(stage.locator('.stage__mini')).toBeVisible();
    expect((await stage.locator('.stage__mini').boundingBox()).height).toBe(56);
    await page.screenshot({ path: info.outputPath('mini-' + theme + '.png') });
    await stage.getByRole('button', { name: '展开读音', exact: true }).click();
    await expect(stage.locator('.stage__mini')).toHaveCount(0);
    await expect(first).toBeInViewport();
    for (const width of [712, 1440, 390]) {
      await page.setViewportSize({ width, height: 844 });
      await expect(stage).toBeVisible();
      await expect(page.locator('.family-atlas, .stage [role=tab]')).toHaveCount(0);
      await expect(first).toContainText('阵雨');
      await expect(page.locator('#entry-reading-panel')).toHaveAccessibleName(/西岸/u);
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    }
    await stage.locator('[data-sheet="regions"]').click();
    await expect(first).not.toBeVisible();
    await stage.locator('[data-sheet="senses"]').click();
    await expect(first).toBeVisible();
    await expect(first).toContainText('阵雨');
  });
}

test('practice uses synthetic local audio, releases the track and submits nothing', async ({ page }, info) => {
  await installVisualFixture(page, { accent: 'cinnabar' });
  await page.addInitScript(() => {
    window.practiceTracks = [];
    // Never request access to the host microphone, even when this test is run locally.
    Object.defineProperty(navigator, 'mediaDevices', {
      value: {
        async getUserMedia() {
          const source = new AudioContext({ sampleRate: 16000 });
          const oscillator = source.createOscillator();
          const output = source.createMediaStreamDestination();
          oscillator.frequency.setValueAtTime(160, source.currentTime);
          oscillator.frequency.linearRampToValueAtTime(240, source.currentTime + 2);
          oscillator.connect(output);
          oscillator.start();
          oscillator.stop(source.currentTime + 3);
          oscillator.onended = () => source.close();
          window.practiceTracks.push(...output.stream.getTracks());
          return output.stream;
        },
      },
    });
  });
  const writes = [];
  page.on('request', (request) => {
    if (['POST', 'PATCH', 'PUT'].includes(request.method())
      && /recordings|evidence|media|speech|entries/.test(request.url())) writes.push(request.url());
  });
  await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
  await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
  await page.goto('/pages/entries/details?id=404&reading=31');
  const stage = page.locator('.stage');
  await expect(stage.locator('.pitch-after')).toHaveCount(2);
  const character = stage.locator('.ruby-col').first();
  const curve = stage.locator('.pitch-cell').first();
  expect(Math.abs((await character.boundingBox()).x - (await curve.boundingBox()).x)).toBeLessThan(1);
  await character.press('Enter');
  await expect(stage.locator('.xray')).toContainText('lo2');
  await character.press('Space');
  await expect(stage.locator('.xray')).toHaveCount(0);
  await stage.getByRole('button', { name: '学者全标' }).click();
  await expect(stage.locator('.ruby-full').first()).toContainText('本音');
  await stage.getByRole('button', { name: '简明' }).click();
  const prompt = stage.getByRole('button', { name: '跟读比腔调' });
  await prompt.click();
  await expect(stage.locator('.pitch-live')).toBeVisible();
  await expect(stage.locator('.practice [aria-live]')).toHaveText('金线表示相对音高，未逐字对齐。可以再跟读一次。');
  await page.screenshot({ path: info.outputPath('practice.png') });
  const states = () => page.evaluate(() => window.practiceTracks.map((track) => track.readyState));
  await expect.poll(states).toEqual(['ended']);
  await prompt.press('Enter');
  await expect.poll(states).toEqual(['ended', 'live']);
  await stage.locator('[data-sheet=regions]').click();
  await page.locator('.region-summary [role=tab][aria-selected=false]').click();
  await expect.poll(states).toEqual(['ended', 'ended']);
  await expect(stage.locator('.pitch-live')).toHaveCount(0);
  expect(writes).toEqual([]);
});

test('regional map changes the stage, keeps senses and switches to the family on a wide reader', async ({ page }, info) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.setViewportSize({ width: 1792, height: 1030 });
  await installVisualFixture(page, { accent: 'cinnabar' });
  await page.route('**/site-settings/capabilities**', (route) => route.fulfill({
    json: { version: 1, capabilities: { recording: false, entry_search: true } },
  }));
  await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
  await page.route('**/entries/404/relations/**', (route) => route.fulfill({
    json: { results: [], concepts: [{ sense_number: 1, concept: { id: 6, label: '雨水' } }] },
  }));
  await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({ json: { points: [] } }));
  await page.goto('/pages/entries/details?id=404&reading=31&sheet=regions');
  const stage = page.locator('.stage');
  const map = page.locator('.family-atlas');
  const first = page.locator('#entry-sense-51');
  await expect(stage.locator('.pitch')).toHaveAttribute('aria-label', '落实读34，雨实读24');
  await expect(map).toContainText('位置不代表地理方位');
  await expect(first).toBeVisible();
  const start = await stage.boundingBox();
  expect((await map.boundingBox()).x).toBeGreaterThan(start.x + start.width);
  await first.locator('.proof__toggle').click();
  await stage.evaluate((node) => {
    window.contours = [];
    node.addEventListener('transitionrun', (event) => {
      if (event.propertyName === 'd') window.contours.push(event.target.getAttribute('d'));
    });
  });
  await map.getByRole('button', { name: /^la2 ho3/ }).press('Enter');
  await expect(stage.locator('.pitch')).toHaveAttribute('aria-label', '落实读21，雨实读35');
  await expect(page.locator('#entry-reading-panel')).toHaveAccessibleName(/西岸/u);
  await expect(first).toContainText('特指阵雨');
  await expect(page).toHaveURL(/reading=32/);
  await expect.poll(() => page.evaluate(() => window.contours.length)).toBeGreaterThan(0);
  await page.screenshot({ path: info.outputPath('atlas-wide.png') });
  await stage.locator('[data-sheet=family]').click();
  await expect(page.locator('.star__center')).toHaveText('落雨');
  await expect(page.locator('.star__node')).toContainText('雨水');
  await expect(first).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(first).not.toBeVisible();
  await stage.locator('[data-sheet=regions]').click();
  await expect(map).toBeVisible();
  await expect(stage.locator('.pitch')).toHaveAttribute('aria-label', '落实读21，雨实读35');
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath('atlas-narrow.png') });
  await stage.locator('[data-sheet=senses]').click();
  await expect(first).toContainText('特指阵雨');
  await info.attach('curve-transitions', {
    body: JSON.stringify(await page.evaluate(() => window.contours)), contentType: 'application/json',
  });
});

test('entry dialect chips and map constrain each other without starting playback', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page, { theme: 'dark' });
  const marked = {
    ...entry,
    pronunciation_variants: entry.pronunciation_variants.map((row) => ({
      ...row,
      dialect: {
        ...row.dialect, qualified_code: '示例.水系.' + row.dialect.name,
        path_names: ['示例', '水系', row.dialect.name],
      },
    })),
  };
  await page.route('**/site-settings/capabilities**', (route) => route.fulfill({
    json: { version: 1, capabilities: { recording: false, entry_search: true } },
  }));
  await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({ json: marked }));
  await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({ json: { points: [] } }));
  await page.addInitScript(() => {
    window.fixturePlays = 0;
    document.addEventListener('play', () => { window.fixturePlays += 1; }, true);
  });
  await page.goto('/pages/entries/details?id=404&reading=31&sheet=regions');
  const chips = page.getByRole('group', { name: '筛选各地读音和地图' });
  const active = chips.locator('[data-current-dialect="true"]');
  const pins = page.locator('.family-atlas .dialect-map__reading');
  await expect(pins).toHaveCount(2);
  await chips.getByRole('button', { name: '示例 · 水系 · 西岸' }).press('Enter');
  await expect(active).toHaveText('西岸');
  await expect(pins).toHaveCount(1);
  await expect(pins).toHaveAccessibleName(/^la2 ho3/u);
  await expect(page.locator('#entry-reading-panel')).toHaveAccessibleName(/西岸/u);
  await expect(page).toHaveURL(/reading=32/);
  expect(await page.evaluate(() => window.fixturePlays)).toBe(0);
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath('entry-filter-mobile.png') });
  await chips.getByRole('button', { name: '清除方言筛选' }).press('Enter');
  await expect(pins).toHaveCount(2);
  await page.setViewportSize({ width: 1792, height: 1030 });
  await expect(page.locator('#entry-sense-51')).toBeVisible();
  await page.locator('.family-atlas').getByRole('button', { name: /^lo2 ho3/u }).press('Enter');
  await expect(active).toHaveText('东岸');
  await expect(pins).toHaveCount(1);
  await expect(page).toHaveURL(/reading=31/);
  await expect(page.locator('#entry-sense-52')).toContainText('雨季到来');
  await page.screenshot({ path: info.outputPath('entry-filter-wide.png') });
});

test('long spellings scroll inside the compact stage and remain complete in the map legend', async ({ page }, info) => {
  const long = Array(20).fill('long2').join(' ') + ' ho3';
  const variants = entry.pronunciation_variants.map((v, index) => (
    index ? { ...v, plan_romanization: long } : v
  ));
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  await page.route('**/site-settings/capabilities**', (route) => route.fulfill({
    json: { version: 1, capabilities: { recording: false, entry_search: true } },
  }));
  await page.route(/\/entries\/404\/(?:\?.*)?$/, (route) => route.fulfill({
    json: { ...entry, pronunciation_variants: variants },
  }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({ json: { points: [] } }));
  await page.goto('/pages/entries/details?id=404&reading=32');
  const stage = page.locator('.stage');
  await expect(page.locator('#entry-reading-panel')).toHaveAccessibleName(/西岸/u);
  await page.locator('.shell-scroll').last().evaluate((el) => { el.scrollTop = 190; });
  const sound = stage.locator('.stage__sound');
  await expect(sound).toHaveText(long);
  await expect(stage.locator('.stage__mini')).toBeVisible();
  expect((await stage.locator('.stage__mini').boundingBox()).height).toBe(56);
  const viewport = sound.locator('.uni-scroll-view > .uni-scroll-view');
  expect(await viewport.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeGreaterThan(60);
  expect((await sound.boundingBox()).height).toBeLessThanOrEqual(24);
  await sound.press('ArrowRight');
  await expect.poll(() => viewport.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0);
  await page.screenshot({ path: info.outputPath('scrollable-reading.png') });
  await stage.getByRole('button', { name: '展开读音', exact: true }).click();
  await stage.locator('[data-sheet="regions"]').click();
  const map = page.locator('.family-atlas');
  const legend = map.getByRole('group', { name: '点位与完整读音' });
  const row = legend.getByRole('button').filter({ hasText: long });
  await expect(row.locator('.dialect-map__transcription')).toHaveText(long);
  expect(await row.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await legend.getByRole('button').filter({ hasText: '东岸' }).click();
  await expect(page).toHaveURL(/reading=31/);
  await row.press('Enter');
  await expect(page).toHaveURL(/reading=32/);
  await expect(map).toContainText('位置不代表地理方位');
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath('map-readings.png') });
});
