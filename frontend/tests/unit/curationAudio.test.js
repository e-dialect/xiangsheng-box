import { flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createReviewPlayer } from '@/services/curationAudio';
import { getRecording } from '@/services/entryRecording';
import recordingAudio from '@/services/recordingMedia';
import { playManaged, stopManagedAudio } from '@/utils/audio';

vi.mock('@/services/entryRecording', () => ({ getRecording: vi.fn() }));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));
vi.mock('@/utils/audio', () => ({
  onExternalStop: vi.fn(), playManaged: vi.fn(), reservePlayback: () => vi.fn(), stopManagedAudio: vi.fn(),
}));

function clip(id) {
  return {
    id, kind: 'recording', target_type: 'recording', revision: 'r1',
    media_id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
  };
}

describe('private review audio', () => {
  let player;
  let clips;
  let onError;
  const valid = () => true;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('uni', { getStorageSync: () => 'synthetic-token' });
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true })));
    clips = [];
    recordingAudio.mockImplementation(async (id) => {
      const media = { source: `blob:${id}`, release: vi.fn() };
      clips.push(media);
      return media;
    });
    getRecording.mockImplementation(async (id) => ({ ...clip(id), updated_at: 'r1', status: 'draft' }));
    playManaged.mockReturnValue({ stop: vi.fn() });
    onError = vi.fn();
    player = createReviewPlayer(vi.fn(), onError);
  });

  afterEach(() => {
    player.clear();
    vi.unstubAllGlobals();
  });

  it('warms at most two, revalidates warmed access, and releases every blob on exit', async () => {
    await player.toggle(clip(1), [clip(2), clip(3), clip(4)], valid);
    await flushPromises();
    expect(recordingAudio).toHaveBeenCalledTimes(3);
    expect(playManaged).toHaveBeenCalledTimes(1);
    fetch.mockResolvedValueOnce({ ok: false });
    await player.toggle(clip(2), [clip(3), clip(4)], valid);
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining(clip(2).media_id), expect.objectContaining({
      method: 'HEAD', cache: 'no-store', headers: expect.objectContaining({ Authorization: 'Bearer synthetic-token' }),
    }));
    expect(stopManagedAudio).toHaveBeenCalledOnce();
    expect(playManaged).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledOnce();
    player.clear();
    await Promise.resolve();
    clips.forEach(({ release }) => expect(release).toHaveBeenCalledOnce());
  });

  it.each([{ status: 'withdrawn' }, { updated_at: 'r2' }, { media_id: clip(4).media_id }])(
    'does not play stale material after a change to %o', async (change) => {
      getRecording.mockResolvedValueOnce({ ...clip(1), status: 'draft', updated_at: 'r1', ...change });
      await player.toggle(clip(1), [clip(2)], valid);
      expect(playManaged).not.toHaveBeenCalled();
      expect(onError).toHaveBeenCalledOnce();
      expect(recordingAudio).not.toHaveBeenCalled();
    },
  );

  it('drops media that arrives after leaving the page', async () => {
    let finish;
    recordingAudio.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const pending = player.toggle(clip(1), [clip(2)], valid);
    await flushPromises();
    player.clear();
    const release = vi.fn();
    finish({ source: 'blob:late', release });
    await pending;
    expect(playManaged).not.toHaveBeenCalled();
    expect(release).toHaveBeenCalledOnce();
  });
});
