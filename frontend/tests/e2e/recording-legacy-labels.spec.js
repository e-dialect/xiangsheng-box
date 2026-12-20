import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`opening legacy draft warnings preserves both storage entries in ${theme}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme, persona: 'member', preserveStorage: true });
    await openVisualRoute(page, '/', { persona: 'member' });
    const drafts = {
      can_drafts: JSON.stringify([{ id: 'old', incompatible: true }]),
      'recording_drafts:v2:user:7': JSON.stringify([{
        id: 'new', owner: 'user:7', form: { original_gloss: '留在草稿箱里的录音' },
      }]),
    };
    await page.evaluate((items) => {
      Object.entries(items).forEach(([key, value]) => uni.setStorageSync(key, value));
    }, drafts);
    await openVisualRoute(page, '/pages/recordings/drafts', { persona: 'member' });
    await expect(page.getByText('1 条旧版录音草稿', { exact: false })).toBeVisible();
    await expect(page.getByText('留在草稿箱里的录音')).toBeVisible();
    await expect(page.getByText(/装罐|当前 V2/)).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputPath(`drafts-${theme}.png`) });
    const stored = await page.evaluate((keys) => Object.fromEntries(
      keys.map((key) => [key, uni.getStorageSync(key)]),
    ), Object.keys(drafts));
    expect(stored).toEqual(drafts);
  });
});
