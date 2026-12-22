import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { canPlayRecording } from '@/services/playbackAvailability';
import BaseButton from '@/components/BaseButton.vue';
import AccentRecordings, { stopAccentRecordings } from '@/components/lexicon/AccentRecordings.vue';
import { getRecording } from '@/services/entryRecording';
import { goRecordingDetail } from '@/services/navigation';
import recordingAudio from '@/services/recordingMedia';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';

vi.mock('@/services/playbackAvailability', () => ({
  canPlayRecording: vi.fn(), forgetUnavailable: vi.fn(),
}));
vi.mock('@/services/entryRecording', () => ({ getRecording: vi.fn() }));
vi.mock('@/services/navigation', () => ({ goRecordingDetail: vi.fn() }));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));
vi.mock('@/utils/audio', () => ({
  onExternalStop: vi.fn(() => vi.fn()),
  playManaged: vi.fn(),
  stopManagedAudio: vi.fn(),
}));

const label = '莆田 · 城里';
const first = { id: 12, sense_specific: true, senses: new Set([2, 1]) };
const second = { id: 19, sense_specific: false, senses: new Set() };
const wrappers = [];

async function mount(recordings = [first, second]) {
  const wrapper = shallowMount(AccentRecordings, {
    props: { recordings, label },
    global: { stubs: { ReadingStratumBadge: false } },
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}

function button(wrapper, text) {
  return wrapper.findAllComponents(BaseButton).find((item) => (
    item.props('text') === text || item.attributes('title') === text || item.props('ariaLabel').split('，').includes(text)
  ));
}

async function press(wrapper, text) {
  button(wrapper, text).vm.$emit('click');
  await flushPromises();
}

function published(id, fields = {}) {
  return {
    id, status: 'published', visibility: true, audio_url: '/sample.mp3', ...fields,
  };
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

describe('AccentRecordings', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    canPlayRecording.mockResolvedValue(true);
    onExternalStop.mockImplementation(() => vi.fn());
    playManaged.mockReturnValue({});
  });

  afterEach(() => {
    wrappers.splice(0).forEach((wrapper) => wrapper.unmount());
    stopAccentRecordings();
  });

  it('keeps the contributor attribution and full action name alongside a compact reading mark', async () => {
    const player = await mount([{ ...first, reading_type: 'literary' }]);
    expect(player.text()).toContain('投稿标注');
    expect(player.get('.reading-stratum').text()).toBe('文');
    expect(button(player, '听录音').props('ariaLabel')).toContain('文读');
    await player.setProps({ compact: true });
    expect(player.find('.reading-stratum').exists()).toBe(false);
    expect(button(player, '听真人录音').props('ariaLabel')).toContain('文读');
    expect(getRecording).not.toHaveBeenCalled();
  });

  it('shows the sense and full accent labels without fetching or displaying recordings or locations', async () => {
    const player = await mount([{
      ...first,
      region: { precise_location: '不可公开的坐标' },
      audio_url: 'https://example.invalid/private-audio',
    }, second]);
    expect(player.get('[role="group"]').attributes('aria-label')).toBe('莆田 · 城里 · 真人录音');
    expect(player.text()).toContain('1 / 2 · 义项 1、2');
    expect(player.html()).not.toMatch(/不可公开的坐标|private-audio/);
    expect(getRecording).not.toHaveBeenCalled();
    expect(recordingAudio).not.toHaveBeenCalled();
    expect(button(player, '听录音').props('ariaLabel')).toContain(label);
    expect(button(player, '听录音').props()).toMatchObject({ text: '', icon: 'voice-human' });
    expect(button(player, '录音详情').props('ariaLabel')).toContain('打开录音详情');
    await press(player, '录音详情');
    expect(goRecordingDetail).toHaveBeenCalledWith(first.id);
    expect(getRecording).not.toHaveBeenCalled();
    expect(playManaged).not.toHaveBeenCalled();
  });

  it('loads only the selected published recording and releases the controlled download when stopped', async () => {
    const download = deferred();
    const release = vi.fn();
    const handle = { src: 'blob:sample' };
    getRecording.mockResolvedValue(published(first.id, {
      media_id: 'fixture-media', audio_url: '/private-link', recorded_place: '不可展示的采录地址',
    }));
    recordingAudio.mockReturnValue(download.promise);
    playManaged.mockReturnValue(handle);
    const player = await mount();
    await press(player, '听录音');
    expect(getRecording.mock.calls).toEqual([[first.id]]);
    expect(recordingAudio.mock.calls).toEqual([['fixture-media', { requireLogin: false }]]);
    expect(player.get('[role="status"]').text()).toContain('正在加载');
    expect(player.find('audio').exists()).toBe(false);
    expect(playManaged).not.toHaveBeenCalled();

    download.resolve({ source: 'blob:sample', release });
    await flushPromises();
    expect(playManaged).toHaveBeenCalledWith('blob:sample', expect.any(Object));
    expect(player.get('[role="status"]').text()).toContain('正在播放');
    expect(player.html()).not.toMatch(/private-link|blob:sample|不可展示的采录地址/);
    await press(player, '停止');
    expect(stopManagedAudio.mock.calls).toEqual([[handle]]);
    expect(release).toHaveBeenCalledTimes(1);
    expect(player.get('[role="status"]').text()).toContain('已停止');
    expect(button(player, '听录音')).toBeTruthy();
  });

  it('omits unavailable IDs, including clips withdrawn after a positive check', async () => {
    canPlayRecording.mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    getRecording.mockResolvedValueOnce(published(first.id, {
      visibility: false, media_id: 'private-id', audio_url: '/private-link',
    }));
    const player = await mount();
    expect(button(player, '换一段')).toBeUndefined();
    await press(player, '听录音');
    expect(player.find('[role="group"]').exists()).toBe(false);
    expect(recordingAudio).not.toHaveBeenCalled();
    expect(playManaged).not.toHaveBeenCalled();
  });

  it('switches the selected sample immediately and ignores an older pending authorization request', async () => {
    const firstDetails = deferred();
    getRecording.mockReturnValueOnce(firstDetails.promise)
      .mockResolvedValueOnce(published(second.id, { audio_url: '/next.mp3' }));
    const player = await mount();
    await press(player, '听录音');
    await press(player, '换一段');
    firstDetails.resolve(published(first.id, { media_id: 'obsolete' }));
    await flushPromises();
    expect(getRecording.mock.calls).toEqual([[first.id], [second.id]]);
    expect(recordingAudio).not.toHaveBeenCalled();
    expect(playManaged.mock.calls).toEqual([['/next.mp3', expect.any(Object)]]);
    expect(player.text()).toContain('2 / 2');
    await press(player, '录音详情');
    expect(stopManagedAudio).toHaveBeenCalledTimes(1);
    expect(goRecordingDetail).toHaveBeenCalledWith(second.id);
  });

  it('releases cancelled downloads and ignores detail responses after the page hides', async () => {
    const firstDownload = deferred();
    const secondDetails = deferred();
    const release = vi.fn();
    getRecording.mockResolvedValueOnce(published(first.id, { media_id: 'fixture-media' }))
      .mockReturnValueOnce(secondDetails.promise);
    recordingAudio.mockReturnValue(firstDownload.promise);
    const player = await mount();

    await press(player, '听录音');
    await press(player, '取消加载');
    firstDownload.resolve({ source: 'blob:cancelled', release });
    await flushPromises();
    expect(release).toHaveBeenCalledTimes(1);
    expect(player.get('[role="status"]').text()).toContain('已取消');

    await press(player, '听录音');
    stopAccentRecordings();
    secondDetails.resolve(published(first.id));
    await flushPromises();
    expect(playManaged).not.toHaveBeenCalled();
    expect(button(player, '听录音')).toBeTruthy();
  });

  it('cancels pending playback across accents and responds only to external stops for its own handle', async () => {
    const firstDetails = deferred();
    const handle = { src: '/second.mp3' };
    getRecording.mockReturnValueOnce(firstDetails.promise)
      .mockResolvedValueOnce(published(second.id, { audio_url: '/second.mp3' }));
    playManaged.mockReturnValue(handle);
    const left = await mount([first]);
    const right = await mount([second]);
    await press(left, '听录音');
    await press(right, '听录音');
    firstDetails.resolve(published(first.id));
    await flushPromises();
    expect(button(left, '听录音')).toBeTruthy();
    expect(playManaged.mock.calls).toEqual([['/second.mp3', expect.any(Object)]]);

    const onStop = onExternalStop.mock.calls[1][0];
    onStop({});
    await flushPromises();
    expect(button(right, '停止')).toBeTruthy();
    onStop(handle);
    await flushPromises();
    expect(button(right, '听录音')).toBeTruthy();
    expect(stopManagedAudio).not.toHaveBeenCalled();
  });

  it('cleans up when playback ends, playback fails, or its reference leaves the list', async () => {
    const release = vi.fn();
    const handle = { src: 'blob:fixture' };
    getRecording.mockResolvedValue(published(first.id, { media_id: 'fixture-media' }));
    recordingAudio.mockResolvedValue({ source: 'blob:fixture', release });
    playManaged.mockReturnValue(handle);
    const player = await mount([first]);
    await press(player, '听录音');
    playManaged.mock.calls[0][1].onEnded();
    await flushPromises();
    expect(player.get('[role="status"]').text()).toContain('播完');
    expect(release).toHaveBeenCalledTimes(1);
    await press(player, '听录音');
    playManaged.mock.calls[1][1].onError();
    await flushPromises();
    expect(button(player, '重试')).toBeUndefined();
    expect(player.find('[role="group"]').exists()).toBe(false);
    expect(release).toHaveBeenCalledTimes(2);
    getRecording.mockResolvedValue(published(second.id, { media_id: 'fixture-media' }));
    await player.setProps({ recordings: [second] });
    await flushPromises();
    expect(button(player, '听录音')).toBeTruthy();
    await press(player, '听录音');
    await player.setProps({ recordings: [] });
    expect(stopManagedAudio.mock.calls).toEqual([[handle]]);
    expect(release).toHaveBeenCalledTimes(3);
  });

  it('stops when the hosting browser document leaves and unsubscribes when unmounted', async () => {
    const unsubscribe = vi.fn();
    onExternalStop.mockReturnValue(unsubscribe);
    getRecording.mockResolvedValue(published(first.id));
    const player = await mount([first]);
    await press(player, '听录音');
    window.dispatchEvent(new Event('pagehide'));
    await flushPromises();
    expect(button(player, '听录音')).toBeTruthy();
    expect(stopManagedAudio).toHaveBeenCalledTimes(1);
    wrappers.pop().unmount();
    expect(unsubscribe).toHaveBeenCalledTimes(1);
  });
});
