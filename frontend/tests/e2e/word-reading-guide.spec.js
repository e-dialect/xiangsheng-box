import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const writing = '例字';
const region = { id: 9, name: '示例方言', qualified_code: '示例.甲' };

async function wordPage(page, available) {
  await installVisualFixture(page);
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasReadingScheme: available && new URL(route.request().url()).searchParams.get('dialect') === region.qualified_code },
  }));
  await page.route('**/lexicon/forms/**', (route) => route.fulfill({
    json: {
      writing,
      results: [{
        id: 5,
        entry_id: 5,
        writing,
        region,
        gloss: '合成例词',
        recordings: [],
        pronunciations: [{
          id: 3, region, romanization: 'ab', status: 'reviewed',
        }],
      }],
    },
  }));
  await page.goto(`/pages/concepts/word?writing=${encodeURIComponent(writing)}`);
  await expect(page.locator('#word-reading-panel')).toBeVisible();
}

test('opens the selected word reading scheme and returns to the word', async ({ page }) => {
  await wordPage(page, true);
  await page.route('**/local-tools/**', (route) => route.fulfill({
    json: {
      dialect: region,
      packs: {
        pinyin: {
          title: '示例方案',
          version: 'sample-1',
          source: '测试夹具',
          accent: region.name,
          content: { sections: [{ title: '说明', text: '示例字按本地音系拼读。' }] },
        },
      },
    },
  }));
  const materials = page.waitForRequest((request) => new URL(request.url()).pathname === '/local-tools/');
  await page.getByRole('button', { name: '查看拼音方案' }).click();
  expect(new URL((await materials).url()).searchParams.get('dialect')).toBe(region.qualified_code);
  await expect(page.locator('.material-source')).toContainText('测试夹具');
  await page.goBack();
  await expect(page.locator('#word-reading-panel')).toBeVisible();
  expect(new URL(page.url()).searchParams.get('writing')).toBe(writing);
});

test('a word with no published reading scheme has no guide action', async ({ page }) => {
  await wordPage(page, false);
  await expect(page.getByRole('button', { name: '查看拼音方案' })).toHaveCount(0);
});
