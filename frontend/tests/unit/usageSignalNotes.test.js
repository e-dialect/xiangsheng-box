import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import UsageSignalNote from '@/components/UsageSignalNote.vue';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { observeUsageNote, releaseUsageNote, usageNoteText } from '@/services/usageSignalNotes';
import request from '@/utils/request';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));
vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }));

const event = 'usage-signal-change';
const same = 'same_word_and_sound';
const vote = { kind: same, recording_id: 101, dialect_id: 3 };
const region = (id, name, status = same) => ({
  dialect: { id, name, common_name: name }, status,
});
const row = { entry_id: 11, mine: [vote], regions: [region(3, '示例话')] };
let storage;
let app;
const wrappers = [];
const handles = [];

function owner(id, dialect = 3) {
  storage = { id, token: id ? `token-${id}` : '' };
  app = { userInfo: id ? { id, primary_dialect: { id: dialect } } : null };
  hydrateAppSessionFromStorage(app);
}

function card(entryId = 11) {
  const wrapper = mount(UsageSignalNote, { props: { entryId } });
  wrappers.push(wrapper);
  return wrapper;
}

beforeEach(() => {
  const listeners = new Map();
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage[key],
    $on: vi.fn((name, callback) => listeners.set(name, callback)),
    $off: vi.fn((name) => listeners.delete(name)),
    $emit: (name, value) => listeners.get(name)?.(value),
  });
  vi.stubGlobal('getApp', () => ({ globalData: app }));
  owner('');
  request.get.mockReset().mockResolvedValue({ results: [row] });
});

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount());
  handles.splice(0).forEach(releaseUsageNote);
  vi.unstubAllGlobals();
});

it('coalesces visible IDs, chunks by 50 and ignores hidden or unrelated entries', async () => {
  for (let id = 11; id <= 61; id += 1) handles.push(observeUsageNote(id));
  handles.push(observeUsageNote('11'));
  releaseUsageNote(observeUsageNote(62));
  expect(observeUsageNote('11,12')).toBeNull();
  await flushPromises();
  const queries = request.get.mock.calls.map(([, query]) => query.entry_ids.split(','));
  expect(queries.map((ids) => ids.length)).toEqual([50, 1]);
  expect(queries.flat()).toEqual(Array.from({ length: 51 }, (_, i) => String(i + 11)));
  expect(uni.$on).toHaveBeenCalledOnce();
  expect(usageNoteText(handles[0].state.note)).toBe('示例话乡亲同读');
  expect(usageNoteText(handles[1].state.note)).toBe('');
  expect(usageNoteText(handles[50].state.note)).toBe('');
  expect(handles[51]).toBe(handles[0]);
  handles.splice(0).forEach(releaseUsageNote);
  expect(uni.$off).toHaveBeenCalledOnce();
});

it('shows only public, distinct regions to guests and keeps coexisting readings separate', async () => {
  request.get.mockResolvedValueOnce({
    results: [{
      ...row,
      regions: [
        ...row.regions,
        region(3, '示例话'),
        region(4, '西部'),
        region(5, '东部'),
        region(5, '东部', 'coexist'),
        region(6, '隐藏', 'disputed'),
        { dialect: { id: 7, place: { name: '私人地址' } }, status: same },
      ],
    }],
  });
  const note = card();
  const unrelated = card(12);
  await flushPromises();
  expect(request.get).toHaveBeenCalledWith('/usage-signals/', { entry_ids: '11,12' }, true, {
    auth: false, loading: false,
  });
  expect(note.text()).toBe('示例话等 2 处乡亲同读 · 东部有并存读法');
  expect(note.find('[role=button]').exists()).toBe(false);
  expect(unrelated.find('.usage-signal-note').exists()).toBe(false);
});

it('does not broaden a public microzone agreement to its parent divisions', async () => {
  const dialect = { id: 3, name: '荔城微片', qualified_code: '闽.莆仙.洋面.城里.荔城' };
  request.get.mockResolvedValueOnce({
    results: [{ entry_id: 11, regions: [{ dialect, status: same }] }],
  });
  const note = card();
  await flushPromises();
  expect(note.text()).toBe('荔城微片乡亲同读');
});

it('re-reads only the changed entry, without letting the earlier response restore a vote', async () => {
  owner(8);
  let finish;
  request.get.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const first = card();
  const duplicate = card();
  const other = card(12);
  await flushPromises();
  uni.$emit(event, { entryId: 23, recordingId: 99 });
  uni.$emit(event, { entryId: 11, recordingId: 101 });
  uni.$emit(event, { entryId: 11, recordingId: 102 });
  await flushPromises();
  expect(request.get).toHaveBeenCalledTimes(2);
  expect(request.get).toHaveBeenLastCalledWith('/usage-signals/', { entry_ids: '11' }, true, {
    auth: true, loading: false,
  });
  expect(first.text()).toBe('你也这么说 · 示例话乡亲同读');
  expect(duplicate.text()).toBe(first.text());
  expect(other.text()).toBe('');
  request.get.mockResolvedValueOnce({ results: [] });
  uni.$emit(event, { entryId: 11, recordingId: 101 });
  await flushPromises();
  finish({ results: [row] });
  await flushPromises();
  expect(first.text()).toBe('');
  expect(duplicate.text()).toBe('');
});

it('shows mixed personal feedback across clips without deriving a regional headcount', async () => {
  owner(8);
  request.get.mockResolvedValueOnce({
    results: [{
      ...row,
      mine: [vote, { ...vote, recording_id: 102, kind: 'different_word' }],
      regions: [],
    }],
  });
  const note = card();
  await flushPromises();
  expect(note.text()).toBe('你已反馈过');
  expect(note.text()).not.toContain('人认可');
  uni.$emit(event, { entryId: 11, recordingId: 102 });
  await flushPromises();
  expect(note.text()).toBe('你也这么说 · 示例话乡亲同读');
});

it('drops stale personal feedback on account, primary dialect and entry changes', async () => {
  owner(7);
  let finish;
  request.get.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const note = card();
  await flushPromises();
  owner(9, 4);
  await flushPromises();
  finish({ results: [{ ...row, regions: [] }] });
  await flushPromises();
  expect(note.text()).toBe('示例话乡亲同读');
  owner(9, 3);
  await flushPromises();
  expect(note.text()).toContain('你也这么说');
  owner('');
  await flushPromises();
  expect(note.text()).toBe('示例话乡亲同读');
  await note.setProps({ entryId: 12 });
  await flushPromises();
  expect(note.text()).toBe('');
});

it('stays empty on a failed request and reads again when a retained page becomes visible', async () => {
  request.get.mockRejectedValueOnce(new Error('offline'));
  const note = card();
  await flushPromises();
  expect(note.find('.usage-signal-note').exists()).toBe(false);
  wrappers.pop().unmount();
  const restored = card();
  await flushPromises();
  expect(restored.text()).toBe('示例话乡亲同读');
  expect(request.get).toHaveBeenCalledTimes(2);
});

it('invites recordings only for public calls on entry details without exposing raw feedback', async () => {
  request.get.mockResolvedValueOnce({
    results: [{
      ...row,
      requests: [
        { dialect: { id: 4, name: '西部' }, kind: 'subregions' },
        { dialect: { id: 3, name: '东部' }, kind: 'audio' },
        { dialect: { id: 5, name: '未裁决' }, kind: 'open' },
        { dialect: { id: 0, name: '错误范围' }, kind: 'audio' },
      ],
    }],
  });
  const search = card();
  const detail = card();
  await detail.setProps({ solicit: true });
  await flushPromises();
  expect(search.find('.record-call').exists()).toBe(false);
  expect(detail.findAll('.record-call')).toHaveLength(2);
  expect(detail.text()).toContain('不同子片区');
  expect(detail.text()).toContain('真人录音');
  detail.getComponent({ name: 'BaseButton' }).vm.$emit('click');
  expect(detail.emitted('record')).toEqual([[4]]);
});
