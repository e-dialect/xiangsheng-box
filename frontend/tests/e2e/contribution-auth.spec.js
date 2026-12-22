import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const hubPath = '/pages/recordings/index';
const draftKey = 'recording_drafts:v2:user:7';
const draft = {
  id: 'saved-fixture',
  owner: 'user:7',
  form: { original_gloss: '以前留下的合成录音草稿', usage_dialect_id: 3 },
};

async function prepare(page, { denyAfterLogin = '' } = {}) {
  await installVisualFixture(page, { persona: 'guest', preserveStorage: true });
  let signedIn = false;
  const writes = [];
  const peerReads = [];
  await page.route('http://localhost:8000/login', (route) => {
    if (route.request().method() === 'POST') signedIn = true;
    return route.fulfill({ json: { id: 7, token: 'fixture-contributor' } });
  });
  await page.route('**/users/7', (route) => route.fulfill({ json: {
    user: {
      id: 7, name: '合成用户', username: 'fixture', has_password: true,
      primary_dialect: { id: 3, name: '样本方言', qualified_code: '样本话.本地' },
    },
    contribution: {},
  } }));
  await page.route('**/lexicon/capabilities/**', (route) => route.fulfill({
    json: { hasArticleRead: true, hasArticleWrite: !(signedIn && denyAfterLogin === 'write') },
  }));
  await page.route('**/site-settings/capabilities*', (route) => route.fulfill({ json: {
    capabilities: { usage_attestation: !(signedIn && denyAfterLogin === 'peer') },
    actions: { article_read: true, article_write: true },
  } }));
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (request.method() === 'GET' && pathname === '/recordings/' && request.url().includes('dialect_scope=exact')) {
      peerReads.push(request.url());
    }
    if (request.method() === 'POST'
      && /^\/(files|recordings|usage-signals|usage-attestations|entries|articles)\/?$/u.test(pathname)) {
      writes.push(pathname);
    }
  });
  await page.goto(hubPath);
  await page.evaluate(({ key, saved }) => {
    uni.setStorageSync(key, JSON.stringify([saved]));
  }, { key: draftKey, saved: draft });
  return { writes, peerReads };
}

async function signIn(page) {
  const fields = page.locator('.password-form input');
  await fields.first().fill('fixture');
  await fields.last().fill('samplepass123');
  await page.getByRole('button', { name: '账号密码登录', exact: true }).click();
}

async function expectDraft(page) {
  expect(await page.evaluate((key) => JSON.parse(uni.getStorageSync(key)), draftKey)).toEqual([draft]);
}

for (const reload of [false, true]) {
  test(`cancelling guest contribution returns to the hub${reload ? ' after reload' : ''}`, async ({ page }) => {
    const { writes } = await prepare(page);
    await page.getByRole('button', { name: '同乡核音', exact: true }).click();
    await expect(page).toHaveURL(/\/pages\/login\/login$/);
    if (reload) await page.reload();
    await page.getByRole('button', { name: '暂不登录，返回浏览', exact: true }).click();
    await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
    await expect(page.getByRole('button', { name: '题卡快录', pressed: true })).toBeVisible();
    await expect(page.getByRole('button', { name: /草稿箱/ })).toHaveCount(0);
    expect(await page.evaluate(() => sessionStorage.getItem('auth_intercept_intent'))).toBeNull();
    await expectDraft(page);
    expect(writes).toEqual([]);
  });
}

test('sign-in restores the selected peer mode without submitting a signal or changing drafts', async ({ page }) => {
  const { writes, peerReads } = await prepare(page);
  await page.getByRole('button', { name: '同乡核音', exact: true }).click();
  await signIn(page);
  await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
  await expect(page.getByRole('button', { name: '同乡核音', pressed: true })).toBeVisible();
  await expect.poll(() => peerReads.length).toBe(1);
  await expectDraft(page);
  expect(writes).toEqual([]);
});

test('re-login from an existing recording editor still restores its owner-bound draft without submitting', async ({ page }) => {
  const { writes } = await prepare(page);
  await page.evaluate((saved) => {
    sessionStorage.setItem('auth_intercept_intent', JSON.stringify({
      version: 1,
      action: 'record_recording',
      context: { page: 'record', draftId: saved.id },
      ownerId: '7',
      createdAt: Date.now(),
    }));
  }, draft);
  await page.goto('/pages/login/login');
  await signIn(page);
  await expect(page).toHaveURL(/\/pages\/recordings\/create$/);
  await expect(page.locator('textarea:visible').first()).toHaveValue(draft.form.original_gloss);
  await expectDraft(page);
  expect(writes).toEqual([]);
});

for (const [label, destination] of [
  ['自由随手录', /\/pages\/recordings\/create$/],
  ['写词与专栏', /\/pages\/recordings\/create\?tab=write$/],
]) {
  test(`sign-in opens ${label} without uploading or submitting`, async ({ page }) => {
    const { writes } = await prepare(page);
    await page.getByRole('button', { name: label, exact: true }).click();
    await signIn(page);
    await expect(page).toHaveURL(destination);
    await expectDraft(page);
    expect(writes).toEqual([]);
  });
}

for (const [mode, label, message] of [
  ['peer', '同乡核音', '这项功能正在维护，请稍后再试'],
  ['write', '写词与专栏', '当前方言暂不开放写词与专栏'],
]) {
  test(`a capability revoked during login keeps the user in the contribution hub for ${mode}`, async ({ page }) => {
    const { writes, peerReads } = await prepare(page, { denyAfterLogin: mode });
    await page.getByRole('button', { name: label, exact: true }).click();
    await signIn(page);
    await expect(page).toHaveURL(/\/pages\/recordings\/index$/);
    await expect(page.getByText(message, { exact: true }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: '题卡快录', pressed: true })).toBeVisible();
    expect(peerReads).toEqual([]);
    await expectDraft(page);
    expect(writes).toEqual([]);
  });
}
