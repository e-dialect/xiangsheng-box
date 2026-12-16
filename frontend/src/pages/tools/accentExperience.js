import materials from 'station-materials.json';
import { readingLocation } from '@/utils/dialectTree';
import { schemeSpelling } from '@/utils/pronunciationAlignment';
import { accentByCode, asDialect } from '@/services/accentCatalog';
import { CITY_DIALECT, synthesizeAccentSpeech, synthesizeCitySpeech } from '@/services/citySpeech';
import { ACCENT_QUESTIONS, compareAccentProfiles, missingClueNote } from '@/utils/accentClues';

export const samples = materials.samples || {};

export const clueLabels = Object.fromEntries(
  ACCENT_QUESTIONS.map(({ key, title }) => [key, title]),
);

// These are examples of the question's specified reading, not every
// pronunciation of the character. A listed form still needs same-point evidence.
const exampleForms = materials.exampleForms || {};

function ipaKey(ipa) {
  if (typeof ipa !== 'string') return '';
  const digits = (tone) => String('⁰¹²³⁴⁵'.indexOf(tone));
  // Match the legacy stop-aspiration notation handled by accent_formants.normalize.
  // A real standalone /h/ and the actual vowel and contour must be preserved.
  return ipa.trim().normalize('NFD').replace(/[⁰¹²³⁴⁵]/gu, digits)
    .replace(/ʦ/gu, 'ts')
    .replace(/^(ts|[ptk])h/u, '$1ʰ');
}

export function attestedExample(key, point, evidence, voices) {
  const sample = samples[key];
  const clue = point?.clues?.[key];
  if (clue?.basis !== 'point') return null;
  const { option } = clue;
  const accepted = exampleForms[key]?.[option]?.map(ipaKey);
  if (!accepted?.length) return null;
  const city = point.code === CITY_DIALECT;
  const voice = city ? null : voices.find(({ dialect_code: code, styles }) => (
    code === point.code && styles?.includes('citation')
  ));
  const readings = (evidence[sample] || [])
    .filter(({ dialect, ipa_context: context }) => (
      dialect?.qualified_code === point.code && (!context || context === 'citation')
    )).map(({ ipa, plan_romanization: spelling }) => ({ ipa, spelling }));
  const examples = (voice?.examples || []).filter((item) => (
    item.text === sample && item.style === 'citation' && item.supported !== false
  )).map((item) => ({ ipa: item.ipa, spelling: item.spelling, note: item.spelling_note }));
  const matches = new Map();
  [...readings, ...examples].forEach((entry) => {
    const sound = ipaKey(entry.ipa);
    if (!accepted.includes(sound)) return;
    const spelling = schemeSpelling(entry.spelling);
    const previous = matches.get(sound);
    if (!previous || (!previous.spelling && spelling.complete)) {
      matches.set(sound, {
        ipa: previous?.ipa || entry.ipa,
        spelling: spelling.complete ? spelling.text : '',
        note: entry.note || '',
      });
    }
  });
  if (matches.size !== 1) return null;
  const [sound] = matches.values();
  return {
    point, city, voice, sample, sound, style: 'citation',
  };
}

export function quizExampleSpecs(question, profiles, evidence, voices) {
  const options = question.options.filter(({ key }) => !['mixed', 'unsure'].includes(key));
  const choices = options.map(({ key: optionKey }) => {
    const examples = profiles.filter(({ clues }) => clues[question.key]?.option === optionKey)
      .map((point) => attestedExample(question.key, point, evidence, voices))
      .filter((item) => item?.city || item?.voice)
      .sort((left, right) => Number(left.city) - Number(right.city));
    return { optionKey, examples };
  });
  return choices.every(({ examples }) => examples.length) ? choices : [];
}

export async function synthesizeAttestedExample(example) {
  const { point, sound, sample } = example;
  let result;
  if (point.code === CITY_DIALECT) {
    result = await synthesizeCitySpeech({
      text: sound.ipa, expectedIpa: sound.ipa, style: 'citation', notation: 'ipa', exactIpa: true,
    });
  } else if (example.voice?.dialect_code === point.code) {
    result = await synthesizeAccentSpeech(example.voice, {
      text: sample, expectedIpa: sound.ipa, style: 'citation', notation: 'text',
    });
  }
  if (!/^https?:\/\//iu.test(result?.url)
    || (point.code !== CITY_DIALECT && result.dialect_code !== point.code)
    || ipaKey(result.ipa) !== ipaKey(sound.ipa)) throw new Error('当前例读暂时无法合成');
  return { url: result.url, expiresAt: Date.now() + 1000 * (Number(result.expires_in) || 60) };
}

export function queryCode(input) {
  if (typeof input !== 'string' || input.length > 240) return '';
  try { return decodeURIComponent(input); } catch { return ''; }
}

export function pointName(point) {
  return point ? readingLocation(asDialect(point)) : '';
}

export function initialComparison(catalog, options = {}, primary = null) {
  const points = catalog.dialects;
  const by = (key) => accentByCode(catalog, queryCode(key));
  const town = by(materials.defaultLeft);
  const basin = by(materials.defaultRight);
  const requestedRight = by(options.right);
  const firstChoices = [by(primary?.qualified_code), town, ...points];
  const first = options.left ? by(options.left)
    : firstChoices.find((point) => point && point.code !== requestedRight?.code);
  const second = options.right ? requestedRight
    : [basin, town, ...points].find((p) => p && p.code !== first?.code);
  return [first?.code || '', second?.code !== first?.code ? second?.code || '' : ''];
}

export function comparisonRows(left, right) {
  return compareAccentProfiles(left, right)
    .map((item) => ({
      ...item,
      sample: samples[item.key],
      cells: [left, right].map((point, index) => {
        const clue = index === 0 ? item.left : item.right;
        return {
          label: clue?.label || '暂无可比资料',
          note: clue?.note || missingClueNote(point, item.key),
          basis: { point: '调查记录', slice: '片区常见' }[clue?.basis] || '',
        };
      }),
    }))
    .sort((a, b) => ['different', 'same', 'unknown'].indexOf(a.relation)
      - ['different', 'same', 'unknown'].indexOf(b.relation));
}

// A large slice may include many towns. Give each matching slice the same
// space; never break a linguistic tie using the user's saved home accent.
export function groupedSuggestions(candidates) {
  const groups = new Map();
  candidates.forEach((match) => {
    const key = match.point.slice_key;
    if (!groups.has(key)) {
      groups.set(key, { key, title: match.point.dialect_slice, items: [] });
    }
    groups.get(key).items.push(match);
  });
  return [...groups.values()];
}

export function profileCheck(result, profile, points, answers) {
  if (!profile || !result?.candidates?.length) return '';
  const { qualified_code: code } = profile;
  const recorded = accentByCode({ dialects: points }, code);
  if (!recorded) {
    if (code !== '闽.莆仙' && !code?.startsWith('闽.莆仙.')) return '';
    return points.some((point) => point.code.startsWith(`${code}.`))
      ? '主方言只选到了较大的范围，还不能逐点核对。' : '当前目录里暂无这个主方言点的可比资料。';
  }
  const name = pointName(recorded);
  const exact = result.candidates.some(({ point }) => point.code === recorded.code);
  const different = Object.entries(answers).filter(([key, answer]) => (
    clueLabels[key] && !['mixed', 'unsure'].includes(answer) && recorded.clues?.[key]?.basis === 'point'
    && recorded.clues[key].option !== answer
  )).map(([key]) => clueLabels[key]);
  if (different.length) {
    const prefix = exact ? `主方言「${name}」也在候选中。` : '';
    return `${prefix}对照主方言「${name}」的资料，${different.join('、')}有读法差异。`;
  }
  if (exact) return `主方言「${name}」也在候选中。`;
  return `主方言「${name}」的可比资料还不够，暂时不能判断。`;
}
