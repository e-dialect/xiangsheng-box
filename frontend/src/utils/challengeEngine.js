import materials from 'station-materials.json';
import {
  ACCENT_ROOT, ACCENT_QUESTIONS, buildAccentProfiles, compareAccentProfiles,
} from './accentClues';
import { publicAccentCode } from './accentCode';
import { inZone, taxonomyFor } from './puxianTaxonomy';

// #ifndef H5
import localSeeds from './puxianChallengeSeed';
// #endif

const PUXIAN = '闽.莆仙';
const under = (code, root) => typeof code === 'string'
  && (code === root || code.startsWith(`${root}.`));
const validId = (id) => Number.isSafeInteger(id) && id > 0;

function allowsMaterials(scope, station) {
  return publicAccentCode(ACCENT_ROOT) && (!station || under(station, ACCENT_ROOT))
    && publicAccentCode(scope === 'all' ? station : scope)
    && under(scope === 'all' ? station : scope, ACCENT_ROOT);
}

function shuffle(items) {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

// A migrated point may carry the original survey address as an alias.
// Accept a single documented address only, never a match on a town name.
function surveyPoint(point) {
  if (!under(point.code, ACCENT_ROOT)) return point;
  const aliases = Array.isArray(point.aliases) ? point.aliases : [];
  const candidates = [point.code, ...aliases].filter((code) => (
    under(code, ACCENT_ROOT) && Object.prototype.hasOwnProperty.call(
      materials.pointOptions || {},
      code.slice(ACCENT_ROOT.length + 1),
    )
  ));
  return candidates.length === 1 ? { ...point, code: candidates[0] } : point;
}

export function prepareChallenge(catalog, scope, station = '') {
  const puxian = ACCENT_ROOT === PUXIAN && allowsMaterials(scope, station)
    && (!catalog?.root || catalog.root === PUXIAN);
  const labels = new Set();
  const ids = new Set();
  const points = (catalog?.dialects || []).filter((point) => {
    if (!validId(point?.id) || !point.label || !publicAccentCode(point.code)
      || ids.has(point.id) || labels.has(point.label)
      || !Array.isArray(point.sample_recording_ids) || !point.sample_recording_ids.some(validId)
      || (station && !under(point.code, station))
      || (scope !== 'all' && !under(point.code, scope)
        && !(puxian && under(point.code, PUXIAN) && inZone(point, scope)))) return false;
    ids.add(point.id);
    labels.add(point.label);
    return true;
  });
  const profiles = puxian ? buildAccentProfiles({
    ...catalog, dialects: points.map(surveyPoint),
  }) : [];
  const macros = new Set(points.map((p) => taxonomyFor(p)?.macro_2char).filter(Boolean));
  return {
    points, profiles, puxian, canChooseDifficulty: puxian && points.length >= 4 && macros.size >= 2,
  };
}

// The default pack has a verifiable citation for city dy1 only. Other
// points need their own station-supplied citation for the observed option.
function lookupClueDemoIpa(profile, key, option) {
  const pack = materials.challengePack;
  if (pack !== undefined) {
    const demo = pack?.demos?.[profile.code]?.[key]?.[option];
    return (!pack?.root || pack.root === ACCENT_ROOT) && typeof demo === 'string' ? demo : '';
  }
  if (profile.code === '闽.莆仙.莆田.城里' && key === 'pig' && option === 'yu'
    && (!materials.samples?.pig || materials.samples.pig === '猪')) return 'ty533';
  return '';
}

export function extractDiscriminativeClues(target, others, maxClues = 2) {
  if (ACCENT_ROOT !== PUXIAN || !under(target?.code, PUXIAN)) return [];
  const observed = (clue) => clue?.basis === 'point' && clue.label
    && !['mixed', 'unsure'].includes(clue.option);
  const comparisons = others.filter((p) => under(p?.code, PUXIAN))
    .map((p) => compareAccentProfiles(target, p));
  return ACCENT_QUESTIONS.flatMap(({ key, title }, index) => {
    const differences = comparisons.map((rows) => rows[index]).filter((row) => (
      row.relation === 'different' && observed(row.left) && observed(row.right)
    ));
    if (!differences.length) return [];
    const { left } = differences[0];
    const contrasts = [...new Set(differences.map(({ right }) => right.label))];
    return [{
      key,
      title,
      count: differences.length,
      character: materials.samples?.[key] || '',
      targetTraitLabel: left.label,
      targetHint: '调查点例读，录音里不一定出现这个字。',
      contrastSummary: `其他选项中有地点读作：${contrasts.join('、')}`,
      note: left.note || '',
      demoIpa: lookupClueDemoIpa(target, key, left.option),
    }];
  }).sort((a, b) => b.count - a.count).slice(0, Math.max(0, Math.min(maxClues, 2)))
    .map((row, i) => ({ ...row, badge: `线索 ${i + 1} · ${row.title}` }));
}

function rank(area, candidate, difficulty) {
  if (!area?.macro_2char || !candidate?.macro_2char) return 3;
  const same = area.macro_2char === candidate.macro_2char;
  if (difficulty === 'hard') return same ? 0 : 1;
  if (!same) return 0;
  return area.sub_code && candidate.sub_code && area.sub_code !== candidate.sub_code ? 1 : 2;
}

// The public catalog already filters to current, accepted links. Never infer
// an entry from a nearby clip, a town label, or unreviewed recording notes.
function linkedEntry(point, id) {
  if (!Array.isArray(point.sample_clips)) return null;
  const matches = point.sample_clips.filter((row) => row?.recording_id === id);
  if (matches.length !== 1) return null;
  const [clip] = matches;
  if (!validId(clip.entry_id) || clip.is_current === false || clip.public === false
    || (clip.status !== undefined && clip.status !== 'accepted')) return null;
  return {
    id: clip.entry_id,
    headword: typeof clip.headword === 'string' ? clip.headword.trim() : '',
    gloss: typeof clip.gloss === 'string' ? clip.gloss.trim() : '',
  };
}

export function buildTownRound(points, profiles = [], {
  difficulty = 'easy', previousId = null,
} = {}) {
  if (points.length < 2) return null;
  const choices = points.flatMap((point) => point.sample_recording_ids
    .filter((id) => validId(id) && id !== previousId).map((id) => ({ point, id })));
  if (!choices.length) return null;
  const { point, id } = choices[Math.floor(Math.random() * choices.length)];
  const profile = (p) => profiles.find((row) => row.id === p.id);
  const area = taxonomyFor(point);
  const others = shuffle(points.filter((p) => p.id !== point.id))
    .map((p) => ({ point: p, priority: rank(area, taxonomyFor(p), difficulty) }))
    .sort((a, b) => a.priority - b.priority).slice(0, 2)
    .map((item) => item.point);
  return {
    id,
    point,
    entry: linkedEntry(point, id),
    options: shuffle([point, ...others]),
    zone: profile(point) ? [area?.macro_2char, area?.sub_2char].filter(Boolean).join(' · ') : '',
    clues: extractDiscriminativeClues(profile(point), others.map(profile)),
  };
}

function validQuestion(row) {
  return ['id', 'scene', 'speaker', 'misheard', 'answer', 'headword', 'spelling', 'ipa', 'explanation']
    .every((k) => typeof row?.[k] === 'string' && row[k].trim())
    && Array.isArray(row.options) && row.options.length === 3 && new Set(row.options).size === 3
    && row.options.every((v) => typeof v === 'string' && v.trim()) && row.options.includes(row.answer)
    && (row.recordingId == null || validId(row.recordingId));
}

export async function loadMishearings(scope, station = '') {
  if (!allowsMaterials(scope, station)) return [];
  const pack = materials.challengePack;
  if (pack !== undefined) {
    const rows = Array.isArray(pack) ? pack : pack?.mishearings;
    if (!Array.isArray(rows) || (pack?.root && pack.root !== ACCENT_ROOT)) return [];
    return [...new Map(rows.filter(validQuestion).map((row) => [row.id, row])).values()];
  }
  const compiled = import.meta.env.VITE_PRODUCT_DIALECT;
  if (ACCENT_ROOT !== PUXIAN || (compiled && !under(compiled, PUXIAN))) return [];
  let rows;
  // #ifndef H5
  rows = localSeeds;
  // #endif
  // #ifdef H5
  rows = (await import('./puxianChallengeSeed')).default;
  // #endif
  return rows;
}

export function drawMishearings(rows, solvedIds = []) {
  if (rows.length < 3) return [];
  const solved = new Set(solvedIds);
  return shuffle(rows).sort((a, b) => Number(solved.has(a.id)) - Number(solved.has(b.id)))
    .slice(0, 3).map((row) => ({ ...row, options: shuffle(row.options) }));
}
