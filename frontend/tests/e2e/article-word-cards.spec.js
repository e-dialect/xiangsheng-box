import { test, expect } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`article word preview, playback, and withdrawal in ${theme}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme });
    await page.addInitScript(() => {
      window.played = [];
      window.Audio = class extends EventTarget {
        constructor(src) { super(); this.src = src; }

        play() { window.played.push(this.src); return Promise.resolve(); }

        pause() { this.paused = true; }
      };
    });
    await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
      json: { hasArticleRead: true, hasCommentRead: true },
    }));
    await page.route('**/heritage/articles/7/', (route) => route.fulfill({
      json: {
        id: 7, title: '合成测试文章', content: '听一听#样词[entry:21]。再读#无声词[entry:22]。\n#概念:四季', visible: true, published: '2026-11-01',
      },
    }));
    const batches = [];
    await page.route('**/heritage/article-words/playable/**', (route) => {
      batches.push(new URL(route.request().url()).searchParams.get('ids'));
      return route.fulfill({ json: { ids: [21] } });
    });
    const link = { role: 'primary', status: 'accepted', is_current: true };
    const entry = {
      id: 21,
      visibility: true,
      status: 'reviewed',
      display_writing: '样词',
      summary: '用于词卡测试。',
      public_recordings: [{ id: 11, entry_links: [{ ...link, entry_id: 21 }] }],
    };
    await page.route('**/heritage/article-words/21/', (route) => route.fulfill({ json: entry }));
    let withdrawn = false;
    let requested = 0;
    await page.route('**/heritage/article-clips/11/', (route) => {
      requested += 1;
      if (withdrawn) return route.fulfill({ status: 404, json: {} });
      return route.fulfill({
        json: {
          id: 11,
          visibility: true,
          status: 'published',
          recording_type: 'word',
          audio_url: '/synthetic-clip.wav',
          entry_links: [{ ...link, entry: { id: 21 } }],
        },
      });
    });
    await openVisualRoute(page, '/pages/articles/details?id=7');
    const button = (name) => page.getByRole('button', { name, exact: true }).last();
    await expect(button('试听 样词')).toBeVisible();
    expect(batches).toEqual(['21,22']);
    await expect(button('查看词条 无声词')).toBeVisible();
    await expect(button('试听 无声词')).toHaveCount(0);
    expect(requested).toBe(0);
    await page.screenshot({ path: testInfo.outputPath(`article-words-${theme}.png`), animations: 'disabled' });
    await button('查看词条 样词').click();
    const dialog = page.getByRole('dialog', { name: '词条速览' });
    await expect(dialog).toContainText('用于词卡测试。');
    await expect(dialog).toBeInViewport({ ratio: 0.99 });
    await dialog.evaluate(async (node) => {
      const transitions = document.getAnimations().filter((animation) => (
        animation.effect?.target?.contains(node)
        && Number.isFinite(animation.effect.getTiming().iterations)
      ));
      await Promise.allSettled(transitions.map((animation) => animation.finished));
    });
    expect(await page.evaluate(() => window.played)).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`article-preview-${theme}.png`) });
    await button('返回正文').click();
    await button('试听 样词').click();
    await expect.poll(() => page.evaluate(() => window.played.length)).toBe(1);
    await button('停止 样词').click();
    withdrawn = true;
    const request = page.waitForResponse('**/heritage/article-clips/11/');
    await button('试听 样词').click();
    await request;
    await expect(button('试听 样词')).toHaveCount(0);
    await expect(button('停止 样词')).toHaveCount(0);
    await expect(button('查看词条 样词')).toBeVisible();
    expect(await page.evaluate(() => window.played.length)).toBe(1);
    await button('查概念 · 四季').click();
    await expect(page).toHaveURL(/mode=concept/u);
  });
});

test('public article compares reviewed words and loads a video only on request', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasArticleRead: true },
  }));
  await page.route('**/heritage/articles/7/', (route) => route.fulfill({
    json: {
      id: 7,
      title: '合成对比文章',
      visible: true,
      published: '2026-11-01',
      content: '#对比[entry:21, entry:22]\nhttps://www.bilibili.com/video/BV1234567890\nhttps://untrusted.invalid/video/BV1234567890',
    },
  }));
  await page.route('**/heritage/article-words/21/', (route) => route.fulfill({
    json: {
      id: 21, visibility: true, status: 'reviewed', display_writing: '合成甲', usage_dialect: { name: '示例地区' },
    },
  }));
  await page.route('**/heritage/article-words/22/', (route) => route.fulfill({ status: 404, json: {} }));
  let embedded = 0;
  await page.route('https://player.bilibili.com/**', (route) => {
    embedded += 1;
    return route.fulfill({ contentType: 'text/html', body: '<p>local player fixture</p>' });
  });
  await openVisualRoute(page, '/pages/articles/details?id=7');
  await page.getByRole('button', { name: '查看词条对比' }).click();
  await expect(page.getByRole('button', { name: '查看词条 合成甲' })).toBeVisible();
  await expect(page.getByRole('button', { name: '试听 合成甲', exact: true })).toHaveCount(0);
  await expect(page.getByText('词条暂不可用', { exact: true })).toBeVisible();
  await expect(page.getByText('https://untrusted.invalid/video/BV1234567890')).toBeVisible();
  expect(embedded).toBe(0);
  await page.getByRole('button', { name: '播放哔哩哔哩视频' }).click();
  await expect(page.locator('iframe[title="哔哩哔哩视频"]')).toHaveAttribute('referrerpolicy', 'no-referrer');
  await expect.poll(() => embedded).toBe(1);
});
