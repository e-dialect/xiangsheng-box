import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute, horizontalOverflow } from './helpers/visualReviewFixture';

const dialect = { id: 8, name: '东岸' };
const revision = 'a'.repeat(64);
for (const theme of ['light', 'dark']) {
  test('review aggregate then record from entry detail · ' + theme, async ({ page }, info) => {
    let decision;
    await installVisualFixture(page, { persona: 'member', theme });
    await page.route('**/curation/usage-signals/**', async (route) => {
      const params = new URL(route.request().url()).searchParams;
      if (params.get('access_only') === '1') return route.fulfill({ json: { allowed: true } });
      if (route.request().method() === 'GET') expect(params.get('entry_id')).toBe('21');
      if (route.request().method() === 'POST') {
        decision = route.request().postDataJSON();
        await route.fulfill({ json: { group_id: 62, decision: 'subregions' } });
      } else await route.fulfill({
        json: {
          count: decision ? 0 : 1, page: 1, has_next: false,
          results: decision ? [] : [{
            group_id: 62, entry_id: 21, summary: '大雨', area: dialect, revision,
            agree: 3, dissent: 2, decision: 'open', recording_ids: [92],
            accents: [{ id: 4, name: '东城', agree: 3, dissent: 2 }],
          }],
        },
      });
    });
    await page.route(/\/usage-signals\/\?entry_ids=.*/, (route) => route.fulfill({
      json: { results: [{ entry_id: 21, regions: [], mine: [], requests: decision ? [{ dialect, kind: 'subregions' }] : [] }] },
    }));
    const click = (text) => page.getByText(text, { exact: true }).last().click();
    await page.goto('/pages/entries/details?id=21');
    await click('查依据');
    await click('查看整理记录');
    await click('核对乡音反馈分歧');
    await expect(page).toHaveURL(/entry_id=21/);
    await expect(page.locator('.signal-card')).toContainText('听录音 #92');
    await page.screenshot({ path: info.outputPath('signal-' + theme + '.png') });
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await click('按子片核对');
    const confirm = page.locator('uni-button[data-type="confirm"]:visible').last();
    await expect(confirm).toContainText('确认处理');
    await confirm.click();
    await expect(page.getByText('暂无待核对的分歧')).toBeVisible();
    expect(decision).toEqual({ group_id: 62, decision: 'subregions', revision });
    await page.goto('/pages/entries/details?id=21');
    await expect(page.locator('.record-call')).toContainText('东岸');
    await page.screenshot({ path: info.outputPath('call-' + theme + '.png') });
    await click('补录当地说法');
    await expect(page).toHaveURL(/recordings\/create.*entry_id=21.*dialect_id=8/);
  });
}

test('a staff flag alone does not open the usage-signals queue', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.route('**/users/7', (route) => route.fulfill({
    json: { user: { id: 7, is_staff: true, has_password: true, primary_dialect: dialect } },
  }));
  await page.route('**/curation/', (route) => route.fulfill({ json: { grants: [] } }));
  await page.route('**/curation/usage-signals/**', (route) => route.fulfill({ json: { allowed: false } }));
  const access = page.waitForResponse((r) => r.url().includes('/curation/usage-signals/?access_only=1'));
  await openVisualRoute(page, '/pages/curation/entry-review?entry_id=21', { persona: 'member' });
  await access;
  await expect(page.getByText('返回词条', { exact: true })).toBeVisible();
  await expect(page.getByText('核对乡音反馈分歧', { exact: true })).toHaveCount(0);
});
