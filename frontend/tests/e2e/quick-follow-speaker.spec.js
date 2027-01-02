import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

for (const theme of ['light', 'dark']) {
  test(`quick follow separates the target reading from the speaker in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { persona: 'member', theme });
    const city = { id: 3, name: '城里', qualified_code: '闽.莆仙.城里' };
    const home = { id: 8, name: '仙游', qualified_code: '闽.莆仙.仙游' };
    await page.route('**/dialects/?*', (route) => route.fulfill({
      json: { results: [city, home], next: null },
    }));
    await page.route('**/entries/42/**', (route) => route.fulfill({ json: {
      id: 42, display_writing: '甲', usage_dialect: city,
      summary: '另一读音',
      pronunciation_variants: [{ id: 5, dialect: city, plan_romanization: 'ka2' }],
      senses: [
        { id: 1, gloss: '另一读音', bound_pronunciation_id: 4, status: 'reviewed' },
        { id: 2, gloss: '示例大意', bound_pronunciation_id: 5, status: 'reviewed' },
      ],
    } }));
    await openVisualRoute(page, '/', { persona: 'member' });
    await page.evaluate((primary) => {
      getApp().globalData.userInfo.primary_dialect = primary;
      uni.navigateTo({ url: '/pages/recordings/create?entry_id=42&pron_id=5&dialect_id=3&quick=1' });
    }, home);
    const region = page.locator('#record-required-dialect');
    await expect(page.locator('.quick-follow-card__gloss')).toHaveText('原词大意：示例大意');
    await expect(region).toContainText('请选择已知范围');
    await region.getByText('使用我的口音 · 仙游', { exact: true }).click();
    await expect(region.getByText('使用我的口音 · 仙游', { exact: true })).toHaveCount(0);
    await expect(region).toContainText('仙游');
    await region.getByText('帮长辈代录', { exact: true }).click();
    await expect(region).toContainText('请确认长辈的口音');
    await expect(region).not.toContainText('仙游');

    const meaning = page.locator('#record-required-gloss textarea');
    await page.getByText('补充差异写法 / 修改大意', { exact: true }).click();
    // UniApp can sync the textarea after the source card is already visible.
    await expect(meaning).toHaveValue('示例大意');
    await meaning.fill('我们村专指晒太阳');
    await page.getByText('收起补充项', { exact: true }).click();
    await expect(meaning).toBeVisible();
    await expect(meaning).toHaveValue('我们村专指晒太阳');
  });
}
