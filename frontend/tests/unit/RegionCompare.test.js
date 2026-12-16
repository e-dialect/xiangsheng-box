import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import RegionCompare from '@/components/lexicon/RegionCompare.vue';
import { compareConceptRegions } from '@/services/lexicon';

const { compareConceptRegionsMock } = vi.hoisted(() => ({
  compareConceptRegionsMock: vi.fn(),
}));

vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(),
  compareConceptRegions: compareConceptRegionsMock,
}));

const buttonStub = {
  props: ['text', 'disabled', 'aria-expanded', 'aria-pressed'],
  emits: ['click'],
  template: '<button :disabled="disabled" @click="$emit(\'click\')">{{ text }}</button>',
};
const mountCompare = () => mount(RegionCompare, {
  props: { conceptId: 42 },
  global: {
    stubs: {
      BaseButton: buttonStub,
      BaseLoading: true,
      EmptyState: { props: ['title'], template: '<p>{{ title }}</p>' },
    },
  },
});

describe('RegionCompare', () => {
  afterEach(() => vi.restoreAllMocks());

  it('does not request until opened, then lets readers select an available region', async () => {
    compareConceptRegionsMock.mockReset();
    compareConceptRegionsMock.mockResolvedValueOnce({
      regions: [{
        region: { name: '福州', qualified_code: '闽.福州' }, reading_count: 2,
      }],
      dialects: [],
    });
    compareConceptRegionsMock.mockResolvedValueOnce({
      dialects: [{
        dialect: { name: '福州', path_names: ['闽', '福州'], qualified_code: '闽.福州' },
        readings: [{
          writings: ['某写法'],
          ipa: 'mai⁵',
          romanization: 'mái',
          reading_type: '白读',
          usage_note: '口语',
        }],
      }],
    });
    const wrapper = mountCompare();
    expect(compareConceptRegions).not.toHaveBeenCalled();

    await wrapper.findAll('button')[0].trigger('click');
    await flushPromises();
    expect(compareConceptRegions).toHaveBeenNthCalledWith(1, 42);
    await wrapper.findAll('button')[1].trigger('click');
    await flushPromises();
    expect(compareConceptRegions).toHaveBeenNthCalledWith(2, 42, '闽.福州');
    expect(wrapper.text()).toContain('福州');
    expect(wrapper.text()).toContain('mai⁵');
    expect(wrapper.text()).toContain('切换到该地区站点');
  });

  it('shows a friendly empty state when no approved public region is available', async () => {
    compareConceptRegionsMock.mockReset().mockResolvedValue({ regions: [] });
    const wrapper = mountCompare();
    await wrapper.findAll('button')[0].trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('暂时没有其他地区已核定的公开读音');
  });
});
