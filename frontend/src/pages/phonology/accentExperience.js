import materials from 'station-materials.json';
import { canonicalDialectCode, readingLocation } from '@/utils/dialectTree';
import { inZone, isZone, taxonomyFor } from '@/utils/puxianTaxonomy';
import { legacyIpaKey, schemeSpelling } from '@/utils/pronunciationAlignment';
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

export function attestedExample(key, point, evidence, voices) {
  const sample = samples[key];
  const clue = point?.clues?.[key];
  if (clue?.basis !== 'point') return null;
  const { option } = clue;
  const accepted = exampleForms[key]?.[option]?.map(legacyIpaKey);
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
    const sound = legacyIpaKey(entry.ipa);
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
    || legacyIpaKey(result.ipa) !== legacyIpaKey(sound.ipa)) throw new Error('当前例读暂时无法合成');
  return { url: result.url, expiresAt: Date.now() + 1000 * (Number(result.expires_in) || 60) };
}

export function queryCode(input) {
  if (typeof input !== 'string' || input.length > 240) return '';
  try { return decodeURIComponent(input); } catch { return ''; }
}

export function pointName(point) {
  if (!point) return '';
  const code = canonicalDialectCode(point.code || point.qualified_code);
  if (code.startsWith('闽.莆仙.') && !isZone(code)) {
    return code.split('.').slice(2).join(' · ');
  }
  return readingLocation(asDialect(point) || { qualified_code: code });
}

export function microzoneName(point) {
  const name = taxonomyFor(point)?.micro_2char;
  return name ? `${name}微片` : '';
}

export function subzoneName(point) {
  const { macro_2char: macro, sub_2char: sub } = taxonomyFor(point) || {};
  return [macro, sub].filter(Boolean).join(' · ');
}

export function zoneName(zone) {
  const tag = taxonomyFor(zone);
  if (!tag) return '';
  if (tag.micro_2char) return `${tag.micro_2char}微片`;
  return tag.sub_2char ? `${tag.sub_2char}小片` : `${tag.macro_2char}大片`;
}

export function accentPointLabel(point) {
  return [microzoneName(point), pointName(point)].filter(Boolean).join(' · ');
}

export function initialComparison(catalog, options = {}, primary = null) {
  const points = catalog.dialects;
  const by = (key) => accentByCode(catalog, queryCode(key));
  const town = by(materials.defaultLeft);
  const basin = by(materials.defaultRight);
  const requestedRight = by(options.right);
  const firstChoices = [by(primary?.qualified_code), town, ...points];
  const first = options.left ? by(options.left) : !isZone(primary)
    && firstChoices.find((point) => point && point.code !== requestedRight?.code);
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

// Group the actual matching points. A microzone can contain other places,
// but their written or recorded pronunciations are independent evidence.
export function groupedSuggestions(candidates) {
  const groups = new Map();
  candidates.forEach((match) => {
    const { point } = match;
    const { micro_code: microCode } = taxonomyFor(point) || {};
    const microzone = microzoneName(point);
    const key = (microzone && microCode) || point.slice_key || point.code;
    if (!groups.has(key)) {
      const title = microzone || point.dialect_slice || pointName(point);
      groups.set(key, { key, title, items: [] });
    }
    groups.get(key).items.push(match);
  });
  return [...groups.values()];
}

export function profileCheck(result, profile, points, answers) {
  if (!profile || !result?.candidates?.length) return '';
  const { qualified_code: code } = profile;
  if (isZone(profile)) {
    const name = zoneName(profile);
    const eligible = new Set(points.filter((point) => inZone(point, profile))
      .map(({ code: id }) => id));
    if (!eligible.size) return `${name}暂无可核对的口音点。`;
    const matches = result.candidates.filter(({ point }) => eligible.has(point.code));
    return matches.length
      ? `${name}内有 ${matches.length} 个实际口音点也在候选中。`
      : `这次候选没有落在${name}已有资料的口音点。`;
  }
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
