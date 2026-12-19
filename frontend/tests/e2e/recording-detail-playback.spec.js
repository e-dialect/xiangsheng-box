import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

for (const viewport of [{ width: 320, height: 740 }, { width: 844, height: 390 }]) {
  test(`wrapped recording title leaves the final action reachable at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await installVisualFixture(page, { persona: 'member' });
    await openVisualRoute(page, '/pages/recordings/details?id=11', { persona: 'member' });
    const bar = page.locator('.shell-topbar').last();
    const original = (await bar.boundingBox()).height;
    await bar.locator('.shell-title').evaluate((title) => {
      title.style.fontSize = '3rem';
      title.style.maxWidth = '2em';
    });
    expect((await bar.boundingBox()).height).toBeGreaterThan(original);
    const scroll = page.locator('.platform-scroll--page-shell').last();
    const last = scroll.getByRole('button').last();
    await last.waitFor();
    await scroll.evaluate((el) => { el.scrollTop = el.scrollHeight; });
    expect(await scroll.evaluate((el) => el.getBoundingClientRect().bottom)).toBeLessThanOrEqual(viewport.height + 1);
    await last.evaluate((el) => el.scrollIntoView({ block: 'nearest', inline: 'nearest' }));
    // Allow one CSS pixel for Chromium's scroll and intersection rounding.
    await expect.poll(async () => {
      const [action, area] = await Promise.all([last.boundingBox(), scroll.boundingBox()]);
      if (!action || !area) return Infinity;
      return Math.max(
        Math.max(0, area.x) - action.x,
        Math.max(0, area.y) - action.y,
        action.x + action.width - Math.min(viewport.width, area.x + area.width),
        action.y + action.height - Math.min(viewport.height, area.y + area.height),
      );
    }).toBeLessThanOrEqual(1);
    await last.focus();
    await expect(last).toBeFocused();
  });
}

['light', 'dark'].forEach((theme) => {
  [390, 1440].forEach((width) => {
    test(`detail playback stops before contributor navigation at ${width}px in ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await installVisualFixture(page, { theme });
      await page.addInitScript(() => {
        window.testAudio = [];
        window.Audio = class extends EventTarget {
          constructor(src) {
            super();
            this.src = src;
            this.paused = true;
            window.testAudio.push(this);
          }

          play() {
            this.paused = false;
            return Promise.resolve();
          }

          pause() {
            this.paused = true;
          }
        };
      });
      await page.route('**/recordings/11/', async (route) => {
        await route.fulfill({
          json: {
            id: 11,
            status: 'published',
            audio_url: '/test-recording.mp3',
            original_gloss: '没有关联词条的乡音',
            visibility: true,
            recorder: { id: 12, nickname: '乡音记录者' },
            entry_links: [],
          },
        });
      });
      await openVisualRoute(page, '/pages/recordings/details?id=11');
      await page.getByRole('button', { name: /^播放真人录音 · 其他录音 · 地区待补充$/ }).press('Space');
      await expect(page.getByRole('button', { name: /^停止真人录音 · 其他录音 · 地区待补充$/ })).toBeVisible();
      expect(await page.evaluate(() => window.testAudio.some((audio) => !audio.paused))).toBe(true);
      await page.getByRole('button', { name: '听这位乡友的录音', exact: true }).click();
      await expect(page).toHaveURL(/\/pages\/users\/details\?id=12$/);
      await expect(page.locator('.profile-overview')).toBeVisible();
      await expect.poll(() => page.evaluate(() => (
        window.testAudio.every((audio) => audio.paused && !audio.src)
      ))).toBe(true);
      await page.goBack();
      await expect(page).toHaveURL(/\/pages\/recordings\/details\?id=11$/);
      await page.getByRole('button', { name: /^播放真人录音 · 其他录音 · 地区待补充$/ }).click();
      await expect(page.getByRole('button', { name: /^停止真人录音 · 其他录音 · 地区待补充$/ })).toBeVisible();
      expect(await page.evaluate(() => window.testAudio.some((audio) => !audio.paused))).toBe(true);
      await page.getByRole('button', { name: '听这位乡友的录音', exact: true }).click();
      await expect(page).toHaveURL(/\/pages\/users\/details\?id=12$/);
      await expect(page.locator('.profile-overview')).toBeVisible();
      await expect.poll(() => page.evaluate(() => (
        window.testAudio.every((audio) => audio.paused && !audio.src)
      ))).toBe(true);
    });
  });
});
