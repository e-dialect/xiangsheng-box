import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import BreathingRubyBlock from '@/components/lexicon/BreathingRubyBlock.vue';
import { framePitch, pitchTrace } from '@/utils/localPitch';
import { extractPeaks, playbackPeaks, waveformPeaks } from '@/utils/audioPeaks';
import { rubyColumns } from '@/utils/rubyTone';
import { posterFields } from '@/utils/recordingPoster';

const props = {
  writing: '甲乙',
  spelling: 'ka2 i3',
  marks: ['白', '文'],
  reading: {
    id: 10, status: 'reviewed', plan_romanization: 'ka2 i3',
    syllables: [
      {
        char: '甲', surface_pinyin: 'ga2', citation_pinyin: 'ka2', surface_ipa: 'ɡa³⁴',
        citation_ipa: 'ka²⁴', liaison_with_next: true, sandhi_note: '示例变调',
      },
      {
        char: '乙', surface_pinyin: 'i3', surface_ipa: 'it', surface_tone: '53',
        citation_tone: '53', tone_class: '入声',
      },
    ],
  },
};

const recording = { id: 33, status: 'published', visibility: true, media_id: 'fixture' };
const wave = Array.from({ length: 48 }, (_, i) => i * 2);
function sample(hz, rate = 16000, length = 1024) {
  const step = (2 * Math.PI * hz) / rate;
  return Float32Array.from({ length }, (_, i) => 0.15 * Math.sin(step * i));
}
let wrapper;

function render(changes = {}) {
  wrapper = mount(BreathingRubyBlock, {
    props: { ...props, ...changes },
    global: {
      stubs: {
        BaseButton: { props: ['text'], template: '<div>{{ text }}</div>' },
        InlinePhonetic: true,
      },
    },
  });
  return wrapper;
}

beforeEach(() => {
  vi.stubGlobal('uni', { getStorageSync: vi.fn(), setStorageSync: vi.fn() });
});

afterEach(() => {
  wrapper?.unmount();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it('aligns both grids, distinguishes the two readings and exposes details by keyboard', async () => {
  const row = render();
  expect(row.get('.ruby-grid').attributes('style')).toBe(row.get('.pitch-grid').attributes('style'));
  expect(row.get('.ruby-top').text()).toBe('ga2');
  expect(row.findAll('.ruby-arc')).toHaveLength(1);
  const marks = row.findAll('.reading-stratum');
  expect(marks.map((mark) => mark.text())).toEqual(['白', '文']);
  expect(marks.map((mark) => mark.attributes('aria-label'))).toEqual(['白读', '文读']);
  expect(row.findAll('.ruby-col').map((button) => button.attributes('aria-label'))).toEqual([
    '甲 ga2 白读 查看单字读音', '乙 i3 文读 查看单字读音',
  ]);
  expect(row.findAll('.pitch-before')).toHaveLength(1);
  expect(row.findAll('.pitch-after')[1].attributes('d')).toMatch(/54 30$/);
  expect(row.find('.pitch-dot').exists()).toBe(true);
  await row.get('.ruby-col').trigger('keydown.enter');
  expect(row.get('.xray').text()).toContain('ka2 /ka²⁴/');
  expect(row.get('.xray').text()).toContain('示例变调');
  expect(row.get('.xray').text()).toContain('ga2 /ɡa³⁴/');
  expect(row.find('inline-phonetic-stub').exists()).toBe(false);
  await row.get('.breathing-density').trigger('click');
  expect(uni.setStorageSync).toHaveBeenCalledWith('ui_phonetic_density', 'scholar');
  expect(row.text()).toContain('入声');
  await row.setProps({ alternate: true, spelling: 'abc def' });
  expect(row.get('.ruby-top').text()).toBe('abc');
  expect(row.find('.xray').exists()).toBe(false);
});

it('announces the full loan badge and keeps unmarked syllables unmarked', () => {
  const row = render({ marks: ['训读', ''] });
  const [first, second] = row.findAll('.ruby-col');
  expect(first.get('.reading-stratum').text()).toBe('训');
  expect(first.attributes('aria-label')).toBe('甲 ga2 训读 · 借义读本音 查看单字读音');
  expect(second.attributes('aria-label')).toBe('乙 i3 查看单字读音');
});

it('does not invent pitch or word audio from scheme numbers, ambiguous metadata or originals', () => {
  const reading = { ...props.reading, syllables: [{ char: '甲', surface_tone: '24' }] };
  const row = render({ reading, marks: ['白', '白'] });
  expect(row.find('.pitch').exists()).toBe(false);
  expect(row.find('.practice').exists()).toBe(false);
  expect(row.find('.reading-stratum').exists()).toBe(false);
  expect(rubyColumns({ ...props, inferred: true })).toEqual([]);
  expect(rubyColumns({ ...props, unaligned: true })).toEqual([]);
  expect(rubyColumns({ ...props, reading: { ipa: 'ka²⁴ i⁵³' } })[0].surfaceTone).toEqual([]);
  expect(rubyColumns({ ...props, reading: { ipa_context: 'connected', ipa: 'ka2 i3' } })[0]
    .surfaceTone).toEqual([]);
  expect(rubyColumns({ ...props, reading: { ipa_context: 'connected', ipa: 'ka24 i53' } })[0]
    .surfaceTone).toEqual([2, 4]);
  expect(rubyColumns({ ...props, reading: { ipa_context: 'citation', ipa: 'ka²⁴ i⁵³' } })[0]
    .citationTone).toEqual([2, 4]);
  expect(rubyColumns({ ...props, reading: { ipa_context: 'connected', ipa: 'ka²⁴ i⁵³' } })[0]
    .surfaceTone).toEqual([2, 4]);
});

it('drives real playback by seconds, and keeps progress usable without samples', async () => {
  const progress = { duration: 2, currentTime: 1.25 };
  const row = render({ recording, progress });
  expect(row.get('.ruby-active').text()).toContain('乙');
  expect(row.find('.pitch-ball').exists()).toBe(true);
  expect(row.find('.acoustic-bar').exists()).toBe(false);
  await row.get('.acoustic').trigger('keydown.right');
  expect(row.emitted('seek')[0]).toEqual([1.35]);
  await row.setProps({ progress: { ...progress, waveform_peaks: wave } });
  expect(row.findAll('.acoustic-bar')).toHaveLength(48);
  await row.setProps({ recording: { ...recording, status: 'withdrawn' } });
  expect(row.find('.acoustic').exists()).toBe(false);
  expect(row.find('.pitch-ball').exists()).toBe(false);
});

it('normalizes measured peaks, rejects malformed data and gates poster fields', () => {
  const levels = extractPeaks([Float32Array.from(wave), Float32Array.from(wave.toReversed())]);
  expect(levels).toHaveLength(48);
  expect(levels[0]).toBe(100);
  expect(levels[47]).toBe(100);
  expect(extractPeaks([new Float32Array(200)])).toEqual([]);
  expect(waveformPeaks([10, 20])).toEqual([]);
  expect(waveformPeaks([...wave.slice(1), 101])).toEqual([]);
  const row = { ...recording, waveform_peaks: levels };
  expect(posterFields(row, 'https://test.invalid').waveform).toEqual(levels);
  expect(posterFields({ ...row, visibility: false }, 'https://test.invalid')).toBeNull();
});

it('decodes only a bounded current object URL, never a remote or expired one', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ blob: async () => new Blob(['sample']) })));
  vi.stubGlobal('OfflineAudioContext', class {
    async decodeAudioData() {
      return { duration: 1, numberOfChannels: 1, getChannelData: () => sample(200) };
    }
  });
  expect(await playbackPeaks('https://test.invalid', 2, () => true)).toEqual([]);
  expect(await playbackPeaks('blob:old', 2, () => false)).toEqual([]);
  expect(await playbackPeaks('blob:long', 300, () => true)).toEqual([]);
  expect(fetch).not.toHaveBeenCalled();
  expect(await playbackPeaks('blob:valid', 2, () => true)).toHaveLength(48);
  expect(fetch).toHaveBeenCalledOnce();
});

it('measures voiced PCM and preserves silent gaps', () => {
  for (const hz of [80, 160, 200, 330, 400]) {
    expect(Math.abs(framePitch(sample(hz)) - hz)).toBeLessThan(4);
  }
  expect(framePitch(new Float32Array(1024))).toBeNull();
  expect(pitchTrace([null, 100, 110, 120, null, 130, 140, 150, null])[3]).toBeNull();
});

function microphone(rate = 16000, rejectRate = false) {
  const stop = vi.fn();
  const stream = { getTracks: () => [{ stop }] };
  const close = vi.fn(async () => {});
  const getUserMedia = vi.fn(async () => stream);
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
  vi.stubGlobal('fetch', vi.fn());
  const analyser = {
    getFloatTimeDomainData: (frame) => frame.set(sample(200, rate, frame.length)),
  };
  function AudioContext(options) {
    if (rejectRate && options?.sampleRate) throw new DOMException('', 'NotSupportedError');
    return {
      sampleRate: rate,
      close,
      resume: vi.fn().mockResolvedValue(),
      createAnalyser: () => analyser,
      createMediaStreamSource: () => ({ connect: vi.fn(), disconnect: vi.fn() }),
    };
  }
  vi.stubGlobal('AudioContext', AudioContext);
  return {
    close, stop, stream, getUserMedia, analyser,
  };
}

it.each([44100, 48000])('samples a complete 40 ms window at the actual %i Hz rate', async (rate) => {
  vi.useFakeTimers();
  const mic = microphone(rate, rate === 48000);
  const row = render();
  await row.get('.practice-hold').trigger('keydown.enter');
  await flushPromises();
  expect(mic.getUserMedia).toHaveBeenCalledOnce();
  expect(mic.analyser.fftSize).toBe(2048);
  await vi.advanceTimersByTimeAsync(600);
  expect(row.find('.pitch-live path').exists()).toBe(true);
  await row.setProps({ pageActive: false });
  expect(mic.stop).toHaveBeenCalledOnce();
  expect(mic.close).toHaveBeenCalledOnce();
  expect(fetch).not.toHaveBeenCalled();
});

it('limits practice to three seconds in memory and clears the trace on hide', async () => {
  vi.useFakeTimers();
  const mic = microphone();
  const row = render();
  await row.get('.practice-hold').trigger('keydown.enter');
  await flushPromises();
  await vi.advanceTimersByTimeAsync(600);
  expect(row.find('.pitch-live').exists()).toBe(true);
  await vi.advanceTimersByTimeAsync(2400);
  expect(mic.stop).toHaveBeenCalledOnce();
  expect(mic.close).toHaveBeenCalledOnce();
  expect(row.get('.practice [aria-live]').text()).toBe('金线表示相对音高，未逐字对齐。可以再跟读一次。');
  expect(fetch).not.toHaveBeenCalled();
  expect(uni.setStorageSync).not.toHaveBeenCalled();
  expect(row.emitted('request-record')).toBeUndefined();
  await row.setProps({ pageActive: false });
  expect(row.find('.pitch-live').exists()).toBe(false);
});

it.each(['11', '33', '55', '15', '51'])('does not grade a relative trace against %s', async (target) => {
  vi.useFakeTimers();
  microphone();
  const row = render({
    writing: '甲',
    spelling: 'ka2',
    marks: [],
    recording,
    reading: { ...props.reading, syllables: [{ char: '甲', surface_tone: target }] },
  });
  expect(row.get('.pitch').attributes('aria-label')).toBe(`甲实读${target}`);
  await row.get('.practice-hold').trigger('keydown.enter');
  await flushPromises();
  await vi.advanceTimersByTimeAsync(3000);
  expect(row.get('.pitch-live path').attributes('d')).toContain(' 30');
  expect(row.get('.practice [aria-live]').text()).toBe('金线表示相对音高，未逐字对齐。可重听原声再练。');
});

it('stops a stream granted after leaving, without ever sampling it', async () => {
  const mic = microphone();
  let grant;
  mic.getUserMedia.mockReturnValue(new Promise((resolve) => { grant = resolve; }));
  const row = render();
  await row.get('.practice-hold').trigger('click');
  await row.setProps({ pageActive: false });
  grant(mic.stream);
  await flushPromises();
  expect(mic.stop).toHaveBeenCalledOnce();
  expect(mic.close).toHaveBeenCalledOnce();
  expect(fetch).not.toHaveBeenCalled();
  expect(row.find('.pitch-live').exists()).toBe(false);
});

it.each([['colloquial', '白'], ['literary', '文']])(
  'keeps the verified %s badge visible without a contrasting reading',
  (register, mark) => {
    const row = render({
      writing: '甲',
      spelling: 'ka2',
      marks: [mark],
      reading: { status: 'reviewed', reading_type: register, plan_romanization: 'ka2' },
    });
    expect(row.get('.reading-stratum').text()).toBe(mark);
    expect(row.get('.ruby-col').attributes('aria-label')).toContain(`${mark}读`);
  },
);
