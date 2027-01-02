import { test, expect } from '@playwright/test';
import { fixtureWav, installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`smart search keeps source evidence and cancels inferred scopes in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme, persona: 'member' });
    const queries = [];
    await page.route(/\/entries\/\?/, (route) => {
      const query = Object.fromEntries(new URL(route.request().url()).searchParams);
      queries.push(query);
      const scoped = query.infer_dialect !== '0';
      const entry = {
        id: 22,
        display_writing: '近音词',
        summary: '相近候选',
        match_info: { kind: 'reverse_sandhi', label: '按连读实音匹配' },
      };
      return route.fulfill({
        json: {
          count: scoped ? 2 : 0,
          results: scoped ? [
            { id: 21, display_writing: '示例词', summary: '示例大意' }, entry,
          ] : [],
          search_meta: {
            normalized_query: '示例词',
            inferred_dialect: scoped ? { id: 3, name: '仙游' } : null,
            answer_summary: scoped ? [{
              entry_id: 21,
              writings: ['示例词', '示例辭'],
              glosses: ['示例大意', '第二义项'],
              readings: [{ dialect: '仙游', ipa: 'a', recording_ids: [] }],
              source_count: 2,
              recording_count: 0,
            }] : [],
          },
        },
      });
    });
    await openVisualRoute(page, '/pages/search', { persona: 'member' });
    const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
    await input.fill('「示例词」怎么读？');
    await input.press('Enter');
    await expect(page.locator('.answers')).toContainText('第二义项');
    await expect(page.locator('.answers')).toContainText('2 处书证');
    await expect(page.getByText('按连读实音匹配')).toBeVisible();
    expect(queries[0]).toMatchObject({ raw_q: '「示例词」怎么读？', search: '示例词' });
    await page.getByRole('button', { name: /已按问句定位/ }).click();
    await expect(page.locator('.answers')).toHaveCount(0);
    await expect(page.getByText(/目前资料还不足以可靠回答这个问题/)).toBeVisible();
    expect(queries.at(-1).infer_dialect).toBe('0');
    await page.getByRole('button', { name: '录一段，让大家帮忙整理' }).click();
    await expect(page.getByRole('searchbox', { name: '查找词条' })).toHaveValue('示例词');
    await expect(page.locator('#record-required-gloss textarea')).toHaveValue('');
  });

  test(`guest confirms an ephemeral audio lookup and opens a candidate in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { theme });
    const uploads = [];
    await page.route(/\/heritage\/translate\/\?/, (route) => {
      const request = route.request();
      if (request.method() === 'GET') return route.fulfill({ json: { phone_search: { lookup: true } } });
      uploads.push(request.url());
      const items = ['甲', '乙', '丙'].map((text, index) => ({
        text, entry_id: index + 21, label: '示例地', tone: '1', ipa: 'a', recording_ids: [],
      }));
      return route.fulfill({ json: { status: 'candidates', kind: 'lookup', candidates: [{ items }] } });
    });
    await openVisualRoute(page, '/pages/search?dialect_id=3');
    await page.getByRole('button', { name: '听音查字词' }).click();
    const panel = page.locator('.voice-lookup');
    const chooser = page.waitForEvent('filechooser');
    await panel.getByText('选择本地录音', { exact: true }).click();
    await (await chooser).setFiles({ name: 'sample.wav', mimeType: 'audio/wav', buffer: fixtureWav() });
    await expect(panel.getByText('确认并查找')).toBeVisible();
    expect(uploads).toHaveLength(0);
    await panel.getByText('确认并查找').click();
    await expect(panel.getByText(/未识别声调/)).toBeVisible();
    expect(uploads).toHaveLength(1);
    expect(new URL(uploads[0]).searchParams.get('dialect_id')).toBe('3');
    await expect(panel.getByRole('button', { name: '乙' })).toHaveCount(0);
    await panel.getByRole('button', { name: /展开同音候选/ }).click();
    await panel.getByRole('button', { name: '乙' }).click();
    await expect(page).toHaveURL(/entries\/detail\S*id=22/);
  });
});

test('a model outage leaves the text and approximate spelling route available', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page);
  await page.route(/\/heritage\/translate\/\?/, (route) => route.fulfill(
    route.request().method() === 'GET'
      ? { json: { phone_search: { lookup: true } } }
      : { status: 503, json: { message: '模型不可用' } },
  ));
  await page.route(/\/entries\/\?/, (route) => route.fulfill({
    json: {
      count: 1,
      results: [{
        id: 21,
        display_writing: '示例字',
        match_info: { kind: 'homophone_approx', label: '近音候选', matched_text: '阿巴' },
      }],
    },
  }));
  await openVisualRoute(page, '/pages/search?dialect_id=3');
  const mic = page.getByRole('button', { name: '听音查字词' });
  await mic.click();
  const chooser = page.waitForEvent('filechooser');
  await page.locator('.voice-lookup').getByText('选择本地录音', { exact: true }).click();
  await (await chooser).setFiles({ name: 'sample.wav', mimeType: 'audio/wav', buffer: fixtureWav() });
  await page.getByText('确认并查找').click();
  await expect(mic).toHaveCount(0);
  const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
  await input.fill('读起来像阿巴的是什么字');
  await input.press('Enter');
  await expect(page.getByText('按近音「阿巴」为你找到以下词条')).toBeVisible();
  await expect(page.getByText('近音候选', { exact: true })).toBeVisible();
});

test('empty meaning lookup carries an editable gloss and leaves the speaker region unconfirmed', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installVisualFixture(page, { theme: 'light', persona: 'member' });
  await page.route(/\/entries\/\?/, (route) => route.fulfill({
    json: {
      count: 0,
      results: [],
      search_meta: {
        normalized_query: '吃早饭',
        intent: 'ASK_HOW_TO_SAY',
        route: 'ROUTE_CONCEPT_BM25',
        inferred_dialect: { id: 3, name: '仙游' },
        answer_summary: [],
      },
    },
  }));
  await openVisualRoute(page, '/pages/search', { persona: 'member' });
  const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
  await input.fill('吃早饭用仙游话怎么说？');
  await input.press('Enter');
  await page.getByRole('button', { name: '录一段，让大家帮忙整理' }).click();
  const gloss = page.locator('#record-required-gloss textarea');
  await expect(gloss).toHaveValue('吃早饭');
  await expect(page.getByText('由查词带入，请核对大意后再投稿。')).toBeVisible();
  await expect(page.getByRole('button', { name: /确认使用搜索地区/ })).toBeVisible();
  await gloss.fill('早上吃饭');
  await expect(gloss).toHaveValue('早上吃饭');
});

test('empty sound lookup switches modes only on request and keeps the chosen region', async ({ page }) => {
  await installVisualFixture(page, { persona: 'guest' });
  const queries = [];
  await page.route(/\/entries\/\?/, (route) => {
    const query = Object.fromEntries(new URL(route.request().url()).searchParams);
    queries.push(query);
    const rows = query.mode === 'sound' ? [] : [{ id: 21, display_writing: '示例词', summary: '合成释义' }];
    return route.fulfill({ json: { count: rows.length, results: rows } });
  });
  await openVisualRoute(page, '/pages/search?dialect_id=3&mode=sound&sound_scope=cross_accent');
  const input = page.getByRole('searchbox', { name: '方言拼音或国际音标' });
  await input.fill('dṳ̂');
  await input.press('Enter');
  await expect(page.getByText(/试试去掉声调/)).toBeVisible();
  expect(queries.at(-1)).toMatchObject({
    search: 'dṳ̂', mode: 'sound', sound_scope: 'cross_accent', dialect_id: '3',
  });
  await page.getByRole('button', { name: '改用综合搜索' }).click();
  await expect(page.getByText('示例词', { exact: true }).first()).toBeVisible();
  expect(queries.at(-1)).toMatchObject({ search: 'dṳ̂', dialect_id: '3' });
  expect(queries.at(-1)).not.toHaveProperty('sound_scope');
  expect(queries.at(-1).mode || 'all').toBe('all');
});
