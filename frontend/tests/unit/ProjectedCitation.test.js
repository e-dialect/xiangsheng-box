import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import { preferVariant, resolveRegionalReading } from '@/utils/regionalReadings';
import { readingFamilies } from '@/utils/readingFamilies';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import ReadingIndex from '@/pages/search/components/ReadingIndex.vue';
import ReadingSeries from '@/components/lexicon/ReadingSeries.vue';
import audioPlayer from '@/services/audioPlayer';
import { productProfile } from '@/services/productProfile';
import rawRequest from '@/utils/rawRequest';

// Invented example only. No station catalog or private field materials.
vi.mock('@/services/productProfile', () => ({
  productProfile: { key: 'sample', default_dialect: '闽.莆仙' },
}));
vi.mock('station-materials.json', () => ({
  default: {
    citationProjections: {
      'projection-demo': {
        station: 'sample',
        sources: ['闽.莆仙.示例片.甲区.示例.甲区', '闽.莆仙.示例片.甲区.示例'],
        target: '闽.莆仙.示例片.乙区',
        sourceIpa: ['ta13'],
        register: '白',
        sourcePlan: 'da2',
        spelling: 'de2',
        ipa: 'te35',
        basis: '虚构规则 v1',
      },
    },
  },
}));
vi.mock('@/utils/rawRequest', () => ({ default: { post: vi.fn() } }));

const city = { id: 5, name: '甲区', qualified_code: '闽.莆仙.示例片.甲区.示例.甲区' };
const local = { id: 148, name: '乙区', qualified_code: '闽.莆仙.示例片.乙区' };
const variant = {
  id: 61,
  status: 'reviewed',
  region: city,
  ipa_context: 'citation',
  ipa: 'ta13',
  plan_romanization: 'da2',
  plan_version: 'test',
  reading_type: 'general',
  register_annotation: { writing: '字', units: [{ character: '字', stratum: 'colloquial' }] },
};
const rows = [
  {
    id: 1, entry_id: 11, writing: '字', region: city, gloss: '散步', pronunciations: [variant],
  },
  {
    id: 2,
    entry_id: 12,
    writing: '字',
    region: city,
    gloss: '样本',
    pronunciations: [{
      ...variant, id: 62, ipa: 'pʰa13', plan_romanization: 'pa2', register_annotation: null,
    }],
  },
];

describe('configured projection', () => {
  it('keeps the source and the sense while switching the group heading and playing only the projected IPA', async () => {
    const play = vi.spyOn(audioPlayer, 'togglePlay').mockReturnValue(() => {});
    rawRequest.post.mockResolvedValue({ supported: true, count: 1, ipa: 'te35' });
    const sounds = wordReadings(rows, {}, local);
    const index = mount(ReadingIndex, { props: { sounds, local } });
    const [walk, bank] = index.findAll('.reading-index__row');
    expect(walk.text()).toContain('散步');
    expect(walk.text()).toContain('de2');
    expect(walk.text()).not.toMatch(/乙区|甲区|ta13/);
    expect(bank.text()).toContain('pa2');
    expect(bank.text()).not.toContain('de2');
    await walk.trigger('tap');
    const [source] = index.emitted('choose')[0];
    expect(source.variant).toMatchObject({ id: 61, plan_romanization: 'da2', ipa: 'ta13' });
    const [family] = readingFamilies(sounds, local);
    expect(family.selection).toMatchObject({ inferred: true, spelling: 'de2', ipa: 'te35' });
    expect(family.selection).not.toHaveProperty('recordings');
    const detail = mount(ReadingSeries, { props: { family, activeKey: source.key } });
    await flushPromises();
    expect(detail.text()).toContain('乙区 · 规则推导 de2');
    expect(detail.text()).toContain('原读 甲区 da2');
    expect(detail.text()).toContain('合成试听');
    expect(rawRequest.post).toHaveBeenCalledWith('/local-tools/accent-speech/check/', {
      site: 'projection-demo',
      dialect_code: local.qualified_code,
      notation: 'ipa',
      text: 'te35',
      expected_ipa: 'te35',
      style: 'citation',
    }, expect.objectContaining({ auth: false }));
    await detail.get('.phonetic__icon').trigger('click');
    expect(play.mock.calls[0][1]).toMatchObject({ text: 'te35', checkedIpa: 'te35' });
    expect(play.mock.calls[0][1]).not.toHaveProperty('recordingId');
    await index.setProps({ local: city });
    expect(index.text()).toContain('da2');
    expect(index.text()).not.toContain('de2');
    detail.unmount();
    index.unmount();
    play.mockRestore();
  });

  it('keeps a shared client on its current station', () => {
    productProfile.key = 'other';
    try {
      expect(preferVariant('字', [variant], local).inferred).toBeFalsy();
    } finally {
      productProfile.key = 'sample';
    }
  });

  it('gives exact evidence priority, and never projects a neighbour or disputed source', () => {
    const real = {
      ...variant, region: local, id: 64, ipa: 'te35', plan_romanization: 'de2',
    };
    expect(preferVariant('字', [variant, real], local).source.variant).toBe(real);
    const source = { variant, dialect: city, writing: '字' };
    const other = { qualified_code: '闽.莆仙.示例片.乙区.乙点' };
    expect(resolveRegionalReading([source], other).inferred).toBeFalsy();
    const district = { qualified_code: '闽.莆仙.示例片.甲区.示例' };
    const book = { ...variant, region: district, reading_type: 'colloquial' };
    expect(preferVariant('字', [book], local).spelling).toBe('de2');
    const documented = { ...variant, region: other };
    expect(preferVariant('字', [variant, documented], local).source.variant).toBe(documented);
    expect(preferVariant('字', [{ ...variant, region: other }], local).inferred).toBeFalsy();
    [
      { status: 'draft' }, { status: 'disputed' }, { ipa_context: 'connected' },
      { ipa: '' }, { reading_type: 'literary' }, { register_annotation: null },
      { plan_note: '待核' }, { inferred: true },
    ].forEach((patch) => {
      expect(preferVariant('字', [{ ...variant, ...patch }], local).inferred).toBeFalsy();
    });
  });
});
