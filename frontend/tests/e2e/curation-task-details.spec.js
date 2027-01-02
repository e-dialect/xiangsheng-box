import { expect, test } from '@playwright/test';
import {
  horizontalOverflow, installVisualFixture, observeRuntime, openVisualRoute,
} from './helpers/visualReviewFixture';

const city = {
  id: 11, name: '城里', qualified_code: 'tests.a', path_names: ['测试话', '城里'],
};
const coast = {
  id: 12, name: '海边', qualified_code: 'tests.b', path_names: ['测试话', '海边'],
};
const api = process.env.VISUAL_REVIEW_API_ORIGIN || 'http://localhost:8000';
const queue = '/pages/curation/index?queue=pronunciation';

function reading(id, dialect = city, status = 'disputed') {
  const writing = '甲乙丙丁戊央庚辛壬癸子丑'[id - 1];
  return {
    id,
    dialect,
    kind: 'pronunciation',
    target_type: 'pronunciation',
    title: `${writing} · 方案转写 oeng1`,
    summary: '核对原标音和口音范围',
    actions: ['reviewed', 'disputed', 'rejected'],
    review: {
      entry_id: id + 15,
      writing,
      status,
      gloss: `示例解释${id}`,
      plan: 'oeng1',
      original: 'oeng1',
      ipa: 'œŋ533',
      register: '',
      context: '本调',
      unspecified: false,
      entry_sources: [],
      sources: [`示例辞书第${id}页`],
      reasons: ['声调待核'],
      alternatives: ['另一读音'],
      recording_id: null,
      examples: [],
    },
  };
}

async function openTasks(page, theme) {
  const runtime = observeRuntime(page);
  const requests = [];
  const posts = [];
  const evidence = [];
  let lostAccess = false;
  await installVisualFixture(page, { persona: 'member', theme });
  await page.route(`${api}/**`, async (route) => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
    if (pathname === '/dialects/') return route.fulfill({ json: { results: [city, coast] } });
    if (pathname === '/curation/') {
      return route.fulfill({ json: { grants: [], pending: { pronunciations: 12 } } });
    }
    if (pathname === '/curation/tasks/') {
      requests.push(Object.fromEntries(searchParams));
      if (lostAccess) return route.fulfill({ status: 403, json: { message: '整理授权已变更' } });
      const tasks = Array.from({ length: 10 }, (_, i) => reading(i + 1));
      tasks.push(reading(11, coast), reading(12, city, 'draft'));
      const results = tasks.filter(({ dialect, review }) => (
        (!searchParams.has('status') || searchParams.get('status') === review.status)
        && (!searchParams.has('dialect_prefix') || searchParams.get('dialect_prefix') === dialect.qualified_code)
      ));
      return route.fulfill({ json: { results, next_cursor: null } });
    }
    if (pathname === '/curation/actions/' && request.method() === 'POST') {
      posts.push(request.postDataJSON());
      return route.fulfill({ status: 201, json: { id: 101 } });
    }
    if (pathname.startsWith('/evidence-records/') || pathname.startsWith('/files/recording-media/')) {
      evidence.push([pathname, searchParams.get('entry_id')]);
      return route.fulfill({ status: 403, json: { message: '不可见的合成证据' } });
    }
    return route.fallback();
  });
  await openVisualRoute(page, queue, { persona: 'member' });
  const cards = page.locator('.task-card');
  await expect(cards).toHaveCount(12);
  return {
    cards,
    requests,
    posts,
    evidence,
    runtime,
    revoke() { lostAccess = true; },
  };
}

const layouts = [['light', 390], ['dark', 390], ['light', 1440], ['dark', 1440]];
layouts.forEach(([theme, width]) => {
  test(`pronunciation review keeps the filtered card in view and confirms only on demand (${theme} ${width})`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    const {
      cards, requests, posts, evidence, runtime,
    } = await openTasks(page, theme);
    await expect(page.locator(`.page-shell.theme-${theme}`).filter({ has: cards })).toBeVisible();
    const state = page.getByRole('group', { name: '筛选待办状态' });
    await state.getByText('有分歧', { exact: true }).click();
    await expect(cards).toHaveCount(11);
    const region = page.getByRole('group', { name: '按方言筛选待办' });
    await region.getByRole('button', { name: '测试话 · 城里', exact: true }).press('Enter');
    await expect(cards).toHaveCount(10);
    expect(requests.at(-1)).toEqual({
      limit: '12', kind: 'pronunciation', status: 'disputed', dialect_prefix: city.qualified_code,
    });
    const reads = requests.length;
    const card = cards.nth(5);
    await expect(card).toContainText('央');
    await expect(card).toContainText('oeng1');
    await expect(card).toContainText('示例解释6');
    await expect(card).toContainText('声调待核');
    await expect(card.locator('.review-details, .task-actions')).toHaveCount(0);
    const open = card.getByText('查看详情', { exact: true });
    await open.scrollIntoViewIfNeeded();
    await open.click();
    const details = card.locator('.review-details');
    await expect(details).toContainText('示例辞书第6页');
    await expect(details).toContainText('原标音');
    await expect(details).toContainText('œŋ533');
    await expect(details).toContainText('另一读音');
    await expect(details.getByText('补证或建议修改', { exact: true })).toBeVisible();
    await expect(details.getByText('试听真人录音', { exact: true })).toHaveCount(0);
    await expect(card.locator('.task-actions')).toBeVisible();
    await expect(page.locator('.review-details')).toHaveCount(1);
    expect(await horizontalOverflow(page)).toBe(0);
    await details.scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`pronunciation-${theme}-${width}.png`) });
    await card.getByText('收起详情', { exact: true }).click();
    await expect(open).toBeInViewport();
    await expect(card.locator('.review-details, .task-actions')).toHaveCount(0);
    await expect(region.locator('[aria-current="true"]')).toContainText('城里');
    await expect(state.getByRole('button', { name: '有分歧' })).toHaveAttribute('aria-pressed', 'true');
    await open.click();
    await card.locator('.task-actions').getByText('核对通过', { exact: true }).click();
    const panel = card.locator('.decision-panel');
    await panel.getByText('读音与当地一致', { exact: true }).click();
    expect(posts).toEqual([]);
    await panel.getByText('确认核对通过', { exact: true }).click();
    await expect(cards).toHaveCount(9);
    await expect(page.locator('.worklist')).not.toContainText('央');
    expect(posts).toEqual([{
      action_type: 'review',
      target_type: 'pronunciation',
      target_id: 6,
      changes: { status: 'reviewed' },
      reason: '读音与当地一致',
    }]);
    expect(requests).toHaveLength(reads);
    expect(evidence).toEqual([]);
    expect(runtime.filter(({ type }) => type === 'pageerror')).toEqual([]);
  });
});

test('return from restricted evidence to the same filtered task and scroll position', async ({ page }) => {
  const {
    cards, requests, evidence, posts,
  } = await openTasks(page, 'light');
  const state = page.getByRole('group', { name: '筛选待办状态' });
  await state.getByText('有分歧', { exact: true }).click();
  await expect(cards).toHaveCount(11);
  const reads = requests.length;
  const card = cards.nth(5);
  await card.getByText('查看详情', { exact: true }).click();
  const material = card.getByText('查看材料与详情', { exact: true });
  await material.scrollIntoViewIfNeeded();
  const scrollTop = () => material.evaluate((el) => el.closest('.shell-scroll').scrollTop);
  const position = await scrollTop();
  expect(position).toBeGreaterThan(0);
  await material.click();
  await expect(page).toHaveURL(/entry-review\?entry_id=21$/u);
  const reader = page.locator('.page-shell').filter({ has: page.locator('.review-layout') });
  await expect(reader).toContainText('当前账号不允许执行此操作');
  await expect(reader).not.toContainText('不可见的合成证据');
  expect(evidence).toEqual([['/evidence-records/', '21']]);
  await reader.locator('.shell-back').click();
  await expect(page).toHaveURL(/curation\/index/u);
  await expect(material).toBeVisible();
  await expect(material).toBeInViewport();
  await expect.poll(scrollTop).toBe(position);
  await expect(card.locator('.review-details')).toContainText('示例辞书第6页');
  await expect(state.getByRole('button', { name: '有分歧' })).toHaveAttribute('aria-pressed', 'true');
  expect(requests).toHaveLength(reads);
  expect(posts).toEqual([]);
});

test('a lost grant clears previously expanded evidence without fetching private records', async ({ page }) => {
  const {
    cards, posts, evidence, revoke,
  } = await openTasks(page, 'dark');
  await cards.first().getByText('查看详情', { exact: true }).click();
  await expect(cards.first().locator('.review-details')).toContainText('示例辞书第1页');
  revoke();
  await page.getByText('刷新待办', { exact: true }).click();
  await expect(page.getByText('工作台暂时没有加载出来')).toBeVisible();
  await expect(cards).toHaveCount(0);
  await expect(page.locator('.review-details, .task-actions')).toHaveCount(0);
  await expect(page.locator('body')).not.toContainText('示例辞书第1页');
  await expect(page.locator('body')).not.toContainText('不可见的合成证据');
  expect(evidence).toEqual([]);
  expect(posts).toEqual([]);
});
