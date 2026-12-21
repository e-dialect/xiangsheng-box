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
