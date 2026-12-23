import { test, expect } from '@playwright/test';
import decode from './helpers/decodePoster';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const region = { id: 7, name: '河口', path_names: ['河口'] };
const reading = {
  id: 51, dialect: region, status: 'reviewed', plan_romanization: 'lo2 ho3',
};
const entry = {
  id: 21,
  status: 'reviewed',
  visibility: true,
  publication_state: 'public',
  display_writing: '落雨',
  summary: '下雨',
  usage_dialect: region,
  in_writing_index: true,
  senses: [{
    id: 41, sense_number: 1, status: 'reviewed', gloss: '下雨',
  }],
  pronunciation_variants: [reading],
  writings: [],
  concepts: [],
};
const path = '/pages/entries/details?id=21&reading=51&sense=41';
const entryApi = /\/entries\/21\/(?:\?.*)?$/;
const preview = (page) => page.locator('.lexicon-poster__image');

function anonymous(route) {
  const headers = route.request().headers();
  expect(headers).not.toHaveProperty('authorization');
  expect(headers).not.toHaveProperty('x-visitor-id');
}

async function save(page, file) {
  await expect(preview(page)).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: '保存图片' }).click();
  await (await download).saveAs(file);
  return decode(file);
}

test('the downloaded entry card reopens the public reading and sense without the original query', async ({ page, baseURL }, info) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.route(entryApi, (route) => route.fulfill({ json: entry }));
  await page.goto(`${path}&source=untrusted`);
  const button = page.getByRole('button', { name: '生成词条卡片' });
  await expect(button).toBeVisible();
  let checks = 0;
  await page.route(entryApi, (route) => {
    anonymous(route);
    checks += 1;
    return route.fulfill({ json: entry });
  }, { times: 2 });
  await button.click();
  const link = await save(page, info.outputPath('entry.png'));
  expect(checks).toBe(2);
  expect(link).toBe(new URL(path, baseURL).href);
  await page.goto(link);
  const heading = page.locator('.entry-hero__title');
  await expect(heading).toHaveAccessibleName('落雨读音');
  await expect(heading).toHaveText(/落.*雨/);
  await expect(heading).toHaveText(/lo2.*ho3/);
  await expect(page.locator('.sense-row--highlight')).toContainText('下雨');
});

test('a changed selection or withdrawal cancels the card download', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  let response = entry;
  await page.route(entryApi, (route) => route.fulfill({ json: response }));
  await page.goto(path);
  await page.getByRole('button', { name: '生成词条卡片' }).click();
  await expect(preview(page)).toBeVisible();
  let downloads = 0;
  page.on('download', () => { downloads += 1; });
  response = { ...entry, display_writing: '下雨' };
  await page.getByRole('button', { name: '保存图片' }).click();
  await expect(page.getByText(/内容已更新/)).toBeVisible();
  response = { ...entry, visibility: false };
  await page.getByRole('button', { name: '保存图片' }).click();
  await expect(preview(page)).toHaveCount(0);
  expect(downloads).toBe(0);
});

test('a comparison card scans into the concept map and is withdrawn with its public regions', async ({ page, baseURL }, info) => {
  await installVisualFixture(page, { theme: 'dark' });
  const rows = ['河口', '南山', '水边', '湖东'].map((name, i) => ({
    id: i + 1,
    entry_id: 21 + i,
    relation_type: 'exact',
    writing: i ? '落雨' : '下雨',
    region: { id: 7 + i, name, path_names: [name] },
    pronunciations: [{
      ...reading,
      id: 51 + i,
      plan_romanization: i ? 'lo2 ho3' : 'ha1 ho3',
      region: { id: 7 + i, name, path_names: [name] },
    }],
  }));
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({ json: { hasAtlas: true } }));
  await page.route('**/lexicon/atlas/**', (route) => route.fulfill({ json: { points: [] } }));
  let available = rows;
  await page.route('**/concepts/1/expressions/**', (route) => {
    if (route.request().url().includes('page_size=')) anonymous(route);
    return route.fulfill({ json: { results: available } });
  });
  await page.goto('/pages/concepts/details?id=1&place=ignored');
  const button = page.getByRole('button', { name: '生成各地说法卡片' });
  await button.click();
  const link = await save(page, info.outputPath('regions.png'));
  expect(link).toBe(new URL('/pages/concepts/details?id=1&view=map', baseURL).href);
  await page.goto(link);
  await expect(page.locator('.lexicon-atlas')).toBeVisible();
  await button.click();
  await expect(preview(page)).toBeVisible();
  available = rows.slice(0, 2);
  await page.getByRole('button', { name: '保存图片' }).click();
  await expect(preview(page)).toHaveCount(0);
  await page.reload();
  await expect(page.locator('.concept-title')).toBeVisible();
  await expect(button).toHaveCount(0);
});
