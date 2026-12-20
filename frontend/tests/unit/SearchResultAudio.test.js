// Search terms and source labels in this fixture are invented.
import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import SearchResultAudio from '@/pages/search/components/SearchResultAudio.vue';
import request from '@/utils/request';
import recordingAudio from '@/services/recordingMedia';
import { playManaged, stopManagedAudio } from '@/utils/audio';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));
vi.mock('@/utils/audio', () => ({
  onExternalStop: vi.fn(() => () => {}),
  playManaged: vi.fn(),
  stopManagedAudio: vi.fn(),
}));

const jiangkou = { id: 7, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
const city = { id: 8, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
const publicRecording = {
  id: 11,
  visibility: true,
  status: 'published',
  audio_url: 'https://media.example.test/recording.mp3',
  usage_dialect: city,
};
const handle = { stop() {} };
const wrappers = [];

function mountAudio(props = {}) {
  const wrapper = shallowMount(SearchResultAudio, {
    props: { entryId: 42, label: '词甲', ...props },
    global: {
      stubs: {
        BaseButton: {
          props: ['text'],
          emits: ['click'],
          template: '<button @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
  wrappers.push(wrapper);
  return wrapper;
}

beforeEach(() => {
  vi.resetAllMocks();
  playManaged.mockReturnValue(handle);
});

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount());
});

describe('public recording playback from a search result', () => {
  it('uses the shown accent first and reports the actual accent if the visible scope supplies a fallback', async () => {
    request.get.mockResolvedValueOnce({ results: [] })
      .mockResolvedValueOnce({ results: [publicRecording] });
    const wrapper = mountAudio({ dialectId: jiangkou.id, scopeId: 3 });
    await wrapper.get('button').trigger('click');
    await flushPromises();
    expect(request.get).toHaveBeenNthCalledWith(1, '/recordings/', {
      entry_id: 42, status: 'published', page_size: 20, dialect_id: 7, dialect_scope: 'exact',
    }, true, { loading: false });
    expect(request.get).toHaveBeenNthCalledWith(2, '/recordings/', {
      entry_id: 42, status: 'published', page_size: 20, dialect_id: 3, dialect_scope: 'subtree',
    }, true, { loading: false });
    expect(playManaged).toHaveBeenCalledWith(publicRecording.audio_url, expect.any(Object));
    expect(wrapper.get('[role="status"]').text()).toBe('正在播放：荔城微片');
    await wrapper.get('button').trigger('click');
    expect(stopManagedAudio).toHaveBeenCalledWith(handle);
  });

  it('keeps an exact region filter and skips unpublished or nonpublic recordings', async () => {
    request.get.mockResolvedValue({
      results: [
        { ...publicRecording, visibility: false },
        { ...publicRecording, status: 'draft' },
      ],
    });
    const wrapper = mountAudio({ dialectId: jiangkou.id, scopeId: jiangkou.id, scopeMatch: 'exact' });
    await wrapper.get('button').trigger('click');
    await flushPromises();
    expect(request.get).toHaveBeenCalledTimes(1);
    expect(playManaged).not.toHaveBeenCalled();
    expect(wrapper.get('[role="status"]').text()).toContain('暂无公开录音');
  });

  it('disposes media that arrives after the listener cancels', async () => {
    let resolveAudio;
    recordingAudio.mockImplementation(() => new Promise((resolve) => { resolveAudio = resolve; }));
    request.get.mockResolvedValue({ results: [{ ...publicRecording, media_id: 'media-11' }] });
    const wrapper = mountAudio();
    await wrapper.get('button').trigger('click');
    await flushPromises();
    expect(recordingAudio).toHaveBeenCalledWith('media-11', { requireLogin: false });
    await wrapper.get('button').trigger('click');
    const release = vi.fn();
    resolveAudio({ source: 'blob:recording', release });
    await flushPromises();
    expect(release).toHaveBeenCalledOnce();
    expect(playManaged).not.toHaveBeenCalled();
  });
});
