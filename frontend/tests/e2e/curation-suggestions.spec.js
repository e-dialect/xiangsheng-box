import { expect, test } from '@playwright/test';
import {
  horizontalOverflow, installVisualFixture, openVisualRoute,
} from './helpers/visualReviewFixture';

for (const [theme, width] of [['light', 390], ['dark', 390], ['light', 712], ['dark', 1440]]) {
  test(`review a sense suggestion from the workbench (${theme} ${width})`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    const posts = [];
    const plan = {
      entry_id: 21, writing: '开', readings: ['示例读音'], original_gloss: '①打开。②开始。',
      proposed_senses: ['打开。', '开始。'], examples: ['义项 1 · 开门', '义项 2 · 开工'],
      sources: ['合成示例辞书'], reason: '原释义按①②编号。', impact: '采纳会写入两个义项，保留原大意。',
      reviewable: true, version: 'revision-a',
    };
    const candidate = {
      kind: 'legacy_candidate', target_type: 'legacy_candidate', id: 18, summary: 'word:888',
      dialect: { id: 3, name: '测试片' }, actions: ['accepted', 'rejected'],
    };
    await installVisualFixture(page, { persona: 'member', theme });
    await page.route('http://localhost:8000/**', async (route) => {
      const request = route.request();
      const { pathname } = new URL(request.url());
      if (pathname === '/login') return route.fulfill({ json: { token: 'visual-review-token', id: '7' } });
      if (pathname === '/curation/') return route.fulfill({ json: { grants: [], pending: { legacy_candidates: 2 } } });
      if (pathname === '/curation/tasks/') return route.fulfill({ json: {
        results: [{ ...candidate, suggestion: plan }, { ...candidate, id: 19 }],
      } });
      if (pathname === '/curation/actions/' && request.method() === 'POST') {
        posts.push(request.postDataJSON());
        return route.fulfill({ status: 201, json: { id: 101 } });
      }
      return route.fallback();
    });
    await openVisualRoute(page, '/pages/curation/index?queue=legacy_candidate', { persona: 'member' });
    const cards = page.locator('.task-card');
    await expect(cards).toHaveCount(2);
    const first = cards.first();
    await expect(first).toContainText('原释义');
    await expect(first).toContainText('开工');
    await expect(first).toContainText('怎么判断');
    await expect(first.locator('.sense')).toHaveCount(2);
    await expect(cards.last()).toContainText('待补全');
    await expect(cards.last().locator('.task-actions')).toHaveCount(0);
    await expect(page.locator('body')).not.toContainText('word:888');
    expect(await horizontalOverflow(page)).toBe(0);
    await first.locator('.entry-proposal').scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`suggestion-${theme}.png`) });
    await first.getByText('修订后采纳', { exact: true }).click();
    const fields = first.locator('.decision-panel textarea');
    await expect(fields).toHaveCount(3);
    await fields.first().fill('开启。');
    await fields.last().fill('已经对照示例逐项核对');
    await first.getByText('确认修订后采纳', { exact: true }).click();
    await expect(cards).toHaveCount(1);
    expect(posts).toEqual([{
      action_type: 'resolve_legacy', target_type: 'legacy_candidate', target_id: 18,
      reason: '已经对照示例逐项核对', changes: {
        status: 'accepted', suggestion_version: 'revision-a', proposed_senses: ['开启。', '开始。'],
      },
    }]);
  });
}
