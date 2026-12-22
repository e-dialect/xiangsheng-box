import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import CoverageMatrixCard from '@/components/atlas/CoverageMatrixCard.vue';
import rawRequest from '@/utils/rawRequest';
import { canPlayRecording } from '@/services/playbackAvailability';
import { goRecord } from '@/services/navigation';
import { ensureCapability } from '@/services/capabilities';
import { bindPromptCheck } from '@/services/recordings/quickPrompt';
import {
  completePrompt, promptCompleted, promptReceiptCount,
} from '@/pages/recordings/services/promptReceipts';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/playbackAvailability', () => ({ canPlayRecording: vi.fn() }));
vi.mock('@/services/navigation', () => ({ goRecord: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { ENTRY_SEARCH: 'entry_search', RECORDING: 'recording' },
  ensureCapability: vi.fn(),
}));

const dialect = { id: 3, qualified_code: '测试.本地', name: '本地' };
const sample = (id, extra = {}) => ({
  id, status: 'reviewed', usage_dialect: dialect, display_writing: '词' + id, summary: '样本释义',
  needs_audio: true, recording_count: 0, ...extra,
});
function recorded(id, extra = {}) {
  return sample(id, {
    needs_audio: false, recording_count: 1,
    public_recordings: [{
      id: id + 100, usage_dialect: dialect,
      entry_links: [{ role: 'primary', status: 'accepted', is_current: true, entry_id: id }],
      ...extra,
    }],
  });
}
let revision = 0;
let card;
let session;
async function load() {
  await card.find('button').trigger('click');
  await flushPromises();
}
const count = (state) => card.findAll('.sample__cell.sample--' + state).length;
describe('wide local sample', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    session = { id: 7, token: String(++revision) };
    vi.stubGlobal('uni', { getStorageSync: (key) => session[key] });
    ensureCapability.mockReturnValue(true);
    card = shallowMount(CoverageMatrixCard, {
      props: { owner: 7, dialect },
      global: {
        stubs: {
          BaseButton: {
            props: ['text', 'ariaLabel'],
            template: '<button :aria-label="ariaLabel">{{ text }}</button>',
          },
        },
      },
    });
  });
  afterEach(() => {
    card.unmount();
    vi.unstubAllGlobals();
  });

  it('samples only on demand, separates verified audio from missing and unknown, and preserves consent', async () => {
    expect(rawRequest.get).not.toHaveBeenCalled();
    const two = recorded(6);
    two.public_recordings.unshift({ ...two.public_recordings[0], id: 12 });
    rawRequest.get.mockResolvedValueOnce({ results: [
      sample(1), sample(1), sample(2, { usage_dialect: { id: 4 } }),
      sample(3, { status: 'draft' }), sample(4, { summary: '' }), sample(5),
      two, recorded(7), recorded(8, { usage_dialect: { id: 4 } }),
      recorded(9, { entry_links: [] }), recorded(10), recorded(11, { is_test: true }),
    ] }).mockResolvedValueOnce({ results: [
      { id: 106, recorder: { id: 7 }, status: 'published', visibility: true, usage_dialect: dialect },
      { id: 107, recorder: { id: 8 }, status: 'published', visibility: true, usage_dialect: dialect },
    ], next: null });
    canPlayRecording.mockImplementation(async (id) => id !== 110);
    bindPromptCheck(promptCompleted);
    completePrompt(5, 3);
    await load();
    expect(rawRequest.get.mock.calls[0]).toEqual([
      '/entries/', { dialect_id: 3, dialect_scope: 'exact', status: 'reviewed', ordering: 'id', page_size: 100 },
      { auth: false, visitor: false, loading: false },
    ]);
    expect(canPlayRecording.mock.calls).toEqual([[12], [107], [110], [106]]);
    expect(count('mine')).toBe(1);
    expect(count('public')).toBe(1);
    expect(count('submitted')).toBe(1);
    expect(promptCompleted(5, 3)).toBe(true);
    expect(promptReceiptCount(3)).toBe(1);
    expect(count('unknown')).toBe(5);
    expect(count('missing')).toBe(1);
    const button = card.get('[aria-label="题卡快录 词1"]');
    ensureCapability.mockReturnValueOnce(false);
    await button.trigger('click');
    expect(goRecord).not.toHaveBeenCalled();
    await button.trigger('click');
    expect(goRecord).toHaveBeenCalledWith({ entry_id: 1, dialect_id: 3, prompt: '1' }, { standalone: true });
    session.id = 8;
    await button.trigger('click');
    expect(goRecord).toHaveBeenCalledTimes(1);
  });

  it('recognizes a sampled clip beyond the newest 100, with the same anonymous scope', async () => {
    const clip = { id: 102, recorder: { id: 7 }, status: 'published', visibility: true, usage_dialect: dialect };
    rawRequest.get.mockResolvedValueOnce({ results: [recorded(2)] })
      .mockResolvedValueOnce({
        results: Array.from({ length: 100 }, (_, i) => ({ ...clip, id: 900 + i })),
        next: 'https://example.invalid/recordings/?page=2', count: 210,
      })
      .mockResolvedValueOnce({ results: [clip], next: '/recordings/?page=3', count: 210 });
    canPlayRecording.mockResolvedValue(true);
    await load();
    expect(count('mine')).toBe(1);
    expect(rawRequest.get).toHaveBeenCalledTimes(3);
    expect(rawRequest.get.mock.calls[2]).toEqual([
      '/recordings/', { ...rawRequest.get.mock.calls[1][1], page: 2 },
      { auth: false, visitor: false, loading: false },
    ]);
  });

  it('stops paging when the account changes during an ownership lookup', async () => {
    rawRequest.get.mockResolvedValueOnce({ results: [recorded(2)] })
      .mockImplementationOnce(async () => {
        session.id = 8;
        return { results: [{ id: 999 }], next: '/recordings/?page=2', count: 150 };
      });
    canPlayRecording.mockResolvedValue(true);
    await load();
    expect(rawRequest.get).toHaveBeenCalledTimes(2);
    expect(count('public') + count('mine')).toBe(0);
  });

  it('stops before ownership lookup on empty, missing or nonplayable samples', async () => {
    rawRequest.get.mockResolvedValueOnce({ results: Array.from({ length: 110 }, (_, i) => sample(i + 1)) });
    await load();
    expect(count('missing')).toBe(100);
    expect(rawRequest.get).toHaveBeenCalledTimes(1);
    expect(canPlayRecording).not.toHaveBeenCalled();
    await card.setProps({ dialect: { id: 4 } });
    expect(count('missing')).toBe(0);
  });

  it('discards a previous account response and keeps failed ownership probes unassigned', async () => {
    rawRequest.get.mockResolvedValueOnce({ results: [recorded(2)] }).mockRejectedValueOnce(new Error('fixture'));
    canPlayRecording.mockResolvedValue(true);
    await load();
    expect(count('public')).toBe(1);
    expect(count('mine')).toBe(0);
    let resolve;
    rawRequest.get.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    await load();
    session.token = 'other';
    resolve({ results: [sample(99)] });
    await flushPromises();
    expect(count('missing')).toBe(0);
  });
});
