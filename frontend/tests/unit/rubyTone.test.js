import { describe, expect, it } from 'vitest';
import {
  pitchAt, pitchPath, pitchSegments, pitchWidth, pitchY, rubyColumns,
} from '@/utils/rubyTone';

describe('rubyTone pitch extraction and Bezier math', () => {
  it('extracts 5-level contours from syllables and IPA without guessing plan tones 1-7', () => {
    const columns = rubyColumns({
      entry: { display_writing: '甲乙' },
      writing: '甲乙',
      spelling: 'ka2 li7',
      marks: ['白', '文'],
      reading: {
        id: 10,
        status: 'reviewed',
        plan_romanization: 'ka2 li7',
        syllables: [
          {
            char: '甲',
            citation_tone: '24',
            surface_tone: '44',
            tone_class: '阳平',
            liaison_with_next: true,
            sandhi_note: '前字变调',
          },
          {
            char: '乙',
            citation_ipa: '/liʔ⁵/',
            surface_ipa: '/liʔ˨˩/',
            tone_class: '入声',
          },
        ],
      },
    });
    expect(columns).toHaveLength(2);
    expect(columns[0]).toMatchObject({
      char: '甲',
      citationTone: [2, 4],
      surfaceTone: [4, 4],
      checked: false,
      mark: '白',
      seal: '白',
      liaison: true,
      note: '前字变调',
    });
    expect(columns[1]).toMatchObject({
      char: '乙',
      citationTone: [],
      surfaceTone: [2, 1],
      checked: true,
      mark: '文',
      seal: '文',
      liaison: false,
    });

    // Plan suffixes (1-7) without syllables or IPA pitch contours must never produce fake curves.
    const planOnly = rubyColumns({
      entry: { display_writing: '甲乙' },
      writing: '甲乙',
      spelling: 'ka2 li7',
      marks: [],
      reading: {
        id: 11,
        status: 'reviewed',
        plan_romanization: 'ka2 li7',
      },
    });
    expect(planOnly.map((col) => [col.citationTone, col.surfaceTone])).toEqual([
      [[], []], [[], []],
    ]);

    // Also ignores plan-like 6/7 in citation_tone.
    const toneCategory = rubyColumns({
      entry: { display_writing: '甲' },
      writing: '甲',
      spelling: 'ka6',
      marks: [],
      reading: {
        id: 12,
        status: 'reviewed',
        plan_romanization: 'ka6',
        syllables: [{ char: '甲', citation_tone: '6', surface_tone: '7' }],
      },
    });
    expect(toneCategory[0].citationTone).toEqual([]);
    expect(toneCategory[0].surfaceTone).toEqual([]);
  });

  it('extracts contour from reading-level ipa + ipa_context', () => {
    const connected = rubyColumns({
      entry: { display_writing: '甲禾' },
      writing: '甲禾',
      spelling: 'ga2 na2',
      marks: [],
      reading: {
        id: 20,
        status: 'reviewed',
        ipa: '/ka21 na13/',
        ipa_context: 'connected',
      },
    });
    expect(connected[0].citationTone).toEqual([]);
    expect(connected[0].surfaceTone).toEqual([2, 1]);
    expect(connected[1].surfaceTone).toEqual([1, 3]);

    const citation = rubyColumns({
      entry: { display_writing: '甲' },
      writing: '甲',
      spelling: 'ka2',
      marks: [],
      reading: {
        id: 21,
        status: 'reviewed',
        ipa: '/ka²⁴/',
        ipa_context: 'citation',
      },
    });
    expect(citation[0].citationTone).toEqual([2, 4]);
    expect(citation[0].surfaceTone).toEqual([]);
    expect(citation[0].checked).toBe(false);

    const checkedCitation = rubyColumns({
      entry: { display_writing: '甲' },
      writing: '甲',
      spelling: 'kaʔ21',
      marks: [],
      reading: {
        id: 22,
        status: 'reviewed',
        ipa: '/kaʔ²¹/',
        ipa_context: 'citation',
      },
    });
    expect(checkedCitation[0].citationTone).toEqual([2, 1]);
    expect(checkedCitation[0].surfaceTone).toEqual([]);
    expect(checkedCitation[0].checked).toBe(true);
  });

  it('returns empty columns for unaligned, inferred, questionable, disputed, or >8 chars', () => {
    const reading = { id: 1, status: 'reviewed', ipa: 'ka24' };
    expect(rubyColumns({ writing: '甲', reading, unaligned: true })).toEqual([]);
    expect(rubyColumns({ writing: '甲', reading, inferred: true })).toEqual([]);
    expect(rubyColumns({ writing: '甲', reading: { ...reading, questionable: true } })).toEqual([]);
    expect(rubyColumns({ writing: '甲', reading: { ...reading, status: 'disputed' } })).toEqual([]);
    expect(rubyColumns({ writing: '一二三四五六七八九', reading })).toEqual([]);
  });

  it('computes identical SVG pitchPath and Canvas pitchSegments', () => {
    expect(pitchY(5)).toBe(10);
    expect(pitchY(3)).toBe(30);
    expect(pitchY(1)).toBe(50);
    expect(pitchWidth(false)).toBe(80);
    expect(pitchWidth(true)).toBe(44);
    expect(pitchAt([], 0.5)).toBeNull();
    expect(pitchAt([3], 0.2)).toBe(3);
    expect(pitchAt([2, 4], 0.5)).toBe(3);
    expect(pitchSegments([], false)).toBeNull();
    expect(pitchPath([], false)).toBe('');

    const twoPoint = pitchSegments([2, 4], false);
    expect(twoPoint.start).toEqual({ x: 10, y: 40 });
    expect(twoPoint.segments).toHaveLength(2);
    expect(twoPoint.segments[1].x).toBe(90);
    expect(twoPoint.segments[1].y).toBe(20);
    expect(pitchPath([2, 4], false)).toBe(
      `M10 40 ${twoPoint.segments.map((s) => `C${s.cp1x} ${s.cp1y} ${s.cp2x} ${s.cp2y} ${s.x} ${s.y}`).join(' ')}`,
    );

    const checked = pitchSegments([5], true);
    expect(checked.segments[1].x).toBe(54);
    expect(checked.segments[1].y).toBe(10);

    const threePoint = pitchSegments([5, 3, 4], false);
    expect(threePoint.segments).toHaveLength(2);
    expect(threePoint.segments[0].x).toBe(50);
    expect(threePoint.segments[0].y).toBe(30);
    expect(threePoint.segments[1].x).toBe(90);
    expect(threePoint.segments[1].y).toBe(20);
  });
});
