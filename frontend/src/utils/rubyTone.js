import {
  alignedSyllables, formatIpa, hanCharacters, readingText,
} from './pronunciationAlignment';
import { alignRuby } from './rubyAligner';
import { readingMarks } from './wordRegister';

// Plan suffixes (1–7) name tone categories. Never convert them into pitch.
function contour(value, ipa) {
  if (/^[1-5]{1,3}$/u.test(readingText(value))) return [...value.trim()].map(Number);
  const numeric = ipa.match(/(?:^|[^0-9])([1-5]{2,3})$/u);
  if (numeric) return [...numeric[1]].map(Number);
  const suffix = ipa.match(/[⁰¹²³⁴⁵⁶⁷⁸⁹˥˦˧˨˩]+$/u)?.[0];
  if (!suffix || !/^(?:[¹²³⁴⁵]{2,3}|[˥˦˧˨˩]{1,3})$/u.test(suffix)) return [];
  return [...suffix].map((symbol) => (' ¹²³⁴⁵'.indexOf(symbol) > 0
    ? ' ¹²³⁴⁵'.indexOf(symbol) : ' ˩˨˧˦˥'.indexOf(symbol)));
}

const strata = new Map([
  ['colloquial', '白'], ['literary', '文'],
  ['文', '文'], ['白', '白'], ['文白', '文白'],
]);

function alternativeMarks(entry, writing, reading) {
  const place = reading.dialect?.id || reading.region?.id;
  if (!place || entry?.display_writing !== writing) return [];
  return (entry.pronunciation_variants || []).filter((other) => (
    other.status === 'reviewed' && !other.questionable && !other.inferred
      && (other.dialect?.id || other.region?.id) === place && other.id !== reading.id
  )).map((other) => readingMarks(writing, other));
}

export function rubyColumns({
  entry, writing, spelling, marks, reading, unaligned, alternate, inferred, semanticLoan,
}) {
  const characters = hanCharacters(writing);
  if (!characters.length || characters.length > 8 || unaligned || inferred || !reading
      || reading.inferred || reading.questionable || reading.status === 'disputed') return [];
  const { syllables } = reading;
  const aligned = Array.isArray(syllables) && syllables.length === characters.length
    && characters.every((char, i) => syllables[i]?.char === char);
  const fallback = alignRuby(writing, spelling, marks);
  const ipa = alignedSyllables(writing, formatIpa(reading.ipa).slice(1, -1));
  const legacy = !reading.plan_version && !reading.plan_romanization;
  const base = legacy ? alignedSyllables(writing, reading.base_romanization) : [];
  const connected = base.length ? alignedSyllables(writing, reading.surface_romanization) : [];
  const alternatives = alternativeMarks(entry, writing, reading);
  const registers = fallback.units.map((unit, i) => (
    unit.stratumMark || (aligned && strata.get(syllables[i].stratum)) || ''
  ));
  const mixed = new Set(registers.filter(Boolean)).size > 1;
  if (!aligned && !fallback.aligned && !ipa.length) return [];
  return characters.map((char, i) => {
    const row = aligned ? syllables[i] : {};
    const original = fallback.aligned ? fallback.units[i].syllable : '';
    const citation = readingText(row.citation_pinyin) || base[i]
      || (!alternate && reading.plan_romanization ? original : '');
    const surface = readingText(row.surface_pinyin) || connected[i] || '';
    const citationIpa = formatIpa(row.citation_ipa).slice(1, -1)
      || (reading.ipa_context === 'citation' && ipa[i]) || '';
    const surfaceIpa = formatIpa(row.surface_ipa).slice(1, -1)
      || (reading.ipa_context === 'connected' && ipa[i]) || '';
    const mark = registers[i];
    // Explicit aligned marks are distinct from an unverified legacy syllable stratum.
    const loan = fallback.units[i]?.stratumMark === '训读'
      || (semanticLoan && characters.length === 1);
    const seal = mixed || alternatives.some((other) => (
      ['白', '文'].includes(other[i]) && other[i] !== mark
    ));
    const registerSeal = seal && ['白', '文'].includes(mark) ? mark : '';
    const toneClass = readingText(row.tone_class);
    return {
      char,
      top: (!alternate && surface) || original || formatIpa(surfaceIpa || citationIpa || ipa[i]),
      citation: [citation, formatIpa(citationIpa)].filter(Boolean).join(' '),
      surface: [surface, formatIpa(surfaceIpa)].filter(Boolean).join(' '),
      citationTone: contour(row.citation_tone, citationIpa),
      surfaceTone: contour(row.surface_tone, surfaceIpa),
      checked: /入声|入$/u.test(toneClass) || /[ptkʔ]([¹²³⁴⁵˥˦˧˨˩0-9]+)?$/u.test(surfaceIpa),
      mark,
      seal: loan ? '训读' : registerSeal,
      toneClass,
      liaison: row.liaison_with_next === true && i < characters.length - 1,
      note: readingText(row.sandhi_note),
      citationClip: row.citation_recording,
    };
  });
}

export function pitchAt(values, ratio) {
  if (!values.length) return null;
  if (values.length === 1 || ratio >= 1) return values[values.length - 1];
  const index = ratio * (values.length - 1);
  const low = Math.floor(index);
  const t = index - low;
  return values[low] + (values[low + 1] - values[low]) * t * t * (3 - 2 * t);
}

export const pitchY = (tone) => 60 - 10 * tone;
export const pitchWidth = (checked) => (checked ? 44 : 80);

// x(t) is linear. The cubic's horizontal tangents give the same smoothstep as pitchAt.
export function pitchPath(values, checked) {
  if (!values.length) return '';
  const points = values.length === 1 ? [values[0], values[0]] : values;
  // Keep two cubic segments for every shape, including flat tones, so SVG
  // can interpolate between regions. Split a single cubic exactly at t=1/2.
  if (points.length === 2) {
    const [a, b] = points.map(pitchY);
    const x = (sixths) => 10 + (pitchWidth(checked) * sixths) / 6;
    return [
      `M10 ${a}`,
      `C${x(1)} ${a} ${x(2)} ${(3 * a + b) / 4} ${x(3)} ${(a + b) / 2}`,
      `C${x(4)} ${(a + 3 * b) / 4} ${x(5)} ${b} ${x(6)} ${b}`,
    ].join(' ');
  }
  const step = pitchWidth(checked) / (points.length - 1);
  const path = [`M10 ${pitchY(points[0])}`];
  points.slice(1).forEach((tone, index) => {
    const x = 10 + index * step;
    const y = pitchY(tone);
    path.push(`C${x + step / 3} ${pitchY(points[index])} ${x + (2 * step) / 3} ${y} ${x + step} ${y}`);
  });
  return path.join(' ');
}
