import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test('long speaker consent labels fit a narrow screen at double text size', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await installVisualFixture(page, { persona: 'member' });
  await openVisualRoute(page, '/pages/recordings/create', { persona: 'member' });
  const button = page.getByRole('button', { name: '帮他人录，发声人已口头同意' });
  const label = button.locator('.t-button__content');
  await label.evaluate((el) => {
    el.style.fontSize = `${2 * parseFloat(getComputedStyle(el).fontSize)}px`;
  });
  const bounds = await label.evaluate((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const text = range.getBoundingClientRect();
    const control = el.closest('[role="button"]').getBoundingClientRect();
    return { left: text.left, right: text.right, height: text.height, buttonHeight: control.height };
  });
  expect(bounds.left).toBeGreaterThanOrEqual(0);
  expect(bounds.right).toBeLessThanOrEqual(320);
  expect(bounds.height).toBeLessThanOrEqual(bounds.buttonHeight + 1);
});

['light', 'dark'].forEach((theme) => {
  [{ width: 390, height: 844 }, { width: 1440, height: 900 }].forEach((viewport) => {
    test(`missing recording step clears the sticky toolbar in ${theme}-${viewport.width}`, async ({ page }, testInfo) => {
      await page.setViewportSize(viewport);
      await installVisualFixture(page, { persona: 'member', theme });
      await openVisualRoute(page, '/pages/recordings/create?dialect_id=3', { persona: 'member' });
      const submit = page.getByRole('button', { name: '同意并提交审核', exact: true });
      const section = page.locator('#record-required-audio');
      const toolbar = page.locator('.record-tools');
      await expect(page.getByRole('textbox', { name: '大意', exact: true })).toBeVisible();
      const assertMissingStepVisible = async () => {
        await submit.press('Enter');
        await expect(section.getByRole('alert')).toHaveText('请先录音或选择一段音频');
        await expect.poll(async () => {
          const target = await section.boundingBox();
          const tools = await toolbar.boundingBox();
          return target.y - tools.y - tools.height;
        }).toBeGreaterThanOrEqual(-1);
        await expect(section.getByText('录下这句乡音', { exact: true })).toBeInViewport();
        await expect(page.getByRole('button', { name: '选择本地录音', exact: true })).toBeInViewport();
      };
      await assertMissingStepVisible();
      await assertMissingStepVisible();
      await page.screenshot({ path: testInfo.outputPath(`validation-${theme}-${viewport.width}.png`) });
    });
  });
});
