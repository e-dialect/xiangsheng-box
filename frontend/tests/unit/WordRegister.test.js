import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import wordRegister, { readingMarks } from '@/utils/wordRegister';
import { inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import { wordReadings } from '@/components/lexicon/wordPresentation';

const example = (units, spelling) => ({
  id: 4,
  status: 'reviewed',
  base_romanization: spelling,
  reading_type: 'general',
  register_annotation: {
    writing: '开学',
    citation: '测试书证',
    units: Array.from('开学', (character, index) => ({ character, stratum: units[index] })),
  },
});

describe('per-reading register labels', () => {
  it('keeps independent register and inference badges under each projected syllable', () => {
    const card = mount(ReadingHeadword, {
      props: {
        entry: {},
        writing: '开学',
        variant: example(['colloquial', 'literary'], 'kui ah'),
        projection: { inferred: true, spelling: 'kui ah' },
      },
    });
    expect(card.findAll('.headword__pair').map((part) => (
      part.findAll('.reading-stratum').map((item) => item.text())
    ))).toEqual([['白', '推'], ['文', '推']]);
    expect(card.find('.reading-stratum--inferred').attributes('title')).toContain('推读');
  });

  it.each([
    [['literary', 'literary'], 'kai hah', '文读'],
    [['colloquial', 'colloquial'], 'kui o', '白读'],
    [['colloquial', 'literary'], 'kui ah', '白＋文'],
  ])('keeps register evidence on each reading', (strata, pronunciation, label) => {
    const variant = example(strata, pronunciation);
    expect(wordRegister('开学', variant).short).toBe(label);
    const [group] = groupEntryPhonetics({
      id: 2, display_writing: '开学', pronunciation_variants: [variant],
    });
    const wrapper = mount(EntryPhoneticGroup, {
      props: { group },
      global: {
        stubs: { BaseButton: true, InlinePhonetic: { template: '<div><slot /></div>' } },
      },
    });
    const marks = strata.map((value) => (value === 'literary' ? '文' : '白'));
    const title = mount(ReadingHeadword, {
      props: { variant, entry: { planView: false }, writing: '开学' },
    });
    [wrapper, title].forEach((card) => {
      const badges = card.findAll('.reading-stratum');
      expect(badges.map((item) => item.text())).toEqual(marks);
      expect(badges.map((item) => item.attributes('aria-label'))).toEqual(marks.map((x) => `${x}读`));
      expect(card.text()).not.toContain('查看读音依据');
      card.unmount();
    });
  });

  it('does not reuse labels when the word or evidence changes', () => {
    const variant = example(['literary', null], 'kai hah');
    expect(wordRegister('开学', variant).marks).toEqual(['文', '']);
    expect(wordRegister('开讲', variant)).toBeNull();
    expect(wordRegister('开学', { ...variant, status: 'disputed' })).toBeNull();
    variant.register_annotation.units.reverse();
    expect(wordRegister('开学', variant)).toBeNull();
  });

  it('recognizes a confirmed single-character register in either payload field', () => {
    const annotation = {
      writing: '行',
      units: [{ character: '行', stratum: 'colloquial' }],
      citation: '管理员核定',
    };
    expect(readingMarks('行', { reading_register: annotation })).toEqual(['白']);
    expect(readingMarks('行', { register_annotation: annotation })).toEqual(['白']);
    expect(readingMarks('形', { reading_register: annotation })).toEqual([]);
  });

  it('shows the reviewed root register on the identical local reading only', () => {
    const city = { qualified_code: '闽.莆仙.莆田.城里', id: 3 };
    const root = { qualified_code: '闽.莆仙', id: 2 };
    const ipa = { gia2: 'kia13', giaⁿ2: 'kiã13' };
    const record = (id, dialect, plan, extra = {}) => ({
      id,
      entry_id: id,
      writing: '行',
      gloss: extra.reading_only ? '' : '走',
      region: dialect,
      status: 'reviewed',
      recordings: [],
      pronunciations: [{
        id,
        region: dialect,
        status: 'reviewed',
        plan_romanization: plan,
        plan_version: 'test-v1',
        ipa: extra.reading_only ? '' : ipa[plan],
        ipa_context: extra.reading_only ? 'original' : 'citation',
        reading_type: extra.reading_only ? 'colloquial' : 'general',
      }],
      ...extra,
    });
    const input = [
      record(1, city, 'gia2'),
      record(2, root, 'gia2', { reading_only: true }),
      record(3, city, 'giaⁿ2'),
    ];
    const sounds = wordReadings(input, {}, city);
    const marks = (id) => readingMarks('行', sounds.find((item) => item.variant.id === id).variant);
    expect(marks(1)).toEqual(['白']);
    expect(marks(3)).toEqual([]);
    expect(input[0].pronunciations[0]).not.toHaveProperty('display_register');
  });

  it('keeps competing labels unresolved and does not cross an unrelated branch', () => {
    const source = (id, readingType, dialect) => ({
      entryId: id,
      writing: '行',
      exactConcepts: [29],
      variant: {
        id, status: 'reviewed', dialect, reading_type: readingType, plan_romanization: 'gia2',
      },
    });
    const root = { qualified_code: '闽.莆仙', id: 2 };
    const local = { qualified_code: '闽.莆仙.莆田.城里', id: 3 };
    const different = { qualified_code: '闽.闽南.厦门', id: 4 };
    const [, conflict, , remote] = inheritReadingRegisters([
      source(1, 'colloquial', root), source(2, 'general', local),
      source(3, 'literary', root), source(4, 'general', different),
    ]);
    expect(readingMarks('行', conflict.variant)).toEqual([]);
    expect(readingMarks('行', remote.variant)).toEqual([]);
  });
});
