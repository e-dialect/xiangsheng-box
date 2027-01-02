import { runInNewContext } from 'node:vm';
import { markRaw, toRaw } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { resetPlaybackChecks } from '@/services/playbackAvailability';
import SpeechSynthesizerSheet from '@/components/lexicon/SpeechSynthesizerSheet.vue';
import audioPlayer from '@/services/audioPlayer';
import { citationSpeechPayload } from '@/utils/entryPhoneticGrouper';
import { CITY_DIALECT } from '@/services/citySpeech';
import { getRecording } from '@/services/entryRecording';
import recordingAudio from '@/services/recordingMedia';
import rawRequest from '@/utils/rawRequest';
// Vite loads the conditional platform source here, without executing it.
// eslint-disable-next-line import/no-unresolved, import/extensions
import source from '@/utils/audio.js?raw';

const api = vi.hoisted(() => ({}));
vi.mock('@/utils/audio', () => Object.fromEntries([
  'reservePlayback', 'playManaged', 'stopManagedAudio', 'onExternalStop',
].map((name) => [name, (...args) => api[name](...args)])));
vi.mock('@/services/entryRecording', () => ({ getRecording: vi.fn() }));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));
vi.mock('@/utils/rawRequest', () => ({ default: { post: vi.fn(), get: vi.fn() } }));
vi.mock('@/services/feedback', () => ({ notify: vi.fn() }));

const clips = [];
const wrappers = [];
const ttsPayload = { text: '月', dialect: CITY_DIALECT, ipa: 'gua11' };
const preview = {
  ipa: 'gua11', count: 1, expires_in: 30, url: 'https://example.test/voice',
};

function context(src) {
  const events = {};
  const clip = {
    src,
    events,
    play: vi.fn(),
    pause: vi.fn(),
    destroy: vi.fn(),
    stop: vi.fn(),
    seek: vi.fn(),
    onTimeUpdate(fn) { events.timeupdate = fn; },
    onEnded(fn) { events.ended = fn; },
    onError(fn) { events.error = fn; },
    addEventListener(name, fn) { events[name] = fn; },
    removeEventListener(name) { delete events[name]; },
  };
  clips.push(clip);
  return clip;
}

function capsule(props) {
  const wrapper = mount(InlinePhonetic, { props: { romanization: 'gua2', ...props } });
  wrappers.push(wrapper);
  return wrapper;
}

describe.each(['H5', 'MP-WEIXIN'])('%s inline audio', (platform) => {
  beforeEach(() => {
    resetPlaybackChecks();
    getRecording.mockReset();
    rawRequest.post.mockReset().mockImplementation(async (url) => (
      url.endsWith('/check/') ? { supported: true, ipa: 'gua11', count: 1 } : undefined
    ));
    rawRequest.get.mockReset().mockResolvedValue({ ids: [3] });
    const code = source.replace(/import .* from 'vue';/g, '').replaceAll('export function ', 'function ')
      .replace(platform === 'H5' ? /\/\/ #ifndef H5[\s\S]*?\/\/ #endif/g : /\/\/ #ifdef H5[\s\S]*?\/\/ #endif/g, '');
    Object.assign(api, runInNewContext(`${code}\n({reservePlayback,playManaged,stopManagedAudio,onExternalStop,stopAudio})`, {
      markRaw, toRaw, Date, Audio: context, uni: { createInnerAudioContext: context },
    }));
  });
  afterEach(() => {
    audioPlayer.stop();
    wrappers.splice(0).forEach((wrapper) => wrapper.unmount());
    clips.length = 0;
  });
  it('uses an accessible human action first and stops the context on second tap', async () => {
    const row = capsule({ audioUrl: '/human.wav', ttsPayload, uid: 'a' });
    expect(row.get('.phonetic__icon').attributes('role')).toBe('button');
    expect(row.text()).not.toContain('合成');
    await row.get('.phonetic__icon').trigger('keydown.enter');
    expect(clips[0].src).toBe('/human.wav');
    expect(row.emitted('play')).toEqual([['a']]);
    await row.get('.phonetic__icon').trigger('click');
    expect(platform === 'H5' ? clips[0].pause : clips[0].destroy).toHaveBeenCalledOnce();
    expect(row.get('.phonetic__icon').attributes('aria-pressed')).toBe('false');
    expect(rawRequest.post).not.toHaveBeenCalled();
  });
  it('separates reading text and IPA from the action and seeks only the current clip', async () => {
    const row = capsule({
      uid: 'a', ipa: 'gua²', audioUrl: '/human.wav', startAt: 0.5,
    });
    expect(row.attributes('role')).toBeUndefined();
    const button = row.get('[role="button"]');
    expect(button.text()).toBe('');
    await row.get('.phonetic__text').trigger('click');
    expect(row.get('.phonetic__ipa').text()).toBe('/gua²/');
    await row.get('.phonetic__ipa').trigger('click');
    expect(clips).toHaveLength(0);
    expect(row.vm.seek(1)).toBe(false);
    await button.trigger('click');
    const clip = clips[0];
    expect(platform === 'H5' ? clip.currentTime : clip.startTime).toBe(0.5);
    clip.currentTime = 1;
    clip.duration = 4;
    const tick = clip.events.timeupdate;
    tick();
    expect(row.emitted('progress')).toEqual([[{ currentTime: 1, duration: 4 }]]);
    expect(row.vm.seek(2)).toBe(true);
    if (platform === 'H5') expect(clip.currentTime).toBe(2);
    else expect(clip.seek).toHaveBeenCalledWith(2);
    audioPlayer.togglePlay('b', '/other.wav');
    expect(row.vm.seek(1)).toBe(false);
    tick();
    expect(row.emitted('progress')).toHaveLength(1);
  });
  it('keeps reading semantics in icon mode and offers only explicitly enabled contribution', async () => {
    const row = capsule({ iconOnly: true, ipa: 'gua²', label: '词头' });
    expect(row.find('.phonetic').exists()).toBe(false);
    await row.setProps({ allowContributePrompt: true });
    expect(row.vm.glyph).toBe('microphone');
    expect(row.get('.phonetic__icon').attributes('title')).toBe('补录 词头 gua2 gua²');
    await row.get('.phonetic__icon').trigger('click');
    expect(row.emitted('request-record')).toHaveLength(1);
    expect(clips).toHaveLength(0);
    await row.setProps({ ttsPayload });
    await flushPromises();
    expect(row.vm.glyph).toBe('voice-synthetic');
    expect(row.get('.phonetic__icon').text()).toBe('');
    expect(row.get('.phonetic__badge').text()).toBe('合成');
    await row.setProps({ audioUrl: '/human.wav' });
    expect(row.vm.glyph).toBe('voice-human');
    expect(row.get('.phonetic__icon').attributes('aria-label')).toBe('播放真人录音 词头 gua2 gua²');
    await row.get('.phonetic__icon').trigger('keydown.enter');
    expect(row.vm.glyph).toBe('stop-circle');
    expect(row.get('.phonetic__icon').attributes('title')).toContain('停止真人录音');
  });
  it('does not imply a model exists at another accent or expose fake muted buttons', async () => {
    const row = capsule({ ttsPayload: { ...ttsPayload, dialect: '另一口音' }, audioUrl: 'null' });
    expect(row.find('[role="button"]').exists()).toBe(false);
    expect(row.find('.phonetic__icon').exists()).toBe(false);
    await row.setProps({ allowContributePrompt: true });
    await row.get('.phonetic__icon').trigger('click');
    expect(row.emitted('request-record')).toHaveLength(1);
    expect(clips).toHaveLength(0);
  });
  it('does not expose unchecked or mismatched plans, including late responses', async () => {
    let finish;
    rawRequest.post.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValueOnce({ supported: true, count: 1, ipa: 'different' });
    const row = capsule({ ttsPayload, iconOnly: true });
    expect(row.find('.phonetic').exists()).toBe(false);
    await row.setProps({ ttsPayload: { ...ttsPayload, ipa: 'a53' } });
    finish({ supported: true, ipa: 'gua11', count: 1 });
    await flushPromises();
    expect(row.find('.phonetic').exists()).toBe(false);
    expect(clips).toHaveLength(0);
    expect(rawRequest.post.mock.calls.map(([path]) => path))
      .toEqual(['/local-tools/city-speech/check/', '/local-tools/city-speech/check/']);
  });
  it('binds the exact book variant on both requests and rejects a changed mapped contour', async () => {
    const variant = {
      id: 412,
      status: 'reviewed',
      plan_version: 'pxm-jmch-repair-v1',
      plan_romanization: 'ga2 na2',
      ipa_context: 'connected',
      ipa: 'ka21na13',
    };
    const payload = citationSpeechPayload(variant, '甲禾', CITY_DIALECT);
    const mapped = {
      ...preview, source_ipa: 'ka21 na13', city_ipa: 'kue11 nieu13', ipa: 'kue11 nieu13', count: 2,
    };
    rawRequest.post.mockResolvedValueOnce({ ...mapped, supported: true })
      .mockResolvedValueOnce(mapped)
      .mockResolvedValueOnce({ ...mapped, city_ipa: 'kue13 nieu13', ipa: 'kue13 nieu13' });
    const row = capsule({ ttsPayload: payload });
    await flushPromises();
    await row.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(clips).toHaveLength(1);
    expect(rawRequest.post.mock.calls[0][1].reference).toEqual({
      variant_id: 412, writing: '甲禾', spelling: 'ga2 na2',
    });
    expect(rawRequest.post.mock.calls[0][1]).toEqual({
      ...rawRequest.post.mock.calls[1][1], include_plan: true,
    });
    await row.get('.phonetic__icon').trigger('click');
    await row.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(clips).toHaveLength(1);
    expect(row.emitted('error')).toHaveLength(1);
  });
  it('rejects mismatched source and conflicting records, without reusing a homograph', async () => {
    const payload = (id) => citationSpeechPayload({
      id,
      status: 'reviewed',
      plan_version: 'pxm-plan-test',
      plan_romanization: 'ga2 na2',
      ipa_context: 'connected',
      ipa: 'ka21na13',
    }, '甲禾', CITY_DIALECT);
    rawRequest.post.mockResolvedValueOnce({ supported: false, reason: 'source_conflict' })
      .mockResolvedValueOnce({
        supported: true, source_ipa: 'ka13 na13', city_ipa: 'kue11 nieu13', ipa: 'kue11 nieu13', count: 2,
      });
    const row = capsule({ ttsPayload: payload(101), iconOnly: true });
    await flushPromises();
    expect(row.find('.phonetic').exists()).toBe(false);
    await row.setProps({ ttsPayload: payload(102) });
    await flushPromises();
    expect(row.find('.phonetic').exists()).toBe(false);
    expect(rawRequest.post.mock.calls.map(([, body]) => body.reference.variant_id))
      .toEqual([101, 102]);
    expect(clips).toHaveLength(0);
  });
  it('retains independently checked citation fallback when the connected plan is missing', async () => {
    const payload = citationSpeechPayload({
      id: 301,
      status: 'reviewed',
      plan_version: 'pxm-plan-test',
      plan_romanization: 'cai4 gua1',
      ipa_context: 'connected',
      ipa: 'tshai55ua533',
    }, '菜瓜', CITY_DIALECT);
    const audio = { ...preview, ipa: 'tsʰai42 kua533', count: 2 };
    rawRequest.post.mockResolvedValueOnce({ supported: false, reason: 'missing' })
      .mockResolvedValueOnce({ ...audio, supported: true })
      .mockResolvedValueOnce(audio);
    const row = capsule({ ttsPayload: payload });
    await flushPromises();
    await row.get('.phonetic__icon').trigger('click');
    await flushPromises();
    const [, check, speak] = rawRequest.post.mock.calls;
    expect(check[1]).toEqual({ ...speak[1], include_plan: true });
    expect(speak[1]).toEqual({
      notation: 'pinyin', style: 'citation', text: 'cai4 gua1', exact_citation: true,
    });
    expect(clips).toHaveLength(1);
  });
  it('removes a play action if the generated sound differs from the verified plan', async () => {
    const row = capsule({ ttsPayload });
    await flushPromises();
    expect(row.text()).toContain('合成');
    rawRequest.post.mockResolvedValueOnce({ ...preview, ipa: 'wrong' });
    await row.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(row.emitted('error')).toHaveLength(1);
    expect(row.find('[role="button"]').exists()).toBe(false);
    expect(clips).toHaveLength(0);
  });
  it('batches recording checks and never exposes withdrawn or absent media', async () => {
    const first = capsule({ recordingId: 3, iconOnly: true });
    const second = capsule({ recordingId: 4, iconOnly: true });
    capsule({ recordingId: 3, iconOnly: true });
    await flushPromises();
    expect(rawRequest.get).toHaveBeenCalledTimes(1);
    expect(rawRequest.get.mock.calls[0][1]).toEqual({ ids: '3,4' });
    expect(first.find('.phonetic').exists()).toBe(true);
    expect(second.find('.phonetic').exists()).toBe(false);
    expect(getRecording).not.toHaveBeenCalled();
  });
  it.each(['tap', 'hide', 'unmount', 'external', 'replacement'])('discards late synthesis after %s', async (action) => {
    const row = capsule({ ttsPayload });
    await flushPromises();
    let finish;
    rawRequest.post.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await row.get('.phonetic__icon').trigger('click');
    if (action === 'tap') await row.get('.phonetic__icon').trigger('click');
    if (action === 'hide') InlinePhonetic.onPageHide.call(row.vm);
    if (action === 'unmount') wrappers.pop().unmount();
    if (action === 'external') api.stopAudio();
    if (action === 'replacement') api.playManaged('/other.wav');
    finish(preview);
    await flushPromises();
    expect(clips.map((clip) => clip.src)).toEqual(action === 'replacement' ? ['/other.wav'] : []);
  });
  it('samples only enabled public blob playback, never a remote URL or mini-program path', async () => {
    const frame = Float32Array.from({ length: 96 }, (_, index) => index / 96);
    const fetchBlob = vi.fn(async () => ({
      blob: async () => ({ size: 8, arrayBuffer: async () => new ArrayBuffer(8) }),
    }));
    vi.stubGlobal('fetch', fetchBlob);
    vi.stubGlobal('OfflineAudioContext', vi.fn(() => ({
      decodeAudioData: async () => ({
        duration: 1, numberOfChannels: 1, getChannelData: () => frame,
      }),
    })));
    const clock = vi.spyOn(Date, 'now').mockReturnValue(5000);
    try {
      const row = capsule({ recordingId: 3, waveform: true, audioUrl: '/ignored.wav' });
      getRecording.mockResolvedValueOnce({
        id: 3, status: 'published', visibility: true, media_id: 'public',
      });
      recordingAudio.mockResolvedValueOnce({
        source: platform === 'H5' ? 'blob:checked' : 'wxfile://checked',
      });
      await flushPromises();
      expect(fetchBlob).not.toHaveBeenCalled();
      await row.get('.phonetic__icon').trigger('click');
      await flushPromises();
      const clip = clips[0];
      clip.currentTime = 0.2;
      clip.duration = 1;
      clip.events.timeupdate();
      await flushPromises();
      clock.mockReturnValue(5500);
      clip.events.timeupdate();
      if (platform !== 'H5') {
        expect(fetchBlob).not.toHaveBeenCalled();
        expect(row.emitted('progress').at(-1)[0].waveform_peaks).toBeUndefined();
        return;
      }
      expect(fetchBlob).toHaveBeenCalledOnce();
      expect(fetchBlob).toHaveBeenCalledWith('blob:checked');
      expect(row.emitted('progress').at(-1)[0].waveform_peaks).toHaveLength(48);
    } finally {
      clock.mockRestore();
      vi.unstubAllGlobals();
    }
  });
  it('refuses unpublished recordings and releases media obtained after a switch', async () => {
    const row = capsule({ recordingId: 3 });
    await flushPromises();
    getRecording.mockResolvedValueOnce({ id: 3, visibility: false, status: 'published' })
      .mockResolvedValueOnce({
        id: 3, visibility: true, status: 'published', media_id: 'm',
      });
    let finish;
    recordingAudio.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await row.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(recordingAudio).not.toHaveBeenCalled();
    expect(row.find('[role="button"]').exists()).toBe(false);
    const next = capsule({ recordingId: 3 });
    await flushPromises();
    await next.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(recordingAudio).toHaveBeenCalledWith('m', { requireLogin: false });
    const release = vi.fn();
    audioPlayer.togglePlay('b', '/b.wav');
    finish({ source: 'blob:stale', release });
    await flushPromises();
    expect(release).toHaveBeenCalledOnce();
    expect(clips.map((clip) => clip.src)).toEqual(['/b.wav']);
  });
  it('rechecks each public tour clip anonymously and skips a withdrawn clip', async () => {
    const error = vi.fn();
    rawRequest.get.mockImplementation(async (path, params) => {
      if (path === '/recordings/playable/') return { ids: params.ids === '2' ? [] : [Number(params.ids)] };
      const id = Number(path.split('/')[2]);
      return {
        id, visibility: true, status: 'published', audio_url: `/clip-${id}`,
      };
    });
    audioPlayer.playQueue([1, 2, 3].map((recordingId) => ({
      uid: `tour-${recordingId}`, recordingId,
    })), error, { shared: true });
    await flushPromises();
    expect(clips[0].src).toBe('/clip-1');
    clips[0].events.ended();
    await flushPromises();
    expect(error).toHaveBeenCalledWith(expect.objectContaining({ code: 'NOT_PUBLIC' }), 'tour-2');
    expect(clips).toHaveLength(2);
    expect(clips[1].src).toBe('/clip-3');
    expect(rawRequest.get).toHaveBeenCalledTimes(6);
    rawRequest.get.mock.calls.forEach(([, , options]) => {
      expect(options).toMatchObject({ auth: false, visitor: false });
    });
    expect(getRecording).not.toHaveBeenCalled();
  });
  it('synchronizes both views, skips missing clips and cancels the queue on manual playback', async () => {
    const row = capsule({ uid: 'b', audioUrl: '/b' });
    const sibling = capsule({ uid: 'b', audioUrl: '/b' });
    const cancel = audioPlayer.playQueue([
      { uid: 'none' }, { uid: 'a', audioUrl: '/a' }, { uid: 'b', audioUrl: '/b' }, { uid: 'c', audioUrl: '/c' },
    ]);
    expect(clips[0].src).toBe('/a');
    clips[0].events.ended();
    await flushPromises();
    expect(row.get('.phonetic__icon').attributes('aria-pressed')).toBe('true');
    expect(sibling.get('.phonetic__icon').attributes('aria-pressed')).toBe('true');
    expect(clips[1].src).toBe('/b');
    const late = clips[1].events.ended;
    audioPlayer.togglePlay('manual', '/manual');
    late();
    cancel();
    expect(clips).toHaveLength(3);
    expect(clips[2].src).toBe('/manual');
    expect(platform === 'H5' ? clips[2].pause : clips[2].destroy).not.toHaveBeenCalled();
  });
  it('labels a checked whole-word plan separately from literary fallback', async () => {
    rawRequest.post.mockResolvedValue({
      supported: true, count: 2, ipa: 'tua11 o13', reading_strategy: 'whole_word',
    });
    const sheet = mount(SpeechSynthesizerSheet, {
      props: { visible: true, text: '大学', dialectCode: CITY_DIALECT },
      global: { stubs: { BaseButton: true } },
    });
    wrappers.push(sheet);
    await flushPromises();
    expect(sheet.text()).toContain('按本点整词连读记音合成 /tua11 o13/');
    expect(sheet.text()).not.toContain('文读回退');
  });
  it('identifies literary connected inferences independently of citation mode', async () => {
    rawRequest.post.mockImplementation(async (_url, body) => ({
      supported: true,
      count: 2,
      ipa: body.style === 'connected' ? 'tai11 aʔ4' : 'tai11 haʔ4',
      literary_fallback: ['大', '学'],
      connected_rule: body.style === 'connected' ? 'city-open-h-57' : '',
    }));
    const sheet = mount(SpeechSynthesizerSheet, {
      props: { visible: true, text: '大学', dialectCode: CITY_DIALECT },
      global: { stubs: { BaseButton: true } },
    });
    wrappers.push(sheet);
    await flushPromises();
    expect(sheet.text()).toContain('文读推演 · 连读 /tai11 aʔ4/');
    await sheet.setData({ selection: 'citation' });
    expect(sheet.text()).toContain('按本调连缀 /tai11 haʔ4/');
  });
  it('only offers supported styles in the sheet and stops when dismissed', async () => {
    const site = {
      dialect_code: '山里', id: 'v1', label: '山里', styles: ['citation'], notations: ['text'],
    };
    const sheet = mount(SpeechSynthesizerSheet, {
      props: {
        visible: true, text: '月', site, dialectCode: '山里',
      },
      global: { stubs: { BaseButton: true } },
    });
    wrappers.push(sheet);
    await flushPromises();
    expect(sheet.text()).toContain('逐字本调');
    expect(sheet.text()).not.toContain('连读');
    rawRequest.post.mockResolvedValueOnce({
      ...preview, dialect_code: '山里', site: 'v1', audio_type: 'parametric_approximation',
    });
    await sheet.get('.phonetic__icon').trigger('click');
    await flushPromises();
    expect(clips[0].src).toBe(preview.url);
    await sheet.setProps({ visible: false });
    expect(platform === 'H5' ? clips[0].pause : clips[0].destroy).toHaveBeenCalledOnce();
  });
});
