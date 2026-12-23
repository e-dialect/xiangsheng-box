import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

// Invented source names and records. No dictionary files or live writes.
const region = { id: 31, name: '东岸', qualified_code: '闽.莆仙.东岸', path_names: ['东岸'] };
const forms = ['刣鱼', '杀鱼', '台鱼', '杀𩵼', '□鱼'];
const variants = [{
  id: 302, dialect: region, status: 'reviewed', plan_version: 'pxm-example',
  plan_romanization: 'tai2 hi2', ipa: 'tai²¹ hi²¹', ipa_context: 'citation',
}];
const sources = forms.map((text, i) => ({
  id: 600 + i, source_type: 'book', citation: `示例资料${i + 1}`, original_writing: text,
}));
const entry = {
  id: 103, display_writing: forms[0], status: 'reviewed', summary: '处理鱼。',
  in_writing_index: true, usage_dialect: region, recording_count: 0, evidence_count: 5,
  pronunciation_variants: variants, concepts: [], visibility: true, publication_state: 'public',
  display_writings: forms.map((text, i) => ({
    text, form_type: ['unclassified', 'proposed', 'proposed', 'unclassified', 'missing_glyph'][i],
    is_verified_type: i === 1 || i === 2, source_count: 1, recording_count: 0,
    sample_sources: [sources[i].citation], type_note: `示例说明${i + 1}`,
  })),
  senses: [{
    id: 98, sense_number: 1, gloss: '处理鱼。', status: 'reviewed',
    evidence_summary: { supports: sources.slice(0, 4), disputes: sources.slice(4) },
  }],
};

async function mockEntry(page, theme) {
  await installVisualFixture(page, { theme });
  await page.route(/\/entries\/103\/(?:\?.*)?$/, (route) => route.fulfill({ json: entry }));
  await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({ json: { results: [] } }));
  await page.route(/\/entries\/(?:\?.*)?$/, (route) => {
    const term = new URL(route.request().url()).searchParams.get('search');
    const results = term === forms[3] ? [{ ...entry, matched_writing: { text: term } }] : [];
    return route.fulfill({ json: { count: results.length, next: null, results } });
  });
}

for (const supported of [false, true]) {
  test(`search links and the writing picker respect reviewed-type support (${supported})`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await mockEntry(page, supported ? 'dark' : 'light');
    if (supported) {
      await page.route('**/site-settings/capabilities', (route) => route.fulfill({
        json: { version: 1, capabilities: {}, supports_reviewed_writing_types: true },
      }));
    }
    const nextSearch = () => page.waitForRequest((req) => new URL(req.url()).pathname === '/entries/');
    const first = nextSearch();
    await page.goto(`/pages/search?key=${encodeURIComponent(forms[3])}&writing_type=unclassified`);
    expect(new URL((await first).url()).searchParams.get('writing_type')).toBe(supported ? 'unclassified' : null);
    await page.getByRole('button', { name: /^专业音系与筛选/u }).click();
    await page.getByRole('button', { name: '更多筛选条件' }).click();
    await page.locator('[aria-label^="写法类型，当前"]').click();
    const options = page.locator('.t-picker-item__item-label:visible');
    const common = ['俗写', '借字', '拟音', '罗马字', '待考写法'];
    await expect(options).toHaveText(supported
      ? ['不限', '未定性写法', '缺字记音', '本字', '训读字', '拟测本字·存疑', ...common]
      : ['不限', '汉字正字', ...common]);
    const label = supported ? '缺字记音' : '汉字正字';
    await options.filter({ hasText: label }).click();
    await page.getByText('确认', { exact: true }).first().click();
    await expect(page.locator(`[aria-label="写法类型，当前${label}"]`)).toBeVisible();
    const applied = nextSearch();
    await page.getByRole('button', { name: '应用筛选' }).click();
    expect(new URL((await applied).url()).searchParams.get('writing_type')).toBe(supported ? 'missing_glyph' : 'orthographic');
  });
}

for (const theme of ['light', 'dark']) {
  for (const width of [390, 1440]) {
    test(`alternate search, preview and original citations at ${width} in ${theme}`, async ({ page }, info) => {
      await page.setViewportSize({ width, height: 844 });
      await mockEntry(page, theme);
      const writes = [];
      page.on('request', (request) => {
        if (request.method() !== 'GET' && /\/(entries|evidence|recordings)\//u.test(request.url())) {
          writes.push(request.method());
        }
      });
      await page.goto('/pages/search');
      const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
      await input.fill(forms[3]);
      await input.press('Enter');
      const result = page.locator('.entry-result');
      await expect(result).toHaveCount(1);
      await expect(result.locator('.writing-hint')).toHaveText('（又作：杀𩵼 · 共 5 写）');
      await expect(result).not.toContainText('台鱼');
      await page.screenshot({ path: info.outputPath('search.png') });
      await result.click();
      const stage = page.locator('.stage');
      const toggle = stage.getByRole('button', { name: '异写对照，共 5 写' });
      await expect(toggle).toBeVisible();
      await expect(toggle.locator(width < 620 ? '.entry-orthography__short' : '.entry-orthography__label'))
        .toBeVisible();
      await expect(stage.locator('.reading-stratum--loan')).toHaveCount(0);
      await expect(stage.locator('.ruby-char')).toHaveText(['刣', '鱼']);
      const keyboard = width === 1440;
      if (keyboard) await toggle.press('Enter');
      else await toggle.click();
      const panel = stage.getByRole('group', { name: '异写对照' });
      await expect(panel.locator('.orthography__row')).toHaveCount(5);
      await expect(panel.locator('.orthography__label')).toHaveText(['拟测本字·存疑', '拟测本字·存疑']);
      await expect(panel.locator('.orthography__slot')).toHaveText([
        '第 1 字（tai2）刣 · 杀 · 台 · □', '第 2 字（hi2）鱼 · 𩵼',
      ]);
      await expect(panel).not.toContainText('台𩵼');
      await expect(panel).not.toContainText('示例说明1');
      await expect(panel).toContainText('示例说明3');
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
      await page.screenshot({ path: info.outputPath('comparison.png') });
      const url = page.url();
      const target = panel.getByRole('button', { name: '以此显示杀𩵼' });
      if (keyboard) {
        for (let i = 0; i < 15; i += 1) {
          if (await target.evaluate((el) => el === document.activeElement)) break;
          await page.keyboard.press('Tab');
        }
        await expect(target).toBeFocused();
        await page.keyboard.press('Enter');
        await expect(panel).toHaveCount(0);
        await expect(toggle).toBeFocused();
      } else await target.click();
      await expect(stage.locator('.ruby-char')).toHaveText(['杀', '𩵼']);
      await expect(stage.locator('.ruby-top')).toHaveText(['tai2', 'hi2']);
      if (keyboard) await page.keyboard.press('Enter');
      else await toggle.click();
      await expect(panel.locator('.orthography__row')).toHaveCount(5);
      await panel.getByRole('button', { name: '以此显示□鱼' }).click();
      await expect(stage.locator('.headword__missing .headword__writing')).toHaveText('□');
      await expect(stage.locator('.headword__syllable')).toHaveText(['tai2', 'hi2']);
      await expect(page).toHaveURL(url);
      await page.locator('#entry-sense-98 .proof__toggle').click();
      await expect(page.locator('#entry-sense-98 .proof__claim')).toHaveText(
        sources.map(({ citation, original_writing: text }) => `文献 · ${citation} 原写「${text}」`),
      );
      expect(writes).toEqual([]);
      await page.screenshot({ path: info.outputPath('evidence.png') });
      await page.goto('/pages/entries/details?id=103');
      await expect(stage.locator('.ruby-char')).toHaveText(['刣', '鱼']);
      await expect(panel).toHaveCount(0);
    });
  }
}

test('the comparison list and map show only a confirmed cluster once', async ({ page }) => {
  await mockEntry(page, 'dark');
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: false } }));
  await page.route('**/lexicon/concepts/91/**', (route) => route.fulfill({ json: { id: 91, label: '处理鱼' } }));
  await page.route('**/concepts/91/expressions/**', (route) => route.fulfill({
    json: {
      next: null,
      results: [{
        id: 98, entry_id: 103, region, writing: forms[0], writings: forms,
        pronunciations: [{ ...variants[0], region }], recordings: [],
      }],
    },
  }));
  await page.goto('/pages/concepts/details?id=91');
  await expect(page.locator('.matrix__row')).toHaveCount(1);
  await expect(page.locator('.matrix__row .writing-hint')).toHaveText('异写 · 5');
  await expect(page.locator('.dialect-map__word')).toHaveCount(1);
  await expect(page.locator('.dialect-map__word')).toContainText('刣鱼 异写 · 5');
});

test('an indexed word opens its own annotated entry and keeps the selected reading', async ({ page }) => {
  await mockEntry(page, 'light');
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({
    json: {
      writing: forms[0], next: null,
      results: [{
        id: 98, entry_id: 103, region, writing: forms[0], writings: forms,
        gloss: '处理鱼。', pronunciations: [{ ...variants[0], region }], recordings: [],
      }],
    },
  }));
  await page.goto('/pages/concepts/word?writing=' + encodeURIComponent(forms[0]) + '&entry=103&reading=302');
  await page.getByRole('button', { name: '查看刣鱼的异写对照' }).click();
  await expect(page.locator('.stage .ruby-top')).toHaveText(['tai2', 'hi2']);
  await expect(page).toHaveURL(/reading=302/u);
  await page.getByRole('button', { name: '异写对照，共 5 写' }).click();
  await expect(page.locator('.orthography__row')).toHaveCount(5);
});

test('single, paired and many forms keep a real 〇 distinct from a documented placeholder', async ({ page }) => {
  await installVisualFixture(page, { theme: 'light' });
  await page.setViewportSize({ width: 320, height: 720 });
  const letters = ['〇', '圆', '元', '原', '园', '員', '圓', '□'];
  await page.route(/\/entries\/10[1248]\/(?:\?.*)?$/, (route) => {
    const id = Number(new URL(route.request().url()).pathname.split('/').at(-2));
    const count = id === 104 ? 1 : id - 100;
    return route.fulfill({ json: {
      ...entry, id, display_writing: '〇', evidence_count: 0, senses: [], summary: '计数。',
      pronunciation_variants: [{ ...variants[0], plan_romanization: 'ling2', ipa: 'liŋ²¹' }],
      display_writings: letters.slice(0, count).map((text) => ({
        text, form_type: id === 104 || text === '□' ? 'missing_glyph' : 'unclassified',
        is_verified_type: id === 104, type_note: '原书以圆圈代缺字',
      })),
    } });
  });
  const stage = page.locator('.stage');
  for (const id of [101, 104, 102, 108]) {
    await page.goto('/pages/entries/details?id=' + id);
    await expect(stage.locator('.ruby-char')).toHaveText('〇');
    await expect(stage.locator('.headword__missing')).toHaveCount(0);
    const toggle = stage.locator('.entry-orthography');
    if (id === 104) await expect(stage).toContainText('缺字记音 原书以圆圈代缺字');
    else await expect(stage).not.toContainText('缺字记音');
    if ([101, 104].includes(id)) await expect(toggle).toHaveCount(0);
    else {
      await expect(toggle).toContainText(id === 102 ? '又作 圆' : '异写 · 8');
      await toggle.click();
      await expect(stage.locator('.orthography__row')).toHaveCount(id - 100);
      await expect(stage.locator('.orthography__slot')).toHaveCount(0);
    }
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  }
});
