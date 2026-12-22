import { mount } from '@vue/test-utils';
import { describe, it, expect } from 'vitest';
import PronunciationForms from '@/components/PronunciationForms.vue';
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import {
  comparisonRows, groupByWriting, groupExpressions, soundKey,
} from '@/components/lexicon/conceptExpressionGroups';
import { displayWritings, writingHint, writingSlots } from '@/utils/orthography';

const region = { id: 4, name: '东岸', qualified_code: '闽.莆仙.东岸' };
const elsewhere = { id: 5, name: '西岸', qualified_code: '闽.莆仙.西岸' };
const readings = { status: 'reviewed', ipa: 'tai²¹', ipa_context: 'citation', region };
const forms = ['刣', '杀', '台', '宰', '□'];
const entry = {
  id: 10, display_writing: '刣', usage_dialect: region, status: 'reviewed',
  pronunciation_variants: [{
    ...readings, id: 22, dialect: region, plan_romanization: 'tai2', stratum: 'loan',
    syllables: [{ char: '刣', stratum: 'loan' }],
  }],
  display_writings: forms.map((text, i) => ({
    text,
    is_verified_type: i === 1 || i === 2,
    form_type: ['semantic_loan', 'proposed', 'proposed', 'unclassified', 'missing_glyph'][i],
    source_count: 3,
    sample_sources: ['甲书', '乙书'],
    type_note: '资料附注',
    recording_count: 5,
  })),
};

describe('public, attested orthography', () => {
  it('counts only distinct public forms, including the representative, and echoes a specific hit', () => {
    const only = { ...entry, display_writings: [entry.display_writings[0]] };
    expect(writingHint(only)).toBe('');
    const pair = { ...entry, display_writings: entry.display_writings.slice(0, 2) };
    expect(writingHint(pair)).toBe('又作 杀');
    expect(writingHint({ ...pair, matched_writing: { text: '杀' } })).toBe('（又作：杀）');
    expect(writingHint(entry)).toBe('共 5 写');
    expect(writingHint(entry, true)).toBe('异写 · 5');
    expect(writingHint({ ...entry, matched_writing: { text: forms[3] } })).toBe('（又作：宰 · 共 5 写）');
    const old = { display_writing: '刣', writings: [
      { writing: { text: '刣', form_type: 'orthographic' } },
      { status: 'rejected', writing: { text: '杀' } },
    ] };
    expect(displayWritings(old)).toMatchObject([{ text: '刣', label: '' }]);
    expect(writingHint({ ...old, matched_writing: { text: '杀' } })).toBe('');
  });

  it('shows only reviewed classifications and never infers character identity from register', async () => {
    const rows = displayWritings(entry);
    expect(rows.map((row) => row.label)).toEqual(['', '拟测本字·存疑', '拟测本字·存疑', '', '']);
    expect(rows[0].note).toBe('');
    expect(rows[1].note).toBe('资料附注');
    expect(rows[0].caption).toBe('甲书、乙书 · 共 3 处来源 · 5 条实录');
    const generic = mount(UniversalLexiconRow, { props: { writing: '刣', stratum: 'loan' } });
    expect(generic.find('.reading-stratum--loan').exists()).toBe(false);
    generic.unmount();
    const crossStation = mount(PronunciationForms, {
      props: { writing: '刣', variant: entry.pronunciation_variants[0], outsideStation: true },
    });
    expect(crossStation.find('.reading-stratum--loan').exists()).toBe(false);
    crossStation.unmount();
    const [group] = groupEntryPhonetics(entry);
    const view = mount(EntryPhoneticGroup, {
      props: { entry, group, readingOnly: true },
      global: { stubs: { InlinePhonetic: true, BaseButton: true, PitchKaraokeTrack: true } },
    });
    expect(view.find('.reading-stratum--loan').exists()).toBe(false);
    await view.setProps({ entry: {
      ...entry, display_writings: [{ text: '刣', form_type: 'semantic_loan', is_verified_type: true }],
    } });
    expect(view.get('.reading-stratum--loan').text()).toBe('训');
    await view.setProps({ displayWriting: '杀' });
    expect(view.find('.reading-stratum--loan').exists()).toBe(false);
    view.unmount();
  });

  it('keeps IVS, compatibility characters and real 〇 distinct from □ without crossing slots', () => {
    const marked = { text: '〇', form_type: 'missing_glyph' };
    expect(displayWritings({ display_writings: [marked] })[0].label).toBe('');
    expect(displayWritings({ display_writings: [{ ...marked, is_verified_type: true }] })[0].label)
      .toBe('缺字记音');
    const rare = '𠮷\u{e0101}';
    const words = [rare + '鱼', '𠮷鱼', '〇鱼', '□鱼', '神𩵼', '神鱼'];
    const rows = displayWritings({ writing: words[0], writings: words });
    expect(rows.map(({ text }) => text)).toEqual(words);
    const slots = writingSlots(rows, 'tai2 hi2');
    expect(slots.map(({ choices }) => choices)).toEqual([
      rare + ' · 𠮷 · 〇 · □ · 神 · 神', '鱼 · 𩵼',
    ]);
    expect(rows).toHaveLength(6);
    expect(writingSlots([...rows, { text: '台，鱼' }], 'tai2 hi2')).toEqual([]);
    expect(writingSlots([...rows, { text: '台' }], 'tai2 hi2')).toEqual([]);
    expect(writingSlots(rows, 'tai2')).toEqual([]);
    const view = mount(RubyWordBlock, { props: { writing: '〇□', spelling: 'a2 hi2' } });
    expect(view.findAll('.headword__missing .headword__writing').map((el) => el.text())).toEqual(['□']);
    view.unmount();
  });
});

function expression(id, writing, extra = {}, variant = {}) {
  return {
    id, entry_id: id, writing, region, concept_id: 1, gloss: '相同的释义',
    pronunciations: [{ id: id + 100, ...readings, ...variant }],
    ...extra,
  };
}

describe('regional alias evidence', () => {
  it('unifies only confirmed aliases at the same point and pitch and keeps each recording target', () => {
    const aliases = forms.map((text, i) => expression(10 + i, text,
      i ? { canonical_entry_id: 10 } : {}, { ipa: i % 2 ? 'tai21' : 'tai²¹' }));
    const words = groupByWriting(groupExpressions(aliases), false);
    expect(words).toHaveLength(1);
    expect(words[0].alternateWritings).toEqual(forms.slice(1));
    const points = [{
      code: '东岸',
      expressions: aliases.map((item) => ({
        ...item, ...item.pronunciations[0], variant_id: item.pronunciations[0].id,
        dialect: region, sense_id: item.id, recording_id: item.entry_id + 200,
      })),
    }];
    const merged = comparisonRows(points, aliases, 'test');
    expect(merged).toHaveLength(1);
    expect(merged[0].writings).toEqual(forms);
    expect(merged[0].recordingIds).toEqual([210, 211, 212, 213, 214]);
    expect(merged[0].targets.map(({ entry: id }) => id)).toEqual([10, 11, 12, 13, 14]);
    const distinct = [
      expression(20, '杀'),
      expression(21, '刣'),
      expression(22, '台', { canonical_entry_id: 10 }, { region: elsewhere }),
      expression(23, '台', { canonical_entry_id: 10 }, { ipa: 'tai22' }),
      expression(24, '台', { canonical_entry_id: 10 }, { status: 'disputed' }),
    ];
    const rows = [...aliases, ...distinct];
    expect(comparisonRows([], rows, 'test')).toHaveLength(6);
    expect(groupByWriting(groupExpressions(rows), false)).toHaveLength(6);
    expect(soundKey('刣', region, readings, 1)).not.toBe(soundKey('刣', region, readings, 2));
  });

  it('does not use a shared concept, gloss or semantic bridge to pick a canonical entry', () => {
    const expressions = [
      expression(1, '甲', { gloss: 'A' }),
      expression(2, '乙', { gloss: 'A' }),
      expression(2, '乙', { id: 9, gloss: 'B' }),
      expression(3, '丙', { gloss: 'B' }),
    ];
    expect(comparisonRows([], expressions, 'test').map((row) => row.glosses))
      .toEqual([['A'], ['A', 'B'], ['B']]);
    const groups = groupByWriting(groupExpressions(expressions), false);
    expect(groups.map((row) => row.alternateWritings)).toEqual([[], [], []]);
  });
});
