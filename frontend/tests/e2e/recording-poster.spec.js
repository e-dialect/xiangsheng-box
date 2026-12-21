import { test, expect } from '@playwright/test';
import decode from './helpers/decodePoster';
import { horizontalOverflow, installVisualFixture } from './helpers/visualReviewFixture';

const path = '/pages/recordings/details?id=11';
const shared = `${path}&share_kind=recording`;
const posterButton = (page) => page.getByRole('button', { name: '生成有声卡片' }).first();

test('save a local card then scan its QR as a guest and play a synthetic WAV', async ({ page, baseURL }, testInfo) => {
  await installVisualFixture(page);
  await page.goto(`${path}&source=untrusted&root=9`);
  await posterButton(page).click();
  await expect(page.locator('.voice-poster__image')).toBeVisible();
  const downloaded = page.waitForEvent('download');
  await page.getByText('保存图片', { exact: true }).click();
  const file = testInfo.outputPath('voice-card.png');
  await (await downloaded).saveAs(file);
  const link = decode(file);
  expect(link).toBe(new URL(shared, baseURL).href);
  await page.route('**/usage-signals/**', (route) => route.fulfill({ json: {
    results: [{ recording_id: 11, entry_id: 21, public_count: 0 }],
  } }));
  await page.goto(link);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await expect(play).toBeInViewport();
  expect((await play.boundingBox()).height).toBeGreaterThanOrEqual(52);
  await expect(play).toBeFocused();
  await expect(play).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('.recording-card--spotlight')).toContainText('我来录');
  await expect(page.getByRole('button', { name: '我也这么说' })).toBeVisible();
  await expect(page.locator('.recording-card--spotlight')).toContainText('表示雨突然下得很大');
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath('listen.png') });
  await play.click();
  await expect(page.getByRole('slider', { name: '录音进度' })).toBeVisible();
  await expect.poll(async () => Number(await page.getByRole('slider').getAttribute('aria-valuenow'))).toBeGreaterThan(0);
});

test('a failed first tap can retry after a fresh public check without reloading', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.goto(shared);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await expect(play).toBeVisible();
  let checks = 0;
  let audio = false;
  page.on('request', (request) => {
    if (request.url().includes('/test-audio/')) audio = true;
  });
  await page.route('**/recordings/playable/**', (route) => {
    expect(route.request().headers()).not.toHaveProperty('authorization');
    checks += 1;
    if (checks === 1) return route.fulfill({ status: 503, json: {} });
    return route.fulfill({ json: { ids: [11] } });
  });
  await play.click();
  await expect(page.getByText('录音暂时无法播放')).toBeVisible();
  expect(audio).toBe(false);
  await expect(play).toBeVisible();
  await play.click();
  await expect.poll(async () => Number(await page.getByRole('slider').getAttribute('aria-valuenow')))
    .toBeGreaterThan(0);
  expect(checks).toBe(2);
  expect(audio).toBe(true);
});

test('the media download can retry a 503 but stops on denied access', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  const media = '00000000-0000-4000-8000-000000000111';
  await page.route('**/recordings/11/**', (route) => route.fulfill({
    json: {
      id: 11, visibility: true, status: 'published', media_id: media, original_writing: '下雨',
    },
  }));
  let attempts = 0;
  await page.route(`**/files/recording-media/${media}/**`, (route) => {
    expect(route.request().headers()).not.toHaveProperty('authorization');
    attempts += 1;
    return route.fulfill({ status: attempts === 1 ? 503 : 403, json: {} });
  });
  await page.goto(shared);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await play.click();
  await expect(page.getByText('录音暂时无法播放')).toBeVisible();
  expect(attempts).toBe(1);
  await play.click();
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  expect(attempts).toBe(2);
  await expect(play).toHaveCount(0);
});

test('withdrawal between arrival and the first tap never starts audio', async ({ page }) => {
  await installVisualFixture(page, { theme: 'dark' });
  await page.goto(shared);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await expect(play).toBeVisible();
  let audio = false;
  page.on('request', (request) => {
    if (request.url().includes('/test-audio/')) audio = true;
  });
  await page.route('**/recordings/playable/**', (route) => route.fulfill({ json: { ids: [] } }));
  await play.click();
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  expect(audio).toBe(false);
});

test('a playable check is repeated on save and on reopening an old card', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.goto(path);
  await posterButton(page).click();
  await expect(page.locator('.voice-poster__image')).toBeVisible();
  let requests = 0;
  await page.route('**/recordings/playable/**', (route) => {
    expect(route.request().headers()).not.toHaveProperty('authorization');
    requests += 1;
    return route.fulfill({ json: { ids: [] } });
  });
  await page.getByText('保存图片', { exact: true }).click();
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  await expect(page.locator('.voice-poster__image')).toHaveCount(0);
  await page.goto(shared);
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  expect(requests).toBe(2);
  await expect(page.locator('.recording-card')).toHaveCount(0);
  await expect(page.getByText('查找词条', { exact: true })).toBeVisible();
});

test('a member gets their own like back without bringing owner fields onto a shared page', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.route('**/recordings/11/**', (route) => {
    const member = Boolean(route.request().headers().authorization);
    return route.fulfill({ json: {
      id: 11, visibility: true, status: 'published', original_writing: '落雨',
      liked: member, audio_url: '/test-audio/fixture.wav', like_count: 3,
      ...(member ? { can_withdraw: true, review_reason: '内部备注', original_writing: '内部改写' } : {}),
    } });
  });
  await page.goto(shared);
  await expect(page.getByRole('button', { name: '取消点赞，3 人赞' }).first()).toBeVisible();
  await expect(page.locator('.recording-card__title')).toContainText('落雨');
  await expect(page.getByText(/内部备注|内部改写|撤回投稿/)).toHaveCount(0);
});

test('a shared URL cannot expose private owner metadata or a different recording', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member', theme: 'dark' });
  for (const state of [{ status: 'withdrawn' }, { visibility: false }, { id: 33 }]) {
    await page.route('**/recordings/11/**', (route) => {
      const headers = route.request().headers();
      expect(headers).not.toHaveProperty('authorization');
      expect(headers).not.toHaveProperty('x-visitor-id');
      return route.fulfill({ json: {
        id: 11, visibility: true, status: 'published', original_gloss: '私有内容',
        media_id: 4, ...state,
      } });
    }, { times: 1 });
    await page.goto(shared);
    await expect(page.getByText(/已停止分享/)).toBeVisible();
    await expect(page.getByText('私有内容')).toHaveCount(0);
    await expect(posterButton(page)).toHaveCount(0);
  }
});

test('cold phone landing scrolls a long description to the play button in dark mode', async ({ page }, testInfo) => {
  await installVisualFixture(page, { theme: 'dark' });
  await page.route('**/recordings/11/**', (route) => route.fulfill({ json: {
    id: 11, visibility: true, status: 'published', original_writing: '落大雨',
    original_gloss: '这是一段合成的较长说明。'.repeat(45),
    audio_url: '/test-audio/fixture.wav',
  } }));
  await page.goto(shared);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await expect(play).toBeInViewport();
  await expect(play).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath('listen-long-dark.png') });
});

test('a share action on a stale normal detail cannot forward its cached title', async ({ page }) => {
  await installVisualFixture(page);
  await page.goto(path);
  await expect(posterButton(page)).toBeVisible();
  await page.route('**/recordings/11/**', (route) => route.fulfill({ json: {
    id: 11, status: 'withdrawn', visibility: true, audio_url: '/test-audio/fixture.wav',
  } }));
  await page.getByRole('button', { name: /复制乡音链接|分享乡音/ }).first().click();
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  await expect(posterButton(page)).toHaveCount(0);
});

test('wide dark landing keeps the target and play action on screen', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 852, height: 756 });
  await installVisualFixture(page, { theme: 'dark' });
  await page.goto(shared);
  const play = page.locator('.recording-card--spotlight .phonetic__icon');
  await expect(play).toBeInViewport();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath('listen-wide.png') });
  await play.focus();
  await play.press('Space');
  await expect(page.getByRole('slider', { name: '录音进度' })).toBeVisible();
});

test('recommended recording opens a checked card preview in one tap and only saves explicitly', async ({ page, baseURL }, testInfo) => {
  await installVisualFixture(page, { persona: 'member', theme: 'dark' });
  await page.goto('/');
  const card = page.locator('.recording-card--listen').first();
  await expect(card).toContainText('表示雨突然下得很大');
  const entry = card.getByRole('button', { name: '生成有声卡片', exact: true });
  let downloads = 0;
  let checks = 0;
  page.on('download', () => { downloads += 1; });
  await page.route('**/recordings/playable/**', (route) => {
    expect(route.request().headers()).not.toHaveProperty('authorization');
    expect(route.request().headers()).not.toHaveProperty('x-visitor-id');
    checks += 1;
    return route.fulfill({ json: { ids: [11] } });
  });
  await entry.click();
  await expect(page).toHaveURL(new URL(path, baseURL).href);
  await expect(page.locator('.voice-poster__image')).toBeVisible();
  expect(checks).toBeGreaterThanOrEqual(1);
  expect(downloads).toBe(0);
  const start = checks;
  const downloaded = page.waitForEvent('download');
  await page.getByText('保存图片', { exact: true }).click();
  const file = testInfo.outputPath('from-listen.png');
  await (await downloaded).saveAs(file);
  expect(downloads).toBe(1);
  expect(checks).toBeGreaterThan(start);
  expect(decode(file)).toBe(new URL(shared, baseURL).href);
  await page.goto(path);
  await expect(posterButton(page)).toBeVisible();
  await expect(page.locator('.voice-poster__image')).toHaveCount(0);
  expect(downloads).toBe(1);
});

test('a stale recommendation cannot preview a withdrawn clip', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member' });
  await page.goto('/');
  const entry = page.locator('.recording-card--listen').first()
    .getByRole('button', { name: '生成有声卡片', exact: true });
  await expect(entry).toBeVisible();
  await page.route('**/recordings/playable/**', (route) => route.fulfill({ json: { ids: [] } }));
  const anonymous = [];
  await page.route('**/recordings/11/**', (route) => {
    const headers = route.request().headers();
    if (!headers.authorization) anonymous.push(headers);
    return route.fulfill({ json: {
      id: 11, status: headers.authorization ? 'published' : 'withdrawn',
      visibility: true, audio_url: '/test-audio/fixture.wav', original_writing: '落大雨',
    } });
  });
  await entry.click();
  await expect(page.getByText(/已停止分享/)).toBeVisible();
  await expect(page.locator('.voice-poster__image')).toHaveCount(0);
  expect(anonymous.length).toBeGreaterThanOrEqual(1);
  expect(anonymous[0]).not.toHaveProperty('x-visitor-id');
});

test('on wide screens the feed action previews the same recording in the detail pane', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await installVisualFixture(page);
  await page.goto('/');
  await page.locator('.recording-card--listen').first()
    .getByRole('button', { name: '生成有声卡片', exact: true }).press('Enter');
  const preview = page.locator('.split__detail .voice-poster__image');
  await expect(preview).toBeVisible();
  const url = new URL(page.url());
  expect(url.searchParams.get('detail')).toBe('recording');
  expect(url.searchParams.get('detail_id')).toBe('11');
  expect([...url.searchParams.keys()].sort()).toEqual(['detail', 'detail_id']);
  await page.screenshot({ path: testInfo.outputPath('feed-poster-wide.png') });
});
