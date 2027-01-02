import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('an explicit second search keeps the chosen region and concept mode', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  const queries = [];
  await page.route(/\/entries\/(?:\?.*)?$/, async (route) => {
    const params = Object.fromEntries(new URL(route.request().url()).searchParams);
    queries.push(params);
    const concepts = params.search === '外祖母' ? [{ id: 9, code: 'family', label: '外祖母' }] : [];
    await route.fulfill({ json: { count: 0, results: [], concepts } });
  });

  const initial = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname.endsWith('/entries/') && url.searchParams.get('search') === '外婆';
  });
  await page.goto(`/pages/search?keywords=${encodeURIComponent('外婆')}&mode=concept&dialect_id=3&dialect_scope=exact`);
  await initial;
  const hint = page.getByRole('button', { name: '换个称呼查「外祖母」' });
  await expect(hint).toBeVisible();
  const scope = { mode: 'concept', dialect_id: '3', dialect_scope: 'exact' };
  expect(queries).toMatchObject([{ search: '外婆', ...scope }]);
  await hint.click();
  await expect(page.getByRole('button', { name: '查看外祖母的各地说法' })).toBeVisible();
  await expect(hint).toHaveCount(0);
  expect(queries).toMatchObject([{ search: '外婆', ...scope }, { search: '外祖母', ...scope }]);
});
