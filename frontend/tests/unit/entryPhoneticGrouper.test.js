import { describe, expect, it } from 'vitest';
import {
  citationSpeechPayload, distributeUnassignedSenses, groupEntryPhonetics, phoneticSenseGloss,
} from '@/utils/entryPhoneticGrouper';

const local = { id: 1, qualified_code: 'sample.local' };
const other = { id: 2, qualified_code: 'sample.other' };
const withReadings = (pronunciationVariants, senses) => ({
  id: 30,
  display_writing: '曆',
  usage_dialect: local,
  pronunciation_variants: pronunciationVariants,
  senses,
});

describe('entry phonetic groups', () => {
  it('keeps uncertain glosses out of binding, other entries, and excluded accents', () => {
    const city = { id: 13, qualified_code: '闽.莆仙.莆田.城里' };
    const xianyou = { id: 15, qualified_code: '闽.莆仙.仙游.城关' };
    const entry = withReadings([
      { id: 5, dialect: city }, { id: 6, dialect: city }, { id: 7, dialect: xianyou },
    ], [
      { id: 1, gloss: '甲', usage_note: '〔莆〕' },
      { id: 2, gloss: '乙', pronunciation_id: 80 },
      { id: 3, gloss: '丙', pronunciation_id: 6 },
    ]);
    const original = groupEntryPhonetics(entry);
    const foreign = { ...original[0], entryId: 40 };
    const [first, second, third, unmatched, otherEntry] = distributeUnassignedSenses(
      [...original, foreign],
    );
    expect(first.uncertainSenses).toMatchObject([{ id: 1, readingUncertain: true }]);
    expect(second.uncertainSenses).toHaveLength(1);
    expect(second.senses.map((s) => s.id)).toEqual([3]);
    expect(third.uncertainSenses).toEqual([]);
    expect(otherEntry.uncertainSenses).toEqual([]);
    expect(unmatched.senses.map((s) => s.id)).toEqual([2]);
    expect(original[3].senses).toHaveLength(2);
    expect(original[3].senses[0].readingUncertain).toBeUndefined();
  });

  it('assigns attested reading IDs and keys, preserving original definitions and review state', () => {
    const variants = [
      { id: 5, base_romanization: 'xu2', stratum: 'colloquial' },
      {
        id: 6, key: 'other-reading', base_romanization: 'xuo4', register: '文', status: 'disputed',
      },
    ];
    const senses = [
      { id: 12, pronunciation_id: '5', gloss: '【白】第一条释义' },
      { id: 13, pronunciation_key: 'other-reading', gloss: '另一条释义' },
      { id: 14, pronunciation_id: 99, gloss: '历史义项' },
    ];
    const [first, second, unresolved] = groupEntryPhonetics(withReadings(variants, senses));
    expect(first.stratum).toBe('colloquial');
    expect(first.senses[0]).toBe(senses[0]);
    expect(phoneticSenseGloss(first.senses[0], first.stratum)).toBe('第一条释义');
    expect(second.stratum).toBe('literary');
    expect(second.variant.status).toBe('disputed');
    expect(second.senses).toEqual([senses[1]]);
    expect(unresolved.variant).toBeNull();
    expect(unresolved.senses).toEqual([senses[2]]);
  });

  it('groups every unbound meaning under a single variant and retains multi-character alignment', () => {
    const variant = {
      id: 5, base_romanization: 'gua1 nai2', surface_romanization: 'gua3 nai2',
    };
    const senses = [{ id: 12, gloss: '义一' }, { id: 13, gloss: '义二' }];
    const entry = { ...withReadings([variant], senses), display_writing: '詞條' };
    const [group] = groupEntryPhonetics(entry);
    expect(group.senses).toEqual(senses);
    expect(group.layout.characters).toEqual(['詞', '條']);
    expect(group.layout.blocks[0].rows[1].syllables).toEqual(['gua3', 'nai2']);
  });

  it('uses a complete, nonconflicting prefix only when the example starts with the headword', () => {
    const readings = [
      { id: 5, base_romanization: 'xu2' }, { id: 6, base_romanization: 'xu22' },
      { id: 7, base_romanization: 'xuo4' },
    ];
    const senses = [
      { id: 11, gloss: '[文读]义项甲', compounds: [{ writing: '曆法', pinyin: 'xu22-fa3' }] },
      { id: 12, gloss: '后缀位置', examples: [{ content: '日曆', pinyin: 'xu2 fa3' }] },
      {
        id: 13,
        gloss: '多条证据冲突',
        examples: [{ content: '曆', pinyin: 'xu2' }, { content: '曆', pinyin: 'xuo4' }],
      },
      { id: 14, gloss: '无读音证据' },
    ];
    const groups = groupEntryPhonetics(withReadings(readings, senses));
    expect(groups.map(({ senses: rows }) => rows.map(({ id }) => id))).toEqual([
      [], [11], [], [12, 13, 14],
    ]);
    expect(groups[1].stratumSource).toBe('gloss');
    expect(groups[3].stratum).toBe('');
  });

  it('uses the local register evidence and keeps explicit loan and sandhi classifications', () => {
    const variants = [
      { id: 5, pinyin: 'xu2', dialect: local },
      {
        id: 6, pinyin: 'xu2', dialect: other, stratum: 'sandhi', reading_type: 'literary',
      },
      {
        id: 7, pinyin: 'xu3', dialect: local, register: 'loan',
      },
      { id: 8, pinyin: 'xu3', dialect: other },
    ];
    const characterRegister = [
      {
        character: '曆', dialect_id: 1, pinyin: 'xu2', register: '白', evidence: '资料甲',
      },
      {
        character: '曆', dialect_id: 1, pinyin: 'xu3', register: '文',
      },
    ];
    const groups = groupEntryPhonetics(withReadings(variants, []), { characterRegister });
    expect(groups.map(({ stratum }) => stratum)).toEqual(['colloquial', 'sandhi', 'loan', '']);
    expect(groups[0].stratumEvidence).toBe('资料甲');
    expect(groups[0].stratumSource).toBe('character-register');
  });

  it('leaves conflicting register marks and an entry with no readings unresolved', () => {
    const senses = [{ gloss: '【文】义项甲' }, { gloss: '【白】义项乙' }];
    const [one] = groupEntryPhonetics(withReadings([{ id: 5 }], senses));
    expect(one.stratumConflict).toBe(true);
    expect(one.stratum).toBe('');
    const [none] = groupEntryPhonetics(withReadings([], senses));
    expect(none.variant).toBeNull();
    expect(none.senses).toEqual(senses);
  });

  it('maps a public local clip only to a unique draft with identical original labels', () => {
    const variant = {
      id: 5,
      dialect: local,
      base_romanization: 'pa2',
      ipa: 'pa13',
      ipa_context: 'connected',
      status: 'draft',
    };
    const labels = {
      source: 'legacy_recording', pinyin: 'pa2', ipa: 'pa13', ipa_context: 'connected',
    };
    const clip = {
      id: 20,
      region: local,
      recording_type: 'word',
      link_role: 'primary',
      pronunciation: labels,
      entry_links: [{
        is_current: true, role: 'primary', status: 'accepted', entry: { id: 30 },
      }],
    };
    function mapped(item, variants = [variant]) {
      const input = withReadings(variants, []);
      return groupEntryPhonetics(input, { recordings: [item] }).flatMap((g) => g.recordings);
    }
    expect(mapped(clip)).toEqual([clip]);
    expect(variant.status).toBe('draft');
    [
      { pinyin: 'pa3' }, { ipa: 'pa21' }, { source: 'word' },
      { ipa_context: 'citation' }, { ipa: '' }, { pinyin: '' },
    ].forEach((change) => {
      expect(mapped({ ...clip, pronunciation: { ...labels, ...change } })).toEqual([]);
    });
    expect(mapped({ ...clip, pronunciation: undefined })).toEqual([]);
    expect(mapped(clip, [variant, { ...variant, id: 6 }])).toEqual([]);
    expect(mapped(clip, [{ ...variant, status: 'disputed' }])).toEqual([]);
  });

  it('uses an accepted recording link only when the local reading is determinate', () => {
    const variants = [
      {
        id: 5, dialect: local, reading_type: 'colloquial', ipa: 'pa21',
      },
      {
        id: 6, dialect: local, reading_type: 'literary', ipa: 'pa13',
      },
      { id: 7, dialect: other, ipa: 'pa21' },
    ];
    const publicRecording = {
      visibility: true,
      status: 'published',
      recording_type: 'word',
      usage_dialect: local,
      entry_links: [{
        is_current: true, role: 'primary', status: 'accepted', entry: { id: 30 },
      }],
    };
    const recordings = [
      { ...publicRecording, id: 1 },
      { ...publicRecording, id: 2, reading_type: 'literary' },
      { ...publicRecording, id: 3, pronunciation_id: 5 },
      {
        ...publicRecording, id: 4, pronunciation_id: 5, visibility: false,
      },
      {
        ...publicRecording, id: 5, pronunciation_id: 7, recording_type: 'example',
      },
      { ...publicRecording, id: 6, pronunciation_id: 7 },
      {
        ...publicRecording, id: 7, pronunciation_id: 5, reading_type: 'literary',
      },
      {
        ...publicRecording, id: 8, pronunciation_id: 5, pronunciation: { ipa: 'ka21' },
      },
      {
        ...publicRecording, id: 9, pronunciation_id: 5, media_id: null, audio_url: '',
      },
    ];
    const groups = groupEntryPhonetics(withReadings(variants, []), { recordings });
    expect(groups.map((group) => group.recordings.map(({ id }) => id))).toEqual([[3], [2], []]);
  });

  it('does not turn a connected transcription or disputed note into a citation audio constraint', () => {
    const variant = {
      id: 5,
      status: 'reviewed',
      plan_version: 'test',
      plan_romanization: 'gua1 nai2',
      ipa_context: 'connected',
      ipa: 'kua21 nai13',
    };
    expect(citationSpeechPayload(variant, '詞條', 'sample.local')).toMatchObject({
      expectedIpa: '', style: 'citation', notation: 'pinyin', text: 'gua1 nai2',
    });
    expect(citationSpeechPayload({ ...variant, status: 'disputed' }, '詞條', 'sample.local')).toBeNull();
  });
});
