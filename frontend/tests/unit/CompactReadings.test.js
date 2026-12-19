import { mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import { openWrittenForm } from '@/services/lexicon';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


const city = { id: 2, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
const local = { id: 4, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
const source = {
  id: 9, dialect: city, plan_romanization: 'gia2', plan_version: 'pxm-plan-v1', status: 'reviewed',
};
const entry = {
  id: 77,
  display_writing: '行',
  usage_dialect: city,
  pronunciation_variants: [source],
  public_recordings: [{ id: 10, pronunciation_id: 9, usage_dialect: city }],
  senses: [{ id: 102, gloss: '走' }],
};

vi.mock('@/utils/readingPreference', async (original) => ({
  ...(await original()), primaryAccent: () => local,
}));
vi.mock('@/services/dialectCapabilities', () => ({ useDialectCapabilities: () => ({}) }));
vi.mock('@/services/lexicon', () => ({ openWrittenForm: vi.fn() }));

function card(row) {
  return mount(CompactReadings, {
    props: { entry: row, showTargets: true },
    global: {
      stubs: {
        EntryPhoneticGroup: true,
        BaseButton: {
          props: ['text'],
          emits: ['click'],
          template: '<button @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
}

describe('阅读卡的原读与推读', () => {
  it('keeps alternatives in a narrow side pane and updates the picked reading', async () => {
    const page = card({
      ...entry,
      public_recordings: [],
      senses: [
        { id: 102, gloss: '走', pronunciation_id: 9 },
        { id: 103, gloss: '行业', pronunciation_id: 33 },
      ],
      pronunciation_variants: [source, { ...source, id: 33, plan_romanization: 'hang2' }],
    });
    await page.setProps({ tabbed: true, reading: '33' });
    expect(page.findAll('.reading-sample__family')).toHaveLength(1);
    const tabs = page.findAll('[role=tab]');
    expect(tabs).toHaveLength(2);
    expect(tabs[1].attributes('aria-selected')).toBe('true');
    await tabs[0].trigger('click');
    expect(page.emitted('choose')[0][0].variant.id).toBe(9);
    expect(tabs[0].attributes('aria-selected')).toBe('true');
    page.unmount();
  });

  it('uses the local record for the same sense and leaves other audio with its source', async () => {
    const here = {
      ...source, dialect: local, id: 12, plan_romanization: 'gia1',
    };
    const page = card({ ...entry, pronunciation_variants: [source, here] });
    expect(page.findAll('.reading-sample__family')).toHaveLength(1);
    expect(page.findComponent(EntryPhoneticGroup).props('group')).toMatchObject({
      variant: here, recordings: [], senses: [{ gloss: '走' }],
    });
    await page.get('button').trigger('click');
    expect(openWrittenForm).toHaveBeenCalledWith('行', { entry: '77', reading: 12, point: 4 });
    page.unmount();
  });

  it('honors a requested original within one family before applying the local preference', async () => {
    const here = {
      ...source, dialect: local, id: 12, plan_romanization: 'gia1',
    };
    const page = card({ ...entry, pronunciation_variants: [source, here] });
    await page.setProps({ tabbed: true, reading: '9', showTargets: false });
    expect(page.vm.primaryReading).toBe(9);
    expect(page.getComponent(EntryPhoneticGroup).props('group')).toMatchObject({
      variant: source, recordings: [{ id: 10 }],
    });
    await page.get('.reading-sample__original').trigger('click');
    expect(page.emitted('open')[0][1]).toBe(9);
    await page.setProps({ reading: 12 });
    expect(page.getComponent(EntryPhoneticGroup).props('group')).toMatchObject({
      variant: here, recordings: [],
    });
    page.unmount();
  });

  it('shows a directly linked source in place of a local projection', async () => {
    const page = card(entry);
    await page.setProps({ tabbed: true, reading: source.id });
    expect(page.text()).not.toContain('推');
    expect(page.getComponent(EntryPhoneticGroup).props('group').variant.id).toBe(source.id);
    page.unmount();
  });

  it.each([
    ['summary', {}, 4],
    ['full', { detailed: true }, 5],
    ['pane', { tabbed: true }, 1],
  ])('switches language in the %s view without opening a different page', async (_, props, count) => {
    const other = { id: 42, name: '福州', qualified_code: '闽.闽东.福州' };
    const variants = [1, 2, 3, 4, 5].map((n) => ({
      id: n + 20, status: 'reviewed', dialect: other, base_romanization: `ka${n}`,
    }));
    variants.push({ ...source, dialect: local });
    const page = card({
      ...entry,
      public_recordings: [],
      pronunciation_variants: variants,
      senses: variants.map(({ id }) => ({ id: id + 100, pronunciation_id: id, gloss: '走' })),
    });
    await page.setProps(props);
    const tabs = () => page.get('[aria-label="切换方言"]').findAll('[role=tab]');
    expect(page.vm.primaryReading).toBe(source.id);
    expect(page.findAllComponents(EntryPhoneticGroup)).toHaveLength(1);
    await tabs()[1].trigger('click');
    expect(page.vm.primaryReading).toBe(21);
    expect(page.emitted('choose')[0][0].dialect.id).toBe(other.id);
    expect(page.emitted('open')).toBeUndefined();
    expect(page.findAllComponents(EntryPhoneticGroup)).toHaveLength(count);
    if (count === 4) {
      await page.findAll('button').find((item) => item.text() === '展开其余读音').trigger('click');
      expect(page.findAllComponents(EntryPhoneticGroup)).toHaveLength(5);
    }
    await tabs()[0].trigger('click');
    expect(page.vm.primaryReading).toBe(source.id);
    expect(page.vm.expanded).toBe(false);
    page.unmount();
  });

  it('never plays the source as an inferred reading and keeps the original accessible', async () => {
    const page = card(entry);
    expect(page.text()).toContain('gie2');
    expect(page.text()).toContain('推');
    expect(page.findComponent(EntryPhoneticGroup).exists()).toBe(false);
    await page.get('button').trigger('click');
    expect(page.findComponent(EntryPhoneticGroup).props('group')).toMatchObject({
      variant: source, recordings: [{ id: 10 }],
    });
    page.unmount();
  });
});
