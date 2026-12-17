import { describe, expect, it, vi } from 'vitest';
import emptyMaterials from '../../profiles/empty-materials.json';
import { alignedSyllables } from '@/utils/pronunciationAlignment';
import { bookSourceLine, briefBookGloss } from '@/utils/lexiconPresentation';
import { readingExamples } from '@/pages/phonology/observedPronunciations';

// All question keys, places, syllables and source records here are invented.
const questions = ['first', 'second', 'third'].map((key) => ({
  key, title: key, sources: [], options: [{ key: 'a', label: 'A' }, { key: 'b', label: 'B' }],
}));
const dialects = ['甲', '乙'].map((label, i) => ({
  code: `闽.莆仙.${label}`, label, id: i + 1, slice_key: label,
}));
const answer = (value) => Object.fromEntries(questions.map(({ key }) => [key, value]));
const pack = {
  questions,
  pointOptions: { 甲: answer('a'), 乙: answer('b') },
  samples: { first: '甲' },
  exampleForms: { first: { a: ['ma1'] } },
};

describe('optional station materials', () => {
  it('ships without questions, readings or examples', async () => {
    expect(emptyMaterials).toEqual({});
    const { ACCENT_QUESTIONS, buildAccentProfiles, nextAccentQuestion } = await import('@/utils/accentClues');
    expect(ACCENT_QUESTIONS).toEqual([]);
    const points = buildAccentProfiles({ dialects });
    expect(points.map(({ clues }) => clues)).toEqual([{}, {}]);
    expect(nextAccentQuestion(points)).toBeNull();
  });

  it('compares, ranks and matches audio evidence using an operator-provided pack', async () => {
    vi.resetModules();
    vi.doMock('station-materials.json', () => ({ default: pack }));
    try {
      const { buildAccentProfiles, nextAccentQuestion, rankAccentProfiles } = await import('@/utils/accentClues');
      const { attestedExample, comparisonRows } = await import('@/pages/phonology/accentExperience');
      const points = buildAccentProfiles({ dialects });
      expect(nextAccentQuestion(points)).toEqual(questions[0]);
      expect(comparisonRows(...points).map(({ relation }) => relation)).toEqual(Array(3).fill('different'));
      expect(rankAccentProfiles(points, answer('a')).candidates.map(({ point }) => point.id)).toEqual([1]);
      const voices = [{ dialect_code: points[0].code, styles: ['citation'] }];
      const evidence = { 甲: [{ dialect: { qualified_code: points[0].code }, ipa: 'ma1' }] };
      expect(attestedExample('first', points[0], evidence, voices)?.sound.ipa).toBe('ma1');
      expect(attestedExample('first', points[0], {}, voices)).toBeNull();
    } finally {
      vi.doUnmock('station-materials.json');
      vi.resetModules();
    }
  });

  it('compares only supplied two-character observations and handles supplementary characters', () => {
    const text = '𠀀甲';
    const rows = [{ anchor: { examples: { [text]: true } }, other: { examples: { [text]: false, 乙丙: true } } }];
    expect(readingExamples(rows)).toMatchObject([{ first: '𠀀', second: '甲' }]);
    expect(readingExamples([])).toEqual([]);
    expect(alignedSyllables('甲乙', 'ma1 na2')).toEqual(['ma1', 'na2']);
  });

  it('formats source fields without knowing a book or edition', () => {
    expect(bookSourceLine([{ title: 'fixture', locator: 'record #8' }])).toBe('fixture 条目 8');
    expect(briefBookGloss('A△B', [{ source: { example_separator: '△' } }])).toBe('A');
    expect(briefBookGloss('A△B', [])).toBe('A△B');
  });
});
