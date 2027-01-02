import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import ReadingIndex from '@/pages/search/components/ReadingIndex.vue';
import ResultHeadword from '@/pages/search/components/ResultHeadword.vue';
import SearchAudition from '@/pages/search/components/SearchAudition.vue';
import { canPlayRecording } from '@/services/playbackAvailability';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));
vi.mock('@/services/playbackAvailability', () => ({
  canPlayRecording: vi.fn(),
  canPlaySpeech: vi.fn(),
  forgetUnavailable: vi.fn(),
}));

const region = { id: 3, name: '甲地', qualified_code: '示例.甲' };
const variant = {
  id: 21, dialect: region, base_romanization: 'aa1', ipa: 'a55', status: 'reviewed',
};
const expressions = [{
  id: 1,
  entry_id: 11,
  writing: '例',
  gloss: '示例释义',
  region,
  pronunciations: [{ ...variant, region }],
  recordings: [],
}];
const link = {
  entry_id: 11, sense_id: 1, role: 'primary', status: 'accepted', is_current: true,
};
const clip = { id: 81, usage_dialect: region, entry_links: [link] };
const entry = {
  id: 11,
  display_writing: '例',
  usage_dialect: region,
  pronunciation_variants: [variant],
  public_recordings: [clip],
  senses: expressions,
};
const global = { stubs: { InlinePhonetic: true } };

function index(overrides = {}) {
  return mount(ReadingIndex, {
    props: {
      sounds: wordReadings(expressions, {}, region),
      entries: [{ ...entry, ...overrides }],
      expressions,
    },
    global,
  });
}

describe('search row audition', () => {
  it('joins a compact character reading to its own public clip without opening the detail', async () => {
    const wrapper = index();
    const action = wrapper.getComponent(SearchAudition);
    expect(action.vm.clip?.id).toBe(81);
    expect(wrapper.text()).toContain('示例释义');
    await action.trigger('tap');
    expect(wrapper.emitted('choose')).toBeUndefined();
    await wrapper.get('.reading-index__row').trigger('tap');
    expect(wrapper.emitted('choose')[0][0].variant.id).toBe(21);
  });

  it.each([
    ['other entry', { id: 12 }],
    ['other writing', { display_writing: '另' }],
    ['other variant', { pronunciation_variants: [{ ...variant, id: 22 }] }],
    ['other region', { public_recordings: [{ ...clip, usage_dialect: { id: 4 } }] }],
    ['other sense', { public_recordings: [{ ...clip, entry_links: [{ ...link, sense_id: 2 }] }] }],
    ['withdrawn clip', { public_recordings: [{ ...clip, status: 'withdrawn' }] }],
    ['obsolete link', { public_recordings: [{ ...clip, entry_links: [{ ...link, is_current: false }] }] }],
  ])('shows an unavailable hint instead of borrowing a sound for %s', (_, overrides) => {
    const wrapper = index(overrides);
    expect(wrapper.getComponent(SearchAudition).text()).toContain('暂无试听');
  });

  it('clears a failed availability hint while checking a different public clip', async () => {
    let finishB;
    canPlayRecording.mockReset()
      .mockResolvedValueOnce(false)
      .mockReturnValueOnce(new Promise((resolve) => { finishB = resolve; }));
    const wrapper = mount(SearchAudition, {
      props: { writing: '例', variant, group: { recordings: [clip] } },
    });
    try {
      await flushPromises();
      expect(wrapper.text()).toContain('试听暂不可用');
      await wrapper.setProps({ group: { recordings: [{ ...clip, id: 82 }] } });
      expect(wrapper.text()).toContain('核验中');
      expect(wrapper.text()).not.toContain('试听暂不可用');
      finishB(true);
      await flushPromises();
      expect(wrapper.find('.phonetic__icon').exists()).toBe(true);
      expect(wrapper.text()).not.toContain('核验中');
    } finally {
      wrapper.unmount();
    }
  });

  it('ignores a late verdict from clip A when clip B is already playable', async () => {
    let finishA;
    let finishB;
    canPlayRecording.mockReset()
      .mockReturnValueOnce(new Promise((resolve) => { finishA = resolve; }))
      .mockReturnValueOnce(new Promise((resolve) => { finishB = resolve; }));
    const wrapper = mount(SearchAudition, {
      props: { writing: '例', variant, group: { recordings: [clip] } },
    });
    try {
      expect(wrapper.text()).toContain('核验中');
      await wrapper.setProps({ group: { recordings: [{ ...clip, id: 82 }] } });
      expect(wrapper.text()).toContain('核验中');
      finishB(true);
      await flushPromises();
      expect(wrapper.find('.phonetic__icon').exists()).toBe(true);
      finishA(false);
      await flushPromises();
      expect(wrapper.find('.phonetic__icon').exists()).toBe(true);
      expect(wrapper.text()).not.toContain('试听暂不可用');
      expect(wrapper.text()).not.toContain('核验中');
    } finally {
      wrapper.unmount();
    }
  });

  it('keeps projected speech separate from the original clip, including when speech is missing', async () => {
    const speech = { ipa: 'i35', dialect: '示例.乙' };
    const projection = { inferred: true, spelling: 'i2', speech };
    const wrapper = mount(ResultHeadword, {
      props: {
        entry, variant, projection, writing: '例',
      },
      global,
    });
    const action = wrapper.getComponent(SearchAudition);
    expect(action.vm.clip).toBeFalsy();
    expect(action.vm.speech).toEqual(speech);
    await wrapper.setProps({ projection: { ...projection, speech: null } });
    expect(action.text()).toContain('暂无试听');
    await wrapper.setProps({ projection: null });
    expect(action.vm.clip?.id).toBe(81);
    expect(action.vm.speech).toBeNull();
  });
});
