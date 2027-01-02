import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`the owner can review a recording consent, cancel, then withdraw from history (${theme})`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { persona: 'member', theme });
    const row = {
      id: 11, original_gloss: '合成示例问候语', recorder: { id: 7 },
      status: 'published', visibility: true, entry_links: [],
      media_id: 'b4e46e29-3d56-4698-b281-353126ab4b29',
    };
    let withdrawals = 0;
    await page.route(/\/recordings\/\?/, (route) => {
      if (!new URL(route.request().url()).searchParams.has('mine')) return route.fallback();
      return route.fulfill({ json: { results: [row], next: null } });
    });
    await page.route('**/recordings/11/', (route) => route.fulfill({
      json: {
        ...row, publication_consent_version: 'public-display-v1', speaker_consent_source: 'self',
        can_withdraw: !withdrawals, review_reason: withdrawals ? '投稿人已撤回' : '',
      },
    }));
    await page.route('**/recordings/11/withdraw/', (route) => {
      expect(route.request().method()).toBe('POST');
      withdrawals += 1;
      row.visibility = false;
      row.status = 'withdrawn';
      return route.fulfill({ json: { status: row.status } });
    });
    await openVisualRoute(page, '/pages/users/me', { persona: 'member' });
    await page.getByRole('button', { name: '我的投稿与文件' }).click();
    await page.getByRole('button', { name: '查看贡献履历' }).click();
    await page.getByRole('button', { name: '查看录音投稿状态' }).click();
    await expect(page.getByText(/打开一条投稿可查看公开展示授权记录/)).toBeVisible();
    await page.getByRole('button', { name: /合成示例问候语/ }).click();
    const scope = page.getByText(/公开展示授权（第 1 版）仅用于审核试听/);
    await expect(scope).toBeVisible();
    const withdraw = page.getByRole('button', { name: '撤回投稿', exact: true });
    await withdraw.click();
    await expect(page.getByText('撤回这段录音？', { exact: true })).toBeVisible();
    await page.locator('.t-dialog__button:visible').filter({ hasText: '取消' }).click();
    expect(withdrawals).toBe(0);
    await expect(scope).toBeVisible();
    await withdraw.click();
    await expect(page.getByText('撤回这段录音？', { exact: true })).toBeVisible();
    await page.locator('.t-dialog__button:visible').filter({ hasText: '确认' }).click();
    const receipt = page.getByText(/公开展示授权（第 1 版）已撤回/);
    await expect(receipt).toBeVisible();
    await expect(page.getByText('处理说明 · 投稿人已撤回')).toBeVisible();
    await expect(withdraw).toHaveCount(0);
    await expect(page.getByRole('button', { name: /生成有声卡片|分享乡音|复制乡音链接/ })).toHaveCount(0);
    await receipt.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`withdrawal-${theme}.png`) });
    expect(withdrawals).toBe(1);
  });
});
