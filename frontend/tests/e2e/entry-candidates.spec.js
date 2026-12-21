import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

[
  { theme: 'light', hints: true },
  { theme: 'dark', hints: true },
  { theme: 'light', hints: false },
].forEach(({ theme, hints }) => {
  test(`existing word offers a recording without sending the editor draft in ${theme} (hints ${hints})`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const member = { persona: 'member', theme };
    await installVisualFixture(page, member);
    await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
      json: { hasEntryCreate: true, hasCorrections: true },
    }));
    const calls = [];
    await page.route('**/entries/dedup-candidates/**', (route) => {
      calls.push(route.request());
      const { searchParams } = new URL(route.request().url());
      const later = searchParams.get('after') === '12';
      return route.fulfill({
        json: {
          results: later
            ? [{
              id: 21,
              writing: '落大雨',
              concepts: ['暴雨'],
              sounds: ['lohdaduyu'],
              dialect: { id: 1, name: '闽语' },
            }]
            : Array.from({ length: 12 }, (_, index) => ({
              id: index + 1, writing: '落大雨', concepts: [], sounds: [],
            })),
          next_cursor: later ? null : '12',
        },
      });
    });
    await openVisualRoute(page, '/pages/recordings/create?tab=correct', member);
    const body = page.getByRole('textbox', { name: '释义、读音或修改建议' });
    await page.getByRole('textbox', { name: '方言写法' }).fill('落大雨');
    const draft = hints ? '暴雨，loh2 da1 du1 yu2，未提交说明' : '';
    if (hints) await body.fill(draft);
    const options = page.getByRole('button', { name: '为落大雨补录' });
    await expect(options).toHaveCount(3);
    await page.getByRole('button', { name: '继续查找同形词' }).click();
    await expect(options).toHaveCount(13);
    const button = hints ? options.first() : options.last();
    await expect(button).toBeVisible();
    await expect(page.getByText(hints ? /暴雨 · 读音相近/ : /暴雨/)).toBeVisible();
    await button.scrollIntoViewIfNeeded();
    expect(calls).toHaveLength(2);
    calls.forEach((request) => {
      expect(request.headers().authorization).toBeUndefined();
      expect(request.postData()).toBeNull();
      const keys = [...new URL(request.url()).searchParams.keys()].sort();
      expect(keys).toEqual(request === calls[0] ? ['dialect', 'writing'] : ['after', 'dialect', 'writing']);
    });
    await page.screenshot({ path: testInfo.outputPath(`suggest-${theme}.png`) });
    await button.click();
    await expect(page.locator('.record-page').last()).toBeVisible();
    await expect.poll(() => page.evaluate(() => getCurrentPages().at(-1).options.entry_id)).toBe('21');
    await expect.poll(() => page.evaluate(() => getCurrentPages().at(-1).options.dialect_id)).toBe('1');
    await page.evaluate(() => uni.navigateBack());
    await expect(body).toHaveValue(draft);
  });
});
