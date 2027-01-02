import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute, horizontalOverflow } from './helpers/visualReviewFixture';

for (const persona of ['guest', 'member']) {
  test(`lookup scope stays independent of the preferred accent · ${persona}`, async ({ page }, info) => {
    await page.setViewportSize({ width: 320, height: 568 });
    await installVisualFixture(page, { persona, preserveStorage: true, theme: persona === 'member' ? 'dark' : 'light' });
    await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
      json: { hasAccents: true },
    }));
    const root = { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' };
    const preferred = { id: 9, name: '江口', qualified_code: '闽.莆仙.莆田.江口', parent_id: 3 };
    const results = [root, preferred];
    await page.route(/\/dialects\/(?:\?.*)?$/, (route) => route.fulfill({
      json: { count: results.length, results },
    }));
    await page.addInitScript(() => {
      const play = HTMLMediaElement.prototype.play;
      HTMLMediaElement.prototype.play = function trackPlayback() {
        this.addEventListener('playing', () => { window.startedAudio = this.currentSrc; }, { once: true });
        return play.call(this);
      };
    });
    const searches = [];
    page.on('request', (req) => {
      const url = new URL(req.url());
      if (url.pathname === '/entries/') searches.push(url.searchParams.get('dialect_id'));
    });
    await openVisualRoute(page, '/pages/search?dialect=all&keywords=落大雨', { persona });
    const scope = page.getByRole('button', { name: /^切换查词范围/ });
    const settings = page.getByRole('button', { name: /^设置首选口音/ });
    const dialog = page.getByRole('dialog');
    await expect(page.locator('.entry-result').first()).toBeVisible();
    const initial = searches.length;
    await settings.click();
    await expect(dialog.getByRole('heading', { name: '设置首选口音' })).toBeInViewport();
    await expect(dialog).toContainText('不改变查词范围或录音归属');
    expect(await dialog.evaluate((node) => node.contains(
      document.elementFromPoint(window.innerWidth / 2, window.innerHeight - 15),
    ))).toBe(true);
    await page.screenshot({ path: info.outputPath('accent.png') });
    const select = async (name) => {
      await dialog.getByRole('textbox').first().fill(name);
      await dialog.getByRole('button', { name: '就选这里', exact: true }).click();
      await expect(dialog).toBeHidden();
    };
    await select('江口');
    await expect(settings).toHaveAccessibleName(/江口/);
    expect(searches.length).toBe(initial);
    await page.setViewportSize({ width: 712, height: 844 });
    await scope.click();
    await expect(dialog.getByRole('heading', { name: '选择查词范围' })).toBeInViewport();
    await expect(dialog).not.toContainText('最近范围 · 江口');
    await expect(dialog).not.toContainText('账号默认口音');
    await page.screenshot({ path: info.outputPath('scope.png') });
    await select('莆仙方言');
    await expect.poll(() => searches.at(-1)).toBe('3');
    await expect(settings).toHaveAccessibleName(/江口/);
    await expect(scope).toHaveAccessibleName(/莆仙/);
    await settings.click();
    await expect(dialog).toContainText('当前首选口音');
    await expect(dialog).toContainText('最近口音');
    await dialog.getByRole('button', { name: '关闭', exact: true }).click();
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await page.locator('.entry-result').first().click();
    const play = page.getByRole('button', { name: /^播放真人录音/ }).first();
    await play.click();
    await expect.poll(() => page.evaluate(() => window.startedAudio)).toContain('fixture.wav');
    await page.goBack();
    await expect(settings).toHaveAccessibleName(/江口/);
    await expect(scope).toHaveAccessibleName(/莆仙/);
  });
}
