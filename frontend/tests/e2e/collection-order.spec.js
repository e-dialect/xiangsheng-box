import { test, expect } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test('collection ordering refreshes a stale directory before the reader can retry', async ({ page }) => {
  await installVisualFixture(page, { persona: 'member', theme: 'dark' });
  const entries = ['面线', '红团', '芋粿'].map((word, index) => ({
    id: index + 30,
    entry: { id: index + 10, display_writing: word },
    recordings: [],
    recording_count: 0,
  }));
  let sections = entries;
  const requests = [];
  await page.route('**/collections/19/', (route) => route.fulfill({
    json: {
      id: 19,
      title: '测试菜单',
      editable: true,
      is_public: false,
      sections,
      pending: [],
    },
  }));
  const conflict = '目录顺序已更新，请根据当前顺序重新调整';
  await page.route('**/collections/19/order/', async (route) => {
    const payload = route.request().postDataJSON();
    requests.push(payload);
    if (requests.length === 1) {
      sections = [entries[2], entries[0], entries[1]];
      await route.fulfill({ status: 409, json: { message: conflict } });
    } else {
      sections = payload.ids.map((id) => entries.find((section) => section.id === id));
      await route.fulfill({ json: { ordered: true } });
    }
  });
  await openVisualRoute(page, '/pages/collections/details?id=19', { persona: 'member' });
  await page.getByText('整理目录', { exact: true }).click();
  const directory = page.locator('.box-section-panel');
  const moveSecondWord = directory.nth(1).getByRole('button', { name: '上移词条' });
  await moveSecondWord.click();
  await expect(page.getByText(conflict, { exact: true })).toBeVisible();
  await expect(directory.first()).toContainText('芋粿');
  await moveSecondWord.click();
  await expect(directory.first()).toContainText('面线');
  expect(requests).toEqual([
    { ids: [31, 30, 32], previous_ids: [30, 31, 32] },
    { ids: [30, 32, 31], previous_ids: [32, 30, 31] },
  ]);
  await openVisualRoute(page, '/pages/collections/details?id=19', { persona: 'member' });
  await expect(directory.first()).toContainText('面线');
  await expect(directory.nth(1)).toContainText('芋粿');
});
