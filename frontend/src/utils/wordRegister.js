import { hanCharacters } from './pronunciationAlignment';
import { readingStratumOf } from './entryPhoneticGrouper';

const labels = { literary: '文', colloquial: '白' };

/** A character label is valid only for the published spelling of this exact reading. */
export default function wordRegister(writing, variant, characters = hanCharacters(writing)) {
  const annotation = [variant?.reading_register, variant?.register_annotation]
    .find((value) => Array.isArray(value?.units));
  const units = annotation?.units;
  if (!characters.length || !Array.isArray(units)
      || annotation.writing !== writing || variant.status === 'disputed'
      || units.length !== characters.length || !units.every((unit, index) => (
    unit?.character === characters[index]
        && (unit.stratum === null || Object.prototype.hasOwnProperty.call(labels, unit.stratum))
  ))) return null;
  const strata = units.map((unit) => unit.stratum);
  if (!strata.some(Boolean)) return null;
  const complete = strata.every(Boolean);
  const mixed = new Set(strata.filter(Boolean)).size > 1;
  const stratum = complete && !mixed ? strata[0] : '';
  const marks = strata.map((item) => labels[item] || '');
  return {
    stratum,
    marks,
    label: stratum ? `${labels[stratum]}读` : marks.map((label, index) => (
      label ? `${characters[index]} ${label}读` : ''
    )).filter(Boolean).join(' · '),
    short: stratum ? `${labels[stratum]}读` : marks.map((mark) => mark || '—').join('＋'),
    source: annotation.citation || '',
  };
}

// Use a word-level register only when there is no more specific evidence.
// A missing unit must not inherit its neighbour's register.
export function attestedReadingMarks(
  writing,
  variant,
  stratum = '',
  conflict = false,
  characters = hanCharacters(writing),
) {
  if (!characters.length || conflict || variant?.status === 'disputed') return [];
  const annotation = wordRegister(writing, variant, characters);
  if (annotation) return annotation.marks;
  const kind = readingStratumOf({ stratum }) || readingStratumOf(variant || {});
  const mark = kind === 'both' ? '文白' : labels[kind];
  return mark ? characters.map(() => mark) : [];
}

export function readingMarks(writing, variant, stratum = '', conflict = false, characters = undefined) {
  const inherited = variant?.display_register;
  if (inherited?.writing === writing && !conflict && variant.status !== 'disputed') {
    return inherited.marks;
  }
  return attestedReadingMarks(writing, variant, stratum, conflict, characters);
}
