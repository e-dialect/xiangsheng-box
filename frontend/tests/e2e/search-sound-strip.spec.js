import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('long sound filters scroll within one row and can be cleared', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  const rows = Array.from({ length: 10 }, (_, i) => ({
    profile: '示例',
    dialect: { id: i + 1, qualified_code: `示例.甲${i}`, name: `甲地${i}` },
    form: 'dy1',
    initial: 'd',
    final: 'y',
    tone: '1',
    label: '未命中指定声调，按无调匹配',
  }));
  await page.route(/\/entries\/(?:\?.*)?$/u, (route) => route.fulfill({
    json: { count: 0, results: [], search_meta: { sound_options: rows } },
  }));
  await page.goto('/pages/search');
  const input = page.locator('.search-input input').first();
  await input.fill('dy');
  await input.press('Enter');
  const strip = page.locator('.sound-lookup__strip');
  await expect(strip).toBeVisible();
  const checkWidth = async (width) => {
    await page.setViewportSize({ width, height: 844 });
    await expect.poll(async () => (await strip.boundingBox())?.height).toBeLessThan(72);
    const contentWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(contentWidth).toBeLessThanOrEqual(width);
  };
  await checkWidth(390);
  await checkWidth(712);
  await checkWidth(1440);
  await page.setViewportSize({ width: 390, height: 844 });
  const last = strip.getByText(/甲地9/).last();
  await last.scrollIntoViewIfNeeded();
  await expect(last).toBeInViewport();
  await last.click();
  await expect(page.locator('.sound-lookup__controls')).toBeVisible();
  await strip.getByText('全部结果').click();
  await expect(page.locator('.sound-lookup__controls')).toBeHidden();
});
