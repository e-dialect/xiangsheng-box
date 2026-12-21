import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute, horizontalOverflow } from './helpers/visualReviewFixture';

const member = { persona: 'member' };

async function openWorkspace(page, route) {
  await installVisualFixture(page, member);
  await page.route('**/lexicon/capabilities/**', (request) => request.fulfill({
    json: { hasArticleWrite: true, hasEntryCreate: true, hasCorrections: true },
  }));
  await openVisualRoute(page, route, member);
}

test('switching contribution modes keeps the recording and both text drafts', async ({ page }) => {
  await openWorkspace(page, '/pages/recordings/create?dialect_id=3');
  const modes = page.getByRole('group', { name: '贡献方式' });
  await expect(modes.getByRole('button')).toHaveCount(3);
  const gloss = page.getByRole('textbox', { name: '大意', exact: true });
  await gloss.fill('试录的意思');
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '选择本地录音' }).click();
  const audio = await page.evaluate(async () => {
    const response = await fetch('/test-audio/fixture.wav');
    return Array.from(new Uint8Array(await response.arrayBuffer()));
  });
  await (await chooser).setFiles({ name: 'test.wav', mimeType: 'audio/wav', buffer: Buffer.from(audio) });
  const preview = page.getByRole('button', { name: '试听录音', exact: true });
  await expect(preview).toBeVisible();
  await modes.getByRole('button', { name: '补词与纠错' }).click();
  await expect(preview).toBeHidden();
  const correction = page.getByRole('textbox', { name: '方言写法' });
  await correction.fill('保留写法');
  await modes.getByRole('button', { name: '写专栏' }).click();
  const title = page.getByRole('textbox', { name: '标题' });
  await title.fill('保留文章标题');
  await modes.getByRole('button', { name: '录乡音' }).click();
  await expect(preview).toBeVisible();
  await expect(gloss).toHaveValue('试录的意思');
  await modes.getByRole('button', { name: '补词与纠错' }).click();
  await expect(correction).toHaveValue('保留写法');
  await modes.getByRole('button', { name: '写专栏' }).click();
  await expect(title).toHaveValue('保留文章标题');
});

test('follow-along drawer on desktop keeps the prompt and submit above folded optional fields', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openWorkspace(page, '/pages/search?detail=record&detail_entry_id=21&detail_pron_id=51');
  const drawer = page.locator('.pane-host--drawer .record-page--drawer');
  await expect(drawer.locator('.record-tools .ruby-word')).toBeInViewport();
  await expect(drawer.locator('#record-required-dialect')).toBeVisible();
  await expect(drawer.getByRole('group', { name: '语料类型' })).toBeHidden();
  const submit = drawer.getByRole('button', { name: '同意并提交审核', exact: true });
  await expect(submit).toHaveAttribute('aria-disabled', 'false');
  await expect(submit).toBeInViewport({ ratio: 1 });
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath('record-drawer.png') });
});

test('wide account keeps a single profile and its menu beside the selected archive', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openWorkspace(page, '/pages/users/me');
  const frame = page.locator('.split--wide').filter({ has: page.locator('.account-page') });
  const me = frame.locator('.split__master .account-page');
  const detail = frame.locator('.split__detail');
  await expect(me.getByText('视觉巡检员', { exact: true })).toBeInViewport();
  await expect(detail).toBeInViewport();
  await expect(me.getByRole('button', { name: '编辑资料' })).toHaveCount(1);
  await expect(me.getByRole('heading', { name: '外观与颜色主题' })).toBeInViewport();
  await expect(me.locator('.appearance__swatch')).toHaveCount(7);
  const identity = await me.locator('.account-identity').boundingBox();
  const activity = await me.locator('.account-activity').boundingBox();
  const right = await detail.boundingBox();
  expect(activity.y).toBeGreaterThanOrEqual(identity.y + identity.height);
  expect(activity.x).toBeCloseTo(identity.x, 0);
  expect(activity.width).toBeCloseTo(identity.width, 0);
  expect(right.x).toBeGreaterThanOrEqual(identity.x + identity.width);
  await page.screenshot({ path: testInfo.outputPath('member-wide.png') });
  await me.getByRole('button', { name: /^优先展示口音/ }).press('Enter');
  const dialog = page.getByRole('dialog', { name: '优先展示口音' });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: '关闭', exact: true }).click();
  await expect(dialog).toBeHidden();
  for (const [name, content] of [
    ['贡献履历', '补录“落大雨”的本地读音'],
    ['我的集盒', '雨落故乡'],
    ['词条收藏', '落大雨'],
    ['录音草稿', '还没有草稿'],
  ]) {
    const menu = me.getByRole('button', { name: `查看${name}`, exact: true });
    await menu.click();
    await expect(detail.getByRole('heading', { name, exact: true })).toBeInViewport();
    await expect(detail.getByText(content, { exact: true })).toBeVisible();
    await expect(menu).toBeInViewport();
    await expect(me.getByRole('button', { name: '编辑资料' })).toBeVisible();
    await expect(page).toHaveURL(/\/pages\/users\/me(?:\?|$)/u);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  }
  await page.screenshot({ path: testInfo.outputPath('member-wide-drafts.png') });
  await me.locator('.dialect-badge').press('Enter');
  await expect(page).toHaveURL(/circles\/details\?id=3/);
});

test('saving a preferred accent edits only that field and leaves the account page in place', async ({ page }) => {
  await installVisualFixture(page, member);
  const choice = { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' };
  let update;
  await page.route('**/users/7', (route) => {
    const request = route.request();
    if (request.method() === 'PUT') update = request.postDataJSON().user;
    return route.fulfill({
      json: {
        user: {
          id: 7,
          nickname: '采集者',
          username: 'collector',
          email: 'collector@example.com',
          has_password: true,
          primary_dialect: update ? choice : { id: 1, name: '闽语', qualified_code: '闽' },
          followed_dialects: update ? [choice] : [],
        },
        contribution: {},
      },
    });
  });
  await openVisualRoute(page, '/pages/users/me', member);
  await page.getByRole('button', { name: /^优先展示口音/ }).click();
  const picker = page.getByRole('dialog', { name: '优先展示口音' });
  await picker.getByRole('textbox').fill('莆仙');
  await picker.getByRole('button', { name: '就选这里', exact: true }).click();
  await expect(page.getByRole('button', { name: /^优先展示口音，.*莆仙/ })).toBeVisible();
  expect(update).toEqual({ primary_dialect_id: choice.id });
  await expect(page).toHaveURL(/pages\/users\/me$/);
  await expect(page.locator('.dialect-badge')).toContainText('莆仙');
});

test('guest appearance controls work without a login', async ({ page }) => {
  await installVisualFixture(page, { persona: 'guest', theme: 'light' });
  await openVisualRoute(page, '/pages/users/me');
  const me = page.locator('.account-page');
  await expect(me.getByRole('heading', { name: '外观与颜色主题' })).toBeInViewport();
  const accent = me.getByRole('button', { name: '配色，茶褐' });
  await accent.press('Enter');
  await expect(accent).toHaveAttribute('aria-pressed', 'true');
  await me.getByText('玄墨 · 绛砂', { exact: true }).click();
  await expect(page.locator('.split.theme-dark:visible').first()).toBeVisible();
});
