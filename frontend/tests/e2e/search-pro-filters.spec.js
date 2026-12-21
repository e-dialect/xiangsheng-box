import { expect, test } from '@playwright/test';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

[390, 1440].forEach((width) => {
  test(`keyboard edits individual search criteria at ${width}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 890 });
    await installVisualFixture(page);
    const requests = [];
    page.on('request', (request) => {
      const url = new URL(request.url());
      if (url.pathname === '/entries/') requests.push(Object.fromEntries(url.searchParams));
    });
    const filters = { ipa: 'a', hasRecording: false, source: '合成示例' };
    const query = new URLSearchParams({ key: '样词', filters: JSON.stringify(filters) });
    await page.goto(`/pages/search?${query}`);
    const toggle = page.getByRole('button', { name: /^专业音系与筛选/ });
    const close = page.getByRole('button', { name: '收起专业音系', exact: true });
    await toggle.press('Enter');
    await expect(close).toBeFocused();
    const drawer = page.locator('#entry-search-filters');
    await expect(drawer).toBeVisible();
    if (width > 1000) {
      await expect(page.locator('.split__detail > #entry-search-filters')).toBeVisible();
      await expect(page.locator('.split__welcome')).toBeHidden();
    } else {
      await expect(page.locator('.entry-search > #entry-search-filters')).toBeVisible();
    }
    expect(await horizontalOverflow(page)).toBe(0);
    await page.screenshot({ path: testInfo.outputPath(`pro-filters-${width}.png`) });
    await page.keyboard.press('Escape');
    await expect(close).toHaveCount(0);
    await expect(toggle).toBeFocused();
    if (width > 1000) await expect(page.locator('.split__welcome')).toBeVisible();
    await toggle.press('Space');
    await close.press('Enter');
    await expect(close).toHaveCount(0);
    const keyword = page.locator('.entry-search__bar input');
    await keyword.fill('尚未提交');
    await page.getByRole('button', { name: '移除筛选：IPA a', exact: true }).press('Enter');
    await expect(page.getByRole('button', { name: '移除筛选：IPA a' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: '移除筛选：来源 合成示例' })).toBeVisible();
    await page.getByRole('button', { name: '移除筛选：待补音' }).press('Space');
    await expect(page.getByRole('button', { name: '移除筛选：待补音' })).toHaveCount(0);
    await expect(keyword).toHaveValue('尚未提交');
    expect(requests.at(-1)).toMatchObject({ search: '样词', source: '合成示例' });
    expect(requests.at(-1)).not.toHaveProperty('ipa');
    expect(requests.at(-1)).not.toHaveProperty('has_recording');
  });
});
