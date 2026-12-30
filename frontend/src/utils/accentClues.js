import materials from 'station-materials.json';
import { challengeRoot } from './challengeScope';
import { publicAccentCode } from './accentCode';

// Packs predating the root field belong to the original Puxian survey.
// A new pack cannot silently supply homonymous localities in another survey.
export const ACCENT_ROOT = challengeRoot;
const prefix = `${ACCENT_ROOT}.`;

export function accentPoints(catalog) {
  if (!publicAccentCode(ACCENT_ROOT) || (catalog?.root && catalog.root !== ACCENT_ROOT)) return [];
  return (catalog?.dialects || []).filter(({ code }) => (
    publicAccentCode(code) && code.startsWith(prefix)
  ));
}

export const ACCENT_QUESTIONS = materials.questions || [];
const SLICE_OPTIONS = materials.sliceOptions || {};
const POINT_OPTIONS = materials.pointOptions || {};
const POINT_NOTES = materials.pointNotes || {};
const CLUE_NOTES = materials.clueNotes || {};
const MISSING_CLUE_NOTES = materials.missingClueNotes || {};
const REGION_NOTE = '片区常见读法，具体地点可能有差别。';

function localCode(point) {
  return point?.code?.startsWith(prefix) ? point.code.slice(prefix.length) : '';
}

export function missingClueNote(point, key) {
  return MISSING_CLUE_NOTES[localCode(point)]?.[key] || '';
}

export function buildAccentProfiles(catalog) {
  return accentPoints(catalog).map((point) => {
    const pointKey = localCode(point);
    const defaults = point.is_unsplit ? {} : SLICE_OPTIONS[point.slice_key] || {};
    const documented = POINT_OPTIONS[pointKey] || {};
    const clues = {};
    ACCENT_QUESTIONS.forEach(({ key }) => {
      if (Object.prototype.hasOwnProperty.call(documented, key)) {
        if (documented[key]) {
          clues[key] = {
            option: documented[key],
            basis: 'point',
            note: CLUE_NOTES[pointKey]?.[key] || POINT_NOTES[pointKey],
          };
        }
      } else if (defaults[key]) {
        clues[key] = { option: defaults[key], basis: 'slice', note: REGION_NOTE };
      }
    });
    return { ...point, clues };
  });
}

function labelFor(question, option) {
  return question.options.find(({ key }) => key === option)?.label || '';
}

function describeClue(question, clue) {
  return clue ? { ...clue, label: labelFor(question, clue.option) } : null;
}

export function compareAccentProfiles(left, right) {
  return ACCENT_QUESTIONS.map((question) => {
    const a = describeClue(question, left?.clues?.[question.key]);
    const b = describeClue(question, right?.clues?.[question.key]);
    let relation = 'unknown';
    if (a?.basis === 'point' && b?.basis === 'point') {
      relation = a.option === b.option ? 'same' : 'different';
    }
    return {
      key: question.key, title: question.title, left: a, right: b, relation,
    };
  });
}

function readAnswers(answers) {
  const completed = ACCENT_QUESTIONS.filter((question) => (
    labelFor(question, answers[question.key])
  ));
  const informative = completed.filter(({ key }) => (
    answers[key] !== 'mixed' && answers[key] !== 'unsure'
  ));
  return { completed, informative };
}

function assessPoints(profiles, questions, answers) {
  return profiles.map((point) => {
    const matches = [];
    const differences = [];
    questions.forEach((question) => {
      const clue = describeClue(question, point.clues?.[question.key]);
      if (!clue) return;
      const comparison = {
        key: question.key,
        title: question.title,
        answerLabel: labelFor(question, answers[question.key]),
        ...clue,
      };
      const bucket = clue.option === answers[question.key] ? matches : differences;
      bucket.push(comparison);
    });
    // Scores order evidence only. They are not probabilities or prior frequencies.
    return {
      point, matches, differences, score: matches.length - 1.3 * differences.length,
    };
  });
}

export function rankAccentProfiles(profiles, answers = {}) {
  const { completed, informative } = readAnswers(answers);
  const answered = informative.length;
  const mixed = completed.filter(({ key }) => answers[key] === 'mixed').length;
  const base = { answered, candidates: [] };
  if (answered < 3) {
    return mixed >= 2
      ? { ...base, status: 'mixed', reason: '多处读法有混用，单一片区目前难以概括。' }
      : { ...base, status: 'insufficient', reason: '至少需要三条你能确定的读音线索。' };
  }

  const assessed = assessPoints(profiles, informative, answers);
  const eligible = assessed.filter(({ matches, differences }) => (
    matches.length >= 3 && matches.filter(({ basis }) => basis === 'point').length >= 2
    && differences.length <= 1
    && matches.length + differences.length >= answered - 2
  )).sort((a, b) => b.score - a.score);
  if (!eligible.length) {
    const contradictions = assessed.some(({ matches, differences }) => (
      matches.length >= 2 && differences.length > 0
    ));
    return contradictions || mixed >= 2
      ? { ...base, status: 'mixed', reason: '读音线索指向不同的片区，可能有混用或受到周边口音影响。' }
      : { ...base, status: 'insufficient', reason: '现有点位资料和这几条读音的重合还不够。' };
  }
  const leadingScore = eligible[0].score;
  const leadingSlices = new Set(eligible.filter(({ score }) => leadingScore - score <= 0.5)
    .map(({ point }) => point.slice_key));
  // Keep near ties across slices. A completely undocumented answer can only
  // widen a leading slice, rather than making an unrelated slice competitive.
  const candidates = eligible.filter(({ point, score }) => (
    leadingScore - score <= (leadingSlices.has(point.slice_key) ? 1 : 0.5)
  ))
    .map(({ point, matches, differences }) => ({ point, matches, differences }));
  return {
    answered,
    candidates,
    status: 'suggestions',
    reason: '这些地点的已知读法和你的回答较接近。相同线索可能出现在多个地点。',
  };
}

function questionValue(question, profiles, sliceSizes) {
  const distribution = new Map();
  let known = 0;
  profiles.forEach(({ slice_key: slice, clues }) => {
    const option = clues?.[question.key]?.option;
    if (!option) return;
    const weight = 1 / sliceSizes.get(slice);
    distribution.set(option, (distribution.get(option) || 0) + weight);
    known += weight;
  });
  const entropy = [...distribution.values()].reduce((sum, mass) => {
    const fraction = mass / known;
    return sum - fraction * Math.log2(fraction);
  }, 0);
  return { information: entropy * (known / sliceSizes.size), coverage: known };
}

export function nextAccentQuestion(profiles, answers = {}) {
  const { completed, informative } = readAnswers(answers);
  const remaining = ACCENT_QUESTIONS.filter((question) => !completed.includes(question));
  if (!profiles.length || !remaining.length) return null;
  const assessed = assessPoints(profiles, informative, answers);
  const leadingScore = Math.max(...assessed.map(({ score }) => score));
  const pool = assessed.filter(({ score }) => score >= leadingScore - 2)
    .map(({ point }) => point);
  // Balance the present slices so a larger catalog of points in one slice does
  // not make that slice more likely to be the user's accent.
  const sliceSizes = new Map();
  pool.forEach(({ slice_key: slice }) => sliceSizes.set(slice, (sliceSizes.get(slice) || 0) + 1));
  const ranked = remaining.map((question) => ({
    question, ...questionValue(question, pool, sliceSizes),
  })).sort((a, b) => b.information - a.information || b.coverage - a.coverage);
  if (!ranked[0].coverage) return null;
  if (ranked[0].information || rankAccentProfiles(profiles, answers).status !== 'suggestions') {
    return ranked[0].question;
  }
  return null;
}
