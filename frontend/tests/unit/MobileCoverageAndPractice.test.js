import { flushPromises, mount } from '@vue/test-utils';
import { nextTick } from 'vue';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import BreathingRubyBlock from '@/components/lexicon/BreathingRubyBlock.vue';
import Hub from '@/pages/recordings/index.vue';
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
vi.mock('@/components/AppShell.vue', async () => {
  const { layoutState: state } = await import('@/services/layoutState');
  return {
    default: {
      setup: () => ({ state }),
      template: `
        <div class="split">
          <div class="split__master"><slot /></div>
          <div v-if="state.isSplitView" class="split__detail"><slot name="companion" /></div>
        </div>
      `,
    },
  };
});
vi.mock('@/services/authGuard', async (original) => ({
  ...await original(),
  requireAuth: vi.fn(() => true),
}));
vi.mock('@/services/capabilities', async (original) => ({
  ...await original(),
  ensureCapability: vi.fn(() => true),
}));
vi.mock('@/services/navigation', () => ({
  goRecord: vi.fn(),
  goMine: vi.fn(),
  goRecordingDrafts: vi.fn(),
  openPage: vi.fn(),
  ROUTES: { search: '/pages/search' },
}));
vi.mock('@/services/dialectCapabilities', () => ({
  getDialectCapabilities: vi.fn(async () => ({ hasArticleWrite: true })),
  useDialectCapabilities: () => ({ hasArticleWrite: true }),
}));
vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn(), post: vi.fn() } }));

const dialect = { id: 3, name: '合成片区', qualified_code: '合成.本地' };
const promptEntry = (id) => ({
  id,
  status: 'reviewed',
  display_writing: `词${id}`,
  summary: '样本释义',
  needs_audio: true,
  recording_count: 0,
  usage_dialect: dialect,
});

const rubyProps = {
  writing: '甲乙',
  spelling: 'ka2 i3',
  marks: ['白', '文'],
  reading: {
    id: 10,
    status: 'reviewed',
    plan_romanization: 'ka2 i3',
    syllables: [
      {
        char: '甲',
        surface_pinyin: 'ga2',
        citation_pinyin: 'ka2',
        surface_ipa: 'ɡa³⁴',
        citation_ipa: 'ka²⁴',
      },
      {
        char: '乙',
        surface_pinyin: 'i3',
        surface_ipa: 'it',
        surface_tone: '53',
        citation_tone: '53',
        tone_class: '入声',
      },
    ],
  },
};
const recording = {
  id: 33, status: 'published', visibility: true, media_id: 'fixture',
};

function sampleWave(hz, rate = 16000, length = 1024) {
  const step = (2 * Math.PI * hz) / rate;
  return Float32Array.from({ length }, (_, i) => 0.15 * Math.sin(step * i));
}

function mockMicrophone(rate = 16000) {
  const stop = vi.fn();
  const stream = { getTracks: () => [{ stop }] };
  const close = vi.fn(async () => {});
  const getUserMedia = vi.fn(async () => stream);
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
  const analyser = {
    getFloatTimeDomainData: (frame) => frame.set(sampleWave(200, rate, frame.length)),
  };
  function AudioContext() {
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
    close, stop, stream, getUserMedia,
  };
}

describe('mobile coverage matrix in recording hub', () => {
  let values;
  let wrapper;

  beforeEach(() => {
    vi.clearAllMocks();
    layoutState.isSplitView = false;
    values = { token: 'session', id: '7' };
    const globalData = { userInfo: { id: 7, primary_dialect: dialect } };
    vi.stubGlobal('getApp', () => ({ globalData }));
    vi.stubGlobal('uni', {
      getStorageSync: (key) => values[key],
      setStorageSync: (key, value) => { values[key] = value; },
      removeStorageSync: (key) => { delete values[key]; },
    });
    hydrateAppSessionFromStorage();
    rawRequest.get.mockResolvedValue({ results: [promptEntry(1), promptEntry(2)] });
    wrapper = mount(Hub, {
      global: {
        stubs: {
          BaseButton: {
            props: ['text', 'ariaLabel'],
            template: '<button :aria-label="ariaLabel">{{ text }}</button>',
          },
          PromptQuickRecording: true,
          PeerRecording: true,
        },
      },
    });
  });

  afterEach(() => {
    wrapper?.unmount();
    layoutState.isSplitView = false;
    layoutState.detailTarget = null;
    vi.unstubAllGlobals();
    hydrateAppSessionFromStorage();
  });

  it('exposes exactly one CoverageMatrixCard on narrow screens without extra requests and swaps cleanly on wide viewports', async () => {
    expect(wrapper.findAll('.sample')).toHaveLength(0);

    page.show();
    await flushPromises();

    expect(wrapper.findAll('.split__detail .sample')).toHaveLength(0);
    expect(wrapper.findAll('.contribution-hub .sample')).toHaveLength(1);
    expect(wrapper.find('.contribution-hub__sample').exists()).toBe(true);
    expect(rawRequest.get).toHaveBeenCalledTimes(1);

    await wrapper.get('.contribution-hub__sample button').trigger('click');
    await flushPromises();
    expect(rawRequest.get).toHaveBeenCalledTimes(2);
    expect(wrapper.findAll('.contribution-hub__sample .sample__cell.sample--missing')).toHaveLength(2);

    await wrapper.get('[aria-label="题卡快录 词1"]').trigger('click');
    expect(goRecord).toHaveBeenCalledWith(
      { entry_id: 1, dialect_id: 3, prompt: '1' },
      { standalone: true },
    );

    layoutState.isSplitView = true;
    await nextTick();
    expect(wrapper.findAll('.contribution-hub .sample')).toHaveLength(0);
    expect(wrapper.findAll('.split__detail .sample')).toHaveLength(1);
    expect(wrapper.findAll('.sample')).toHaveLength(1);

    layoutState.isSplitView = false;
    await nextTick();
    expect(wrapper.findAll('.split__detail .sample')).toHaveLength(0);
    expect(wrapper.findAll('.contribution-hub .sample')).toHaveLength(1);
    expect(wrapper.findAll('.sample')).toHaveLength(1);

    page.hide();
    await nextTick();
    expect(wrapper.findAll('.sample')).toHaveLength(0);
  });
});

describe('persistent pitch practice and single-character X-ray hint', () => {
  let wrapper;

  function renderRuby(changes = {}) {
    wrapper = mount(BreathingRubyBlock, {
      props: { ...rubyProps, ...changes },
      global: {
        stubs: {
          BaseButton: {
            props: ['text'],
            template: '<div class="base-btn-stub">{{ text }}</div>',
          },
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

  it('keeps practice visible during reference playback and preserves a completed pitch trace', async () => {
    vi.useFakeTimers();
    const mic = mockMicrophone();
    const row = renderRuby({ recording, allowContributePrompt: true });

    expect(row.find('.practice').exists()).toBe(true);
    await row.get('.practice-hold').trigger('keydown.enter');
    await flushPromises();
    await vi.advanceTimersByTimeAsync(3000);

    expect(mic.stop).toHaveBeenCalledOnce();
    expect(row.find('.pitch-live path').exists()).toBe(true);
    expect(row.get('.practice [aria-live]').text()).toBe(
      '金线表示相对音高，未逐字对齐。可重听原声再练。',
    );
    expect(row.text()).toContain('另录一段，投稿到词库');

    await row.setProps({ progress: { duration: 2, currentTime: 1.1 } });
    expect(row.find('.practice').exists()).toBe(true);
    expect(row.find('.acoustic').exists()).toBe(true);
    expect(row.find('.pitch-ball').exists()).toBe(true);
    expect(row.find('.pitch-live path').exists()).toBe(true);
    expect(row.get('.practice [aria-live]').text()).toBe(
      '金线表示相对音高，未逐字对齐。可重听原声再练。',
    );
    expect(row.text()).toContain('另录一段，投稿到词库');
  });

  it('cancels active capture or pending microphone request when reference playback starts', async () => {
    vi.useFakeTimers();
    const mic = mockMicrophone();
    const row = renderRuby({ recording });

    await row.get('.practice-hold').trigger('keydown.enter');
    await flushPromises();
    await vi.advanceTimersByTimeAsync(600);
    expect(row.get('.practice-hold').attributes('aria-pressed')).toBe('true');
    expect(row.find('.pitch-live').exists()).toBe(true);

    await row.setProps({ progress: { duration: 1.8, currentTime: 0.2 } });
    expect(mic.stop).toHaveBeenCalledOnce();
    expect(mic.close).toHaveBeenCalledOnce();
    expect(row.get('.practice-hold').attributes('aria-pressed')).toBe('false');
    expect(row.get('.practice-hold').text()).toBe('跟读比腔调');
    expect(row.find('.pitch-live').exists()).toBe(false);

    await row.setProps({ progress: null });
    let grant;
    mic.getUserMedia.mockReturnValueOnce(new Promise((resolve) => { grant = resolve; }));
    await row.get('.practice-hold').trigger('keydown.enter');
    expect(row.get('.practice-hold').text()).toBe('取消麦克风请求');

    await row.setProps({ progress: { duration: 2.2, currentTime: 0 } });
    expect(row.get('.practice-hold').text()).toBe('跟读比腔调');
    grant(mic.stream);
    await flushPromises();
    expect(mic.stop).toHaveBeenCalledTimes(2);
    expect(row.find('.pitch-live').exists()).toBe(false);
  });

  it('renders an aria-hidden single-character X-ray hint only while no character is expanded', async () => {
    const row = renderRuby();
    const hint = row.find('.breathing-hint');
    expect(hint.exists()).toBe(true);
    expect(hint.text()).toBe('点汉字看单字本音');
    expect(hint.attributes('aria-hidden')).toBe('true');
    expect(row.findAll('[role="button"]')).toHaveLength(3);

    await row.get('.ruby-col').trigger('click');
    expect(row.find('.xray').exists()).toBe(true);
    expect(row.find('.breathing-hint').exists()).toBe(false);

    await row.get('.ruby-col').trigger('click');
    expect(row.find('.xray').exists()).toBe(false);
    expect(row.find('.breathing-hint').exists()).toBe(true);

    const fallback = renderRuby({ unaligned: true });
    expect(fallback.find('.breathing-hint').exists()).toBe(false);
  });
});
