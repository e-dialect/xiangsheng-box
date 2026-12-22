import { test, expect } from '@playwright/test';
import {
  horizontalOverflow, installVisualFixture, observeRuntime, openVisualRoute,
} from './helpers/visualReviewFixture';

// All examples in this suite are local UI fixtures.
const region = { id: 3, name: '示例话', qualified_code: '示例话' };
const words = ['春雨', '夏风', '秋霜', '冬雪'];
const meanings = ['春天落下的雨。', '夏日里吹来的清风。', '秋日清晨的霜。', '冬天飘落的雪。'];
const entry = (index) => ({
  id: 21 + index, display_writing: words[index], summary: meanings[index],
  usage_dialect: region, recording_count: 0,
  pronunciation_variants: [{ id: 51 + index, romanization: 'a1 ba2', dialect: region }],
});

async function fixture(page, width, theme = 'light') {
  await page.setViewportSize({ width, height: width >= 1200 ? 900 : 844 });
  await installVisualFixture(page, { theme });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: {
      hasReadingScheme: true, hasCharacterReadings: true, hasAccents: true,
      hasArticleRead: true, hasCommentRead: true,
    },
  }));
}

async function capture(page, testInfo, name) {
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath(name + '.png') });
}

for (const width of [375, 840, 1440]) {
  test('collection keeps the active word at ' + width, async ({ page }, testInfo) => {
    const runtime = observeRuntime(page);
    await fixture(page, width, width === 840 ? 'dark' : 'light');
    const sections = words.map((word, i) => ({
      id: i + 1, entry: entry(i), recording_count: 0, recordings: [],
    }));
    await page.route('**/collections/41/', (route) => route.fulfill({
      json: {
        id: 41, title: '四季的声音', description: '把四时的风物说给你听。',
        is_public: true, sections, pending: [], entry_count: words.length, recording_count: 0,
      },
    }));
    const wide = width >= 640;
    if (wide) await page.goto('/pages/search?detail=collection&detail_id=41');
    else await openVisualRoute(page, '/pages/collections/details?id=41');
    const directory = page.locator('.box-reading__directory');
    if (wide) {
      await expect(directory).toBeVisible();
      const reader = page.locator('.box-reading__current');
      const left = await directory.boundingBox();
      const right = await reader.boundingBox();
      await expect(page.locator('.split__master .entry-search__bar')).toBeVisible();
      if (width < 1300) {
        expect(left.y + left.height).toBeLessThanOrEqual(right.y);
        expect(right.width).toBeCloseTo(left.width, 0);
      } else {
        expect(left.x + left.width).toBeLessThanOrEqual(right.x);
      }
      expect(right.width).toBeGreaterThan(300);
      await directory.getByRole('button', { name: /夏风/ }).press('Enter');
    } else {
      await page.getByRole('button', { name: '夏风', exact: true }).click();
    }
    await expect(page.locator('.box-reader')).toContainText('第 2 / 4 个词');
    await page.getByRole('button', { name: '下一个词' }).click();
    await expect(page.locator('.box-reader')).toContainText('第 3 / 4 个词');
    await expect(page.locator('.reader-nav')).toBeInViewport({ ratio: 1 });
    await capture(page, testInfo, 'collection-' + width);
    if (wide) {
      await expect(page).toHaveURL(/detail_section=3/u);
      await page.getByRole('button', { name: '打开词条' }).click();
      await expect(page.locator('.entry-hero')).toBeVisible();
      await page.goBack();
      await expect(directory.getByRole('button', { name: /秋霜/ })).toHaveAttribute('aria-pressed', 'true');
    }
    expect(runtime).toEqual([]);
  });
}

test('official list restores later pages after Back and a failed page without losing the selection', async ({ page }, testInfo) => {
  await fixture(page, 840);
  const requested = [];
  const expressions = [];
  let returning = false;
  let retry = false;
  await page.route('**/lexicon/topics/17/**', (route) => {
    const current = Number(new URL(route.request().url()).searchParams.get('page'));
    requested.push(current);
    if (returning && current === 2 && !retry) {
      retry = true;
      return route.fulfill({ status: 503, json: { detail: '暂时无法读取' } });
    }
    return route.fulfill({
      json: {
        topic: {
          id: 17, title: '四季的天气', concept_count: 4, recorded_concept_count: 3,
        },
        results: words.map((label, i) => ({
          id: i + 1, code: 'weather-' + i, label, definition: meanings[i],
        })).slice(current - 1, current),
        next: current < words.length ? current + 1 : null,
      },
    });
  });
  await page.route('**/concepts/*/expressions/**', (route) => {
    const i = Number(new URL(route.request().url()).pathname.split('/').at(-3)) - 1;
    expressions.push(i);
    return route.fulfill({
      json: { results: [{
        id: i + 10, entry_id: 21 + i, writing: words[i], region, gloss: meanings[i],
        pronunciations: [{ id: i + 51, region, romanization: 'a1 ba2' }],
      }] },
    });
  });
  await page.goto('/pages/search?detail=collection&detail_topic_id=17');
  await expect(page.locator('.box-cover-card')).toContainText('有录音 3/4');
  const list = page.locator('.collection-box__list');
  for (let i = 1; i < words.length; i += 1) {
    await list.getByRole('button', { name: '加载更多' }).click();
    await expect(list.getByText(words[i])).toBeVisible();
  }
  await list.getByText('冬雪').click();
  await expect(page).toHaveURL(/detail_concept=weather-3/u);
  await expect(page.locator('.concept-reader__title')).toHaveText('冬雪');
  await expect(page.locator('.concept-reader .reader-nav')).toContainText('打开词条');
  await capture(page, testInfo, 'official-840');
  await page.getByRole('button', { name: '打开词条' }).click();
  await expect(page).toHaveURL(/detail_id=24/);
  await expect(page).toHaveURL(/detail_reading=54/);
  await expect(page.locator('.entry-hero')).toBeVisible();
  returning = true;
  requested.length = 0;
  expressions.length = 0;
  await page.goBack();
  const resume = page.getByRole('button', { name: '重试加载' });
  await expect(resume).toBeVisible();
  await expect(page).toHaveURL(/detail_concept=weather-3/u);
  await expect(page.locator('.concept-reader__title')).toHaveCount(0);
  expect(expressions).toEqual([]);
  await resume.click();
  await expect(page.locator('.concept-reader__title')).toHaveText('冬雪');
  await expect(list.getByRole('button', { name: /冬雪/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.concept-reader .reader-nav')).toContainText('打开词条');
  expect(requested).toEqual([1, 2, 2, 3, 4]);
  expect(expressions).toEqual([3]);
  await expect(page).toHaveURL(/detail_concept=weather-3/u);
});

for (const choose of [false, true]) {
  const action = choose ? 'respects an explicit choice during restoration'
    : 'falls back only after the saved concept has disappeared from all pages';
  test('official list ' + action, async ({ page }) => {
    await fixture(page, 840);
    let release;
    const pause = new Promise((resolve) => { release = resolve; });
    const list = page.locator('.collection-box__list');
    const title = page.locator('.concept-reader__title');
    const target = choose ? 'weather-3' : 'retired';
    await page.route('**/lexicon/topics/17/**', async (route) => {
      const current = Number(new URL(route.request().url()).searchParams.get('page'));
      if (current === 2) await pause;
      return route.fulfill({
        json: {
          topic: { id: 17, title: '四季的天气', concept_count: words.length },
          results: words.map((label, i) => ({ id: i + 1, code: 'weather-' + i, label }))
            .slice((current - 1) * 2, current * 2),
          next: current === 1 ? 2 : null,
        },
      });
    });
    await page.goto('/pages/search?detail=collection&detail_topic_id=17&detail_concept=' + target);
    try {
      await expect(list.getByText('夏风')).toBeVisible();
      await expect(title).toHaveCount(0);
      if (choose) await list.getByText('夏风').click();
    } finally {
      release();
    }
    await expect(list.getByText('冬雪')).toBeVisible();
    await expect(title).toHaveText(choose ? '夏风' : '春雨');
    await expect(page).toHaveURL(choose ? /detail_concept=weather-1/u : /detail_concept=weather-0/u);
  });
}

test('wide reader loads the next comment page near the lower edge exactly once', async ({ page }) => {
  await fixture(page, 840);
  const requests = [];
  await page.route('**/heritage/articles/7/', (route) => route.fulfill({
    json: { id: 7, title: '四季', author: '春天', content: '风吹过。', visible: true },
  }));
  await page.route('**/heritage/articles/7/comments/**', (route) => {
    const num = Number(new URL(route.request().url()).searchParams.get('page'));
    requests.push(num);
    const results = Array.from({ length: 12 }, (_, i) => ({
      id: num * 100 + i, body: '第' + num + '页留言' + i, author: '春天',
    }));
    return route.fulfill({ json: { next: num < 2 ? 'next' : null, results } });
  });
  await page.goto('/pages/search?detail=article&detail_id=7&detail_mode=comments');
  const content = page.locator('.pane-host .shell-scroll');
  await expect(content.getByText('第1页留言11')).toBeAttached();
  await content.evaluate((el) => { el.scrollTop = el.scrollHeight - el.clientHeight - 55; });
  await expect(content.getByText('第2页留言11')).toBeAttached();
  expect(requests).toEqual([1, 2]);
});

test('wide entry continues past its first page of recordings', async ({ page }) => {
  await fixture(page, 1440);
  const requests = [];
  await page.route(/\/recordings\/\?.*entry_id=21/, (route) => {
    const num = Number(new URL(route.request().url()).searchParams.get('page'));
    requests.push(num);
    return route.fulfill({
      json: {
        count: 51,
        next: num < 2 ? 'next' : null,
        results: Array.from({ length: num === 1 ? 50 : 1 }, (_, i) => ({
          id: num * 100 + i, original_writing: '春雨', original_gloss: '第' + num + '页录音' + i,
          usage_dialect: { id: 3 }, visibility: true, status: 'published',
          pronunciation_id: 51, recording_type: 'word',
          entry_links: [{ entry_id: 21, is_current: true, role: 'primary', status: 'accepted' }],
        })),
      },
    });
  });
  await page.goto('/pages/search?detail=entry&detail_id=21');
  const content = page.locator('.pane-host .shell-scroll');
  await expect(content.locator('.entry-hero')).toBeVisible();
  const reveal = content.getByRole('button', { name: /^查看录音/u });
  await expect(content.getByTestId('load-more-recordings').or(reveal)).toBeVisible();
  if (await reveal.isVisible()) await reveal.click();
  await expect(content.getByText('第1页录音49')).toBeAttached();
  await content.evaluate((el) => { el.scrollTop = el.scrollHeight - el.clientHeight - 45; });
  await expect(content.getByText('第2页录音0')).toBeAttached();
  expect(requests).toEqual([1, 2]);
});

for (const width of [375, 840, 1440]) {
  test('annotates a matching whole word and keeps the search at ' + width, async ({ page }, testInfo) => {
    await fixture(page, width);
    await page.route('**/entries/character-readings/**', (route) => route.fulfill({
      json: Array.from('落大雨', (character) => ({ character, kind: 'han', entries: [] })),
    }));
    await page.goto('/pages/search');
    const search = page.getByRole('searchbox', { name: '写法、意思或读音' });
    await expect(page.getByRole('button', { name: /^切换方言范围/ })).toHaveCount(1);
    await page.getByRole('button', { name: '专业音系与筛选' }).click();
    const tools = page.getByRole('group', { name: '音系工具' });
    for (const label of ['按声韵调找字', '多字逐字注音', '两地口音对比']) {
      await expect(tools.getByRole('button', { name: label })).toHaveCount(1);
    }
    await page.getByRole('button', { name: '专业音系与筛选' }).click();
    await search.fill('落大雨');
    await search.press('Enter');
    const result = page.locator('.entry-result__content').first();
    await expect(result).toBeVisible();
    const dimensions = await result.evaluate((row) => ({
      width: row.clientWidth, content: row.scrollWidth, gloss: row.querySelector('.entry-result__body')?.clientWidth,
    }));
    expect(dimensions.content).toBeLessThanOrEqual(dimensions.width + 1);
    expect(dimensions.gloss).toBeGreaterThanOrEqual(dimensions.width - 2);
    await capture(page, testInfo, 'search-' + width);
    await page.locator('.search-annotate').click();
    await expect(page.locator('.character')).toHaveCount(3);
    if (width >= 640) {
      await expect(page.locator('.pane-host .lookup')).toBeVisible();
      await expect(search).toHaveValue('落大雨');
      await capture(page, testInfo, 'annotate-' + width);
    }
  });
}
