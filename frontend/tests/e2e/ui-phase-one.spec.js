import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute, horizontalOverflow } from './helpers/visualReviewFixture';

const pages = [
  {
    target: '/', slug: 'listen', persona: 'guest', ready: '.recording-card',
  },
  {
    target: '/pages/search', slug: 'search', persona: 'guest', ready: '.search-discover',
  },
  {
    target: '/pages/entries/details?id=21', slug: 'entry', persona: 'guest', ready: '.entry-hero',
  },
  {
    target: '/pages/recordings/create?dialect_id=3', slug: 'record', persona: 'member', ready: '.record-form',
  },
  {
    target: '/pages/users/me', slug: 'mine', persona: 'member', ready: '.archive-menu',
  },
];

const humanPlayback = { name: /^播放真人录音\s+.+/ };

async function checkLayout(page, { item, theme, wide }) {
  const shell = item.slug === 'entry' ? '.page-shell' : '.split';
  await expect(page.locator(`${shell}.theme-${theme}:visible`).first()).toBeVisible();
  const navigation = page.getByRole('navigation', { name: '主要入口' });
  await expect(navigation).toHaveClass(wide ? /\brail\b/ : /home-tab-bar/);
  await expect(navigation).toBeInViewport({ ratio: 1 });
  await expect(page.locator(item.ready).first()).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
}

['light', 'dark'].forEach((theme) => {
  pages.forEach((item) => {
    test(`${item.slug} has a readable ${theme} core layout`, async ({ page }, testInfo) => {
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));
      await installVisualFixture(page, { persona: item.persona, theme });
      await openVisualRoute(page, item.target, { persona: item.persona });
      await checkLayout(page, { item, theme, wide: false });
      if (item.slug === 'search') {
        await expect(page.getByRole('searchbox', { name: '写法、意思或读音' })).toBeInViewport();
        await expect(page.getByRole('group', { name: '查词工具' })).toBeVisible();
      }
      if (item.slug === 'mine') {
        await expect(page.locator('.account-page .appearance')).toHaveCount(0);
        await expect(page.getByRole('button', { name: /^外观设置，/ })).toHaveCount(1);
        await expect(page.getByRole('button', { name: /^优先展示口音/ })).toBeInViewport();
        await expect(page.getByRole('button', { name: '编辑资料', exact: true })).toHaveCount(1);
        await expect(page.getByRole('button', { name: '查看录音草稿' })).toBeVisible();
        await expect(page.getByRole('button', { name: '查看词条收藏' })).toBeVisible();
      }
      if (item.slug === 'listen') {
        const play = page.locator('.recording-card').first().getByRole('button', humanPlayback);
        await expect(play).toBeInViewport({ ratio: 1 });
        await expect(play).toHaveAttribute('aria-pressed', 'false');
        const bounds = await play.boundingBox();
        const nav = await page.locator('.home-tab-bar').boundingBox();
        expect(bounds.y + bounds.height).toBeLessThanOrEqual(nav.y);
      }
      if (item.slug === 'entry') {
        const order = await page.locator('[data-detail-section]').evaluateAll(
          (nodes) => nodes.map((node) => node.dataset.detailSection),
        );
        expect(order).toEqual(['meaning', 'pronunciation', 'recordings', 'evidence', 'actions']);
        const pronunciation = page.locator('[data-detail-section="pronunciation"]');
        await expect(pronunciation.getByRole('button', { name: /展开标音与来源/ })).toBeVisible();
        const recordings = page.locator('[data-detail-section="recordings"]');
        await expect(recordings.getByRole('button', humanPlayback)).toBeVisible();
      }
      if (item.slug === 'record') {
        const modes = page.getByRole('group', { name: '贡献方式' });
        await expect(modes.getByRole('button', { name: '录乡音' })).toHaveAttribute('aria-pressed', 'true');
        await expect(modes.getByRole('button', { name: /^草稿箱/ })).toHaveCount(0);
        await expect(page.getByRole('button', { name: /^草稿箱/ })).toBeInViewport();
        await expect(page.locator('.record-progress [aria-current="step"]')).toHaveCount(1);
        await expect(page.getByText('说一个日常用的词或短句，最长 15 秒')).toBeVisible();
        const recordButton = await page.locator('.record-primary.t-button').boundingBox();
        expect(recordButton.width).toBeGreaterThanOrEqual(88);
        expect(Math.abs(recordButton.width - recordButton.height)).toBeLessThanOrEqual(1);
        await page.getByRole('button', { name: '同意并提交审核', exact: true }).scrollIntoViewIfNeeded();
        await expect(page.getByText('草稿仅保存在当前设备，不会公开。')).toBeVisible();
        await expect(page.getByRole('button', { name: '保存草稿', exact: true })).toHaveCount(1);
      }
      // Capture the initial screen, then check every supported shell size.
      await page.locator('.platform-scroll, .shell-content, .app-shell__content').evaluateAll(
        (nodes) => nodes.forEach((node) => node.scrollTo(0, 0)),
      );
      await page.screenshot({ path: testInfo.outputPath(`${item.slug}-${theme}.png`) });
      const resize = async (width, height) => {
        await page.setViewportSize({ width, height });
        await checkLayout(page, { item, theme, wide: width >= 640 });
      };
      await resize(375, 812);
      await resize(660, 840);
      await resize(840, 960);
      await resize(844, 390);
      await resize(768, 1024);
      await resize(1440, 900);
      expect(errors).toEqual([]);
    });
  });
  test(`featured audio uses the ${theme} listening layout`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'guest', theme });
    await openVisualRoute(page, '/');
    await page.getByRole('button', { name: '今日精选', exact: true }).click();
    const featured = page.locator('.recording-feed__discovery .recording-card');
    await expect(featured).toBeVisible();
    await expect(featured.getByRole('button', humanPlayback)).toBeInViewport({ ratio: 1 });
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await page.screenshot({ path: testInfo.outputPath(`featured-${theme}.png`) });
  });
});
