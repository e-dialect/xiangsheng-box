import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

['light', 'dark'].forEach((theme) => {
  test(`curator narrows the displayed draft revision and reloads its locality in ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installVisualFixture(page, { persona: 'member', theme });
    const dialects = [
      { id: 4, name: '莆田', qualified_code: '闽.莆仙.莆田' },
      { id: 6, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
    ];
    const revision = '2026-12-24T12:00:00Z';
    const actions = [];
    await page.route('**/dialects/?**', (route) => route.fulfill({ json: { results: dialects } }));
    await page.route('**/recordings/55/', (route) => route.fulfill({
      json: {
        id: 55,
        recorder: { id: 99 },
        status: 'draft',
        visibility: false,
        can_review: true,
        usage_dialect: dialects[actions.length],
        original_gloss: '合成样例',
        entry_links: [],
        updated_at: actions.length ? '2026-12-24T12:01:00Z' : revision,
      },
    }));
    await page.route('**/curation/actions/', (route) => {
      actions.push(route.request().postDataJSON());
      return route.fulfill({ status: 201, json: { id: 99 } });
    });
    await openVisualRoute(page, '/pages/recordings/details?id=55', { persona: 'member' });
    const bar = page.locator('.curator-bar');
    await bar.getByText('缩小口音归属', { exact: true }).click();
    await bar.getByText('城里', { exact: true }).click();
    await bar.getByText('确认缩小口音归属', { exact: true }).click();
    await expect(bar.locator('.curator-bar__scope')).toContainText('城里');
    expect(actions).toEqual([{
      action_type: 'narrow_scope',
      target_type: 'recording',
      target_id: 55,
      changes: { dialect_id: 6, revision },
      reason: '经本地听辨核对，口音归属细分为城里',
    }]);
  });
});
