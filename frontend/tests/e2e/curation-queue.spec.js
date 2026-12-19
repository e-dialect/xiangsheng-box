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
    await page.locator('.undo-bar').getByText('撤销').click();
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
