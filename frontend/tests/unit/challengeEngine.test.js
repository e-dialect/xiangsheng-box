import { afterEach, describe, expect, it, vi } from 'vitest';
import { localChallengeAvailable } from '@/utils/challengeScope';
import pinyin from '@/const/pinyin';
import {
  prepareChallenge, buildTownRound, extractDiscriminativeClues, loadMishearings, drawMishearings,
} from '@/utils/challengeEngine';

vi.mock('station-materials.json', async () => {
  const { default: base } = await import('../fixtures/stationExample');
  // Synthetic survey solely for checking ranking, never a source for the app.
  const options = ['yu', 'i', 'u'].map((key) => ({ key, label: key }));
  return { default: {
    ...base,
    questions: ['one', 'pig', 'regional'].map((key) => ({ key, title: key, options })),
    samples: { pig: '猪' },
    pointOptions: {
      '莆田.城里': { one: 'i', pig: 'yu' },
      '仙游.枫亭': { one: 'i', pig: 'i' },
      '仙游.城关': { one: 'yu', pig: 'u', regional: 'yu' },
    },
    sliceOptions: { bucket: { regional: 'i' } },
    pointNotes: { '莆田.城里': 'source' },
  } };
});

const root = '闽.莆仙';
const dialects = ['莆田.城里', '莆田.江口', '莆田.涵江', '仙游.枫亭', '仙游.城关']
  .map((label, index) => ({
    label, id: index + 1, code: root + '.' + label,
    sample_recording_ids: [index + 11], slice_key: 'bucket',
  }));
const catalog = { root, dialects };
afterEach(() => vi.restoreAllMocks());

describe('town evidence', () => {
  it('prioritizes different macrozones in easy and same macrozone in hard', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0);
    const { points, profiles, canChooseDifficulty } = prepareChallenge(catalog, root);
    expect(canChooseDifficulty).toBe(true);
    const ids = (difficulty) => buildTownRound(points, profiles, { difficulty })
      .options.map((p) => p.id).sort();
    expect(ids('easy')).toEqual([1, 4, 5]);
    expect(ids('hard')).toEqual([1, 2, 3]);
    expect(buildTownRound(points, profiles).zone).toBe('洋面 · 城里');
    expect(buildTownRound(points, profiles, { previousId: 11 }).id).toBe(12);
  });

  it('keeps only observed contrasts ordered by number of discriminated points', () => {
    const { profiles: [city, river, , feng, county] } = prepareChallenge(catalog, root);
    expect(extractDiscriminativeClues(city, [feng, county])).toMatchObject([
      { key: 'pig', count: 2, demoIpa: 'ty533', note: 'source' },
      { key: 'one', count: 1, demoIpa: '' },
    ]);
    expect(extractDiscriminativeClues(city, [river])).toEqual([]);
    expect(extractDiscriminativeClues(feng, [city], 1)[0].demoIpa).toBe('');
    expect(extractDiscriminativeClues(county, [city], 1)).toHaveLength(1);
  });

  it('retains the real ID and code when a unique survey alias supplies evidence', () => {
    const migrated = { ...dialects[0], code: root + '.洋面.城里.荔城.新址', aliases: [dialects[0].code] };
    const { points, profiles } = prepareChallenge({ dialects: [migrated] }, root);
    expect(points[0]).toEqual(migrated);
    expect(profiles[0].clues.pig.basis).toBe('point');
    expect(buildTownRound(points, profiles)).toBeNull();
  });

  it('only associates an unambiguous public clip with the exact sample', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0);
    const linked = { recording_id: 11, entry_id: 17, headword: '甲', gloss: '义项', notes: 'private' };
    const entry = (clips) => buildTownRound([
      { ...dialects[0], sample_clips: clips }, dialects[1],
    ]).entry;
    expect(entry([{ recording_id: 14, entry_id: 3 }, linked]))
      .toEqual({ id: 17, headword: '甲', gloss: '义项' });
    expect(entry([{ recording_id: 11, entry_id: 17 }])).toEqual({ id: 17, headword: '', gloss: '' });
    for (const clips of [undefined, {}, [], [null], [linked, linked], [{ recording_id: 11 }],
      ...[{ recording_id: 12 }, { entry_id: -1 }, { entry_id: '17' }, { entry_id: 1.5 },
        { entry_id: Number.MAX_SAFE_INTEGER + 1 }, { status: 'pending' }, { public: false },
        { is_current: false }].map((patch) => [{ ...linked, ...patch }])]) {
      expect(entry(clips)).toBeNull();
    }
  });

  it('degrades gracefully with few valid samples and duplicate choices', () => {
    const invalid = [dialects[0], { ...dialects[1], sample_recording_ids: [0, null, -1] },
      { ...dialects[2], label: dialects[0].label }, { ...dialects[3], id: 1 }];
    const { points, canChooseDifficulty } = prepareChallenge({ dialects: invalid }, root);
    expect(points).toEqual([dialects[0]]);
    expect(canChooseDifficulty).toBe(false);
    expect(buildTownRound([], [])).toBeNull();
  });
});

describe('station and scope isolation', () => {
  it('keeps the offline entry scoped to a known station and a failed capability request', () => {
    const failure = { failed: true, ready: false };
    expect(localChallengeAvailable(failure, root, root)).toBe(true);
    expect(localChallengeAvailable(failure, root + '.莆田', root)).toBe(true);
    expect(localChallengeAvailable({}, root, root)).toBe(false);
    expect(localChallengeAvailable({ ready: true, hasAccents: false }, root, root)).toBe(false);
    for (const other of ['', 'all', '闽.闽南', '蒙古语', '闽.莆仙外']) {
      expect(localChallengeAvailable(failure, root, other)).toBe(false);
      expect(localChallengeAvailable(failure, other, root)).toBe(false);
      expect(localChallengeAvailable(failure, other, other)).toBe(false);
    }
  });

  it.each(['闽.闽南', '粤.广府', '蒙古语', '闽.莆仙外'])('keeps generic rounds in %s', async (scope) => {
    const local = dialects.slice(0, 2).map((p) => ({ ...p, code: scope + '.' + p.label, aliases: [p.code] }));
    const data = prepareChallenge({ dialects: [...dialects, ...local] }, scope);
    expect(data.points).toEqual(local);
    expect(data.profiles).toEqual([]);
    expect(buildTownRound(data.points, data.profiles)).toMatchObject({ zone: '', clues: [] });
    expect(await loadMishearings(scope)).toEqual([]);
    expect(await loadMishearings('all', scope)).toEqual([]);
    expect(await loadMishearings(root, scope)).toEqual([]);
  });

  it('activates on all only for the Puxian station and schedules unseen items first', async () => {
    expect(await loadMishearings('all')).toEqual([]);
    const rows = await loadMishearings('all', root);
    expect(rows).toHaveLength(6);
    expect(await loadMishearings(dialects[0].code)).toEqual(rows);
    const solved = rows.slice(0, 3).map((r) => r.id);
    const game = drawMishearings(rows, solved);
    expect(game).toHaveLength(3);
    expect(game.every((r) => !solved.includes(r.id) && r.options.includes(r.answer))).toBe(true);
    expect(drawMishearings(rows.slice(0, 2))).toEqual([]);
  });

  it('matches every spelling, segment and citation contour against public city tables', async () => {
    const initials = [...pinyin.shengmu.filter((r) => r.key !== 14), { pinyin: '', IPA: '' }];
    const finals = [...pinyin.kai, ...pinyin.bi, ...pinyin.se];
    for (const row of await loadMishearings(root)) {
      expect([...initials, ...finals].some((r) => r.example?.includes(row.headword + ' ' + row.spelling))).toBe(true);
      const tone = pinyin.tone[Number(row.spelling.slice(-1)) - 1].tone.split(' ')[0];
      expect(initials.some((onset) => finals.some((final) => (
        onset.pinyin + final.pinyin === row.spelling.slice(0, -1)
        && onset.IPA + final.IPA + tone === row.ipa
      )))).toBe(true);
    }
  });

  it('accepts a station-specific pack only under its own root', async () => {
    vi.resetModules();
    const item = { id: 'local', scene: 'A', speaker: 'B', misheard: 'C', answer: 'D',
      headword: 'E', spelling: 'F', ipa: 'a1', explanation: 'G', options: ['D', 'E', 'F'], recordingId: 42 };
    vi.doMock('station-materials.json', () => ({ default: {
      accentRoot: '蒙古语', challengePack: { mishearings: [item, item, null] },
    } }));
    try {
      const engine = await import('@/utils/challengeEngine');
      expect(await engine.loadMishearings('蒙古语')).toEqual([item]);
      expect(await engine.loadMishearings(root)).toEqual([]);
    } finally {
      vi.doUnmock('station-materials.json');
      vi.resetModules();
    }
  });
});
