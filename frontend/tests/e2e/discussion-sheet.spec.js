import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

async function openThread(page, target, { empty = false, theme = 'light' } = {}) {
  await installVisualFixture(page, { theme });
  const requested = [];
  const parent = {
    id: 81, author_name: '甲', body: '这里怎样说？', reply_count: empty ? 1 : 16,
  };
  await page.route('**/entry-comments/**', (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (!params.has('parent_id')) {
      return route.fulfill({ json: { count: 1, next: null, results: [parent] } });
    }
    const number = Number(params.get('page') || 1);
    requested.push(number);
    if (empty) return route.fulfill({ json: { count: 0, next: null, results: [] } });
    const results = Array.from({ length: number === 1 ? 15 : 1 }, (_, index) => ({
      id: 100 + 15 * (number - 1) + index,
      author_name: '乙',
      body: '另一种当地的用法',
      parent_id: parent.id,
    }));
    return route.fulfill({ json: { results, count: 16, next: number === 1 ? 'next-page' : null } });
  });
  await openVisualRoute(page, target);
  return requested;
}

test('a replies panel stays inside the detail pane and pages without stealing the outer scroll', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const requests = await openThread(page, '/pages/search?detail=entry&detail_id=21');
  const pane = page.locator('.pane-host');
  const root = pane.locator('#comment-81');
  await root.getByRole('button', { name: /查看全部回复/ }).click();
  const panel = pane.locator('.reply-sheet');
  await expect(panel.locator('#reply-100')).toBeVisible();
  const bounds = await pane.boundingBox();
  expect((await panel.boundingBox()).x).toBeCloseTo(bounds.x, 0);
  const input = panel.getByRole('textbox');
  await input.fill('我也听过这个说法');
  await panel.locator('#reply-100').getByRole('button', { name: '回复', exact: true }).click();
  await expect(input).toHaveValue('我也听过这个说法');
  await expect(input).toBeFocused();
  const scroller = panel.locator('.reply-sheet__scroll');
  await scroller.evaluate((el) => el.scrollTo({ top: el.scrollHeight }));
  await expect(panel.locator('#reply-115')).toBeVisible();
  expect(requests).toEqual([1, 2]);
  await panel.getByRole('button', { name: '返回', exact: true }).click();
  await expect(panel).toBeHidden();
  await expect(root).toBeInViewport();
});

test('a mobile reply composer follows the visible viewport when the keyboard opens and closes', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openThread(page, '/pages/entries/details?id=21');
  await page.locator('#comment-81').getByRole('button', { name: '回复', exact: true }).click();
  const panel = page.locator('.reply-sheet');
  await expect(panel.getByRole('textbox')).toBeFocused();
  const send = panel.getByRole('button', { name: '发送回复' });
  // Model a soft keyboard reducing only the visual viewport, leaving layout height intact.
  await page.evaluate(() => {
    Object.defineProperty(window.visualViewport, 'height', { configurable: true, value: 426 });
    window.visualViewport.dispatchEvent(new Event('resize'));
  });
  await expect.poll(async () => {
    const button = await send.boundingBox();
    return button.y + button.height;
  }).toBeLessThanOrEqual(426);
  await page.evaluate(() => {
    Reflect.deleteProperty(window.visualViewport, 'height');
    window.visualViewport.dispatchEvent(new Event('resize'));
  });
  await expect.poll(async () => (await panel.boundingBox()).height).toBeGreaterThan(740);
});

test('the empty reply panel is readable in dark mode and offers a way to focus the composer', async ({ page }) => {
  await openThread(page, '/pages/entries/details?id=21', { empty: true, theme: 'dark' });
  await page.locator('#comment-81').getByRole('button', { name: /查看全部回复/ }).click();
  const panel = page.getByRole('dialog', { name: '全部回复' });
  await expect(panel.getByText('还没有回复')).toBeVisible();
  await expect(panel).toHaveCSS('background-color', 'rgb(0, 0, 0)');
  await panel.getByRole('button', { name: '写回复' }).click();
  await expect(panel.getByRole('textbox')).toBeFocused();
  await panel.getByRole('button', { name: '返回', exact: true }).click();
  await expect(panel).toBeHidden();
});
