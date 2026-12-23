import { expect, test } from '@playwright/test';
import kinshipFixture from '../fixtures/kinship';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const height = 844;
const searchLabel = '写法、意思或读音';
const reading = '落大雨';
const official = { id: 86, title: '示例节令集盒', concept_count: 1 };
const kinship = {
  id: 87, title: '亲属关系', concept_count: 1, presentation: { kind: 'kinship', dialect: 'sample' },
};

async function expectNavigation(page, wide, active) {
  const navigation = page.getByRole('navigation', { name: '主要入口' });
  await expect(navigation).toHaveCount(1);
  await expect(navigation).toHaveClass(wide ? /\brail\b/u : /\bhome-tab-bar\b/u);
  await expect(navigation.getByRole('button', { name: active, exact: true })).toBeInViewport();
  await expect(navigation.getByRole('button', { name: active, exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(page.locator(wide ? '.home-tab-bar:visible' : '.rail:visible')).toHaveCount(0);
}

async function expectSideBySide(page, width) {
  const master = page.locator('.split__master:visible');
  const detail = page.locator('.split__detail:visible');
  await expect(master).toBeVisible();
  await expect(detail).toBeVisible();
  const left = await master.boundingBox();
  const right = await detail.boundingBox();
  expect(left.x + left.width).toBeLessThanOrEqual(right.x);
  expect(right.x + right.width).toBeLessThanOrEqual(width + 1);
  if (width === 1440) {
    expect(left.width).toBeGreaterThanOrEqual(440);
    expect(right.width).toBeGreaterThan(left.width);
  }
}

async function capture(page, testInfo, name) {
  const path = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await testInfo.attach(name, { path, contentType: 'image/png' });
}

test('search switches from the bottom bar to the rail exactly at 640 CSS pixels', async ({ page }) => {
  await page.setViewportSize({ width: 390, height });
  await installVisualFixture(page);
  await page.goto('/pages/search');

  /* eslint-disable no-restricted-syntax, no-await-in-loop -- Resize the same page in order. */
  for (const width of [390, 430, 639, 640, 712, 899, 900, 1199, 1200, 1440, 1600]) {
    await test.step(`${width}px`, async () => {
      const wide = width >= 640;
      await page.setViewportSize({ width, height });
      await expectNavigation(page, wide, '查词条');
      await expect(page.getByRole('searchbox', { name: searchLabel })).toBeInViewport();
      if (wide) {
        await expectSideBySide(page, width);
        const rail = await page.locator('.rail:visible').boundingBox();
        const bands = [[1600, 196], [1200, 188], [900, 76], [640, 60]];
        expect(rail.width).toBe(bands.find(([min]) => width >= min)[1]);
      } else {
        await expect(page.locator('.split__detail:visible')).toHaveCount(0);
        const bottomBar = await page.locator('.home-tab-bar').boundingBox();
        expect(Math.abs(bottomBar.y + bottomBar.height - height)).toBeLessThanOrEqual(1);
      }
      expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    });
  }
  /* eslint-enable no-restricted-syntax, no-await-in-loop */
});

[712, 1440].forEach((width) => {
  test(`official collection and calculator leave search visible at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height });
    await installVisualFixture(page);
    await page.route('**/site-settings/product-profile', (route) => route.fulfill({
      json: { profile: { key: 'general', name: '测试站', enabled_tools: ['kinship'] } },
    }));
    await page.route(/\/lexicon\/topics\/\?/u, (route) => route.fulfill({
      json: { results: [official, kinship] },
    }));
    await page.route('**/lexicon/topics/86/**', (route) => route.fulfill({
      json: { topic: official, results: [{ id: 1, label: '大雨' }] },
    }));
    await page.route('**/lexicon/topics/87/**', (route) => route.fulfill({
      json: { topic: kinship, results: [] },
    }));
    await page.route('**/local-tools/**', (route) => route.fulfill({
      json: {
        dialect: { name: '示例方言', qualified_code: 'sample' },
        packs: { kinship: { official_topic: { id: kinship.id }, content: kinshipFixture() } },
      },
    }));
    await page.goto('/pages/search');
    const master = page.locator('.split__master:visible');
    const detail = page.locator('.split__detail .pane-host');
    await master.getByRole('button', { name: /^示例节令集盒/u }).click();
    await expect(detail.locator('.collection-box')).toContainText(official.title);
    await expectSideBySide(page, width);
    await expectNavigation(page, true, '查词条');
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await capture(page, testInfo, `collection-${width}`);

    await master.getByRole('button', { name: '亲属称谓计算器', exact: true }).click();
    const calculator = detail.locator('.kinship');
    await calculator.getByRole('button', { name: '父亲', exact: true }).click();
    await expect(calculator.locator('.kinship-reverse')).toContainText('女儿');
    await expectSideBySide(page, width);
    await expectNavigation(page, true, '查词条');
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await capture(page, testInfo, `kinship-${width}`);
  });

  test(`tools opened by URL have one active rail at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await installVisualFixture(page, { persona: 'member' });
    const tools = [
      { path: '/pages/concepts/index', title: '查各地说法' },
      { path: '/pages/concepts/atlas', title: '地区总览' },
      { path: '/pages/phonology/voice-lookup', title: '听音查字词' },
      { path: '/pages/exams/index', title: '方言水平自测' },
      { path: '/pages/curation/index', title: '整理工作台', active: '我的账户' },
    ];
    /* eslint-disable no-restricted-syntax, no-await-in-loop -- Deep links share the page. */
    for (const { path, title, active = '查词条' } of tools) {
      await test.step(path, async () => {
        await page.goto(path);
        await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
        await expectNavigation(page, true, active);
        const nav = await page.locator('.rail:visible').boundingBox();
        expect(nav.width).toBe(width === 712 ? 60 : 188);
        const titleBox = await page.getByRole('heading', { name: title, exact: true }).boundingBox();
        expect(titleBox.x).toBeGreaterThanOrEqual(nav.x + nav.width);
        expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
      });
    }
    /* eslint-enable no-restricted-syntax, no-await-in-loop */
  });
});

// The compact header is plain text. In the reading stage only the base
// characters form the headword, with a separate pronunciation above each.
async function expectHeadword(title) {
  await expect(title).toBeVisible();
  await expect.poll(() => title.evaluate((element) => {
    const chars = element.querySelectorAll('.ruby-char, .headword__writing');
    return chars.length
      ? Array.from(chars, (node) => node.textContent.trim()).join('')
      : element.textContent.trim();
  })).toBe(reading);
}

test('an entry opened from search survives unfolding and folding and returns to the same results', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height });
  await installVisualFixture(page);
  await page.goto('/pages/search');
  const search = page.getByRole('searchbox', { name: searchLabel });
  const result = page.getByRole('link', { name: `查看词条：${reading}`, exact: true });
  await search.fill(reading);
  await search.press('Enter');
  await result.click();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21(?:&|$)/u);
  await expectHeadword(page.locator('.entry-hero__title:visible'));
  await expectNavigation(page, false, '查词条');

  await page.setViewportSize({ width: 712, height });
  const detail = page.locator('.split__detail .entry-hero__title');
  await expectHeadword(detail);
  await expect(detail).toBeVisible();
  await expectSideBySide(page, 712);
  await expectNavigation(page, true, '查词条');
  await expect(search).toHaveValue(reading);
  await expect(result).toBeVisible();
  await capture(page, testInfo, 'entry-unfolded');

  await page.setViewportSize({ width: 390, height });
  await expectNavigation(page, false, '查词条');
  await expect(detail).toBeVisible();
  await expectHeadword(detail);
  await expect(result).toBeHidden();
  const back = page.locator('.split__detail').getByRole('button', { name: /^返回(?:列表)?$/u });
  await expect(back).toBeInViewport();
  await capture(page, testInfo, 'entry-folded');
  await back.click();
  await expect(detail).toBeHidden();
  await expect(search).toHaveValue(reading);
  await expect(result).toBeVisible();
});

test('keyboard modifiers can open a public tool separately while an ordinary click docks it', async ({ page }) => {
  await page.setViewportSize({ width: 712, height });
  await installVisualFixture(page);
  await page.goto('/pages/search');
  const link = page.locator('.split__master').getByRole('button', { name: '各地说法', exact: true });
  const opened = [];
  await page.exposeFunction('captureNewTab', (...args) => opened.push(args));
  await page.evaluate(() => { window.open = window.captureNewTab; });
  await link.click({ modifiers: ['ControlOrMeta'] });
  await expect.poll(() => opened.length).toBe(1);
  expect(new URL(opened[0][0]).pathname).toBe('/pages/concepts/index');
  expect(opened[0].slice(1)).toEqual(['_blank', 'noopener,noreferrer']);
  await expect(page).toHaveURL(/\/pages\/search$/u);
  await link.click();
  await expect(page.locator('.split__detail').getByRole('heading', { name: '查各地说法' })).toBeVisible();
  await expectSideBySide(page, 712);
});

test('an accent quiz deep link keeps the same tool instance through unfolding', async ({ page }) => {
  await page.setViewportSize({ width: 390, height });
  await installVisualFixture(page);
  await page.goto('/pages/phonology/accents?tab=quiz');
  const tool = page.locator('.accent-page:visible');
  await expect(tool).toBeVisible();
  const original = await tool.elementHandle();
  await page.setViewportSize({ width: 712, height });
  await expectNavigation(page, true, '查词条');
  await expect(page).toHaveURL(/\/pages\/phonology\/accents\?tab=quiz$/u);
  expect(await original.evaluate((node) => node.isConnected)).toBe(true);
  await page.setViewportSize({ width: 390, height });
  await expectNavigation(page, false, '查词条');
  expect(await original.evaluate((node) => node.isConnected)).toBe(true);
});

test('returning from a match keeps the text and remaining matches in the lookup pane', async ({ page }) => {
  await page.setViewportSize({ width: 712, height });
  await installVisualFixture(page);
  let lookups = 0;
  await page.route('**/heritage/translate/**', (route) => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: { text_lookup: true } });
    lookups += 1;
    const body = route.request().postDataJSON();
    const segments = [reading, '示例'].map((text, index) => ({
      text,
      matches: [{
        id: 21 + index, kind: 'entry', summary: `匹配${index + 1}`, readings: [], recordings: [],
      }],
    }));
    return route.fulfill({
      json: {
        ...body, status: 'exact', segments, transcribed: false,
      },
    });
  });
  await page.goto('/pages/search?detail=voiceLookup');
  const lookup = page.locator('.split__detail .translate-page');
  const input = lookup.getByRole('textbox', { name: '输入汉字' });
  await input.fill(`${reading}示例`);
  await lookup.getByRole('button', { name: '查读音', exact: true }).click();
  const matches = lookup.getByRole('button', { name: '词条详情', exact: true });
  await expect(matches).toHaveCount(2);
  await matches.first().click();
  await expectHeadword(page.locator('.split__detail .entry-hero__title'));
  await expect(lookup).toBeHidden();
  expect(decodeURIComponent(page.url())).not.toContain(reading);
  await page.goBack();
  await expect(input).toHaveValue(`${reading}示例`);
  await expect(matches.last()).toBeVisible();
  expect(lookups).toBe(1);
});

test('各地说法 keeps the current search and matches after reading a concept', async ({ page }) => {
  await page.setViewportSize({ width: 712, height });
  await installVisualFixture(page);
  let searches = 0;
  await page.route(/\/lexicon\/concepts\/\?/u, (route) => {
    searches += 1;
    return route.fulfill({
      json: { results: [{ id: 1, label: '大雨' }, { id: 2, label: '小雨' }], next: null },
    });
  });
  await page.goto('/pages/search');
  await page.locator('.split__master').getByRole('button', { name: '各地说法', exact: true }).click();
  const browser = page.locator('.split__detail .lexicon-browser');
  const query = browser.getByRole('searchbox', { name: '想查什么说法' });
  await query.fill('雨');
  await browser.getByRole('button', { name: '查找', exact: true }).click();
  await browser.getByRole('button', { name: '大雨', exact: true }).click();
  await expect(page.locator('.split__detail .concept-title')).toHaveText('大雨');
  await page.goBack();
  await expect(query).toHaveValue('雨');
  await expect(browser.getByRole('button', { name: '小雨', exact: true })).toBeVisible();
  expect(searches).toBe(1);
});
