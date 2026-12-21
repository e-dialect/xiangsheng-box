import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('contribution history still renders when the same account renews during the request', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  let started;
  let finish;
  const historyRequested = new Promise((resolve) => { started = resolve; });
  const releaseHistory = new Promise((resolve) => { finish = resolve; });

  // The stored owner is a string. The usual login response supplies a numeric
  // ID for that same person. Let startup finish before the slower history GET.
  await page.route('**/login', async (route) => {
    await historyRequested;
    await route.fallback();
  });
  await page.route('**/contributions/me/**', async (route) => {
    started();
    await releaseHistory;
    await route.fallback();
  });
  try {
    await page.goto('/pages/users/contributions');
    await page.waitForFunction(() => getApp()?.globalData?.userInfo?.id === 7);
  } finally {
    finish();
  }
  await expect(page.getByRole('heading', { name: '贡献履历' })).toBeVisible();
  const recordings = page.locator('.metric-item').filter({ hasText: '录音' });
  await expect(recordings.locator('.metric-number')).toHaveText('12');
});
