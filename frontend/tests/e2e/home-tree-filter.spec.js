import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('home loads all dialect pages, explores an intermediate code and applies only the real ID', async ({ page }, testInfo) => {
  await installVisualFixture(page);
  const dialect = (index) => ({
    id: 20 + index, name: '点' + index, qualified_code: '合成.北.点' + index,
  });
  await page.route(/\/dialects\/\?/, (route) => {
    const second = new URL(route.request().url()).searchParams.get('page') === '2';
    const rows = second ? [dialect(7), { id: 92, name: '南', qualified_code: '合成.南' }]
      : Array.from({ length: 7 }, (_, index) => dialect(index));
    return route.fulfill({ json: { next: second ? null : '?page=2', results: rows } });
  });
  const recordingQueries = [];
  await page.route(/\/recordings\/\?/, (route) => {
    const params = new URL(route.request().url()).searchParams;
    recordingQueries.push({ id: params.get('dialect_id'), scope: params.get('dialect_scope') });
    return route.fulfill({ json: { next: null, results: [] } });
  });
  await page.goto('/');
  const tree = page.getByRole('group', { name: '听音地区' });
  const options = tree.getByRole('group', { name: '可选方言' });
  await options.getByRole('button', { name: '合成 · 北', exact: true }).click();
  const leaf = options.getByRole('button', { name: '合成 · 北 · 点7', exact: true });
  await expect(leaf).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: '当前听音范围：全部地区' })).toBeVisible();
  expect(recordingQueries.filter(({ id }) => id !== null)).toEqual([]);
  await leaf.click();
  await expect.poll(() => recordingQueries.at(-1)).toEqual({ id: '27', scope: 'subtree' });
  await page.getByRole('tab', { name: '关注动态' }).click();
  await expect(page.getByRole('tab', { name: '关注动态' })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('tab', { name: '推荐乡音' }).click();
  await expect(tree.getByText('点7', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('home-scope.png') });
  await tree.getByRole('button', { name: '清除方言筛选' }).click();
  await expect.poll(() => recordingQueries.at(-1)).toEqual({ id: null, scope: null });
  await page.getByRole('button', { name: /选择听音地区/ }).click();
  await expect(page.getByText('听哪里的话', { exact: true })).toBeVisible();
});
