import { flushPromises, mount } from '@vue/test-utils';
import { nextTick } from 'vue';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import Hub from '@/pages/recordings/index.vue';
import { completePrompt } from '@/pages/recordings/services/promptReceipts';
import { clearResumedTask, peekResumedTask, stageResumedTask } from '@/services/authGuard';
import { getDialectCapabilities } from '@/services/dialectCapabilities';
import { layoutState } from '@/services/layoutState';
import { goRecord } from '@/services/navigation';
import { hydrateAppSessionFromStorage } from '@/services/session';
import rawRequest from '@/utils/rawRequest';

const page = vi.hoisted(() => ({}));
vi.mock('@dcloudio/uni-app', () => ({
  onLoad: vi.fn(),
  onShow(fn) { page.show = fn; },
  onHide(fn) { page.hide = fn; },
  onUnload: vi.fn(),
}));
vi.mock('@/components/AppShell.vue', () => ({
  default: { template: '<div><slot /><slot name="companion" /></div>' },
}));
vi.mock('@/services/authGuard', async (original) => ({
  ...await original(),
  requireAuth: vi.fn(),
}));
vi.mock('@/services/navigation', () => ({ goRecord: vi.fn(), goMine: vi.fn(), goRecordingDrafts: vi.fn() }));
vi.mock('@/services/dialectCapabilities', () => ({
  getDialectCapabilities: vi.fn(async () => ({ hasArticleWrite: true })),
  useDialectCapabilities: () => ({ hasArticleWrite: true }),
}));
vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn(), post: vi.fn() } }));

const dialect = { id: 3, name: '合成片区' };
const draftKey = 'recording_drafts:v2:user:7';
const sample = (id) => ({
  id, display_writing: '样本', needs_audio: true, recording_count: 0, usage_dialect: dialect,
});
let values;
let wrapper;

beforeEach(() => {
  values = { token: 'session', id: '7' };
  const globalData = { userInfo: { id: 7, primary_dialect: dialect } };
  vi.stubGlobal('getApp', () => ({ globalData }));
  vi.stubGlobal('uni', {
    getStorageSync: (key) => values[key],
    setStorageSync: (key, value) => { values[key] = value; },
    removeStorageSync: (key) => { delete values[key]; },
  });
  hydrateAppSessionFromStorage();
  rawRequest.get.mockResolvedValue({ results: [sample(1), sample(2), sample(3)] });
  wrapper = mount(Hub, {
    global: {
      stubs: {
        BaseButton: { props: ['text'], template: '<button>{{ text }}</button>' },
        PromptQuickRecording: true,
        PeerRecording: true,
      },
    },
  });
});
afterEach(() => {
  wrapper.unmount();
  clearResumedTask();
  layoutState.detailTarget = null;
  vi.unstubAllGlobals();
  hydrateAppSessionFromStorage();
});

it('consumes a resumed contribution choice once and opens only the editor', async () => {
  const drafts = JSON.stringify([
    { id: 'draft_1', owner: 'user:7', form: { original_gloss: '样本释义' } },
  ]);
  values[draftKey] = drafts;
  stageResumedTask({
    action: 'record_recording',
    createdAt: Date.now(),
    context: { page: 'main_navigation', contributionMode: 'write' },
  }, 7);
  expect(peekResumedTask()).not.toBeNull();

  page.show();
  await flushPromises();
  expect(goRecord.mock.calls).toEqual([[{ tab: 'write' }, { standalone: true }]]);
  expect(peekResumedTask()).toBeNull();

  page.hide();
  page.show();
  await flushPromises();
  expect(getDialectCapabilities).toHaveBeenCalledTimes(1);
  expect(goRecord).toHaveBeenCalledTimes(1);
  expect(rawRequest.post).not.toHaveBeenCalled();
  expect(values[draftKey]).toBe(drafts);
});

it('reuses the live prompt queue and counts only successful same-region receipts, never skips', async () => {
  page.show();
  await flushPromises();
  expect(wrapper.text()).toContain('本批还有 3 题待录');
  await wrapper.findAll('button').find((item) => item.text() === '换一题').trigger('click');
  expect(wrapper.text()).toContain('本批还有 2 题待录');
  expect(wrapper.text()).toContain('本片区已提交 0 道题卡');
  page.hide();
  await nextTick();
  completePrompt(2, 3);
  completePrompt(2, 3);
  completePrompt(3, 9);
  page.show();
  await flushPromises();
  expect(wrapper.text()).toContain('本批还有 1 题待录');
  expect(wrapper.text()).toContain('本片区已提交 1 道题卡');
  expect(rawRequest.get).toHaveBeenCalledTimes(1);
});

it('previews only local drafts for the current owner and resumes through the recording editor', async () => {
  values[draftKey] = JSON.stringify([
    { id: 'draft_1', owner: 'user:7', form: { original_gloss: '样本释义' } },
    { id: 'draft_2', owner: 'user:9', form: { original_gloss: '其他账号草稿' } },
  ]);
  page.show();
  await flushPromises();
  expect(wrapper.text()).not.toContain('其他账号草稿');
  const resume = wrapper.get('[aria-label="继续编辑：样本释义"]');
  await resume.trigger('click');
  expect(goRecord).toHaveBeenCalledWith({ draft_id: 'draft_1' });
  layoutState.detailTarget = { key: 'record' };
  await nextTick();
  values[draftKey] = '[]';
  layoutState.detailTarget = null;
  await nextTick();
  expect(wrapper.text()).not.toContain('样本释义');
  expect(wrapper.text()).toContain('当前账号在本机还没有草稿');
  values.id = '';
  hydrateAppSessionFromStorage();
  await nextTick();
  expect(wrapper.find('.contribution-companion').exists()).toBe(false);
});
