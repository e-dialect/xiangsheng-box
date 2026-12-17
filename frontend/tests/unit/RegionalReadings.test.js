import { describe, expect, it, vi } from 'vitest';
import { mount } from '@vue/test-utils';
import { readingFamilies } from '@/utils/readingFamilies';
import { resolveRegionalReading, selectionPriority } from '@/utils/regionalReadings';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import ReadingIndex from '@/pages/search/components/ReadingIndex.vue';
import ReadingSeries from '@/components/lexicon/ReadingSeries.vue';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


const point = (id, code) => ({ id, name: code.split('.').at(-1), qualified_code: code });
const local = point(3, '示例.河东.南街.渡口');
const town = point(4, '示例.河东.南街');
const other = point(7, '示例.河西');
const third = point(8, '示例.河西.北街');
const base = (d, spelling, id = d.id) => ({
  id,
  region: d,
  dialect: d,
  plan_romanization: spelling,
  plan_version: 'example-1',
  status: 'reviewed',
});
const sound = (dialect, spelling, senseIds = [25]) => ({
  dialect,
  reading: spelling,
  writing: '春天',
  key: [dialect.id, spelling].join('/'),
  variant: base(dialect, spelling),
  senseIds,
  recordings: [],
});
const profile = {
  root: '示例',
  representatives: { '示例.河东': '示例.河东.集市' },
  derive(plan, from, to) {
    if (from !== other.qualified_code) return '';
    return to === town.qualified_code ? plan.replace('a1', 'o2') : '';
  },
};
const source = sound(other, 'a1 da2');
const neighbour = sound(third, 'bu1 di2');
const resolve = (items, to = local) => resolveRegionalReading(items, to, [profile]);

describe('shared reading policy', () => {
  it('tries each parent in turn and distinguishes a derived point from its evidence', () => {
    const result = resolve([source]);
    expect(result).toMatchObject({
      inferred: true, dialect: { qualified_code: town.qualified_code }, spelling: 'o2 da2',
    });
    expect(result.source).toBe(source);
    expect(result).not.toHaveProperty('id');
    expect(result).not.toHaveProperty('recordings');
    expect(result.dialect).not.toHaveProperty('id');
    const actual = sound(town, 'ka1 da2');
    expect(resolve([source, actual]).source).toBe(actual);
    const child = sound(local, 'da2 a1');
    expect(resolve([source, actual, child]).source).toBe(child);
    expect(resolve([source, child], town).inferred).toBe(true);
    expect(resolve([source], other).inferred).toBeFalsy();
    expect(selectionPriority(result, local, [profile])).toBeGreaterThan(
      selectionPriority(resolve([neighbour]), local, [profile]),
    );
  });

  it('uses only real readings without a profile and respects a separate writing system', () => {
    expect(resolveRegionalReading([source, neighbour], local)?.source).toBe(source);
    expect(resolveRegionalReading([source, neighbour], local)?.inferred).toBeFalsy();
    expect(resolveRegionalReading([], local)).toBeNull();
    expect(resolveRegionalReading([source, neighbour], { id: third.id }).source).toBe(neighbour);
    const alt = {
      ...profile,
      parse: (text) => ({ text, complete: true }),
      unitCount: (word) => word.split('-').length,
      derive: (plan) => plan.replace('tā', 'tē'),
    };
    const item = { ...sound(other, 'tā mā'), writing: 'TA-MA' };
    expect(resolveRegionalReading([item], local, [alt]).spelling).toBe('tē mā');
  });

  it('never chains guesses across subtrees, drafts, missing tones, conflicts or partial results', () => {
    const doubtful = [{ questionable: true }, { stratumConflict: true }, { disputed: true }];
    doubtful.forEach((patch) => {
      expect(resolve([{ ...source, ...patch }]).inferred).toBeFalsy();
    });
    [
      { status: 'draft' }, { status: 'disputed' }, { plan_romanization: 'a1 da' },
      { plan_note: '本调待核' }, { plan_note: '跨书异注' }, { plan_romanization: 'a1' },
    ].forEach((patch) => {
      const variant = { ...source.variant, ...patch };
      expect(resolve([{ ...source, variant }]).inferred).toBeFalsy();
    });
    expect(resolve([source, sound(other, 'a1 go2')]).inferred).toBeFalsy();
    expect(resolve([source], point(11, '示例外.河东.南街')).inferred).toBeFalsy();
    expect(resolveRegionalReading([source], local, [{ ...profile, derive: () => 'o2' }])
      .inferred).toBeFalsy();
  });

  it('groups corresponding readings without collapsing homographs or conflicting registers', () => {
    const a = sound(local, 'a1 da2');
    const b = sound(other, 'o2 da2');
    const c = sound(other, 'a1 da2', [26]);
    const groups = readingFamilies([a, b, c], other);
    expect(groups.map((group) => group.members.length)).toEqual([2, 1]);
    expect(groups[0].lead).toBe(b);
    const changed = (row) => readingFamilies([a, { ...b, ...row }], local).length;
    expect(changed({ questionable: true })).toBe(2);
    expect(changed({ writing: '秋天' })).toBe(2);
    expect(changed({ senseIds: [] })).toBe(2);
    expect(changed({ dialect: local })).toBe(2);
    const mixed = (row, list) => ({
      ...row,
      variant: {
        ...row.variant,
        register_annotation: {
          writing: row.writing,
          units: Array.from(row.writing, (character, i) => ({ character, stratum: list[i] })),
        },
      },
    });
    expect(readingFamilies([mixed(a, ['colloquial', 'literary']),
      mixed(b, ['literary', 'literary'])], local)).toHaveLength(2);
    expect(readingFamilies([{ ...a, exactConcepts: [19] }, { ...c, exactConcepts: [19] }], local))
      .toHaveLength(1);
  });

  it('rejects an ambiguous bridge independently of input order', () => {
    const a = sound(local, 'du2 li1', [25, 26]);
    const b = sound(other, 'du2 i1', [25]);
    const c = sound(other, 'da2 li3', [26]);
    [[a, b, c], [b, a, c], [c, b, a]].forEach((rows) => {
      expect(readingFamilies(rows, local)).toHaveLength(3);
    });
    const end = sound(third, 'di2 lu1', [26]);
    expect(readingFamilies([b, end, a], local)).toHaveLength(1);
  });

  it('groups a compound from the written-form API and lets the reader pick the actual source', async () => {
    const a = base(local, 'da1 li2');
    const b = base(other, 'do1 li2');
    const rows = [
      {
        id: 18, entry_id: 41, region: local, writing: '春天', pronunciations: [a, b], gloss: '第一季',
      },
      {
        id: 19, entry_id: 42, region: local, writing: '春天', pronunciations: [{ ...a, id: 32 }], gloss: '春季',
      },
    ];
    const sounds = wordReadings(rows, {}, local);
    expect(sounds).toHaveLength(2);
    const [card] = readingFamilies(sounds, local);
    expect(card.members).toHaveLength(2);
    expect(card.lead.meanings.map((m) => m.text)).toEqual(['第一季', '春季']);
    const index = mount(ReadingIndex, { props: { sounds, local } });
    expect(index.findAll('.reading-index__row')).toHaveLength(1);
    await index.get('.reading-index__row').trigger('keydown', { key: 'Enter' });
    expect(index.emitted('choose')[0][0].variant.id).toBe(a.id);
    const strip = mount(ReadingSeries, { props: { family: card, activeKey: card.lead.key } });
    await strip.findAll('[role=tab]')[0].trigger('keydown', { key: 'ArrowRight' });
    expect(strip.emitted('choose')[0][0].variant.id).toBe(b.id);
    strip.unmount();
    index.unmount();
  });
});

describe('莆仙分片与实测地点分开', () => {
  const city = point(11, '闽.莆仙.莆田.城里');
  const localCity = point(12, '闽.莆仙.洋面.城里.荔城');
  const jiangkou = point(13, '闽.莆仙.莆田.江口');
  const suanxi = point(14, '闽.莆仙.洋面.江口.蒜溪');
  const otherSide = point(15, '闽.莆仙.洋面.江口.涵东');
  const citation = { ...sound(city, 'dua3'), writing: '大' };

  it('keeps matching microzone recordings ahead of defaults without relabelling their point', () => {
    const xitianwei = point(21, '闽.莆仙.莆田.西天尾');
    const otherRow = { ...sound(xitianwei, 'dua3'), writing: '大' };
    expect(resolveRegionalReading([otherRow, citation], localCity).source).toBe(citation);
    expect(resolveRegionalReading([citation, otherRow], xitianwei).source).toBe(otherRow);
    const actual = { ...sound(jiangkou, 'duo3'), writing: '大' };
    expect(resolveRegionalReading([citation, actual], suanxi).source).toBe(actual);
    const inner = point(24, `${suanxi.qualified_code}.采音点`);
    expect(resolveRegionalReading([citation, actual], inner).source).toBe(actual);
    expect(resolveRegionalReading([otherRow], localCity).dialect).toBe(xitianwei);
  });

  it('only uses an unambiguous survey within the matching microzone', () => {
    const projected = resolveRegionalReading([citation], suanxi);
    expect(projected.inferred).toBe(true);
    expect(projected.spelling).toBe('duo3');
    expect(projected.dialect.qualified_code).toBe(jiangkou.qualified_code);
    expect(projected.dialect.id).toBeUndefined();
    expect(resolveRegionalReading([citation], otherSide).inferred).toBeFalsy();
    expect(resolveRegionalReading([citation], otherSide).dialect).toBe(city);
  });
});
