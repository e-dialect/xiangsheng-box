import { flushPromises, mount } from '@vue/test-utils';
import { ref } from 'vue';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import MobileSignals from '@/pages/curation/signals.vue';
import { ensureCapability } from '@/services/capabilities';
import { confirm, cancelConfirmation } from '@/services/feedback';
import { openPage, ROUTES } from '@/services/navigation';
import { request } from '@/utils/httpClient';

const viewer = ref(3);
vi.mock('@/components/PageShell.vue', () => ({ default: { template: '<div><slot /></div>' } }));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { CURATION_WORKBENCH: 'curation_workbench' },
  ensureCapability: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(), cancelConfirmation: vi.fn(), notifySuccess: vi.fn(),
}));
vi.mock('@/services/navigation', () => ({
  ROUTES: { recordingDetail: '/recording', entryDetail: '/entry' }, openPage: vi.fn(),
}));
vi.mock('@/services/session', () => ({
  readAppSession: () => ({ id: viewer.value }),
  captureSessionCheck: () => {
    const owner = viewer.value;
    return () => viewer.value === owner;
  },
}));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));

const endpoint = '/curation/usage-signals/';
const revision = 'a'.repeat(64);
const card = {
  group_id: 91,
  entry_id: 42,
  agree: 8,
  dissent: 3,
  decision: 'open',
  summary: '吃饭',
  area: { id: 2, name: '福州' },
  accents: [{
    id: 4, name: '鼓楼', agree: 5, dissent: 2,
  }],
  recording_ids: [33],
  revision,
};
function listing(row = card, extra = {}) {
  return {
    results: [row], count: 1, page: 1, has_next: false, ...extra,
  };
}
let page;
const show = async () => {
  page = mount(MobileSignals, {
    global: {
      stubs: {
        BaseButton: {
          props: ['text', 'disabled'],
          emits: ['click'],
          template: '<button :disabled="disabled" @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
  MobileSignals.onShow.call(page.vm);
  await flushPromises();
};
const button = (label) => page.findAll('button').find((item) => item.text() === label);
const posts = () => request.mock.calls.filter(([method]) => method === 'POST');
beforeEach(() => {
  viewer.value = 3;
  ensureCapability.mockReturnValue(true);
  confirm.mockReset().mockResolvedValue(true);
  request.mockReset().mockResolvedValue(listing());
});
afterEach(() => page.unmount());

it('renders only area totals and public detail links, and requests the next page', async () => {
  request.mockResolvedValueOnce(listing({
    ...card, nickname: '不应显示', accents: [{ ...card.accents[0], user_id: 1234 }],
  }, { count: 13, has_next: true }));
  await show();
  expect(request).toHaveBeenCalledWith('GET', endpoint, { page: 1, closed: 0 }, expect.objectContaining({ visitor: false }));
  expect(page.text()).toContain('鼓楼');
  expect(page.text()).toContain('同音 5 · 异读或异词 2');
  expect(JSON.stringify(page.vm.$data)).not.toMatch(/不应显示|user_id|aaaaaaa/);
  expect(button('撤销处理')).toBeUndefined();
  expect(button('暂缓')).toBeUndefined();
  await button('听录音 #33').trigger('click');
  expect(openPage).toHaveBeenCalledWith(ROUTES.recordingDetail, { id: 33 });
  await button('查看词条').trigger('click');
  expect(openPage).toHaveBeenCalledWith(ROUTES.entryDetail, { id: 42 });
  request.mockResolvedValueOnce(listing(card, { count: 13, page: 2 }));
  await button('下一页').trigger('click');
  await flushPromises();
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 2, closed: 0 }, expect.any(Object));
  expect(page.text()).toContain('第 2 页');
});

it.each([
  ['本地有并存读法', 'coexist'],
  ['按子片核对', 'subregions'],
  ['待补真人录音', 'audio'],
  ['不采用本组反馈', 'dismiss'],
])('confirms and posts %s once with the original revision', async (label, decision) => {
  await show();
  request.mockResolvedValueOnce({ group_id: 91, decision });
  const action = button(label);
  await Promise.all([action.trigger('click'), action.trigger('click')]);
  await flushPromises();
  expect(confirm).toHaveBeenCalledOnce();
  expect(confirm).toHaveBeenCalledWith(expect.objectContaining({
    danger: decision === 'dismiss', title: `确认${label}？`,
  }));
  expect(posts()).toEqual([['POST', endpoint, { group_id: 91, decision, revision }, expect.any(Object)]]);
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed: 0 }, expect.any(Object));
});

it('can cancel or explicitly reopen a processed group', async () => {
  await show();
  request.mockResolvedValueOnce(listing({ ...card, decision: 'audio' }));
  await button('已处理').trigger('click');
  await flushPromises();
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed: 1 }, expect.any(Object));
  expect(button('待补真人录音')).toBeUndefined();
  confirm.mockResolvedValueOnce(false);
  await button('撤销处理').trigger('click');
  await flushPromises();
  expect(posts()).toEqual([]);
  request.mockResolvedValueOnce({ group_id: 91, decision: 'open' });
  await button('撤销处理').trigger('click');
  await flushPromises();
  expect(posts()[0][2]).toEqual({ group_id: 91, decision: 'open', revision });
});

it('hides stale decisions after conflict and requires a new review, without automatic writes', async () => {
  await show();
  request.mockRejectedValueOnce({ statusCode: 409 });
  await button('按子片核对').trigger('click');
  await flushPromises();
  expect(page.text()).toContain('反馈有变化');
  expect(page.text()).not.toContain('吃饭');
  request.mockResolvedValueOnce(listing({ ...card, dissent: 7, revision: 'b'.repeat(64) }));
  await button('重新加载').trigger('click');
  await flushPromises();
  expect(page.text()).toContain('异读或异词 7 人');
  expect(posts()).toHaveLength(1);
  expect(confirm).toHaveBeenCalledOnce();
});

it('cancels a pending confirmation and clears cards on account switch', async () => {
  const dialog = Promise.withResolvers();
  confirm.mockReturnValueOnce(dialog.promise);
  await show();
  await button('不采用本组反馈').trigger('click');
  cancelConfirmation.mockClear();
  viewer.value = 5;
  await flushPromises();
  expect(cancelConfirmation).toHaveBeenCalled();
  dialog.resolve(true);
  await flushPromises();
  expect(posts()).toEqual([]);
  expect(page.text()).not.toContain('吃饭');
});

it('ignores a stale response after navigating to the other list', async () => {
  const old = Promise.withResolvers();
  request.mockReturnValueOnce(old.promise)
    .mockResolvedValueOnce(listing({ ...card, decision: 'coexist', summary: '新回执' }));
  await show();
  await button('已处理').trigger('click');
  old.resolve(listing());
  await flushPromises();
  expect(page.text()).toContain('新回执');
  expect(page.text()).not.toContain('吃饭');
});

it('makes no privileged requests when signed out or disabled', async () => {
  viewer.value = '';
  await show();
  expect(request).not.toHaveBeenCalled();
  viewer.value = 9;
  ensureCapability.mockReturnValue(false);
  await page.vm.$nextTick();
  MobileSignals.onShow.call(page.vm);
  expect(request).not.toHaveBeenCalled();
});

it('keeps the selected entry on both reads and decisions until explicitly broadened', async () => {
  await show();
  MobileSignals.onLoad.call(page.vm, { entry_id: '42' });
  await page.vm.load(1, 0);
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed: 0, entry_id: 42 }, expect.any(Object));
  request.mockResolvedValueOnce({ group_id: 91, decision: 'audio' });
  await page.vm.decide(page.vm.rows[0], 'audio');
  expect(posts()[0][1]).toBe(`${endpoint}?entry_id=42`);
  page.vm.showAll();
  await flushPromises();
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed: 0 }, expect.any(Object));
});

it('cancels the write if the workbench is disabled during confirmation', async () => {
  await show();
  confirm.mockImplementationOnce(async () => {
    ensureCapability.mockReturnValue(false);
    return true;
  });
  await page.vm.decide(page.vm.rows[0], 'audio');
  expect(posts()).toEqual([]);
  expect(page.vm.rows).toEqual([]);
});

it.each([0, 1])('broadens the current tab %s without retaining the entry filter', async (closed) => {
  await show();
  MobileSignals.onLoad.call(page.vm, { entry_id: '42' });
  const row = closed ? { ...card, decision: 'audio' } : card;
  request.mockResolvedValueOnce(listing(row, { count: 13, page: 2 }));
  await page.vm.load(2, closed);
  request.mockResolvedValueOnce(listing(row));
  await button('当前词条 #42 · 查看全部词条').trigger('click');
  await flushPromises();
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed }, expect.any(Object));
  request.mockResolvedValueOnce({ group_id: 91, decision: closed ? 'open' : 'audio' });
  await button(closed ? '撤销处理' : '待补真人录音').trigger('click');
  await flushPromises();
  expect(posts()[0][1]).toBe(endpoint);
  expect(request).toHaveBeenLastCalledWith('GET', endpoint, { page: 1, closed }, expect.any(Object));
});
