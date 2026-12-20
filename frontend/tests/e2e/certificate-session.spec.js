import { expect, test } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test('a certificate closes when another tab signs out', async ({ page, context }) => {
  const id = 'PLPT0123456789';
  await installVisualFixture(page, { persona: 'member' });
  await page.route(`**/exams/certificates/${id}/`, (route) => route.fulfill({
    json: {
      id,
      status: 'valid',
      name: '合成持证人',
      place: '模拟考点',
      scores: [65],
    },
  }));
  await openVisualRoute(page, `/pages/exams/certificate?id=${id}`, { persona: 'member' });
  const paper = page.locator('.certificate-paper');
  await expect(paper).toContainText('合成持证人');
  await expect(page.getByText('打印或保存为 PDF')).toBeVisible();

  const other = await context.newPage();
  await other.route('**/session-fixture', (route) => route.fulfill({
    contentType: 'text/html', body: '<title>合成会话</title>',
  }));
  await other.goto('/session-fixture');
  await other.evaluate(() => {
    localStorage.removeItem('token');
    localStorage.removeItem('id');
  });
  await expect(paper).toHaveCount(0);
  await expect(page.getByText('打印或保存为 PDF')).toHaveCount(0);
  await expect(page.locator('.certificate-page')).toContainText('请重新查验');
  await other.close();
});
