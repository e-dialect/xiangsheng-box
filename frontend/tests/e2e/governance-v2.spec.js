import { expect, test } from '@playwright/test';

async function signedIn(page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'curator-token');
    localStorage.setItem('id', '7');
  });
  await page.route('**/login', (route) => route.fulfill({ json: { token: 'curator-token', id: '7' } }));
  await page.route('**/users/7', (route) => route.fulfill({
    json: { user: { id: 7, has_password: true, primary_dialect: { id: 3, name: '测试方言' } } },
  }));
}

test('ordinary contributor can prepare a scoped curator application', async ({ page }) => {
  await signedIn(page);
  await page.route('**/curator-applications/**', async (route) => {
    await route.fulfill({
      json: {
        count: 0, next: null, previous: null, results: [],
      },
    });
  });
  await page.route('**/curator-grants/**', async (route) => {
    await route.fulfill({
      json: {
        count: 0, next: null, previous: null, results: [],
      },
    });
  });
  await page.route('**/dialects/**', async (route) => {
    await route.fulfill({
      json: {
        count: 1,
        next: null,
        previous: null,
        results: [{
          id: 3,
          name: '莆仙方言',
          qualified_code: 'min.puxian',
          path_names: ['闽语', '莆仙方言'],
          sort_order: 1,
        }],
      },
    });
  });

  await page.goto('/pages/curation/apply');

  await expect(page.getByText('申请成为整理员').first()).toBeVisible();
  await expect(page.getByText('申请一块你真正熟悉的范围')).toBeVisible();
  await expect(page.getByText('权限有范围')).toBeVisible();
  await expect(page.getByRole('button', { name: '选择词条整理权限' })).toBeVisible();
  await expect(page.getByRole('button', { name: '选择地区整理权限' })).toBeVisible();
  await expect(page.getByText('逐级选择地区范围')).toBeVisible();
  await expect(page.getByText('当前有效授权')).toBeVisible();
});

test('authorized curator can record a scoped decision and view history', async ({ page }) => {
  await signedIn(page);
  // Direct visits can render the first page before startup renews the bearer.
  let release;
  const renewal = new Promise((resolve) => { release = resolve; });
  await page.route('**/login', async (route) => {
    await renewal;
    await route.fulfill({ json: { token: 'renewed-curator-token', id: 7 } });
  });
  const queueAccess = [];
  const actions = [];
  await page.route('**/curation/', async (route) => {
    await route.fulfill({
      json: {
        grants: [{
          id: 1,
          role: 'regional_curator',
          dialect: { id: 3, name: '莆仙方言', path_names: ['闽语', '莆仙方言'] },
        }],
        pending: { recordings: 1 },
      },
    });
  });
  await page.route('**/curation/tasks/**', async (route) => {
    queueAccess.push(route.request().headers().authorization);
    await route.fulfill({
      json: {
        count: 1,
        results: [{
          kind: 'recording',
          id: 6,
          title: '表示害怕',
          summary: '核对地区范围、原始大意与授权',
          target_type: 'recording',
          dialect: { id: 3, name: '莆仙方言', path_names: ['闽语', '莆仙方言'] },
          actions: ['published', 'disputed', 'rejected'],
        }],
      },
    });
  });
  await page.route('**/curation/actions/**', async (route) => {
    actions.push(route.request().postDataJSON());
    await route.fulfill({ json: { id: 12 } });
  });
  await page.route('**/contributions/me/**', async (route) => {
    await route.fulfill({
      json: {
        summary: {
          recordings: 2, evidence: 1, revisions: 3, dialects: 1,
        },
        dialect_footprint: [],
        recent_activity: [],
      },
    });
  });

  await page.goto('/pages/curation/index');
  await expect(page.getByText('表示害怕')).toBeVisible();
  release();
  await expect.poll(() => queueAccess).toEqual(['Bearer curator-token', 'Bearer renewed-curator-token']);
  await expect(page.getByText('准备记录这项判断')).toHaveCount(0);
  await page.getByRole('button', { name: '录音：保留争议' }).click();
  await expect(page.getByText('准备记录这项判断')).toBeVisible();
  await expect(page.getByText('等待更多证据后再作结论')).toBeVisible();
  await page.locator('.task textarea').fill('现有证据不足，先保留不同解释。');
  await page.getByText('确认保留争议').click();
  await expect.poll(() => actions.length).toBe(1);
  expect(actions[0]).toMatchObject({
    action_type: 'review',
    target_type: 'recording',
    target_id: 6,
    changes: { status: 'disputed' },
  });

  await page.goto('/pages/users/contributions');
  await expect(page.getByRole('heading', { name: '贡献履历' })).toBeVisible();
  const metrics = page.locator('.metric-strip');
  await expect(metrics.locator('.metric-item').filter({ hasText: '录音' }).locator('.metric-number')).toHaveText('2');
  await expect(metrics.locator('.metric-label')).toHaveText(['录音', '补证', '修订', '地区足迹']);
  await expect(page.getByText('积分')).toHaveCount(0);
});

test('expired login clears pending evidence and cancels a quick decision', async ({ page }) => {
  await signedIn(page);
  let expire;
  const expired = new Promise((resolve) => { expire = resolve; });
  await page.route('**/login', async (route) => {
    await expired;
    await route.fulfill({ status: 401, json: {} });
  });
  const actions = [];
  await page.route('**/curation/', (route) => route.fulfill({ json: { grants: [], pending: {} } }));
  await page.route('**/curation/tasks/**', (route) => route.fulfill({
    json: {
      count: 1,
      results: [{
        id: 6,
        kind: 'recording',
        target_type: 'recording',
        actions: ['published'],
        title: '待审的合成素材',
        revision: '2026-12-01T00:00:00Z',
        media_id: '00000000-0000-4000-8000-000000000001',
      }],
    },
  }));
  await page.route('**/curation/actions/**', (route) => {
    actions.push(route.request().postDataJSON());
    return route.fulfill({ status: 201, json: {} });
  });
  await page.goto('/pages/curation/index');
  await page.getByText('通过并发布').click();
  await expect(page.locator('.undo-bar')).toBeVisible();
  expire();
  await expect(page.getByText('账号已变更，请重新加载')).toBeVisible();
  await expect(page.getByText('待审的合成素材')).toHaveCount(0);
  await expect(page.locator('.undo-bar')).toHaveCount(0);
  expect(actions).toHaveLength(0);
});
