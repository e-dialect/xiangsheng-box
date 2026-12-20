import { readingRoot } from './regionalReadings';
import { canonicalDialectCode } from './dialectTree';
import {
  alignedSyllables, hanCharacters, readingText, schemeSpelling,
} from './pronunciationAlignment';
import { attestedReadingMarks, readingMarks } from './wordRegister';

const clean = (value) => readingText(value).normalize('NFC').replace(/\s+/gu, ' ');
const writingOf = (row) => clean(row.writing || row.entry?.display_writing);
const point = (row) => row.dialect || row.variant?.dialect || row.variant?.region;
const code = (row) => canonicalDialectCode(point(row)?.qualified_code);
const id = (value) => (value == null ? '' : String(value));
const shared = (a = [], b = []) => {
  const keys = new Set(b.map(id).filter(Boolean));
  return a.some((value) => keys.has(id(value)));
};

export function entryRegisterRows(entry, variants = entry.pronunciation_variants || []) {
  const senses = entry.senses || [];
  const concepts = [...(entry.concepts || []), ...senses.flatMap((sense) => sense.concepts || [])];
  const exactConcepts = concepts.filter(({ relation_type: relation }) => relation === 'exact')
    .map(({ id: conceptId }) => conceptId);
  const senseIds = senses.map((sense) => sense.id).filter(Boolean);
  const meaningKeys = [entry.summary, ...senses.map((sense) => sense.gloss)]
    .map((text) => clean(text).replace(/。$/u, ''))
    .filter((text) => text && [...text].length < 200 && !/(?:…|\.\.\.)$/u.test(text));
  return variants.filter(Boolean).map((variant) => ({
    entry,
    variant,
    exactConcepts,
    senseIds,
    meaningKeys,
    writing: entry.display_writing || entry.writing,
    questionable: entry.revision?.questionable,
    readingOnly: entry.reading_only === true,
  }));
}

function related(a, b) {
  const entry = id(a.entry?.id || a.entryId);
  return (entry && entry === id(b.entry?.id || b.entryId))
    || shared(a.senseIds, b.senseIds) || shared(a.exactConcepts, b.exactConcepts)
    || shared(a.meaningKeys, b.meaningKeys);
}

function nested(a, b) {
  const left = code(a);
  const right = code(b);
  if (!left || !right) return shared([point(a)?.id], [point(b)?.id]);
  return left === right || left.startsWith(`${right}.`) || right.startsWith(`${left}.`);
}

function sameBranch(a, b) {
  const left = code(a);
  const right = code(b);
  if (left && right) {
    if (readingRoot(point(a)) !== readingRoot(point(b))) return false;
    return left === right || (left.includes('.')
      && left.split('.').slice(0, 2).join('.') === right.split('.').slice(0, 2).join('.'));
  }
  return shared([point(a)?.id], [point(b)?.id]);
}

function usable(row) {
  const { variant } = row;
  return variant && !row.inferred && !row.questionable && !row.disputed && !row.stratumConflict
    && !variant.inferred && !variant.questionable && !['rejected', 'disputed'].includes(variant.status)
    && !/推导|推测|拟音|待核|未核|跨书异注/u.test(variant.plan_note || '');
}

function sound(writing, variant) {
  const count = hanCharacters(writing).length;
  const ipa = clean(variant.ipa);
  const parts = alignedSyllables(writing, ipa);
  const plan = schemeSpelling(variant.plan_romanization);
  const spelling = plan.complete && count && plan.text.split(' ').length === count ? plan.text : '';
  const base = clean(variant.base_romanization);
  const surface = clean(variant.surface_romanization);
  const distinctSurface = Boolean(base && surface && base !== surface);
  const connected = variant.ipa_context === 'connected' || distinctSurface;
  return {
    ipa: parts.length ? parts.join(' ') : ipa,
    spelling,
    connected,
    surface: connected ? surface : '',
  };
}

function sameSound(left, right) {
  if (left.connected !== right.connected) return false;
  if (left.ipa && right.ipa && left.ipa !== right.ipa) return false;
  if (left.spelling && right.spelling && left.spelling !== right.spelling) return false;
  if (left.connected && left.surface && right.surface && left.surface !== right.surface) {
    return false;
  }
  return Boolean((left.ipa && left.ipa === right.ipa)
    || (!left.connected && left.spelling && left.spelling === right.spelling));
}

function equivalents(item, candidates, knownFamily) {
  const match = ({ row, pronunciation }) => sameBranch(item.row, row)
    && sameSound(item.pronunciation, pronunciation);
  const compatible = candidates.filter(match);
  return compatible.filter((candidate) => {
    const { row } = item;
    const other = candidate.row;
    if (candidate === item || knownFamily || related(row, other)) return true;
    const supplement = Boolean(row.readingOnly) !== Boolean(other.readingOnly);
    if (!supplement || !nested(row, other)) return false;
    // A regional character source with no definition can corroborate one
    // group of attested meanings, never choose between unrelated readings.
    const reference = row.readingOnly ? item : candidate;
    const meanings = (reference === item ? compatible : candidates.filter((lexical) => (
      sameBranch(reference.row, lexical.row)
        && sameSound(reference.pronunciation, lexical.pronunciation)
    ))).filter((lexical) => !lexical.row.readingOnly
      && lexical.row.variant.status === 'reviewed' && nested(reference.row, lexical.row));
    return meanings.every((a, i) => meanings.slice(i + 1).every((b) => (
      related(a.row, b.row)
    )));
  });
}

// Decoration is a separate projection. A borrowed label never becomes
// authority to bind an audio clip, select a different IPA or edit a source row.
export function inheritReadingRegisters(rows, { knownFamily = false } = {}) {
  const byWriting = new Map();
  const prepared = rows.map((row) => {
    const writing = writingOf(row);
    if (!writing || !usable(row)) return null;
    const { variant, stratum } = row;
    const marks = attestedReadingMarks(writing, variant, stratum);
    const verified = (variant.status === 'reviewed' || row.reviewedRegister)
      && row.stratumSource !== 'gloss';
    const item = {
      row, pronunciation: sound(writing, variant), marks, verified,
    };
    const siblings = byWriting.get(writing) || [];
    siblings.push(item);
    byWriting.set(writing, siblings);
    return item;
  });
  return rows.map((row, index) => {
    const item = prepared[index];
    if (!item) return row;
    const writing = writingOf(row);
    const candidates = byWriting.get(writing);
    if (candidates.length < 2) return row;
    const donors = equivalents(item, candidates, knownFamily).filter(({ verified }) => verified);
    const original = readingMarks(writing, row.variant, row.stratum);
    const marks = hanCharacters(writing).map((_, position) => {
      if (item.marks[position]) return item.marks[position];
      const names = new Set(donors.map((donor) => donor.marks[position]).filter(Boolean));
      if (names.size > 1) return '';
      return [...names][0] || original[position] || '';
    });
    if (!marks.some(Boolean) && !row.variant.display_register) return row;
    if (marks.every((mark, i) => mark === (original[i] || ''))) return row;
    return { ...row, variant: { ...row.variant, display_register: { writing, marks } } };
  });
}
