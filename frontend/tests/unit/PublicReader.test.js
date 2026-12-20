import { mount } from '@vue/test-utils';
import { afterEach, expect, it, vi } from 'vitest';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import DialectMap from '@/components/lexicon/DialectMap.vue';
import { mergeAccentReadings } from '@/utils/lexicalReadings';
import { createKinshipEngine } from '@/utils/localtools/kinshipEngine.mjs';
import { observedSurvey, pairMeasurements } from '@/pages/phonology/services/observedPronunciations';

// These spellings, text, places, and measurements are invented for component tests.
afterEach(() => vi.unstubAllGlobals());

const entry = { id: 1, display_writing: '甲乙', usage_dialect: { id: 1, name: '试验区' } };

it('renders the submitted spelling even without an attached recording or edition', () => {
  const view = mount(ReadingHeadword, { props: { entry, writing: entry.display_writing }, global: { renderStubDefaultSlot: true } });
  expect(view.text()).toContain('甲');
  expect(view.text()).toContain('乙');
});

it('groups identical readings in the same region and keeps distinct regional readings separate', () => {
  const variant = { ipa: 'ma1 na2', ipa_context: 'citation', dialect: { id: 1 } };
  const row = { entry, variant, reading: 'ma1 na2', gloss: '虚构义甲' };
  const rows = [row, { ...row, gloss: '虚构义乙' }, { ...row, variant: { ...variant, dialect: { id: 2 } } }];
  const groups = mergeAccentReadings(rows);
  expect(groups.map(({ rows: matches }) => matches.length)).toEqual([2, 1]);
  expect(groups[0].meanings.map(({ text }) => text)).toEqual(['虚构义甲', '虚构义乙']);
});

it('opens an empty public map without a basemap image or attribution request', () => {
  vi.stubGlobal('uni', {});
  const view = mount(DialectMap, { props: { points: [], bounds: null, basemap: {}, attribution: '', attributionUrl: '' } });
  expect(view.find('image').exists()).toBe(false);
  expect(view.find('a[href]').exists()).toBe(false);
  view.unmount();
});

it('restricts counts to present points and rejects inconsistent measurements', () => {
  const dialects = [{ code: 'example.a' }, { code: 'example.b' }];
  const data = {
    dialects,
    phonology: {
      points: dialects.map(({ code }, index) => ({ code, key: String(index), sample: code })),
      pairs: [{ a: '0', b: '1', identical: 2, segmental: 3, common: 4 }],
    },
  };
  const rows = pairMeasurements(observedSurvey(data), 'example.a', 'example.b', 'identical');
  expect(rows).toMatchObject([{ percent: '50.0%' }]);
  expect(observedSurvey({ ...data, dialects: [dialects[0]] })).toBe(null);
});

it('requires valid relations in an independently supplied kinship pack', () => {
  expect(() => createKinshipEngine({ selfId: 'actor', nodes: [
    { id: 'actor', relations: { fa: ['missing'] } },
  ] })).toThrow();
  expect(createKinshipEngine({ selfId: 'actor', nodes: [{ id: 'actor', relations: {} }] }).createSession()).toBeDefined();
});
