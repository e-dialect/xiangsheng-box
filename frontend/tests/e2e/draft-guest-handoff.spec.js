import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

for (const [width, height, theme] of [
  [390, 844, 'light'], [390, 844, 'dark'], [844, 390, 'light'], [1280, 800, 'dark'],
]) {
  test(`guest handoff and targeted cleanup at ${width}x${height} ${theme}`, async ({ page }, testInfo) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.setViewportSize({ width, height });
    await installVisualFixture(page, { theme, preserveStorage: true });
    await openVisualRoute(page, '/');
    const keys = await page.evaluate(async () => {
      const now = Date.now();
      const old = 'guest:session_' + (now - 90000000) + '_old';
      const active = 'session_' + now + '_current';
      uni.setStorageSync('recording_drafts:guest_session:v2', active);
      function seed(owner, text) {
        const name = 'recording_drafts:v2:' + owner;
        uni.setStorageSync(name, JSON.stringify([{
          owner, id: 'draft', schemaVersion: 2, form: { original_gloss: text },
        }]));
        return name;
      }
      const db = await new Promise((resolve, reject) => {
        const request = indexedDB.open('guantou-recording-drafts-v2', 1);
        request.onupgradeneeded = () => request.result.createObjectStore('audio');
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      const orphan = old + ':draft:' + (now - 89000000);
      const tx = db.transaction('audio', 'readwrite');
      tx.objectStore('audio').put(new Blob(['orphan']), orphan);
      tx.objectStore('audio').put(new Blob(['keep']), 'unclassified');
      await new Promise((resolve) => { tx.oncomplete = resolve; });
      db.close();
      return {
        old: seed(old, '上次访问的私人草稿'),
        current: seed('guest:' + active, '本次访问的录音草稿'),
        account: seed('user:7', '其他账号的私人草稿'),
      };
    });
    await openVisualRoute(page, '/pages/recordings/drafts');
    await expect(page.getByText('本次访问的录音草稿')).toBeVisible();
    await expect(page.getByText(/私人草稿/)).toHaveCount(0);
    await expect(page.getByText(/另有 1 份/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: testInfo.outputPath('guest-drafts.png'), fullPage: true });
    await page.getByText('清理本机残留', { exact: true }).click();
    await page.locator('[data-type="confirm"]').click();
    await expect(page.getByText('清理本机残留', { exact: true })).toHaveCount(0);
    const after = await page.evaluate(async ({ old, current, account }) => {
      const files = await new Promise((resolve) => {
        const open = indexedDB.open('guantou-recording-drafts-v2', 1);
        open.onsuccess = () => {
          const get = open.result.transaction('audio').objectStore('audio').getAllKeys();
          get.onsuccess = () => resolve(get.result);
          open.result.close();
        };
      });
      return [Boolean(uni.getStorageSync(old)), Boolean(uni.getStorageSync(current)),
        Boolean(uni.getStorageSync(account)), files];
    }, keys);
    expect(after).toEqual([false, true, true, ['unclassified']]);
    await page.getByText('结束本次游客访问', { exact: true }).click();
    await page.locator('[data-type="confirm"]').click();
    await expect(page.getByText('本次访问的录音草稿')).toHaveCount(0);
    await openVisualRoute(page, '/pages/recordings/drafts');
    await expect(page.getByText(/已结束的游客访问有 1 条/)).toBeVisible();
    await expect(page.getByText(/私人草稿|本次访问的录音草稿/)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}
