import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import TranslationPage from '@/pages/phonology/voice-lookup.vue';
import PhoneMatches from '@/pages/phonology/components/PhoneMatches.vue';
import request from '@/utils/request';
import { upload } from '@/utils/httpClient';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
vi.mock('@/utils/httpClient', async (original) => ({
  ...await original(), upload: vi.fn(),
}));

const city = '闽.莆仙.莆田.城里';
const fengting = '闽.莆仙.仙游.枫亭';
const unsupported = '闽.莆仙.山里.常太';
const capabilities = {
  text_lookup: true,
  max_characters: 64,
  voice: { mandarin: 'available', puxian: 'available' },
  phone_search: {
    max_seconds: 5,
    sites: [
      { code: city, label: '城里', words: true },
      { code: fengting, label: '枫亭', words: false },
    ],
  },
};
const candidate = (overrides = {}) => ({
  status: 'candidates',
  kind: 'character',
  accent: city,
  label: '莆田 · 城里',
  transcribed: false,
  requires_confirmation: true,
  candidates: [{ items: [{ text: '猪', forms: [{ spelling: 'dy1' }] }] }],
  ...overrides,
});
const button = {
  props: ['text', 'disabled'],
  emits: ['click'],
  template: '<button :disabled="disabled" @click="$emit(\'click\')">{{ text }}</button>',
};
let owner;

beforeEach(() => {
  vi.clearAllMocks();
  owner = 7;
  const state = { userInfo: { id: owner } };
  vi.stubGlobal('getApp', () => ({ globalData: state }));
  vi.stubGlobal('uni', {
    getStorageSync: (key) => ({ id: owner, token: owner ? 'session' : '' }[key]),
  });
  request.get.mockResolvedValue(capabilities);
});
afterEach(() => vi.unstubAllGlobals());

async function page(accent = city) {
  const wrapper = mount(TranslationPage, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: button,
        AudioCapture: true,
        DialectSelector: true,
        PronunciationForms: true,
        BaseField: true,
        BaseLoading: true,
        EmptyState: true,
      },
    },
  });
  TranslationPage.onLoad.call(wrapper.vm, { mode: 'puxian', accent: encodeURIComponent(accent) });
  TranslationPage.onShow.call(wrapper.vm);
  await flushPromises();
  return wrapper;
}

describe('translation scope and voice submission', () => {
  it('groups only identical single-reading lexical summaries and preserves every recording', () => {
    const reading = {
      dialect_code: city, ipa: 'a13', ipa_context: 'citation', reading_type: '白读',
    };
    const first = {
      id: 1, summary: '一种树', readings: [reading], recordings: [{ id: 12 }],
    };
    const segment = {
      matches: [
        first,
        { ...first, id: 2, recordings: [{ id: 12 }, { id: 13 }] },
        { ...first, id: 3, summary: '一种草' },
        { ...first, id: 4, readings: [{ ...reading, reading_type: '文读' }] },
        { ...first, id: 5, confidence: 0.9 },
      ],
    };
    const original = JSON.stringify(segment);
    const cards = TranslationPage.methods.lookupCards.call({
      exactRecording: TranslationPage.methods.exactRecording,
    }, segment);
    expect(cards.map(({ lead }) => lead.id)).toEqual([1, 3, 4, 5]);
    expect(cards[0].recordings.map(({ id }) => id)).toEqual([12, 13]);
    expect(JSON.stringify(segment)).toBe(original);
  });

  it('keeps unsupported requested points for text and clears audio when changing supported scope', async () => {
    const wrapper = await page(unsupported);
    expect(wrapper.vm.scope).toBe(unsupported);
    expect(wrapper.vm.canRecord).toBe(false);
    expect(wrapper.text()).toContain('常太暂未开通听音查字词');
    wrapper.vm.changeScope(city);
    wrapper.vm.changeKind('word');
    wrapper.vm.changeAudio({ path: 'clip' });
    wrapper.vm.changeScope(fengting);
    expect(wrapper.vm.kind).toBe('character');
    expect(wrapper.vm.audio).toEqual({});
    wrapper.vm.changeKind('word');
    expect(wrapper.vm.kind).toBe('character');
    wrapper.unmount();
  });

  it('uploads the chosen mode and point, and requires an explicit listed candidate before text lookup', async () => {
    const wrapper = await page();
    upload.mockResolvedValueOnce(candidate());
    wrapper.vm.changeAudio({ path: 'clip', durationMs: 1200 });
    await wrapper.vm.lookupVoice();
    expect(upload).toHaveBeenCalledWith('clip', expect.objectContaining({
      url: '/heritage/translate/?mode=puxian', formData: { kind: 'character', accent: city },
    }));
    expect(wrapper.vm.audio).toEqual({});
    expect(wrapper.vm.text).toBe('');
    expect(wrapper.vm.scrollTarget).toBe('translation-candidates');
    expect(request.post).not.toHaveBeenCalled();
    await wrapper.vm.confirmWord('未返回');
    expect(request.post).not.toHaveBeenCalled();
    request.post.mockResolvedValueOnce({
      text: '猪', accent: city, status: 'no_match', segments: [],
    });
    await wrapper.vm.confirmWord('猪');
    expect(wrapper.vm.scrollTarget).toBe('translation-results');
    expect(request.post).toHaveBeenCalledWith(
      '/heritage/translate/',
      { text: '猪', accent: city },
      true,
      expect.any(Object),
    );
    wrapper.unmount();
  });

  it('reports an invalid point response and refuses to upload a clip above five seconds', async () => {
    const wrapper = await page();
    wrapper.vm.changeAudio({ path: 'clip', durationMs: 6000 });
    await wrapper.vm.lookupVoice();
    expect(upload).not.toHaveBeenCalled();
    expect(wrapper.vm.problem).toContain('5 秒');
    wrapper.vm.changeAudio({ path: 'clip', durationMs: 1500 });
    upload.mockResolvedValueOnce(candidate({ accent: fengting }));
    await wrapper.vm.lookupVoice();
    expect(wrapper.vm.suggestions).toBeNull();
    expect(wrapper.vm.problem).toContain('资料不完整');
    wrapper.unmount();
  });

  it.each(['background', 'account'])('drops late microphone results when leaving the %s', async (mode) => {
    const wrapper = await page();
    let resolve;
    upload.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    wrapper.vm.changeAudio({ path: 'clip', durationMs: 1200 });
    const pending = wrapper.vm.lookupVoice();
    if (mode === 'background') TranslationPage.onHide.call(wrapper.vm);
    else owner = 8;
    resolve(candidate());
    await pending;
    expect(wrapper.vm.audio).toEqual({});
    expect(wrapper.vm.suggestions).toBeNull();
    expect(wrapper.vm.working).toBe('');
    wrapper.unmount();
  });
});

describe('phone matches', () => {
  it('expands the complete returned group and keeps missing spellings selectable', async () => {
    const items = [...'一二三四五六七八九十百千'].map((text) => ({ text }));
    const wrapper = mount(PhoneMatches, {
      props: { result: candidate({ candidates: [{ items }] }) },
      global: { stubs: { BaseButton: button } },
    });
    expect(wrapper.findAll('.glyph')).toHaveLength(8);
    await wrapper.findAll('button').find((item) => item.text() === '展开全部 12 个候选').trigger('click');
    expect(wrapper.findAll('.glyph')).toHaveLength(12);
    await wrapper.findAll('button').find((item) => item.text() === '千').trigger('click');
    expect(wrapper.emitted('select')).toEqual([['千']]);
    wrapper.unmount();
  });
});
