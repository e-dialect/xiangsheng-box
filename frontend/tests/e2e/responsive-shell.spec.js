import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const enabledCapabilities = {
  listen_feed: true,
  entry_search: true,
  recording: true,
  usage_attestation: true,
  curation_workbench: true,
  wechat_auth: true,
};

const strictConsole = process.env.RESPONSIVE_CONSOLE_STRICT === '1';

const viewports = [
  { name: 'mobile portrait', width: 390, height: 844 },
  { name: 'mobile landscape', width: 844, height: 390 },
  { name: 'compact split view', width: 660, height: 840 },
  { name: 'foldable open', width: 840, height: 960 },
  {
    name: 'foldable dark', width: 840, height: 960, theme: 'dark',
  },
  { name: 'tablet portrait', width: 768, height: 1024 },
  { name: 'desktop', width: 1440, height: 900 },
  {
    name: 'desktop dark', width: 1440, height: 900, theme: 'dark',
  },
];

async function routeStableShellData(page, theme = 'light', useCatalog = false) {
  await installVisualFixture(page, { theme });
  await page.route('**/site-settings/capabilities', (route) => route.fulfill({
    json: { capabilities: enabledCapabilities },
  }));
  await page.route('**/recordings/**', (route) => route.fulfill({
    json: {
      count: 0, next: null, previous: null, results: [],
    },
  }));
  await page.route(/\/entries\/(?:\?.*)?$/, (route) => route.fulfill({
    json: {
      count: 0, next: null, previous: null, results: [],
    },
  }));
  if (!useCatalog) {
    await page.route('**/dialects/**', (route) => route.fulfill({
      json: { count: 0, results: [] },
    }));
  }
  await page.route('**/product-events/', (route) => route.fulfill({
    status: 202,
    json: { accepted: 1 },
  }));
  await page.route('**/users/theme/events/', (route) => route.fulfill({
    status: 202,
    json: { accepted: 1 },
  }));
}

async function shellGeometry(page, selector) {
  return page.locator(selector).evaluate((element) => {
    const box = element.getBoundingClientRect();
    return {
      left: box.left,
      right: box.right,
      width: box.width,
      documentScrollWidth: document.documentElement.scrollWidth,
      viewportWidth: window.innerWidth,
      rootFontSize: Number.parseFloat(getComputedStyle(document.documentElement).fontSize),
    };
  });
}

async function checkShell(page, viewport, selector) {
  const split = viewport.width >= 640;
  const standalone = selector === '.page-shell';
  const frame = standalone ? '.page-shell' : '.split';
  const nav = page.getByRole('navigation', { name: '主要入口' });
  await expect(nav).toHaveClass(split ? /\brail\b/ : /home-tab-bar/);
  await expect(nav).toBeInViewport({ ratio: 1 });
  await Promise.all(['听乡音', '查词条', '录语料', '我的账户'].map((name) => (
    expect(nav.getByRole('button', { name, exact: true })).toBeInViewport({ ratio: 1 })
  )));
  await expect(page.locator(frame)).toHaveClass(new RegExp(`theme-${viewport.theme || 'light'}`));
  const geometry = await shellGeometry(page, frame);
  expect(geometry.documentScrollWidth).toBeLessThanOrEqual(geometry.viewportWidth + 2);
  expect(Math.abs(geometry.left)).toBeLessThan(2);
  expect(Math.abs(geometry.right - viewport.width)).toBeLessThan(2);
  const navigation = await nav.boundingBox();
  if (!split) {
    const single = await shellGeometry(page, standalone ? '.shell-content' : selector);
    expect(Math.abs(single.width - Math.min(viewport.width, 640))).toBeLessThan(2);
    expect(Math.abs(single.left - (viewport.width - single.width) / 2)).toBeLessThan(2);
    expect(Math.abs(navigation.y + navigation.height - viewport.height)).toBeLessThan(2);
    await expect(page.locator('.split__detail')).toHaveCount(0);
  } else if (standalone) {
    const login = await shellGeometry(page, '.shell-content');
    const available = viewport.width - navigation.width;
    expect(login.left).toBeGreaterThanOrEqual(navigation.width - 1);
    expect(Math.abs(login.width - Math.min(available, 880))).toBeLessThan(2);
    expect(Math.abs(login.left - navigation.width - (available - login.width) / 2)).toBeLessThan(2);
  } else {
    const master = await shellGeometry(page, '.split__master');
    const detail = await shellGeometry(page, '.split__detail');
    const content = await shellGeometry(page, selector);
    expect(Math.abs(master.left - navigation.width)).toBeLessThan(2);
    expect(Math.abs(content.width - master.width)).toBeLessThan(2);
    expect(master.width).toBeGreaterThanOrEqual(270);
    expect(detail.left).toBeGreaterThan(master.right);
    expect(detail.width).toBeGreaterThan(master.width);
    expect(Math.abs(detail.right - viewport.width)).toBeLessThan(2);
    await expect(page.locator('.split__welcome .welcome__title')).toBeInViewport();
  }
  return geometry;
}

viewports.forEach((viewport) => {
  test(`${viewport.name} keeps the three page shells usable`, async ({ page }, testInfo) => {
    const consoleNoise = [];
    const pageErrors = [];
    page.on('console', (message) => {
      if (['warning', 'error'].includes(message.type())) {
        consoleNoise.push(`${message.type()}: ${message.text()}`);
      }
    });
    page.on('pageerror', (error) => pageErrors.push(error.message));

    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await routeStableShellData(page, viewport.theme);

    await page.goto('/');
    await expect(page.locator('[data-feed-state="empty"]')).toBeVisible();
    const homeGeometry = await checkShell(page, viewport, '.home-page');
    if (viewport.width >= 600) {
      expect(homeGeometry.rootFontSize).toBeLessThanOrEqual(viewport.height <= 500 ? 20.1 : 24.1);
    }

    if (viewport.height <= 500) {
      const landscape = await page.evaluate(() => {
        const feed = document.querySelector('.recording-feed').getBoundingClientRect();
        const state = document.querySelector('[data-feed-state="empty"]').getBoundingClientRect();
        const bottom = Math.min(window.innerHeight, feed.bottom);
        return {
          feedHeight: feed.height,
          stateHeight: state.height,
          visibleStateHeight: Math.min(state.bottom, bottom) - Math.max(state.top, feed.top),
          stateBottom: state.bottom,
          bottom,
        };
      });
      expect(landscape.feedHeight).toBeGreaterThanOrEqual(250);
      expect(landscape.stateHeight).toBeGreaterThanOrEqual(138);
      expect(landscape.visibleStateHeight).toBeGreaterThanOrEqual(landscape.stateHeight - 2);
      expect(landscape.stateBottom).toBeLessThanOrEqual(landscape.bottom + 2);
    }

    await testInfo.attach(`listen-${viewport.width}x${viewport.height}-${viewport.theme || 'light'}`, {
      body: await page.screenshot(),
      contentType: 'image/png',
    });

    await page.goto('/pages/search');
    await expect(page.locator('.app-shell')).toBeVisible();
    await checkShell(page, viewport, '.app-shell');
    await expect(page.locator('.entry-search__bar')).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('searchbox', { name: '写法、意思或读音' })).toBeInViewport();

    await page.goto('/pages/login/login');
    await expect(page.locator('.page-shell')).toBeVisible();
    await checkShell(page, viewport, '.page-shell');

    expect(pageErrors).toEqual([]);
    if (strictConsole) {
      expect(consoleNoise).toEqual([]);
    }
  });
});

test('landscape scope actions occupy separate rows', async ({ page }) => {
  await page.setViewportSize({ width: 844, height: 390 });
  await routeStableShellData(page);
  await page.goto('/');
  await page.getByRole('button', { name: '关注动态' }).click();
  const prompt = page.locator('[data-feed-state="scope"]:visible');
  const login = prompt.getByRole('button', { name: '去登录' });
  const listenAll = prompt.getByRole('button', { name: '先听全部' });
  await expect(login).toBeInViewport({ ratio: 1 });
  await expect(listenAll).toBeInViewport({ ratio: 1 });
  const first = await login.boundingBox();
  expect((await listenAll.boundingBox()).y).toBeGreaterThanOrEqual(first.y + first.height - 1);
  await listenAll.click();
  await expect(prompt).toHaveCount(0);
  await expect(page.getByRole('button', { name: '关注动态' })).toHaveAttribute('aria-pressed', 'false');
  await expect(page.getByRole('tab', { name: '推荐乡音' })).toHaveAttribute('aria-selected', 'true');
});

test('landscape keeps the station, phonology tools and listening area reachable with a rail', async ({ page }) => {
  await page.setViewportSize({ width: 844, height: 390 });
  await routeStableShellData(page, 'light', true);
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasReadingScheme: true },
  }));
  let sections = ['tools', 'entries'];
  await page.route('**/site-settings/product-profile', (route) => route.fulfill({
    json: {
      profile: {
        key: 'pxm',
        name: '兴化语记',
        default_dialect: '闽.莆仙',
        home_sections: sections,
        enabled_tools: ['pinyin'],
        local_tools_dialect: '闽.莆仙',
        featured: [],
      },
      switch_targets: [{
        key: 'box', name: '示例站', origin: 'https://box.test.example.invalid',
      }],
    },
  }));

  const navigation = page.getByRole('navigation', { name: '主要入口' });
  const tools = page.getByRole('group', { name: '查词工具' });
  const station = page.getByRole('button', { name: '切换站点', exact: true });
  const feed = page.locator('.recording-feed');
  await page.goto('/');
  await expect(page.getByRole('button', { name: '分享 · 兴化语记' })).toBeVisible();
  await expect(feed).toBeVisible();
  const before = await feed.boundingBox();
  expect(before.height, 'landscape listening area before opening the tools').toBeGreaterThanOrEqual(250);
  await expect(navigation).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('button', { name: '拼音方案', exact: true })).toHaveCount(0);

  await page.getByRole('button', { name: '查找词条' }).click();
  await expect(station).toBeVisible();
  await expect(tools).toBeVisible();
  await page.getByRole('button', { name: '专业音系与筛选' }).click();
  await page.getByRole('group', { name: '音系工具' }).getByRole('button', { name: '按声韵调找字' }).click();
  await expect(page).toHaveURL((url) => url.pathname === '/pages/search'
    && url.searchParams.get('detail') === 'sounds'
    && url.searchParams.get('detail_tool') === 'sounds'
    && url.searchParams.get('detail_dialect') === '闽.莆仙');
  await expect(page.locator('.split__master .entry-search__bar')).toBeVisible();
  await page.getByRole('button', { name: '拼音方案', exact: true }).click();
  await expect(page.getByRole('heading', { name: '拼音方案' })).toBeVisible();
  await expect(page.getByText('示例拼音指南', { exact: true })).toBeVisible();
  await expect(page.locator('.tools-panel').getByRole('listitem').first()).toBeVisible();

  sections = ['entries', 'recordings', 'collections'];
  await page.goto('/');
  await expect(page.getByRole('button', { name: '分享 · 兴化语记' })).toBeVisible();
  await expect(navigation).toBeInViewport({ ratio: 1 });
  await expect(feed).toBeVisible();
  expect((await feed.boundingBox()).height).toBeGreaterThanOrEqual(250);
  await navigation.getByRole('button', { name: '查词条' }).press('Enter');
  await expect(tools).toBeVisible();
  await station.click();
  await expect(page.getByText('示例站', { exact: true })).toBeVisible();
});
