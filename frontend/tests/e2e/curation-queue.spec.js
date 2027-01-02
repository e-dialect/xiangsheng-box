import { expect, test } from '@playwright/test';
import {
  fixtureWav, horizontalOverflow, installVisualFixture, observeRuntime, openVisualRoute,
} from './helpers/visualReviewFixture';

const revision = '2026-12-01T00:00:00Z';

function recording(id) {
  return {
    id, kind: 'recording', target_type: 'recording', actions: ['published', 'rejected'],
    revision, media_id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
    title: ['落大雨', '食早饭', '月亮', '红团', '出门'][id - 1],
    dialect: { id: 3, name: '莆田', path_names: ['闽语', '莆仙方言', '莆田'] },
    summary: '核对地区范围、原始大意与授权 · 本人发声',
  };
}

for (const theme of ['light', 'dark']) {
  test(`curation queue prefetch, protected listening and delayed decisions (${theme})`, async ({ page }, testInfo) => {
    const runtime = observeRuntime(page);
    const posts = [];
    const pages = [];
    const audio = [];
    await installVisualFixture(page, { persona: 'member', theme });
    await page.route('http://localhost:8000/**', async (route) => {
      const request = route.request();
      const { pathname, searchParams } = new URL(request.url());
      if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
      if (pathname === '/curation/tasks/') {
        const cursor = searchParams.get('cursor');
        pages.push(cursor);
        const results = (cursor === 'next' ? [4, 5] : [1, 2, 3]).map(recording);
        return route.fulfill({ json: { count: results.length, results, next_cursor: cursor ? null : 'next' } });
      }
      if (pathname.startsWith('/files/recording-media/')) {
        audio.push({ method: request.method(), id: Number(pathname.slice(-13, -1)), auth: request.headers().authorization });
        return route.fulfill({ contentType: 'audio/wav', body: request.method() === 'GET' ? fixtureWav() : '' });
      }
      if (/^\/recordings\/[1-5]\/$/.test(pathname)) {
        const task = recording(Number(pathname.split('/')[2]));
        return route.fulfill({ json: { ...task, status: 'draft', updated_at: revision } });
      }
      if (pathname === '/curation/actions/' && request.method() === 'POST') {
        posts.push(request.postDataJSON());
        return route.fulfill({ status: 201, json: { id: 51 } });
      }
      return route.fallback();
    });
    await openVisualRoute(page, '/pages/curation/index', { persona: 'member' });
    const cards = page.locator('.task-card');
    await expect(cards).toHaveCount(3);
    await expect.poll(() => pages).toEqual([null, 'next']);
    expect(audio).toEqual([]);
    expect(await horizontalOverflow(page)).toBe(0);
    const first = cards.first();
    await first.getByText('试听录音').click();
    await expect.poll(() => audio.length).toBe(3);
    expect(audio.map(({ id }) => id).sort()).toEqual([1, 2, 3]);
    expect(audio.every(({ auth }) => auth === 'Bearer visual-review-token')).toBe(true);
    await cards.nth(1).getByText('试听录音').click();
    await expect.poll(() => audio.some(({ id, method }) => id === 2 && method === 'HEAD')).toBe(true);
    await expect(cards.nth(1).getByText('停止试听')).toBeVisible();
    await expect(first.getByText('试听录音')).toBeVisible();
    await first.getByText('通过并发布').click();
    await expect(page.locator('.undo-bar')).toBeInViewport();
    await page.screenshot({ path: testInfo.outputPath(`queue-${theme}.png`) });
    await page.locator('.undo-bar').getByRole('button', { name: '撤销', exact: true }).click();
    await expect(page.locator('.undo-bar')).toHaveCount(0);
    expect(posts).toHaveLength(0);
    await page.locator('.page-shell .shell-scroll').last().evaluate((el) => {
      el.scrollTop = el.scrollHeight - el.clientHeight - 220;
    });
    await expect(cards).toHaveCount(5);
    expect(pages).toEqual([null, 'next']);
    await first.getByText('退回 · 听不清').click();
    await expect.poll(() => posts.length, { timeout: 8000 }).toBe(1);
    expect(posts[0]).toEqual({
      action_type: 'review', target_type: 'recording', target_id: 1,
      changes: { status: 'rejected', revision }, reason: '录音不清晰，请重新录制',
    });
    await expect(cards).toHaveCount(4);
    await expect(first).toContainText('食早饭');
    expect(pages).toEqual([null, 'next']);
    expect(runtime.filter(({ type }) => type === 'pageerror')).toEqual([]);
  });
}

test('an outdated decision refreshes the queue and a temporary failure allows a manual retry', async ({ page }) => {
  const posts = [];
  let reads = 0;
  await installVisualFixture(page, { persona: 'member' });
  await page.route('http://localhost:8000/**', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
    if (pathname === '/curation/tasks/') {
      reads += 1;
      const ids = reads === 1 ? [1, 2, 3] : [2, 3];
      return route.fulfill({ json: { count: ids.length, results: ids.map(recording), next_cursor: null } });
    }
    if (pathname === '/curation/actions/' && route.request().method() === 'POST') {
      posts.push(route.request().postDataJSON());
      if (posts.length === 1) return route.fulfill({ status: 400, json: {
        code: 400, message: '请求参数校验失败',
        data: { 'changes.revision': { code: 'invalid', message: '录音已更新，请重新试听后处理' } },
      } });
      if (posts.length === 2) return route.abort('connectionreset');
      return route.fulfill({ status: 201, json: { id: 51 } });
    }
    return route.fallback();
  });
  await openVisualRoute(page, '/pages/curation/index', { persona: 'member' });
  const cards = page.locator('.task-card');
  await expect(cards).toHaveCount(3);
  await cards.first().getByText('通过并发布').click();
  await expect(page.locator('.undo-bar')).toContainText('3 秒内可取消，提交后不可撤销');
  await expect(cards).toHaveCount(2, { timeout: 8000 });
  await expect(cards.first()).toContainText('食早饭');
  expect(posts[0].target_id).toBe(1);
  await cards.first().getByText('退回 · 听不清').click();
  const retry = cards.first().getByRole('button', { name: '确认退回', exact: true });
  await expect(retry).toBeEnabled({ timeout: 8000 });
  await expect.poll(() => posts.length).toBe(2);
  await retry.click();
  await expect(cards).toHaveCount(1);
  expect(posts).toHaveLength(3);
  expect(posts[2]).toEqual(posts[1]);
  expect(reads).toBe(2);
});

test('region filtering preserves authorized next-page tasks and supports keyboard reset', async ({ page }, testInfo) => {
  const area = (id, code, name, path_names) => ({ id, qualified_code: code, name, path_names });
  const regionA = area(11, 'tests.a', '甲片', ['测试话', '甲片']);
  const regionB = area(12, 'tests.ab', '乙片', ['测试话', '乙片']);
  const regionChild = area(13, 'tests.a.x', '测试点', ['测试话', '甲片', '测试点']);
  await installVisualFixture(page, { persona: 'member' });
  await page.route('http://localhost:8000/dialects/**', (route) => route.fulfill({
    json: { results: [regionA, regionB, regionChild] },
  }));
  const pages = [];
  await page.route('http://localhost:8000/curation/tasks/**', (route) => {
    const params = new URL(route.request().url()).searchParams;
    const next = params.get('cursor');
    const prefix = params.get('dialect_prefix');
    pages.push([prefix, next]);
    const initial = [{ ...recording(1), dialect: regionA }];
    if (!prefix) initial.push({ ...recording(2), dialect: regionB });
    const results = next ? [{ ...recording(3), dialect: regionChild }] : initial;
    return route.fulfill({ json: { results, next_cursor: next ? null : 'next' } });
  });
  await openVisualRoute(page, '/pages/curation/index', { persona: 'member' });
  const filter = page.getByRole('group', { name: '按方言筛选待办' });
  const region = filter.getByRole('button', { name: '测试话 · 甲片', exact: true });
  await region.press('Enter');
  await expect(filter.locator('[aria-current="true"]')).toBeFocused();
  await expect(page.locator('.task-card')).toHaveCount(1);
  await page.getByRole('button', { name: '加载更多待办' }).click();
  await expect(page.locator('.task-card')).toHaveCount(2);
  await expect(page.locator('.task-card').filter({ hasText: '月亮' })).toHaveCount(1);
  await page.screenshot({ path: testInfo.outputPath('curation-dialect-filter.png') });
  await filter.getByRole('button', { name: '清除方言筛选' }).press('Space');
  await expect(page.locator('.task-card')).toHaveCount(2);
  await page.getByRole('button', { name: '加载更多待办' }).click();
  await expect(page.locator('.task-card')).toHaveCount(3);
  expect(pages).toContainEqual(['tests.a', 'next']);
});

test('a late prefetch cannot cross region and status changes', async ({ page }) => {
  const regionA = { id: 11, qualified_code: 'tests.a', name: '甲片', path_names: ['测试话', '甲片'] };
  const regionB = { id: 12, qualified_code: 'tests.b', name: '乙片', path_names: ['测试话', '乙片'] };
  // Include an otherwise matching row in the old response so local
  // dialect filtering alone cannot hide an invalid append.
  const pages = [];
  let releaseOld;
  let oldReleased = false;
  await installVisualFixture(page, { persona: 'member' });
  await page.route('http://localhost:8000/dialects/**', (route) => route.fulfill({
    json: { results: [regionA, regionB] },
  }));
  await page.route('http://localhost:8000/curation/tasks/**', async (route) => {
    const params = new URL(route.request().url()).searchParams;
    const scope = params.get('dialect_prefix');
    const state = params.get('status');
    const cursor = params.get('cursor');
    pages.push([scope, state, cursor]);
    const row = (id, dialect) => ({ ...recording(id), dialect });
    if (!scope && cursor === 'old-next') {
      await new Promise((resolve) => { releaseOld = resolve; });
      await route.fulfill({ json: { results: [row(5, regionB)], next_cursor: 'old-stale' } });
      oldReleased = true;
      return;
    }
    if (!scope) {
      return route.fulfill({ json: { results: [row(1, regionA)], next_cursor: 'old-next' } });
    }
    if (cursor) {
      return route.fulfill({ json: { results: [row(4, regionB)], next_cursor: null } });
    }
    return route.fulfill({ json: {
      results: [row(2, regionB)], next_cursor: state === 'disputed' ? 'new-disputed' : 'new-next',
    } });
  });
  try {
    await openVisualRoute(page, '/pages/curation/index', { persona: 'member' });
    await expect.poll(() => Boolean(releaseOld)).toBe(true);
    const filter = page.getByRole('group', { name: '按方言筛选待办' });
    await filter.getByRole('button', { name: '测试话 · 乙片', exact: true }).click();
    await expect(page.locator('.task-card').first()).toContainText('食早饭');
    await page.getByRole('button', { name: '有分歧', exact: true }).click();
    await expect.poll(() => pages).toContainEqual(['tests.b', 'disputed', 'new-disputed']);
    releaseOld();
    await expect.poll(() => oldReleased).toBe(true);
    await page.getByRole('button', { name: '加载更多待办' }).click();
    await expect(page.locator('.task-card')).toHaveCount(2);
    await expect(page.locator('.task-card').filter({ hasText: '红团' })).toHaveCount(1);
    await expect(page.locator('.task-card').filter({ hasText: '出门' })).toHaveCount(0);
    expect(pages).not.toContainEqual(['tests.b', 'disputed', 'old-stale']);
  } finally {
    if (releaseOld && !oldReleased) releaseOld();
  }
});

for (const theme of ['light', 'dark']) {
  test(`a replacement after locality narrowing requires a fresh listen (${theme})`, async ({ page }) => {
    await installVisualFixture(page, { persona: 'member', theme });
    const dialects = [
      { id: 3, name: '莆田', qualified_code: '闽.莆仙.莆田' },
      { id: 6, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
    ];
    const original = { ...recording(1), dialect: dialects[0] };
    const replacement = {
      ...original, media_id: recording(2).media_id, dialect: dialects[1], revision: '2026-12-01T00:02:00Z',
    };
    const posts = [];
    const audio = [];
    await page.route('http://localhost:8000/**', async (route) => {
      const { pathname } = new URL(route.request().url());
      const row = posts.length ? replacement : original;
      if (pathname === '/dialects/') return route.fulfill({ json: { results: dialects } });
      if (pathname === '/curation/tasks/') return route.fulfill({ json: { results: [row] } });
      if (pathname === '/recordings/1/') {
        return route.fulfill({ json: { ...row, status: 'draft', updated_at: row.revision } });
      }
      if (pathname.startsWith('/files/recording-media/')) {
        audio.push(pathname);
        return route.fulfill({ contentType: 'audio/wav', body: fixtureWav() });
      }
      if (pathname === '/curation/actions/' && route.request().method() === 'POST') {
        posts.push(route.request().postDataJSON());
        return route.fulfill({ status: 201, json: {
          id: 51, recording_receipt: { id: 1, media_id: original.media_id, revision: '2026-12-01T00:01:00Z' },
        } });
      }
      return route.fallback();
    });
    await openVisualRoute(page, '/pages/curation/index', { persona: 'member' });
    const card = page.locator('.task-card').first();
    await card.getByText('试听录音').click();
    await expect.poll(() => audio[0]).toContain(original.media_id);
    await card.getByText('缩小口音归属', { exact: true }).click();
    await card.getByText('确认缩小口音归属', { exact: true }).click();
    await expect(card).toContainText('请重新试听完整录音');
    expect(posts[0].changes).toEqual({ dialect_id: 6, revision });
    await expect(card.getByText('通过并发布')).toHaveCount(0);
    await expect(card.locator('.task-actions')).toHaveCount(0);
    await card.getByText('试听录音').click();
    await expect.poll(() => audio[1]).toContain(replacement.media_id);
    await expect(card.getByText('通过并发布')).toBeVisible({ timeout: 10000 });
    await card.getByText('通过并发布').click();
    await expect.poll(() => posts.length, { timeout: 8000 }).toBe(2);
    expect(posts[1].changes).toEqual({ status: 'published', revision: replacement.revision });
  });
}

test('curation shows reading evidence and starts fresh pages on status changes', async ({ page }, testInfo) => {
  await installVisualFixture(page, { persona: 'member' });
  const requests = [];
  await page.route('http://localhost:8000/**', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
    if (pathname !== '/curation/tasks/') return route.fallback();
    requests.push(Object.fromEntries(searchParams));
    const filtered = searchParams.get('status') === 'disputed';
    const results = Array.from({ length: filtered ? 1 : 12 }, (_, id) => ({
      id: id + 1, kind: 'pronunciation', target_type: 'pronunciation',
      actions: ['reviewed', 'disputed', 'rejected'],
      title: '于 · 文读 · 方案转写 y5',
      summary: '来源：合成样书 · 原标音 yü5 · 未标 IPA · 适用范围 闽.莆仙 · 未细分口音 · 原书注音待核',
      dialect: { id: 2, name: '莆仙', qualified_code: '闽.莆仙' },
    }));
    return route.fulfill({ json: { results, next_cursor: null } });
  });
  await openVisualRoute(page, '/pages/curation/index?queue=pronunciation', { persona: 'member' });
  const cards = page.locator('.task-card');
  await expect(cards).toHaveCount(12);
  await expect(cards.first()).toContainText('原标音 yü5');
  await expect(cards.first()).toContainText('原书注音待核');
  await page.getByText('有分歧', { exact: true }).click();
  await expect(cards).toHaveCount(1);
  await page.getByText('刷新待办', { exact: true }).click();
  await expect.poll(() => requests.length).toBe(3);
  expect(requests.slice(1)).toEqual(Array(2).fill({ kind: 'pronunciation', limit: '12', status: 'disputed' }));
  await expect(cards).toHaveCount(1);
  expect(await horizontalOverflow(page)).toBe(0);
  await page.screenshot({ path: testInfo.outputPath('curation-reading.png') });
});
