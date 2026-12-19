import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

test('listening surfaces apply card and avatar dress and keep cached tabs', async ({ page }, testInfo) => {
  await installVisualFixture(page, {
    persona: 'guest', theme: 'light', preserveStorage: true,
  });
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasHeritage: true },
  }));
  await page.goto('/');
  await expect(page.locator('[data-feed-state="normal"]')).toBeVisible();

  await page.evaluate(() => {
    localStorage.setItem('ui_theme_overlay_local', '0');
    localStorage.setItem('ui_local_dress', JSON.stringify({
      cards: 'cards-paper',
      'cards-tag': 'cards-tag-chip',
      avatar: 'avatar-frame',
    }));
  });
  await page.reload();

  const card = page.locator('.home-page__feed:visible .recording-card').first();
  const dialect = card.locator('.recording-card__dialect');
  await expect(card).toBeVisible();
  await expect(card).toHaveCSS('border-radius', '4px');
  await expect(dialect).toHaveCSS('border-top-width', '1px');
  await expect(card.locator('.recording-card__texture')).toHaveCSS(
    'background-size',
    '7.28px 7.28px',
  );

  await card.evaluate((node) => { node.setAttribute('data-theme-cache-probe', 'kept'); });
  await page.getByRole('tab', { name: '日常短语', exact: true }).click();
  await expect(page.getByRole('tab', { name: '日常短语', selected: true })).toBeVisible();
  const cached = page.locator('[data-theme-cache-probe="kept"]');
  await expect(cached).toHaveCount(1);
  await expect(cached).toBeHidden();
  await page.getByRole('tab', { name: '推荐乡音', exact: true }).click();
  await expect(page.getByRole('tab', { name: '推荐乡音', selected: true })).toBeVisible();
  const returnedCard = page.locator('.home-page__feed:visible .recording-card').first();
  await expect(returnedCard).toHaveAttribute('data-theme-cache-probe', 'kept');

  await page.evaluate(() => {
    document.documentElement.dataset.theme = 'dark';
    uni.$emit('theme-change', { accent: 'tea' });
  });
  await expect(returnedCard).toHaveAttribute('data-theme-cache-probe', 'kept');
  await expect(returnedCard).toHaveCSS('border-radius', '4px');

  await page.screenshot({
    path: testInfo.outputPath('h5-iphone-390x844.png'),
    fullPage: true,
  });

  await returnedCard.getByRole('button', { name: /查看录音详情$/ }).click();
  await expect(page).toHaveURL(/\/pages\/recordings\/details\?id=11$/);
  const avatar = page.locator('.page-shell:visible .recording-card .avatar-frame');
  await expect(avatar).toBeVisible();
  await expect(avatar).toHaveCSS('border-top-width', '4px');
});
