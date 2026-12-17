import { mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import PinyinGuide from '@/components/localtools/PinyinGuide.vue';
import LocalToolsPage from '@/pages/phonology/filter.vue';
import { CITY_DIALECT } from '@/services/citySpeech';
import { productProfile } from '@/services/productProfile';
import pinyin from '../../../backend/guantou/localtools/examples/pinyin.json';
import quiz from '../../../backend/guantou/localtools/examples/quiz.json';

vi.mock('@/services/dialectCapabilities', () => ({
  browsingCode: { value: 'all' },
  useDialectCapabilities: () => ({ hasCityTts: true }),
}));

function guide(props = {}) {
  return mount(PinyinGuide, {
    props: {
      sections: pinyin.payload.sections,
      soundRows: pinyin.payload.sound_rows,
      cityGuide: true,
      ...props,
    },
  });
}

const select = (wrapper, label) => wrapper.findAllComponents({ name: 'BaseButton' })
  .find((button) => button.props('text') === label).vm.$emit('click');
const players = (wrapper) => wrapper.findAllComponents({ name: 'InlinePhonetic' });

describe('拼音方案试听', () => {
  beforeEach(() => vi.stubEnv('VITE_PINYIN_AUDIO_BASE_URL', 'https://audio.example.invalid/pinyin'));
  afterEach(() => vi.unstubAllEnvs());

  it('restores the five original groups and their exact clip names at the Puxian station', async () => {
    const wrapper = guide({ localReference: true });
    expect(players(wrapper)).toHaveLength(15);
    expect(players(wrapper)[0].props('audioUrl')).toMatch(/\/b\.mp3$/u);
    expect(players(wrapper)[12].props('audioUrl')).toMatch(/\/ng-\.mp3$/u);
    expect(players(wrapper)[14].props('audioUrl')).toMatch(/%E9%9B%B6%E5%A3%B0%E6%AF%8D\.mp3$/u);
    await select(wrapper, '韵母 · 开尾');
    expect(players(wrapper)).toHaveLength(19);
    await select(wrapper, '韵母 · 鼻尾');
    expect(players(wrapper)).toHaveLength(12);
    await select(wrapper, '韵母 · 塞尾');
    expect(players(wrapper)).toHaveLength(13);
    await select(wrapper, '声调');
    expect(players(wrapper)).toHaveLength(7);
    expect(players(wrapper)[0].props('audioUrl')).toMatch(/%E9%98%B4%E5%B9%B3\.mp3$/u);
  });

  it('falls back from an unavailable local clip through an exact published recording', async () => {
    const wrapper = guide({
      localReference: true,
      soundRows: [{ character: '布', form: 'bou4', recording_id: 12 }],
    });
    await players(wrapper)[0].vm.$emit('error');
    expect(players(wrapper)[0].props('recordingId')).toBe(12);
    await players(wrapper)[0].vm.$emit('error');
    expect(players(wrapper)[0].props('ttsPayload')).toEqual({
      dialect: CITY_DIALECT, notation: 'pinyin', text: 'bou4', style: 'citation',
    });
    expect(players(wrapper)[0].props('iconOnly')).toBe(false);
  });

  it('keeps generic guide samples out of the original media and does not pick homographs', () => {
    const wrapper = guide({
      soundRows: [{ character: '布', form: 'bou1', recording_id: 19 }],
    });
    expect(players(wrapper)).toHaveLength(5);
    const first = players(wrapper)[0];
    expect(first.props('audioUrl')).toBe('');
    expect(first.props('recordingId')).toBeNull();
    expect(first.props('ttsPayload')?.text).toBe('bou4');
    expect(players(guide({ cityGuide: false }))).toHaveLength(0);
  });

  it('uses the matching guide and an explicit audio source or dialect, independent of branding', () => {
    const { localReference, displayMaterial } = LocalToolsPage.computed;
    const original = productProfile.default_dialect;
    try {
      productProfile.default_dialect = '示例语';
      expect(localReference.call({ cityGuide: true })).toBe(true);
      vi.stubEnv('VITE_PINYIN_AUDIO_BASE_URL', '');
      expect(localReference.call({ cityGuide: true })).toBe(false);
      productProfile.default_dialect = '闽.莆仙';
      expect(localReference.call({ cityGuide: true })).toBe(true);
      expect(localReference.call({ cityGuide: false })).toBe(false);
      expect(displayMaterial.call({ material: pinyin, tool: 'pinyin', cityGuide: true }))
        .toMatchObject({ title: '莆仙话拼音', source_url: pinyin.source_url });
      const publicQuiz = displayMaterial.call({ material: quiz, tool: 'quiz', cityGuide: true });
      expect(publicQuiz.source).toContain('莆仙话拼音');
      expect(publicQuiz.source).not.toContain('乡音社');
      expect(quiz.source).toContain('乡音社旧版拼音方案');
    } finally {
      productProfile.default_dialect = original;
    }
  });
});
