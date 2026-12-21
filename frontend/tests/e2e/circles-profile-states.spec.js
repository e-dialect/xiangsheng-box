import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const circle = {
  id: 4,
  name: '莆仙方言圈',
  description: '一起听、录和核对莆仙方言乡音。',
  dialect: { id: 2, name: '莆仙方言' },
  is_member: false,
  member_count: 18,
  recording_count: 3,
};

const entry = {
  id: 21,
  display_writing: '行',
  summary: '走；步行',
  pronunciation_variants: [{ surface_romanization: 'giang' }],
};

const recording = {
  id: 11,
  audio_url: 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEA',
  original_gloss: '走路',
  recording_type: 'word',
  usage_dialect: { id: 2, name: '莆仙方言' },
  entry_links: [{ id: 31, role: 'primary', entry }],
};

const publicProfile = {
  user: {
    id: 9,
    avatar: '',
    nickname: '阿荔',
    username: 'field_li',
    primary_dialect: { id: 2, name: '莆仙方言' },
    follower_count: 12,
    following_count: 5,
    is_following: false,
  },
  contribution: { recordings: 3, entries: 2, senses: 0 },
};

async function routeBackgroundRequests(page) {
  await installVisualFixture(page);
  await page.route('**/product-events/', async (route) => {
    await route.fulfill({ status: 202, json: { accepted: 1 } });
  });
}

async function expectLoadingBeforeResponse(page, path, label, responseGate) {
  try {
    await page.goto(path, { waitUntil: 'domcontentloaded' });
    await expect(page.getByText(label)).toBeVisible();
  } finally {
    responseGate.resolve();
  }
}

test('circle directory leads from context and search into a real circle', async ({ page }) => {
  await routeBackgroundRequests(page);
  await page.route(/\/circles\/(?:\?.*)?$/, async (route) => {
    await route.fulfill({ json: { count: 1, results: [circle] } });
  });
  await page.route('**/circles/4/', async (route) => {
    await route.fulfill({ json: circle });
  });
  await page.route(/\/circles\/4\/recordings\/(?:\?.*)?$/, async (route) => {
    await route.fulfill({ json: { count: 1, results: [recording] } });
  });

  await page.goto('/pages/circles/index?view=all');

  const search = page.locator('.search-panel');
  const results = page.locator('[data-circle-state="results"]');
  const query = search.getByRole('searchbox', { name: '搜索地区或方言' });
  await expect(results.getByText('全部方言圈', { exact: true })).toBeVisible();
  await expect(results.getByText('莆仙方言圈', { exact: true })).toBeVisible();
  expect((await search.boundingBox()).y).toBeLessThan((await results.boundingBox()).y);

  const searched = page.waitForRequest((request) => {
    const { pathname, searchParams } = new URL(request.url());
    return pathname === '/circles/' && searchParams.get('search') === '莆仙';
  });
  await query.fill('莆仙');
  await search.getByRole('button', { name: '搜索', exact: true }).click();
  await searched;
  await expect(results.getByText('搜索结果', { exact: true })).toBeVisible();
  await results.getByRole('button', { name: '查看圈子：莆仙方言圈', exact: true }).press('Enter');
  await expect(page).toHaveURL(/\/pages\/circles\/details\?id=4$/);
  await expect(page.getByText('圈内录音')).toBeVisible();
  await expect(page.getByText('走路', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '录一段', exact: true })).toHaveCount(1);
});

test('circle directory exposes loading, failure, and empty next steps', async ({ page }) => {
  await routeBackgroundRequests(page);
  const responseGate = Promise.withResolvers();
  let requests = 0;
  await page.route(/\/circles\/(?:\?.*)?$/, async (route) => {
    requests += 1;
    if (requests === 1) {
      await responseGate.promise;
      await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
      return;
    }
    await route.fulfill({ json: { count: 0, results: [] } });
  });

  await expectLoadingBeforeResponse(page, '/pages/circles/index?view=all', '正在加载方言圈…', responseGate);
  await expect(page.getByRole('button', { name: '重新加载' })).toBeVisible();
  await page.getByRole('button', { name: '重新加载' }).click();
  await expect(page.getByText('还没有匹配的方言圈')).toBeVisible();
  await expect(page.getByRole('button', { name: '去听乡音' })).toBeVisible();
});

test('circle detail keeps its context when recordings alone fail', async ({ page }) => {
  await routeBackgroundRequests(page);
  const responseGate = Promise.withResolvers();
  let recordingRequests = 0;
  await page.route('**/circles/4/', async (route) => {
    await responseGate.promise;
    await route.fulfill({ json: circle });
  });
  await page.route(/\/circles\/4\/recordings\/(?:\?.*)?$/, async (route) => {
    recordingRequests += 1;
    if (recordingRequests === 1) {
      await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
      return;
    }
    await route.fulfill({ json: { count: 0, results: [] } });
  });

  await expectLoadingBeforeResponse(page, '/pages/circles/details?id=4', '正在进入方言圈…', responseGate);
  await expect(page.getByText('莆仙方言', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '重新获取录音' })).toBeVisible();
  await page.getByRole('button', { name: '重新获取录音' }).click();
  await expect(page.getByText('圈里还没有公开录音')).toBeVisible();
  await expect(page.getByRole('button', { name: '录第一段' })).toHaveCount(1);
});

test('public profile moves from recoverable error to an accessible contribution view', async ({ page }) => {
  await routeBackgroundRequests(page);
  const responseGate = Promise.withResolvers();
  let requests = 0;
  await page.route(/\/users\/9\/?(?:\?.*)?$/, async (route) => {
    requests += 1;
    if (requests === 1) {
      await responseGate.promise;
      await route.fulfill({ status: 503, json: { detail: 'unavailable' } });
      return;
    }
    await route.fulfill({ json: publicProfile });
  });

  await page.route('**/entries/public-contributions/?*', async (route) => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get('creator_id')).toBe('9');
    await route.fulfill({
      json: {
        count: 1, next: null, previous: null, results: [entry],
      },
    });
  });
  await expectLoadingBeforeResponse(page, '/pages/users/details?id=9', '正在读取用户档案…', responseGate);
  await expect(page.getByRole('button', { name: '重新加载' })).toBeVisible();
  await page.getByRole('button', { name: '重新加载' }).click();
  await expect(page.getByText('阿荔', { exact: true }).last()).toBeVisible();
  await expect(page.locator('.avatar--fallback')).toHaveText('阿');
  await expect(page.getByRole('tab', { name: '录音 3', selected: true })).toBeVisible();

  await page.getByRole('tab', { name: '词条' }).press('Enter');
  await expect(page.getByRole('tab', { name: '词条', selected: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '查看词条：行' })).toBeVisible();

  await page.getByRole('tab', { name: '义项 0' }).click();
  await expect(page.getByText('还没有公开义项', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '先去听乡音' })).toBeVisible();
});

test('PXM listening directory shares all five circles and keeps the selected circle on reload', async ({ page }) => {
  await routeBackgroundRequests(page);
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'share', {
      value: async ({ url }) => { window.sharedCircleUrl = url; },
    });
    Object.defineProperty(navigator, 'canShare', { value: () => true });
  });
  const divisions = ['洋面', '山海', '仙溪', '北山', '下路'].map((name, index) => ({
    ...circle,
    // Different identifiers ensure read navigation never substitutes a dialect ID.
    id: 100 + index,
    name: name + '大片',
    dialect: { id: 200 + index, name: name + '大片', qualified_code: '闽.莆仙.' + name },
  }));
  const root = {
    ...circle,
    dialect: { ...circle.dialect, qualified_code: '闽.莆仙' },
  };
  const navigation = {
    root_id: root.id,
    divisions: divisions.map(({ id, name }) => ({ id, name })),
  };
  await page.route(/\/site-settings\/product-profile(?:\/pxm)?$/, (route) => route.fulfill({
    json: {
      profile: {
        key: 'pxm', name: '兴化语记', default_dialect: '闽.莆仙', version: 1,
      },
    },
  }));
  await page.route(/\/circles\/(?:\?.*)?$/, (route) => {
    const params = new URL(route.request().url()).searchParams;
    const rows = params.get('station_root') === 'true' ? [root] : divisions;
    return route.fulfill({ json: { count: rows.length, results: rows } });
  });
  await page.route(/\/circles\/\d+\/$/, (route) => {
    const id = Number(new URL(route.request().url()).pathname.split('/').at(-2));
    const selected = [root, ...divisions].find((item) => item.id === id);
    return route.fulfill(selected
      ? { json: { ...selected, navigation } }
      : { status: 404, json: { detail: '未找到方言圈' } });
  });
  await page.route(/\/circles\/\d+\/recordings\/(?:\?.*)?$/, (route) => route.fulfill({
    json: { count: 1, results: [recording] },
  }));

  await page.goto('/');
  await expect(page).toHaveTitle('兴化语记');
  await page.getByRole('tab', { name: '方言圈' }).click();
  const cards = page.locator('.stream .circle:visible');
  await expect(cards).toHaveCount(5);
  for (const row of divisions) await expect(cards.getByText(row.name)).toBeVisible();
  await page.getByRole('button', { name: /分享 · 方言圈广场/ }).click();
  await expect.poll(() => page.evaluate(() => window.sharedCircleUrl)).toContain('/pages/circles/index?view=all');

  const sharedDirectory = await page.evaluate(() => window.sharedCircleUrl);
  await page.goto(sharedDirectory);
  const rows = page.locator('[data-circle-state="results"]');
  for (const row of divisions) await expect(rows.getByText(row.name, { exact: true })).toBeVisible();
  await rows.getByRole('button', { name: '查看圈子：洋面大片', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/circles\/details\?id=100$/);
  const region = page.getByRole('group', { name: '切换方言圈' });
  await expect(region.getByRole('button', { name: '全部', exact: true })).toBeVisible();
  await region.getByRole('button', { name: '北山', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/circles\/details\?id=103$/);
  await page.reload();
  await expect(region.getByRole('button', { name: '北山', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await region.getByRole('button', { name: '全部', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/circles\/details\?id=4$/);
  await expect(page.getByText('走路', { exact: true })).toBeVisible();
});
