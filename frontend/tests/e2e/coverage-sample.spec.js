import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

const member = { persona: 'member', accent: 'vermilion' };

for (const route of ['/pages/users/me', '/pages/recordings/index']) {
  test('wide local sample on ' + route + ' preserves its host and opens an exact prompt', async ({ page }, testInfo) => {
    await installVisualFixture(page, {
      ...member, theme: route.endsWith('me') ? 'light' : 'dark',
    });
    let requests = 0;
    const labels = Array.from('春夏秋冬东西南北日月星辰山海风雨云雪霜露青松翠竹花开结果天地江河溪流湖泊');
    await page.route('**/recordings/playable/?**', (route) => {
      const ids = new URL(route.request().url()).searchParams.get('ids').split(',').map(Number);
      return route.fulfill({ json: { ids } });
    });
    await page.route('**/recordings/?**', (route) => {
      const query = new URL(route.request().url()).searchParams;
      if (query.get('recorder_id') !== '7') return route.fallback();
      if (query.get('page') === '1') {
        return route.fulfill({ json: {
          count: 104, next: '/recordings/?page=2',
          results: Array.from({ length: 100 }, (_, i) => ({
            id: 1000 + i, recorder: { id: 7 }, usage_dialect: { id: 3 }, visibility: true, status: 'published',
          })),
        } });
      }
      expect(query.get('page')).toBe('2');
      return route.fulfill({ json: { results: [101, 116, 131, 155].map((id) => ({
        id, recorder: { id: 7 }, usage_dialect: { id: 3 }, visibility: true, status: 'published',
      })) } });
    });
    await page.route('**/entries/?**', (request) => {
      const query = new URL(request.request().url()).searchParams;
      if (query.get('page_size') !== '100') return request.fallback();
      requests += 1;
      return request.fulfill({
        json: {
          results: Array.from({ length: 100 }, (_, index) => ({
            id: index + 21, status: 'reviewed', usage_dialect: { id: 3 },
            display_writing: index ? labels[index % labels.length] : '落大雨', summary: '合成样本',
            needs_audio: index % 3 === 0, recording_count: index % 3 === 0 ? 0 : 1,
            public_recordings: index % 3 === 1 ? [{
              id: index + 100, usage_dialect: { id: 3 },
              entry_links: [{ role: 'primary', is_current: true, status: 'accepted', entry_id: index + 21 }],
            }] : [],
          })),
        },
      });
    });
    await openVisualRoute(page, route, member);
    const sample = page.locator('.split__detail .sample');
    await expect(sample).toHaveCount(0);
    await page.setViewportSize({ width: 712, height: 900 });
    if (route.endsWith('/me')) {
      await expect(sample).toHaveCount(0);
      await page.getByRole('button', { name: '我的投稿与文件' }).click();
    }
    await expect(sample).toBeVisible();
    expect(requests).toBe(0);
    await sample.getByRole('button', { name: '查看样本' }).press('Enter');
    await expect(sample.locator('.sample__cell')).toHaveCount(100);
    expect(requests).toBe(1);
    await expect(sample.locator('.sample__cell.sample--mine')).toHaveCount(4);
    await expect(sample.locator('.sample__cell.sample--public')).toHaveCount(29);
    await expect(sample.locator('.sample__cell.sample--unknown')).toHaveCount(33);
    if (route.endsWith('me')) {
      await expect(page.locator('.split__detail .shelf')).toBeVisible();
    } else {
      await expect(page.getByText('本次献声回执', { exact: true })).toBeVisible();
      await expect(page.getByText('本地草稿速览', { exact: true })).toBeVisible();
    }
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await sample.screenshot({ path: testInfo.outputPath('sample-712.png') });
    await page.setViewportSize({ width: 1440, height: 900 });
    await expect(sample.locator('.sample__cell')).toHaveCount(100);
    const main = page.locator(route.endsWith('me') ? '.account-identity' : '.contribution-hub__modes');
    const left = await main.boundingBox();
    const right = await sample.boundingBox();
    expect(right.x).toBeGreaterThanOrEqual(left.x + left.width);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await sample.screenshot({ path: testInfo.outputPath('sample.png') });
    await sample.getByRole('button', { name: '题卡快录 落大雨' }).click();
    await expect(page).toHaveURL(/recordings\/create\?.*entry_id=21.*dialect_id=3.*prompt=1/);
    await expect(page.locator('.record-page')).toBeVisible();
  });
}
