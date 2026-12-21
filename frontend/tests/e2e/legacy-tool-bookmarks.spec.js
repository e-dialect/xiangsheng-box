import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const dialect = '示例.当地';

async function station(page, key, enabled, persona = 'guest') {
  await installVisualFixture(page, { persona });
  await page.route('**/site-settings/product-profile', (route) => route.fulfill({
    json: {
      profile: {
        key, name: '测试站', local_tools_dialect: dialect, enabled_tools: enabled,
      },
    },
  }));
}

[['/pinyin', 'pinyin'], ['/PuxianExam', 'quiz']].forEach(([bookmark, tool]) => {
  test(`Hinghwa ${bookmark} bookmark opens only the configured tool`, async ({ page }) => {
    await station(page, 'pxm', [tool], tool === 'quiz' ? 'member' : 'guest');
    await page.goto(`${bookmark}?saved=discarded`);
    await expect(page.getByText('找不到这个页面', { exact: true })).toBeVisible();
    const materials = page.waitForRequest((request) => new URL(request.url()).pathname === '/local-tools/');
    await page.getByRole('button', { name: tool === 'pinyin' ? '打开本站拼音方案' : '打开本站地方题集' }).click();
    await expect(page).toHaveURL(/\/pages\/phonology\/filter\?/u);
    const current = new URL(page.url());
    expect([...current.searchParams.keys()].sort()).toEqual(['dialect', 'tool']);
    expect(current.searchParams.get('tool')).toBe(tool);
    expect(new URL((await materials).url()).searchParams.get('dialect')).toBe(dialect);
  });
});

[['general', ['pinyin']], ['pxm', []]].forEach(([key, enabled]) => {
  test(`old tool stays on recovery page for ${key} without a matching station tool`, async ({ page }) => {
    await station(page, key, enabled);
    await page.goto('/pinyin');
    await expect(page.getByText('找不到这个页面', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '查找词条' })).toBeVisible();
    await expect(page.getByRole('button', { name: '打开本站拼音方案' })).toHaveCount(0);
  });
});

const findWord = (page) => page.getByRole('button', { name: '查找对应的公开词条' });

['/words/65', '/pages/words/details?id=65'].forEach((bookmark) => {
  test(`old bookmark ${bookmark} uses only its public entry mapping on demand`, async ({ page }) => {
    await station(page, 'pxm', [], 'member');
    const requests = [];
    await page.route('**/entries/from-hinghwa/**', (route) => {
      requests.push(route.request());
      return route.fulfill({ json: { id: 21 } });
    });
    await page.goto(bookmark);
    await expect(findWord(page)).toBeVisible();
    expect(requests).toHaveLength(0);
    await findWord(page).click();
    await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/u);
    await expect(page.getByRole('group', { name: '落大雨 loh dua ho', exact: true })
      .first()).toBeVisible();
    expect(requests).toHaveLength(1);
    expect(new URL(requests[0].url()).pathname).toBe('/entries/from-hinghwa/65/');
    expect(requests[0].headers().authorization).toBeUndefined();
    expect(requests[0].headers()['x-visitor-id']).toBeUndefined();
  });
});

test('unavailable or ambiguous targets stay on recovery without opening a guessed entry', async ({ page }) => {
  await station(page, 'pxm', []);
  let calls = 0;
  await page.route('**/entries/from-hinghwa/**', (route) => {
    calls += 1;
    return route.fulfill(calls === 1
      ? { status: 404, json: {} }
      : { json: [{ id: 21 }, { id: 23 }] });
  });
  await page.goto('/words/65');
  const checkUnavailable = async (count) => {
    await findWord(page).click();
    await expect(page.getByText(/暂时找不到对应的公开词条/)).toBeVisible();
    expect(calls).toBe(count);
  };
  await checkUnavailable(1);
  await checkUnavailable(2);
  await page.getByRole('button', { name: '查找词条', exact: true }).click();
  await expect(page).toHaveURL(/\/pages\/search$/u);
});

test('station explains retired pages and leaves unrelated paths alone', async ({ page }) => {
  await station(page, 'pxm', []);
  await page.goto('/articles/7');
  await expect(page.getByText('旧版文章链接暂未接入。')).toBeVisible();
  await page.goto('/music');
  await expect(page.getByText('本站已停止提供旧版音乐。')).toBeVisible();
  await page.goto('/words/Create');
  await expect(page.getByText('找不到这个页面', { exact: true })).toBeVisible();
  await expect(findWord(page)).toHaveCount(0);
});

test('general station keeps its normal recovery links for a historical word', async ({ page }) => {
  await station(page, 'general', []);
  await page.goto('/words/65');
  await expect(page.getByText('找不到这个页面', { exact: true })).toBeVisible();
  await expect(findWord(page)).toHaveCount(0);
});

test('a delayed mapping cannot take the reader away from search', async ({ page }) => {
  await station(page, 'pxm', []);
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const endpoint = '**/entries/from-hinghwa/65/';
  await page.route(endpoint, async (route) => {
    await gate;
    await route.fulfill({ json: { id: 21 } });
  });
  await page.goto('/words/65');
  const started = page.waitForRequest(endpoint);
  const finished = page.waitForResponse(endpoint);
  try {
    await findWord(page).click();
    await started;
    await page.getByRole('button', { name: '查找词条', exact: true }).click();
    await expect(page).toHaveURL(/\/pages\/search$/u);
  } finally {
    release();
  }
  await (await finished).finished();
  await expect(page.getByRole('searchbox', { name: '写法、意思或读音' })).toBeVisible();
  await expect(page).toHaveURL(/\/pages\/search$/u);
});
