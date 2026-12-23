import { expect, test } from '@playwright/test';
import { installVisualFixture } from './helpers/visualReviewFixture';

const local = {
  id: 321, name: '甲片', qualified_code: '测试话.甲', path_names: ['测试话', '甲片'],
};
const nearby = {
  id: 322, name: '乙片', qualified_code: '测试话.甲乙', path_names: ['测试话', '乙片'],
};
const preview = (dialect, id) => ({
  dialect, headword: '示例', featured_recording_id: id, ipa: 'ta',
  pinyin: 'ta', place_label: dialect.name,
});
const both = {
  id: 801, code: 'both', label: '两地试词',
  preview_variants: [preview(local, 911), preview(nearby, 912)],
};
const other = {
  id: 802, code: 'other', label: '乙片试词', preview_variants: [preview(nearby, 913)],
};
const changed = { ...both, preview_variants: [preview(nearby, 912)] };
const newOther = { ...other, id: 803, code: 'new-other', label: '另一个乙片词' };
const nextLocal = {
  id: 804, code: 'next-local', label: '第三页甲片词', preview_variants: [preview(local, 914)],
};
const queryResult = { ...other, id: 805, code: 'query-change', label: '新查询结果' };
const topic = { id: 82, title: '合成集盒', concept_count: 4, recorded_concept_count: 4 };

const surfaces = [
  {
    name: '概念目录',
    path: '/pages/concepts/index?q=旧查询',
    api: '**/lexicon/concepts/?*',
    filter: '筛选已载入的概念试听',
    more: '查看更多',
    search: (page) => page.getByRole('searchbox', { name: '想查什么说法' }),
    row: '.lexicon-browser__result',
  },
  {
    name: '官方集盒',
    path: '/pages/collections/details?topic_id=82&mode=list',
    api: '**/lexicon/topics/82/?*',
    filter: '筛选已载入的集盒试听',
    more: '加载更多',
    search: (page) => page.locator('.collection-box__search').getByRole('searchbox'),
    row: '.collection-box__card',
  },
];

for (const surface of surfaces) {
  test(`${surface.name}：预取、按实际试听地区筛选、空页续读和返回`, async ({ page }, testInfo) => {
    await installVisualFixture(page);
    const calls = [];
    await page.route(surface.api, (route) => {
      const params = new URL(route.request().url()).searchParams;
      const q = params.get('q') || '';
      const number = Number(params.get('page'));
      calls.push([q, number]);
      const rowsByPage = [[both, other], [changed, newOther], [nextLocal]];
      const rows = q === '新查询' ? [queryResult] : rowsByPage[number - 1];
      return route.fulfill({
        json: { topic, results: rows, next: q !== '新查询' && number < 3 ? number + 1 : null },
      });
    });
    await page.route('**/lexicon/concepts/by-code/next-local/', (route) => route.fulfill({
      json: nextLocal,
    }));
    await page.route('**/concepts/804/expressions/**', (route) => route.fulfill({
      json: { results: [], next: null },
    }));
    await page.goto(surface.path);
    const filter = page.getByRole('group', { name: surface.filter });
    await expect.poll(() => calls.map(([, number]) => number)).toEqual([1, 2]);
    await expect(page.locator(surface.row)).toHaveCount(2);
    await filter.getByRole('button', { name: '测试话 · 甲片' }).press('Enter');
    await expect(page.locator(surface.row)).toHaveCount(1);
    await expect(page.locator(surface.row).getByRole('button', { name: /播放真人录音 甲片/ })).toHaveCount(1);
    await expect(page.locator(surface.row).getByRole('button', { name: /播放真人录音 乙片/ })).toHaveCount(0);

    await page.getByRole('button', { name: surface.more, exact: true }).click();
    await expect(page.getByText('已载入的概念暂无这个方言的试听')).toBeVisible();
    await expect(page.locator(surface.row)).toHaveCount(0);
    expect(calls.map(([, number]) => number)).toEqual([1, 2]);
    await page.getByRole('button', { name: surface.more, exact: true }).click();
    const target = page.locator(surface.row).getByText('第三页甲片词', { exact: true });
    await expect(target).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath('filtered-directory.png') });
    await target.click();
    await expect(page).toHaveURL(/concepts\/details\?code=next-local/);
    await page.goBack();
    await expect(filter.locator('[aria-current="true"]')).toHaveText('甲片');
    await expect(target).toBeVisible();
    expect(calls.map(([, number]) => number)).toEqual([1, 2, 3]);

    const search = surface.search(page);
    await search.fill('新查询');
    await search.press('Enter');
    await expect(page.locator(surface.row)).toContainText('新查询结果');
    await expect(filter.locator('[aria-current="true"]')).toHaveText('全部');
    expect(calls.at(-1)).toEqual(['新查询', 1]);
  });
}
