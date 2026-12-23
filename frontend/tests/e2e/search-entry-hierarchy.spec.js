// Search terms and source labels in this fixture are invented.
import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const enabledCapabilities = {
  listen_feed: true,
  entry_search: true,
  recording: true,
  usage_attestation: true,
  curation_workbench: true,
  wechat_auth: false,
};

const entries = [
  {
    id: 21,
    display_writing: '行',
    summary: '走；步行',
    status: 'reviewed',
    recording_count: 2,
    needs_audio: false,
    usage_dialect: { id: 3, name: '莆仙方言' },
  },
  {
    id: 22,
    display_writing: '行',
    summary: '金融机构或行业',
    status: 'draft',
    recording_count: 0,
    needs_audio: true,
    usage_dialect: { id: 4, name: '福州话' },
  },
];

const entry = {
  ...entries[0],
  identity_note: '本条只收录“步行”义，不与金融机构用字合并。',
  attestation_count: 7,
  evidence_count: 4,
  is_bookmarked: false,
  senses: [{
    id: 1,
    sense_number: 1,
    gloss: '走；步行',
    usage_note: '常用于描述出门或赶路。',
    examples: [{ type: '例', content: '有出处的原文例句，不与其他义项合并。', explain: '这里只展示资料已有的解释。' }],
    concepts: [{ code: 'WALK', label: '行走' }],
  }],
  writings: [{
    id: 2,
    writing: { text: '行', form_type: 'orthographic' },
  }],
  pronunciation_variants: [{
    id: 3,
    dialect: { id: 3, name: '莆仙方言' },
    surface_romanization: 'giang',
    ipa: 'kiaŋ',
  }],
};

async function routeCapabilities(page, overrides = {}) {
  await installVisualFixture(page);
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

async function routeBackgroundRequests(page) {
  await page.route('**/product-events/', async (route) => {
    await route.fulfill({ status: 202, json: { accepted: 1 } });
  });
  await page.route('**/dialects/**', async (route) => {
    await route.fulfill({ json: { count: 0, results: [] } });
  });
}

[390, 1440].forEach((width) => {
  test(`entry examples remain readable on Web at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await routeCapabilities(page);
    await routeBackgroundRequests(page);
    await page.route('**/entries/21/**', (route) => route.fulfill({ json: entry }));
    await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({
      json: { count: 0, next: null, results: [] },
    }));
    await page.goto('/pages/entries/details?id=21');
    const examples = page.locator('.sense-examples');
    await expect(examples).toBeVisible();
    await expect(examples).toContainText('有出处的原文例句，不与其他义项合并。');
    await expect(examples).toContainText('这里只展示资料已有的解释。');
    const bounds = await examples.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
    await page.screenshot({ path: testInfo.outputPath(`examples-${width}.png`), fullPage: true });
  });
});

test('search moves from one clue to separate same-writing results', async ({ page }) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const query = new URL(route.request().url()).searchParams.get('search');
    const results = query === '行' ? entries : [];
    await route.fulfill({ json: { count: results.length, next: null, results } });
  });

  await page.goto('/pages/search');

  const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
  const initial = page.locator('[data-search-state="initial"]');
  const filterButton = page.getByRole('button', { name: '专业音系与筛选', exact: true });
  const filters = page.locator('#entry-search-filters');
  const tools = initial.getByRole('group', { name: '查词工具' });
  await expect(page.getByRole('button', { name: '读音', exact: true })).toBeVisible();
  await expect(tools.getByRole('button', { name: '各地说法' })).toBeVisible();
  await expect(page.getByRole('button', { name: '综合', pressed: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '字面', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '概念', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '例句', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '更多查找方式' })).toHaveCount(0);
  const suggestions = page.getByLabel('搜索辅助');
  await expect(suggestions.getByText('大家在听')).toBeVisible();
  await expect(suggestions.getByRole('button', { name: '落大雨' })).toBeVisible();
  await expect(filters).toHaveCount(0);
  await expect(filterButton).toHaveAttribute('aria-expanded', 'false');
  expect((await input.boundingBox()).y).toBeLessThan((await initial.boundingBox()).y);

  await input.fill('行');
  await input.press('Enter');

  const summary = page.locator('[data-search-state="summary"]');
  const results = page.locator('[data-search-state="results"]');
  await expect(summary).toContainText('找到 2 个结果');
  await expect(results.getByRole('link', { name: '查看词条：行' })).toHaveCount(2);
  await expect(results.getByText('走；步行', { exact: true })).toBeVisible();
  await expect(results.getByText('金融机构或行业', { exact: true })).toBeVisible();
  const states = await page.locator('[data-search-state]').evaluateAll(
    (nodes) => nodes.map((node) => node.dataset.searchState),
  );
  expect(states).toEqual(['summary', 'results']);
  expect((await summary.boundingBox()).y).toBeLessThan((await results.boundingBox()).y);
  await expect(filters).toHaveCount(0);
});

test('search failures and empty results each provide a clear next step', async ({ page }) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  let requestCount = 0;
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    requestCount += 1;
    if (requestCount === 1) {
      await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
      return;
    }
    await route.fulfill({ json: { count: 0, next: null, results: [] } });
  });

  await page.goto('/pages/search?keywords=%E8%A1%8C');
  await expect(page.locator('[data-search-state="error"]')).toBeVisible();
  await page.getByRole('button', { name: '重新查询' }).click();
  await expect(page.locator('[data-search-state="empty"]')).toBeVisible();
  await expect(page.getByRole('button', { name: '录一段，让大家帮忙整理' })).toBeVisible();
});

test('scoped results keep the matching reading, consume prefetched pages once and restore the list', async ({ page }, testInfo) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  const a = { id: 31, name: '甲片', qualified_code: '测试话.甲', path_names: ['测试话', '甲片'] };
  const b = { id: 32, name: '乙片', qualified_code: '测试话.甲乙', path_names: ['测试话', '乙片'] };
  const makeEntry = (id, name, dialect, voices = [dialect]) => ({
    id,
    display_writing: name,
    summary: '合成搜索释义',
    status: 'reviewed',
    usage_dialect: dialect,
    pronunciation_variants: voices.map((accent) => ({
      id: id * 100 + accent.id, dialect: accent, ipa: accent === a ? 'ta¹' : 'ta³',
    })),
  });
  const first = makeEntry(201, '同词异音', b, [a, b]);
  const districtB = makeEntry(202, '仅乙片', b);
  const inScope = Array.from({ length: 11 }, (_, index) => makeEntry(210 + index, `甲片例词${index + 1}`, a));
  const final = makeEntry(229, '第三页甲片词', a);
  const reads = [];
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get('search') !== '合成地区筛选') return route.fallback();
    const number = Number(params.get('page'));
    reads.push(number);
    const rows = number === 1 ? [first, districtB, ...inScope] : (number === 2 ? [districtB] : [final]);
    return route.fulfill({
      json: { results: rows, next: number < 3 ? `/entries/?page=${number + 1}` : null },
    });
  });
  await page.route('**/entries/229/**', (route) => route.fulfill({ json: {
    ...final, senses: [{ id: 71, sense_number: 1, gloss: '第三页合成详情' }],
  } }));
  await page.goto(`/pages/search?mode=literal&dialect=all&keywords=${encodeURIComponent('合成地区筛选')}`);
  await expect.poll(() => reads).toEqual([1, 2]);
  const filters = page.getByRole('group', { name: '按已加载词条的方言筛选' });
  await filters.getByRole('button', { name: '测试话 · 甲片' }).click();
  await expect(page.getByRole('link', { name: '查看词条：仅乙片' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: '查看词条：第三页甲片词' })).toHaveCount(0);
  const more = page.getByRole('button', { name: '加载更多词条' });
  async function loadWithKeyboard() {
    // Focusing without scrolling keeps the keyboard action separate from
    // PlatformScroll's independent bottom-triggered pagination.
    await more.evaluate((element) => element.focus({ preventScroll: true }));
    await page.keyboard.press('Enter');
  }
  await loadWithKeyboard();
  expect(reads).toEqual([1, 2]);
  await loadWithKeyboard();
  const detail = page.getByRole('link', { name: '查看词条：第三页甲片词' });
  await expect(detail).toBeVisible();
  expect(reads).toEqual([1, 2, 3]);

  await detail.scrollIntoViewIfNeeded();
  const scroll = page.locator('.app-shell__scroll:visible').last();
  const top = () => scroll.evaluate((node) => node.scrollTop);
  const position = await top();
  expect(position).toBeGreaterThan(0);
  await page.screenshot({ path: testInfo.outputPath('search-dialect-filter.png') });
  await detail.click();
  await expect(page).toHaveURL(/entries\/details\?id=229&reading=22931/);
  await page.goBack();
  await expect(filters.locator('[aria-current="true"]')).toHaveText('甲片');
  await expect.poll(top).toBe(position);
  expect(reads).toEqual([1, 2, 3]);
});

test('the search box looks up a question and opens a sourced entry', async ({ page }, testInfo) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const query = new URL(route.request().url()).searchParams.get('search');
    const results = query === '行' ? entries : [];
    await route.fulfill({ json: { count: results.length, next: null, results } });
  });
  await page.route('**/entries/21/**', (route) => route.fulfill({ json: entry }));
  await page.route(/\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({
    json: { count: 0, next: null, results: [] },
  }));

  await page.goto('/pages/search');
  const input = page.locator('.entry-search__bar input');
  await input.fill('行怎么读？');
  await input.press('Enter');
  await expect(input).toHaveValue('行怎么读？');
  await expect(page.getByText('按「行」查找词条')).toBeVisible();
  const results = page.getByRole('link', { name: '查看词条：行' });
  await expect(results).toHaveCount(2);
  await page.screenshot({ path: testInfo.outputPath('question-results.png') });
  await page.getByText('走；步行', { exact: true }).click();
  await expect(page.locator('.sense-examples')).toContainText('有出处的原文例句');
});

test('a disabled search flow leads back to the working listening surface', async ({ page }) => {
  await routeCapabilities(page, { entry_search: false });
  await routeBackgroundRequests(page);

  await page.goto('/pages/search?keywords=%E8%A1%8C');
  await expect(page.locator('[data-search-state="error"]')).toBeVisible();
  await page.getByRole('button', { name: '返回听乡音' }).click();
  await expect(page).toHaveURL(/\/(?:pages\/index)?$/);
});

test('entry detail presents pronunciation and recordings before evidence and actions', async ({ page }) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  await page.route('**/entries/21/**', async (route) => {
    await route.fulfill({ json: entry });
  });
  await page.route(/\/recordings\/(?:\?.*)?$/, async (route) => {
    await route.fulfill({ json: { count: 0, next: null, results: [] } });
  });

  await page.goto('/pages/entries/details?id=21');

  const sections = page.locator('[data-detail-section]');
  await expect(sections).toHaveCount(5);
  expect(await sections.evaluateAll(
    (nodes) => nodes.map((node) => node.dataset.detailSection),
  )).toEqual(['meaning', 'pronunciation', 'recordings', 'evidence', 'actions']);
  const evidence = page.locator('[data-detail-section="evidence"]');
  await expect(evidence.getByText('本条只收录“步行”义，不与金融机构用字合并。')).toHaveCount(0);
  await evidence.getByRole('button', { name: '查依据', exact: true }).click();
  await expect(evidence.getByRole('button', { name: '收起依据', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByText('本条只收录“步行”义，不与金融机构用字合并。')).toBeVisible();
  await expect(page.getByRole('button', { name: '录下我这边的说法' })).toBeVisible();
});

test('entry detail keeps later regional recordings reachable and retries a failed page', async ({ page }) => {
  await routeCapabilities(page);
  await routeBackgroundRequests(page);
  const readings = [
    { id: 31, dialect: { id: 11, name: '莆田' }, ipa: 'kiaŋ' },
    { id: 32, dialect: { id: 12, name: '仙游' }, ipa: 'kioŋ' },
  ];
  await page.route('**/entries/21/**', (route) => route.fulfill({
    json: { ...entry, pronunciation_variants: readings },
  }));
  let pageTwoRequests = 0;
  const makeRecording = (id, reading) => ({
    id,
    original_gloss: `${reading.dialect.name}真人样例`,
    recording_type: 'word',
    status: 'published',
    visibility: true,
    usage_dialect: reading.dialect,
    pronunciation_id: reading.id,
    entry_links: [{
      role: 'primary', status: 'accepted', is_current: true, entry_id: entry.id,
    }],
    audio_url: `/test-audio/${id}.wav`,
  });
  await page.route(/\/recordings\/(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get('page') === '2') {
      pageTwoRequests += 1;
      if (pageTwoRequests === 1) {
        await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
        return;
      }
      await route.fulfill({
        json: { count: 2, next: null, results: [makeRecording(12, readings[1])] },
      });
      return;
    }
    await route.fulfill({
      json: {
        count: 2,
        next: '/recordings/?entry_id=21&page=2&page_size=50',
        results: [makeRecording(11, readings[0])],
      },
    });
  });
  await page.goto('/pages/entries/details?id=21');
  await expect(page.getByText('莆田真人样例', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '听更多乡音', exact: true }).click();
  await expect(page.getByText('更多乡音暂时没加载出来，已显示的录音仍可播放。请重试。')).toBeVisible();
  await expect(page.getByText('莆田真人样例', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '重试加载更多乡音', exact: true }).click();
  await expect(page.getByText('仙游真人样例', { exact: true })).toBeVisible();
  await expect(page.locator('[data-testid="load-more-recordings"]')).toHaveCount(0);
  expect(pageTwoRequests).toBe(2);
});
