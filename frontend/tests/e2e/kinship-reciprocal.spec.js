import { expect, test } from '@playwright/test';
import kinshipFixture from '../fixtures/kinship';
import { horizontalOverflow, installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`kinship collection shows reciprocal terms inline (${theme})`, async ({ page }, testInfo) => {
    await installVisualFixture(page, { theme });
    await page.route('**/local-tools/**', (route) => route.fulfill({
      json: {
        dialect: { name: '示例方言', qualified_code: 'sample' },
        packs: { kinship: { title: '亲属称谓', version: 'fixture', content: kinshipFixture() } },
      },
    }));
    await openVisualRoute(page, '/pages/collections/details?preset=kinship&mode=calculator&dialect=sample');
    const calculator = page.locator('.kinship');
    const press = (name) => calculator.getByRole('button', { name, exact: true }).click();
    const results = calculator.locator('.kinship-results');
    const reciprocal = results.locator('.kinship-reverse');
    await press('父亲');
    await expect(results).toContainText('爸爸');
    await expect(reciprocal).toContainText(/我是男性：\s*儿子/);
    await expect(reciprocal).toContainText(/我是女性：\s*女儿/);
    await reciprocal.scrollIntoViewIfNeeded();
    expect(await horizontalOverflow(page)).toBe(0);
    await page.screenshot({ path: testInfo.outputPath(`kinship-${theme}.png`) });
    await press('父亲');
    await expect(reciprocal).toContainText('孙女');
    await press('撤销一步');
    await expect(reciprocal).toContainText('女儿');
    await press('女性');
    await expect(reciprocal).toHaveCount(0);
    await press('父亲');
    await expect(reciprocal).toContainText('闺女');
    await expect(reciprocal).not.toContainText('儿子');
    await press('清空关系');
    await expect(results).toHaveCount(0);
  });
});
