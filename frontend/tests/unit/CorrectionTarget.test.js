import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import RecordingCreate from '@/pages/recordings/create.vue';
import { getEntry, listEntries } from '@/services/entryRecording';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { request } from '@/utils/httpClient';

vi.mock('@/services/entryRecording', async (original) => ({
  ...await original(), getEntry: vi.fn(), listEntries: vi.fn(),
}));
vi.mock('@/services/authGuard', () => ({
  requireAuth: vi.fn(() => true),
  registerAuthEditor: () => () => {},
  takeResumedEditor: vi.fn(() => null),
}));
vi.mock('@/services/dialectCapabilities', async (original) => ({
  ...await original(),
  useDialectCapabilities: () => ({
    ready: true, hasArticleWrite: true, hasCorrections: true, hasEntryCreate: true,
  }),
}));
vi.mock('@/services/capabilities', async (original) => ({
  ...await original(),
  ensureCapability: () => true,
  observeStationActions: () => () => {},
  stationActionEnabled: () => true,
}));
vi.mock('@/services/guantou', () => ({ listAllDialects: async () => [{ id: 7 }] }));
vi.mock('@/services/feedback', () => ({ notify: vi.fn(), notifySuccess: vi.fn() }));
vi.mock('@/utils/httpClient', async (original) => ({ ...await original(), request: vi.fn() }));

const row = {
  id: 42,
  display_writing: '行',
  summary: '走路',
  usage_dialect: { id: 7, common_name: '甲话', region_name: '东部' },
};
let wrapper;
let storage;

beforeEach(() => {
  vi.clearAllMocks();
  getEntry.mockResolvedValue(row);
  storage = { id: '3', token: 'token' };
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage[key],
    navigateTo: vi.fn(),
    redirectTo: vi.fn(),
  });
});

afterEach(() => {
  wrapper?.unmount();
  vi.unstubAllGlobals();
});

async function open(entryId = '42', senseId) {
  wrapper = shallowMount(RecordingCreate, {
    global: {
      stubs: {
        AppShell: { template: '<main><slot /></main>' },
        ContributionEditor: false,
      },
    },
  });
  const page = wrapper.vm;
  await RecordingCreate.onLoad.call(page, { tab: 'correct', entry_id: entryId, sense_id: senseId });
  RecordingCreate.onShow.call(page);
  await flushPromises();
  return page;
}

it('previews the intended word without copying fields and preserves the correction through tabs', async () => {
  const suggestion = { writing: '', body: '建议补充释义', reason: '本地口述' };
  takeResumedEditor.mockReturnValueOnce({ suggestion: { ...suggestion } });
  const page = await open();
  const preview = wrapper.get('.correction-target');
  expect(preview.text()).toContain('行');
  expect(preview.text()).toContain('甲话 · 东部');
  expect(preview.text()).toContain('走路');
  expect(preview.text()).not.toContain('#42');
  await preview.trigger('keydown', { key: 'Enter' });
  expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=42' });
  await page.switchEditor('write');
  await page.switchEditor('record');
  await page.switchEditor('correct');
  await flushPromises();
  expect(getEntry).toHaveBeenCalledTimes(1);
  expect(page.form).toMatchObject({
    usage_dialect_id: '', original_pronunciation: '', original_writing: '', target_pron_id: '',
  });
  expect(page.$refs.contribution.suggestion).toEqual(suggestion);
  expect(request).not.toHaveBeenCalled();
  await page.$refs.contribution.correct();
  expect(request).toHaveBeenCalledWith('POST', '/heritage/corrections/', { ...suggestion, entry_id: '42' }, expect.anything());
  expect(uni.navigateTo).toHaveBeenLastCalledWith({ url: '/pages/incentives/records?tab=corrections' });
});

it('keeps the route ID on a failed or mismatched response and retries without resetting edits', async () => {
  getEntry.mockRejectedValueOnce({ statusCode: 404 }).mockResolvedValueOnce({ ...row, id: 43 });
  const page = await open();
  const retry = () => wrapper.getComponent('[aria-label="重新读取词条"]').vm.$emit('click');
  expect(wrapper.text()).toContain('暂时无法读取，已保留关联');
  page.$refs.contribution.suggestion.body = '保留';
  retry();
  await flushPromises();
  expect(wrapper.find('.correction-target').exists()).toBe(false);
  expect(page.linkedEntryId).toBe('42');
  retry();
  await flushPromises();
  expect(wrapper.get('.correction-target').text()).toContain('走路');
  expect(page.$refs.contribution.suggestion.body).toBe('保留');
});

it('uses the selected record and ignores the late response for a different entry', async () => {
  let finish;
  getEntry.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
  const page = await open();
  page.$refs.contribution.suggestion.body = '只属于原词';
  page.selectEntry({ ...row, id: 42 });
  await flushPromises();
  expect(page.$refs.contribution.suggestion.body).toBe('只属于原词');
  page.selectEntry({ id: 52, display_writing: '走', senses: [{ gloss: '步行' }] });
  finish(row);
  await flushPromises();
  expect(page.$refs.contribution.suggestion.body).toBe('');
  expect(wrapper.get('.correction-target').text()).toContain('步行');
  expect(getEntry).toHaveBeenCalledTimes(1);
  await wrapper.get('.correction-target').trigger('tap');
  expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=52' });
});

it('drops drafts and pending metadata on account switch even if the first account returns', async () => {
  let finish;
  getEntry.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
  const page = await open();
  page.$refs.contribution.suggestion.body = '私人建议';
  storage.id = '4';
  window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
  storage.id = '3';
  window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
  finish(row);
  await flushPromises();
  expect(page.linkedEntryId).toBeNull();
  expect(page.selectedEntry).toBeNull();
  expect(page.$refs.contribution.suggestion.body).toBe('');
  expect(wrapper.text()).not.toContain('走路');
});

it('does not silently turn malformed correction links into new submissions', async () => {
  await open('42/other');
  expect(getEntry).not.toHaveBeenCalled();
  expect(requireAuth).not.toHaveBeenCalled();
  expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/error/not-found' });
});

it('discards late entry choices after the search or selected target changes', async () => {
  const page = await open(null);
  await page.switchEditor('record');
  let finish;
  listEntries.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  page.updateEntryKeyword('行');
  const first = page.searchEntries();
  page.updateEntryKeyword('走');
  finish({ results: [row] });
  await first;
  expect(page.entryCandidates).toEqual([]);
  const second = page.searchEntries();
  page.selectEntry({ id: 55, display_writing: '走' });
  finish({ results: [row] });
  await second;
  expect(page.entryCandidates).toEqual([]);
  expect(page.linkedEntryId).toBe(55);
  expect(page.entrySearching).toBe(false);
});

it('keeps the selected meaning separate from editable source, without sending a correction', async () => {
  getEntry.mockResolvedValueOnce({
    ...row, senses: [{ id: 52, status: 'reviewed', sense_number: 2, gloss: '行列' }],
  });
  const page = await open('42', '52');
  expect(wrapper.get('.correction-target').text()).toContain('第 2 义 · 行列');
  const editor = page.$refs.contribution;
  expect(editor.suggestion.reason).toBe('');
  expect(editor.suggestion.body).toBe('');
  await editor.correct();
  expect(request).not.toHaveBeenCalled();
  editor.suggestion.body = '补充例句';
  await editor.correct();
  expect(request).toHaveBeenCalledWith('POST', '/heritage/corrections/',
    expect.objectContaining({ body: '补充例句', entry_id: '42', reason: '第 2 义（义项 52）' }),
    expect.anything());
});

it('keeps existing drafts and ignores a meaning absent from the returned entry', async () => {
  const suggestion = { writing: '', body: '草稿', reason: '书面资料' };
  takeResumedEditor.mockReturnValueOnce({ suggestion: { ...suggestion } });
  const page = await open('42', '78');
  expect(page.$refs.contribution.suggestion).toEqual(suggestion);
  expect(wrapper.get('.correction-target').text()).toContain('走路');
  expect(request).not.toHaveBeenCalled();
});


it('keeps the selected sense and original source across failure, retry and submission', async () => {
  getEntry.mockResolvedValueOnce({
    ...row, senses: [{ id: 52, status: 'reviewed', sense_number: 2, gloss: '行列' }],
  });
  const editor = (await open('42', '52')).$refs.contribution;
  editor.suggestion.body = '补充例句';
  editor.suggestion.reason = '第 2 义（义项 52）';
  expect(editor.correctionReason).toBe('第 2 义（义项 52）');
  editor.suggestion.reason = '字'.repeat(400);
  await editor.correct();
  expect(request).not.toHaveBeenCalled();
  expect(editor.sourceError).toContain('缩短');
  expect(editor.suggestion.reason).toHaveLength(400);
  editor.suggestion.reason = '本地口述';
  request.mockRejectedValueOnce(new Error('offline'));
  await editor.correct();
  expect(editor.intent().context).toMatchObject({ senseId: '52', suggestion: { reason: '本地口述' } });
  await editor.correct();
  expect(request).toHaveBeenCalledTimes(2);
  for (const call of request.mock.calls) {
    expect(call[2]).toMatchObject({ reason: '第 2 义（义项 52）\n本地口述', entry_id: '42' });
  }
  expect(editor.suggestion.body).toBe('');
});

it('does not submit an unverified sense as a whole-entry correction', async () => {
  const editor = (await open('42', '88')).$refs.contribution;
  editor.suggestion.body = '例句';
  expect(editor.senseNote).toContain('无法核对');
  await editor.correct();
  expect(request).not.toHaveBeenCalled();
});
