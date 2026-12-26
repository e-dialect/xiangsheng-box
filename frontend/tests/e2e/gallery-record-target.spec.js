import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

for (const found of [true, false]) {
  test(`gallery checks page two before choosing a recording target (match=${found})`, async ({ page }) => {
    await installVisualFixture(page, { persona: 'member' });
    const region = { id: 8, name: '东岸', qualified_code: '示例.东岸' };
    const topic = { id: 21, title: '示例食俗', concept_count: 1 };
    const concept = {
      id: 101, code: 'sample-cake', label: '糕', definition: '示例糕点',
      preview_variants: [{
        headword: '糕', dialect: region, place_label: region.name, featured_recording_id: 501,
      }],
    };
    await page.route(/\/lexicon\/topics\/21\//, (route) => route.fulfill({
      json: { topic, results: [concept], next: null, count: 1 },
    }));
    const pages = [];
    await page.route(/\/concepts\/101\/expressions\//, (route) => {
      const number = Number(new URL(route.request().url()).searchParams.get('page') || 1);
      pages.push(number);
      const entry = {
        entry_id: number === 1 ? 31 : 84, writing: '糕', region,
        recordings: [{ id: found && number === 2 ? 501 : 502, region }],
      };
      return route.fulfill({ json: { results: [entry], next: number === 1 ? '?page=2' : null } });
    });
    await openVisualRoute(page, '/pages/collections/details?topic_id=21&mode=gallery', { persona: 'member' });
    await page.locator('.gallery-card').getByRole('button', { name: '我来录' }).click();
    await expect(page).toHaveURL(found
      ? /recordings\/create\?.*entry_id=84(?:&|$)/
      : /concepts\/details\?.*code=sample-cake(?:&|$)/);
    expect(pages).toEqual([1, 2]);
  });
}
