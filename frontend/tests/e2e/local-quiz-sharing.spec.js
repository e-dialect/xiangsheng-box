import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const dialect = '示例';
const pack = {
  version: 'practice-1',
  title: '示例题集',
  accent: dialect,
  source: '自动化测试夹具',
  content: {
    questions: [{
      prompt: '选出甲', options: ['甲', '乙'], answer: 0, explanation: '第一项是甲',
    }],
  },
};
const route = `/pages/phonology/filter?tool=quiz&dialect=${encodeURIComponent(dialect)}`;

async function setup(page, quiz) {
  await installVisualFixture(page);
  await page.route('**/local-tools/**', (request) => request.fulfill({
    json: {
      dialect: { name: dialect, qualified_code: dialect },
      packs: quiz ? { quiz } : {},
      quiz_unavailable: !quiz,
    },
  }));
}

test('a finished local quiz shares just the version for a fresh reader', async ({ page, browser }) => {
  await setup(page, pack);
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'share', { value: async ({ url }) => { window.sharedQuizUrl = url; } });
  });
  await page.goto(route);
  await page.getByRole('button', { name: '甲', exact: true }).click();
  await page.getByRole('button', { name: '查看结果与解析' }).click();
  await expect(page.locator('.quiz-review')).toContainText('第一项是甲');
  await page.getByRole('button', { name: '分享这组题' }).click();
  const shared = new URL(await page.evaluate(() => window.sharedQuizUrl));
  expect(shared.searchParams.get('quiz')).toBe(pack.version);
  expect(shared.searchParams.get('dialect')).toBe(dialect);
  expect(shared.searchParams.get('tool')).toBe('quiz');
  expect([...shared.searchParams.keys()].sort()).toEqual(['dialect', 'quiz', 'share_kind', 'tool']);
  const reader = await browser.newPage();
  try {
    await setup(reader, pack);
    await reader.goto(shared.href);
    await expect(reader.locator('.quiz-step')).toContainText('第 1 题');
    await expect(reader.getByRole('button', { name: '查看结果与解析' })).toBeDisabled();
    await expect(reader.locator('.quiz-review')).toHaveCount(0);
  } finally {
    await reader.close();
  }
});

[
  ['empty', { ...pack, content: { questions: [] } }, '这组题暂时没有可作答的题目'],
  ['withdrawn', null, '分享的这组题暂不可用'],
].forEach(([label, quiz, message]) => {
  test(`a ${label} shared quiz has a recovery action instead of a score`, async ({ page }) => {
    await setup(page, quiz);
    await page.goto(`${route}&quiz=practice-1`);
    await expect(page.getByText(message, { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '选择方言' })).toBeVisible();
    await expect(page.locator('.quiz-flow')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '分享这组题' })).toHaveCount(0);
  });
});

test('phonology selector drills into the scoped directory and fetches only the selected point', async ({ page }, testInfo) => {
  const points = Array.from({ length: 8 }, (_, index) => {
    const region = index < 4 ? 'a' : 'b';
    const name = `测试点${index + 1}`;
    return {
      id: 100 + index,
      qualified_code: `tests.${region}.p${index}`,
      name,
      path_names: ['测试话', region === 'a' ? '甲片' : '乙片', name],
    };
  });
  const queried = [];
  await installVisualFixture(page);
  await page.route('**/dialects/**', (route) => route.fulfill({
    json: { results: points, next: null },
  }));
  await page.route('**/local-tools/**', (route) => {
    const code = new URL(route.request().url()).searchParams.get('dialect');
    queried.push(code);
    return route.fulfill({
      json: { dialect: points.find((point) => point.qualified_code === code), packs: {} },
    });
  });
  await page.goto('/pages/phonology/filter?tool=sounds&dialect=tests.b.p7');
  await expect(page.locator('.tools-region')).toHaveText('测试点8');
  await page.getByRole('button', { name: '选择方言' }).click();
  const filter = page.getByRole('group', { name: '选择查音方言' });
  await filter.getByRole('button', { name: '测试话 · 甲片', exact: true }).press('Enter');
  await expect(filter.getByRole('button', { name: '测试话 · 甲片 · 测试点1' })).toBeVisible();
  expect(queried).toEqual(['tests.b.p7']);
  await page.screenshot({ path: testInfo.outputPath('phonology-dialect-filter.png') });
  await filter.getByRole('button', { name: '测试话 · 甲片 · 测试点1' }).click();
  await expect(page.locator('.tools-region')).toHaveText('测试点1');
  expect(queried).toEqual(['tests.b.p7', 'tests.a.p0']);
});
