import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import ConceptPreview from '@/pages/search/components/ConceptPreview.vue';
import { getDialectAtlas } from '@/services/lexicon';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


vi.mock('@/services/lexicon', () => ({ getDialectAtlas: vi.fn() }));
const local = { id: 20, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
const city = { id: 10, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
const expression = {
  entry_id: 1,
  variant_id: 2,
  sense_id: 3,
  writing: '行',
  status: 'reviewed',
  plan_romanization: 'gia2',
  plan_version: 'pxm-test',
  plan_note: '',
  questionable: false,
  dialect: city,
  recording_id: 74,
};

async function preview(items) {
  getDialectAtlas.mockResolvedValueOnce({
    points: items.map((item) => ({ id: item.dialect.id, expressions: [item] })),
  });
  const wrapper = mount(ConceptPreview, {
    props: { map: true, local, concept: { id: 25, label: '走' } },
    global: { stubs: { InlinePhonetic: true } },
  });
  await flushPromises();
  return wrapper;
}

describe('concept search preview', () => {
  it('projects only from a reviewed sense and keeps the voice on its real point', async () => {
    const wrapper = await preview([expression]);
    const [projected, original] = wrapper.findAll('.meaning__place');
    expect(projected.text()).toContain('江口');
    expect(projected.text()).toContain('gie2');
    expect(projected.text()).toContain('推');
    expect(projected.find('inline-phonetic-stub').exists()).toBe(false);
    expect(original.get('inline-phonetic-stub').attributes('recordingid')).toBe('74');
    await original.get('inline-phonetic-stub').trigger('tap');
    expect(wrapper.emitted('open')).toBeUndefined();
    await original.trigger('tap');
    expect(wrapper.emitted('open')).toHaveLength(1);
    await wrapper.setProps({ local: null });
    expect(wrapper.text()).not.toContain('推');
    wrapper.unmount();
  });

  it('puts local evidence before derivation or a different audible point', async () => {
    const wrapper = await preview([expression, {
      ...expression, variant_id: 8, dialect: local, plan_romanization: 'gia2', recording_id: null,
    }]);
    expect(wrapper.get('.meaning__place').text()).toContain('江口');
    expect(wrapper.text()).not.toContain('推');
    wrapper.unmount();
  });

  it('ignores clip IDs on rows without a reviewed reading at that point', async () => {
    const wrapper = await preview([
      { ...expression, variant_id: null },
      { ...expression, dialect: local, status: 'disputed' },
    ]);
    expect(wrapper.find('inline-phonetic-stub').exists()).toBe(false);
    wrapper.unmount();
  });

  it.each([
    { status: 'draft' }, { plan_note: '待核' }, { questionable: true },
    { sense_id: undefined }, { plan_version: '' }, { plan_note: undefined },
  ])('leaves uncertain or incomplete evidence at the source point (%j)', async (patch) => {
    const wrapper = await preview([{ ...expression, ...patch }]);
    expect(wrapper.text()).toContain('城里');
    expect(wrapper.text()).not.toContain('江口');
    wrapper.unmount();
  });
});
