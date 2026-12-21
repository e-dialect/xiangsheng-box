import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import rankEntryCandidates from '@/services/entryCandidates';
import { request } from '@/utils/httpClient';
import { goRecord } from '@/services/navigation';
import ExistingEntries from '@/pages/recordings/components/ExistingEntries.vue';

vi.mock('@/services/navigation', () => ({ goEntryDetail: vi.fn(), goRecord: vi.fn() }));
vi.mock('@/services/browsingContext', () => ({ browsingCode: { value: 'all' } }));
vi.mock('@/services/capabilities', () => ({ CAPABILITIES: {}, isCapabilityEnabled: () => true }));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));

const word = {
  id: 21, writing: '圆灯', sounds: ['lamdeng'], concepts: ['灯具'], dialect: { id: 41 },
};
const rows = [
  {
    ...word, id: 22, sounds: [], concepts: ['灯'],
  },
  { ...word, id: 23, sounds: [] },
  word,
];

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); vi.resetAllMocks(); });

it('ranks an exact concept plus a spelling key first without guessing substrings', () => {
  expect(rankEntryCandidates(rows, '灯具，lám2 deng1').map((row) => row.score)).toEqual([3, 2, 0]);
  expect(rankEntryCandidates(rows, '灯具商店，lam2 deng1 a').map((row) => row.score)).toEqual([0, 0, 0]);
  expect(rankEntryCandidates(rows, '未说明')[0].id).toBe(22);
  expect(rankEntryCandidates({ results: rows }, '')).toEqual([]);
});

it('discards stale matches and ranks the private hints locally without submitting', async () => {
  let slow;
  request.mockReturnValueOnce(new Promise((resolve) => { slow = resolve; }))
    .mockResolvedValueOnce({ results: rows, next_cursor: null });
  const wrapper = shallowMount(ExistingEntries, { props: { writing: '圆', body: '' } });
  await vi.advanceTimersByTimeAsync(400);
  await wrapper.setProps({ writing: '圆灯' });
  await vi.advanceTimersByTimeAsync(400);
  slow({ results: [{ ...word, writing: '过期' }], next_cursor: '21' });
  await flushPromises();
  expect(wrapper.text()).not.toContain('过期');
  expect(goRecord).not.toHaveBeenCalled();
  await wrapper.setProps({ body: '灯具，lam2 deng1' });
  await vi.advanceTimersByTimeAsync(400);
  expect(request).toHaveBeenCalledTimes(2);
  expect(request).toHaveBeenLastCalledWith(
    'GET',
    '/entries/dedup-candidates/',
    { writing: '圆灯', dialect: 'all' },
    expect.objectContaining({ auth: false, visitor: false }),
  );
  wrapper.findComponent({ name: 'BaseButton' }).vm.$emit('click');
  expect(goRecord).toHaveBeenCalledWith({ entry_id: 21, dialect_id: 41 }, { standalone: true });
  await wrapper.setProps({ writing: '' });
  expect(wrapper.text()).not.toContain('圆灯');
  wrapper.unmount();
});

it('recalls and reranks the 13th match with only the public cursor, then requests explicit dialect selection', async () => {
  const firstPage = Array.from({ length: 12 }, (_, i) => ({
    id: i + 1, writing: '圆灯', sounds: [], concepts: [],
  }));
  request.mockResolvedValueOnce({ results: firstPage, next_cursor: '12' })
    .mockResolvedValueOnce({ results: [{ ...word, id: 13, dialect: null }], next_cursor: null });
  const wrapper = shallowMount(ExistingEntries, { props: { writing: '圆灯', body: '灯具，lam2 deng1' } });
  await vi.advanceTimersByTimeAsync(400);
  const more = wrapper.findAllComponents({ name: 'BaseButton' }).at(-1);
  expect(more.props('text')).toBe('继续查找同形词');
  more.vm.$emit('click');
  more.vm.$emit('click');
  await flushPromises();
  expect(request).toHaveBeenCalledTimes(2);
  expect(request).toHaveBeenLastCalledWith(
    'GET',
    '/entries/dedup-candidates/',
    { writing: '圆灯', dialect: 'all', after: '12' },
    expect.objectContaining({ auth: false, visitor: false }),
  );
  expect(wrapper.vm.matches[0].id).toBe(13);
  expect(wrapper.text()).toContain('读音相近');
  wrapper.findComponent({ name: 'BaseButton' }).vm.$emit('click');
  expect(goRecord).toHaveBeenCalledWith({ entry_id: 13, dialect_id: 'choose' }, { standalone: true });
  wrapper.unmount();
});

it('opens tied matches beyond the preview with or without a server cursor', async () => {
  const ties = Array.from({ length: 13 }, (_, i) => ({
    ...word, id: i + 1, concepts: [`含义${i + 1}`],
  }));
  request.mockResolvedValueOnce({ results: ties.slice(0, 12), next_cursor: '12' })
    .mockResolvedValueOnce({ results: ties.slice(12), next_cursor: null })
    .mockResolvedValueOnce({ results: ties.slice(0, 5), next_cursor: null });
  const wrapper = shallowMount(ExistingEntries, { props: { writing: '圆灯', body: '' } });
  const buttons = () => wrapper.findAllComponents({ name: 'BaseButton' });
  const click = async (text) => {
    buttons().find((button) => button.props('text') === text).vm.$emit('click');
    await flushPromises();
  };
  await vi.advanceTimersByTimeAsync(400);
  expect(wrapper.findAll('.match')).toHaveLength(3);
  await click('继续查找同形词');
  expect(wrapper.findAll('.match')).toHaveLength(13);
  expect(wrapper.text()).toContain('含义13');
  buttons().filter((b) => b.props('text') === '补录').at(-1).vm.$emit('click');
  expect(goRecord).toHaveBeenCalledWith({ entry_id: 13, dialect_id: 41 }, { standalone: true });
  await click('收起');
  expect(wrapper.findAll('.match')).toHaveLength(3);
  await click('展开其余 10 条');
  expect(wrapper.findAll('.match')).toHaveLength(13);
  expect(request).toHaveBeenCalledTimes(2);
  await wrapper.setProps({ owner: 'other' });
  await vi.advanceTimersByTimeAsync(400);
  expect(wrapper.findAll('.match')).toHaveLength(3);
  await click('展开其余 2 条');
  expect(wrapper.findAll('.match')).toHaveLength(5);
  expect(request).toHaveBeenCalledTimes(3);
  wrapper.unmount();
});
