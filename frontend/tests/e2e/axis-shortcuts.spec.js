import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

for (const width of [390, 712]) {
  test(`guest can browse contribution modes and use the keyboard shortcuts at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    await installVisualFixture(page);
    await openVisualRoute(page, '/');
    const nav = page.getByRole('navigation', { name: '主要入口' });
    const record = nav.getByRole('button', { name: '录语料', exact: true });
    await record.click();
    await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
    await expect(page.getByRole('group', { name: '语料贡献方式' })).toBeVisible();
    await expect(page.getByRole('button', { name: /草稿箱/ })).toHaveCount(0);
    await page.getByRole('button', { name: '自由随手录' }).click();
    await expect(page).toHaveURL(/\/pages\/login\/login$/);

    const search = nav.getByRole('button', { name: '查词条', exact: true });
    await search.focus();
    await search.press('ArrowDown');
    const dialog = page.getByRole('dialog', { name: '查词条快捷入口' });
    await expect(dialog).toBeVisible();
    const first = dialog.getByRole('button', { name: '概念索引' }).first();
    await expect(first).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(dialog.getByRole('button', { name: '关闭' }).first()).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(first).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(search).toBeFocused();
    await search.press('ArrowDown');
    await expect(first).toBeFocused();
    await expect(nav.locator('.t-popup')).toHaveCSS('opacity', '1');
    await page.screenshot({ path: testInfo.outputPath(`quick-jump-${width}.png`) });
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/\/pages\/concepts\/index/);
    await search.click();
    await expect(page).toHaveURL(/\/pages\/search$/);
  });
}

for (const width of [390, 712, 1440]) {
  test(`shortcut overlay dismissal returns to its axis in the dark at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 844 });
    await installVisualFixture(page, { theme: 'dark' });
    await openVisualRoute(page, '/');
    const nav = page.getByRole('navigation', { name: '主要入口' });
    const search = nav.getByRole('button', { name: '查词条', exact: true });
    await search.press('ArrowDown');
    const dialog = page.getByRole('dialog', { name: '查词条快捷入口' });
    await expect(dialog.getByRole('button', { name: '概念索引' }).first()).toBeFocused();
    const mask = nav.locator('.t-overlay');
    await expect(mask).toHaveCSS('opacity', '1');
    await expect(nav.locator('.t-popup')).toHaveCSS('opacity', '1');
    await page.screenshot({ path: info.outputPath(`shortcut-dark-${width}.png`), animations: 'disabled' });
    const box = await dialog.boundingBox();
    const trigger = await search.boundingBox();
    if (width === 390) expect(box.y + box.height).toBeLessThanOrEqual(trigger.y);
    else expect(box.x).toBeGreaterThanOrEqual(trigger.x + trigger.width);
    await mask.click({ position: { x: width - 12, y: 40 } });
    await expect(dialog).toHaveCount(0);
    await expect(search).toHaveAttribute('aria-expanded', 'false');
    await expect(search).toBeFocused();
    await expect(page).toHaveURL(/\/$/);
  });
}

for (const width of [390, 712]) {
  test(`holding the search axis opens its shortcuts without switching on release at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await installVisualFixture(page);
    await openVisualRoute(page, '/');
    const search = page.getByRole('navigation', { name: '主要入口' })
      .getByRole('button', { name: '查词条' });
    const box = await search.boundingBox();
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: true });
    await cdp.send('Input.dispatchTouchEvent', {
      type: 'touchStart', touchPoints: [{ x: box.x + box.width / 2, y: box.y + box.height / 2 }],
    });
    const dialog = page.getByRole('dialog', { name: '查词条快捷入口' });
    await expect(dialog).toBeVisible();
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(dialog).toBeVisible();
    await expect(page).toHaveURL(/\/$/);
    await dialog.getByRole('button', { name: '集盒目录' }).first().click();
    await expect(page).toHaveURL(/\/pages\/collections\/index/);
  });
}
