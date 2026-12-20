import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import EntryLexicon from '@/components/lexicon/EntryLexicon.vue';
import { getEntryRelations } from '@/services/lexicon';
import { openPage, ROUTES } from '@/services/navigation';

vi.mock('@/services/lexicon', () => ({
  getEntryRelations: vi.fn(),
  openConcept: vi.fn(),
  openLexiconSource: vi.fn(),
}));
vi.mock('@/services/navigation', () => ({
  openPage: vi.fn(),
  ROUTES: { entryDetail: '/pages/entries/details' },
}));

const target = {
  id: 97, entry_id: 12, sense_number: 1, writing: '样词', gloss: '样例释义',
};
const edge = {
  id: 1,
  source_sense_number: 1,
  direction: 'outgoing',
  kind: 'regional',
  label: '地区说法',
  expression: target,
  region: { name: '仙游', qualified_code: '闽.莆仙.仙游' },
};
const citation = (id) => ({ id, source: { id, title: `示例资料 ${id}` } });

function mountGraph(props = {}) {
  return mount(EntryLexicon, {
    props: {
      entryId: 22, senseCount: 1, showSources: false, ...props,
    },
    global: {
      stubs: {
        BaseButton: { props: ['text'], template: '<button>{{ text }}</button>' },
        RecommendationCards: true,
      },
    },
  });
}

describe('entry relation cards', () => {
  it('merges a reciprocal regional link across pages and retains its evidence and sense link', async () => {
    getEntryRelations.mockResolvedValueOnce({
      results: [{ ...edge, sources: [citation(11)] }], next: 'page-2',
    }).mockResolvedValueOnce({
      results: [{
        ...edge,
        id: 2,
        direction: 'incoming',
        region: { name: '城里' },
        sources: [citation(11), citation(12)],
      }],
    });
    const wrapper = mountGraph();
    await flushPromises();
    await wrapper.findAll('button').find((button) => button.text() === '加载更多说法').trigger('click');
    await flushPromises();
    const rows = wrapper.findAll('.entry-lexicon__relation');
    expect(rows).toHaveLength(1);
    expect(rows[0].text()).toContain('仙游的说法');
    expect(rows[0].text()).not.toContain('城里');
    expect(rows[0].get('button').text()).toBe('样词');
    expect(rows[0].text()).not.toContain('义 1');
    expect(rows[0].find('.citations').exists()).toBe(false);
    await rows[0].get('button').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.entryDetail, { id: 12, sense: 97 });
    await wrapper.setProps({ showSources: true });
    expect(rows[0].findAll('.citation')).toHaveLength(2);
  });

  it('keeps distinct senses, entries and directed references independently accessible', async () => {
    const other = {
      ...target, id: 98, sense_number: 2, gloss: '第二种意思',
    };
    const reference = {
      ...edge, kind: 'see_also', label: '另见', region: null,
    };
    getEntryRelations.mockResolvedValueOnce({
      results: [
        edge, { ...edge, id: 2, expression: other }, { ...edge, id: 3, source_sense_number: 2 },
        { ...reference, id: 4 },
        {
          ...reference, id: 5, direction: 'incoming', label: '见于另条的参见',
        },
        { ...edge, id: 6, expression: { ...target, entry_id: 13, id: 99 } },
      ],
    });
    const wrapper = mountGraph({ senseCount: 2 });
    await flushPromises();
    const rows = wrapper.findAll('.entry-lexicon__relation');
    expect(rows).toHaveLength(6);
    expect(rows[0].text()).toContain('第 1 义 · 仙游的说法');
    expect(rows[0].get('button').text()).toBe('样词 · 第 1 义');
    expect(rows[1].get('button').text()).toBe('样词 · 第 2 义');
    expect(rows[1].text()).toContain('第二种意思');
    await rows[1].get('button').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.entryDetail, { id: 12, sense: 98 });
    expect(rows[2].text()).toContain('第 2 义 · 仙游的说法');
    expect(rows[3].text()).toContain('另见');
    expect(rows[4].text()).toContain('见于另条的参见');
    expect(rows[5].get('button').text()).toBe('样词');
  });
});
