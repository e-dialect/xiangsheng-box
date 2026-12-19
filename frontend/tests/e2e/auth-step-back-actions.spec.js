import { expect, test } from '@playwright/test';
import { stableScreenshot } from './helpers/stableScreenshot';
import {
  horizontalOverflow,
  installVisualFixture,
  observeRuntime,
  openVisualRoute,
} from './helpers/visualReviewFixture';

const viewports = [
  { width: 390, height: 844, theme: 'light' },
  { width: 390, height: 844, theme: 'dark' },
  { width: 844, height: 390, theme: 'light' },
  { width: 768, height: 1024, theme: 'light' },
  { width: 1440, height: 900, theme: 'dark' },
];

async function mockForgetJourney(page) {
  await page.route('http://localhost:8000/login/forget*', async (route) => {
    await route.fulfill({
      status: 200,
      json: { email_masked: 'c***@example.com' },
    });
  });
}

function fieldInput(page, label) {
  return page.locator('.base-field')
    .filter({ has: page.getByText(label, { exact: true }) })
    .locator('input.uni-input-input');
}

async function openRegisterContactStep(page) {
  await openVisualRoute(page, '/pages/login/register');
  await fieldInput(page, '用户名').fill('collector');
  await fieldInput(page, '密码').fill('password123');
  await fieldInput(page, '确认密码').fill('password123');
  await page.getByRole('button', { name: '继续验证邮箱' }).click();
  await expect(page.getByText('确认你的联络方式')).toBeVisible();
}

async function openForgetPasswordStep(page) {
  await openVisualRoute(page, '/pages/login/forget');
  await fieldInput(page, '用户名').fill('collector');
  await page.getByRole('button', { name: '下一步' }).click();
  await expect(page.getByRole('progressbar', { name: '设置新密码：第 2 步，共 2 步' })).toBeVisible();
}

async function expectStepBackAction(action) {
  await expect(action).toBeVisible();
  await expect(action).toBeEnabled();
  const box = await action.boundingBox();
  expect(box?.height || 0).toBeGreaterThanOrEqual(39);
  expect(box?.width || 0).toBeGreaterThanOrEqual(100);
}

viewports.forEach(({ width, height, theme }) => {
  test(`auth step-back actions stay consistent at ${width}x${height} ${theme}`, async ({ page }) => {
    const runtimeIssues = observeRuntime(page);
    await page.setViewportSize({ width, height });
    await installVisualFixture(page, { persona: 'guest', theme });
    await mockForgetJourney(page);

    await openRegisterContactStep(page);
    const registerBack = page.getByRole('button', { name: '返回修改账号信息' });
    await expectStepBackAction(registerBack);
    await expect(horizontalOverflow(page)).resolves.toBeLessThanOrEqual(2);
    await registerBack.scrollIntoViewIfNeeded();
    await stableScreenshot(page, {
      path: `test-results/register-step-back-${width}x${height}-${theme}.png`,
    });

    await openForgetPasswordStep(page);
    const forgetBack = page.getByRole('button', { name: '返回修改用户名' });
    await expectStepBackAction(forgetBack);
    await expect(horizontalOverflow(page)).resolves.toBeLessThanOrEqual(2);
    await forgetBack.scrollIntoViewIfNeeded();
    await stableScreenshot(page, {
      path: `test-results/forget-step-back-${width}x${height}-${theme}.png`,
    });
    expect(runtimeIssues).toEqual([]);
  });
});

test('auth step-back actions preserve account drafts and clear reset secrets', async ({ page }) => {
  const runtimeIssues = observeRuntime(page);
  await installVisualFixture(page, { persona: 'guest', theme: 'light' });
  await mockForgetJourney(page);

  await openRegisterContactStep(page);
  await fieldInput(page, '邮箱').fill('collector@example.com');
  await fieldInput(page, '验证码').fill('123456');
  const registerBack = page.getByRole('button', { name: '返回修改账号信息' });
  await registerBack.focus();
  await page.keyboard.press('Space');
  await expect(page.getByText('先留下一个署名')).toBeVisible();
  await page.getByRole('button', { name: '继续验证邮箱' }).click();
  await expect(fieldInput(page, '邮箱')).toHaveValue('collector@example.com');
  await expect(fieldInput(page, '验证码')).toHaveValue('123456');

  await openForgetPasswordStep(page);
  await fieldInput(page, '新密码').fill('password123');
  await fieldInput(page, '重复密码').fill('password123');
  await fieldInput(page, '验证码').fill('654321');
  const forgetBack = page.getByRole('button', { name: '返回修改用户名' });
  await forgetBack.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('progressbar', { name: '确认账号：第 1 步，共 2 步' })).toBeVisible();
  await expect(fieldInput(page, '用户名')).toHaveValue('collector');
  await page.getByRole('button', { name: '下一步' }).click();
  await expect(fieldInput(page, '新密码')).toHaveValue('');
  await expect(fieldInput(page, '重复密码')).toHaveValue('');
  await expect(fieldInput(page, '验证码')).toHaveValue('');
  expect(runtimeIssues).toEqual([]);
});

test('registration shows a disabled send button while the code request is pending', async ({ page }) => {
  await installVisualFixture(page, { persona: 'guest', theme: 'light' });
  let releaseResponse;
  const pendingResponse = new Promise((resolve) => { releaseResponse = resolve; });
  await page.route('http://localhost:8000/users/email-code', async (route) => {
    await pendingResponse;
    await route.fulfill({ status: 200, json: {} });
  });

  await openRegisterContactStep(page);
  await fieldInput(page, '邮箱').fill('collector@example.com');
  await page.getByRole('button', { name: '获取验证码' }).click();
  try {
    await expect(page.getByRole('button', { name: '发送中…' })).toBeDisabled();
  } finally {
    releaseResponse();
  }
  await expect(page.getByText('验证码已发送')).toBeVisible();
  await expect(page.getByRole('button', { name: /重新获取/ })).toBeDisabled();
});

test('browser and page back follow both form steps and preserve the login task', async ({ page }) => {
  await installVisualFixture(page, { preserveStorage: true });
  await mockForgetJourney(page);
  await openVisualRoute(page, '/pages/entries/details?id=21');
  await page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ }).click();
  const login = /\/pages\/login\/login$/;
  await expect(page).toHaveURL(login);
  await page.getByRole('button', { name: '用户注册' }).click();
  await fieldInput(page, '用户名').fill('collector');
  await fieldInput(page, '密码').fill('password123');
  await fieldInput(page, '确认密码').fill('password123');
  await page.getByRole('button', { name: '继续验证邮箱' }).click();
  await expect(page.getByText('确认你的联络方式')).toBeVisible();
  await page.goBack();
  await expect(fieldInput(page, '用户名')).toHaveValue('collector');
  await page.getByRole('button', { name: '返回', exact: true }).click();
  await expect(page).toHaveURL(login);
  await expect(page.getByText('登录后将这个词条加入收藏。')).toBeVisible();

  await fieldInput(page, '用户名').fill('collector');
  await page.getByRole('button', { name: '忘记密码' }).click();
  await expect(fieldInput(page, '用户名')).toHaveValue('collector');
  await page.getByRole('button', { name: '下一步' }).click();
  await expect(page.getByRole('progressbar', { name: '设置新密码：第 2 步，共 2 步' })).toBeVisible();
  await page.getByRole('button', { name: '返回', exact: true }).click();
  await expect(fieldInput(page, '用户名')).toHaveValue('collector');
  await page.goBack();
  await expect(page).toHaveURL(login);
  await page.goBack();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
  await expect(page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ })).toBeVisible();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('auth_intercept_intent'))).toBeNull();
});

test('a completed reset returns to password login with only the username filled', async ({ page }) => {
  await installVisualFixture(page, { persona: 'guest' });
  await mockForgetJourney(page);
  await openVisualRoute(page, '/pages/login/login');
  await page.getByRole('button', { name: '忘记密码' }).click();
  await fieldInput(page, '用户名').fill('collector');
  await page.getByRole('button', { name: '下一步' }).click();
  await fieldInput(page, '新密码').fill('password123');
  await fieldInput(page, '重复密码').fill('password123');
  await fieldInput(page, '验证码').fill('654321');
  await page.locator('.base-button').filter({ hasText: '重置密码' }).click();
  await expect(page).toHaveURL(/\/pages\/login\/login$/);
  await expect(fieldInput(page, '用户名')).toHaveValue('collector');
  await expect(fieldInput(page, '密码')).toHaveValue('');
});

test('browser Back from a cold login restores the public entry', async ({ page }) => {
  await installVisualFixture(page, { preserveStorage: true });
  await page.goto('/');
  await page.evaluate(() => {
    localStorage.setItem('auth_intercept_intent', JSON.stringify({
      version: 1, action: 'record_recording', context: { entryId: 21 }, createdAt: Date.now(),
    }));
  });
  await page.goto('/pages/login/login');
  await expect(page.getByText(/你刚才想录制乡音/)).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
  await expect(page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ })).toBeVisible();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('auth_intercept_intent'))).toBeNull();
});

for (const outcome of ['retry', 'cancel']) {
  test(`profile load failure can ${outcome} without asking for credentials twice`, async ({ page }) => {
    await installVisualFixture(page, { preserveStorage: true });
    let logins = 0;
    let profileAvailable = false;
    await page.route('**/login', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      logins += 1;
      return route.fulfill({ json: { id: 7, token: 'profile-retry-token' } });
    });
    await page.route('**/users/7', (route) => route.fulfill(profileAvailable
      ? { json: { user: { id: 7, username: 'collector', has_password: true, primary_dialect: { id: 3 } }, contribution: {} } }
      : { status: 503, json: { message: '请重试' } }));
    await openVisualRoute(page, '/pages/entries/details?id=21');
    await page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ }).click();
    await fieldInput(page, '用户名').fill('collector');
    await fieldInput(page, '密码').fill('password123');
    await page.getByRole('button', { name: '账号密码登录' }).click();
    await expect(page.getByText('暂时无法读取账号资料', { exact: true })).toBeVisible();
    await expect(page.locator('.password-form')).toHaveCount(0);
    if (outcome === 'retry') {
      profileAvailable = true;
      await page.getByRole('button', { name: '重新加载' }).click();
    } else {
      await page.getByRole('button', { name: '退出账号，返回浏览' }).click();
    }
    await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
    await expect.poll(() => page.evaluate(() => Boolean(uni.getStorageSync('token')))).toBe(outcome === 'retry');
    expect(logins).toBe(1);
  });
}

test('cancelling while the verified profile is loading stays in guest mode', async ({ page }) => {
  await installVisualFixture(page, { preserveStorage: true });
  await page.route('**/login', (route) => route.request().method() === 'POST'
    ? route.fulfill({ json: { id: 7, token: 'slow-profile-token' } })
    : route.fallback());
  let releaseProfile;
  const gate = new Promise((resolve) => { releaseProfile = resolve; });
  await page.route('**/users/7', async (route) => {
    await gate;
    await route.fulfill({ json: {
      user: { id: 7, username: 'collector', has_password: true, primary_dialect: null },
      contribution: {},
    } });
  });
  await openVisualRoute(page, '/pages/entries/details?id=21');
  await page.getByRole('button', { name: /^(取消收藏|收藏词条)$/ }).click();
  await fieldInput(page, '用户名').fill('collector');
  await fieldInput(page, '密码').fill('password123');
  const requestStarted = page.waitForRequest((request) => (
    new URL(request.url()).pathname === '/users/7'
    && request.headers().authorization === 'Bearer slow-profile-token'
  ));
  await page.getByRole('button', { name: '账号密码登录' }).click();
  try {
    await requestStarted;
    await page.getByRole('button', { name: '暂不登录，返回浏览' }).click();
    await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
    expect(await page.evaluate(() => uni.getStorageSync('token'))).toBe('');
    const received = page.waitForResponse((response) => new URL(response.url()).pathname === '/users/7');
    releaseProfile();
    await received;
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await expect(page).toHaveURL(/\/pages\/entries\/details\?id=21$/);
    expect(await page.evaluate(() => Boolean(uni.getStorageSync('auth_pending_profile')))).toBe(false);
  } finally {
    releaseProfile();
  }
});
