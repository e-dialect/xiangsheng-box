import { alignedSyllables, schemeSpelling } from './pronunciationAlignment';

const clean = (text) => (typeof text === 'string' ? text.trim().normalize('NFC') : '');

// Do not conflate a synonym, a broader gloss, an exclamation or a gloss with
// usage restrictions. A sentence-final full stop is a typesetting difference.
export const glossKey = (text) => clean(text).replace(/。$/u, '').trim();

function readingKind(variant) {
  const label = variant.reading_label || variant.kind;
  if (variant.reading_type === 'literary' || label === '文读') return '文读';
  if (variant.reading_type === 'colloquial' || label === '白读') return '白读';
  return '';
}

function groupRows(rows, identity, make) {
  const groups = new Map();
  rows.forEach((row, index) => {
    const key = JSON.stringify(identity(row, index));
    if (!groups.has(key)) groups.set(key, { key, rows: [], ...make(row) });
    groups.get(key).rows.push(row);
  });
  return [...groups.values()];
}

function ipaLine(row) {
  const { variant = {}, entry } = row;
  const ipa = clean(variant?.ipa);
  if (!ipa) return '';
  // In the Puxian books uppercase Ǿ/Ø marks a zero onset, only at a
  // syllable boundary. Never strip a vowel ø or a glottal stop.
  const value = variant?.plan_version?.startsWith('pxm-')
    ? ipa.replace(/(^|[0-9\s])[ǾØ](?=[^0-9\s])/gu, '$1') : ipa;
  const parts = alignedSyllables(entry.display_writing, value);
  return parts.length ? parts.join(' ') : ipa;
}

function pronunciation(row, index) {
  const variant = row.variant || {};
  const dialect = variant.dialect || variant.region || row.entry.usage_dialect || {};
  const typed = clean(row.reading);
  const plan = variant.plan_version || variant.plan_romanization
    ? schemeSpelling(variant.plan_romanization) : null;
  const reading = plan ? plan.text : typed;
  // Only combine complete readings. Neither an unmarked syllable nor a
  // missing transcription asserts that two attested sounds are identical.
  const distinct = !reading || reading === '本调待核' || (plan && !plan.complete);
  return {
    row,
    kind: readingKind(variant),
    reading,
    ipa: ipaLine(row),
    context: variant.ipa_context || 'original',
    dialect: dialect.qualified_code || dialect.id || dialect.name,
    disputed: variant.status === 'disputed',
    separate: distinct ? [row.entry.id ?? index, variant.id ?? variant.ipa] : null,
  };
}

function sounds(items) {
  return groupRows(
    items.filter((item) => item.ipa),
    (item) => [item.context, item.ipa],
    ({ ipa, context }) => ({ ipa, context }),
  )
    .map((sound) => ({ ...sound, rows: sound.rows.map((item) => item.row) }));
}

function definitions(rows) {
  return groupRows(rows, (row, index) => {
    const gloss = glossKey(row.gloss);
    const unspecified = !gloss || /(?:\.\.\.|…)$/u.test(gloss);
    return [
      gloss, row.meaningScope || '',
      unspecified ? [row.entry.id ?? index, row.sense?.id, row.variant?.id] : null,
    ];
  }, (row) => ({ text: clean(row.gloss) }));
}

// A read-only projection over public records for one spelling and accent.
// Keep every source pointer on its own row. Subgroups must NOT imply that all
// meanings, dialects and recordings can be paired with every pronunciation.
export function mergeAccentReadings(rows) {
  const groups = groupRows(rows.map(pronunciation), (sound) => [
    sound.row.entry.display_writing, sound.dialect, sound.kind, sound.disputed,
    sound.reading, sound.separate,
  ], ({ kind, reading, disputed }) => ({ kind, reading, disputed }));
  return groups.map((group) => {
    const forms = sounds(group.rows);
    const originals = group.rows.map((item) => item.row);
    return {
      ...group,
      rows: originals,
      connected: forms.filter((form) => form.context === 'connected'),
      other: forms.filter((form) => form.context !== 'connected'),
      meanings: definitions(originals),
    };
  });
}
