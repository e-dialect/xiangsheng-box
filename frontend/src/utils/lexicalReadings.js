import { alignedSyllables, schemeSpelling } from './pronunciationAlignment';
import { groupEntryPhonetics, readingStratumOf } from './entryPhoneticGrouper';

const clean = (text) => (typeof text === 'string' ? text.trim().normalize('NFC') : '');

// Do not conflate a synonym, a broader gloss, an exclamation or a gloss with
// usage restrictions. A sentence-final full stop is a typesetting difference.
export const glossKey = (text) => clean(text).replace(/。$/u, '').trim();

function readingKind(variant) {
  if (variant.stratum) return variant.stratum;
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

// Use attested sound as the identity of a public reading. A connected form
// needs its own context and cannot prove an unattested citation reading.
export function sameReadingKey(row, index = 0) {
  const sound = pronunciation(row, index);
  const { entry, variant } = row;
  const region = variant?.dialect || variant?.region || entry.usage_dialect;
  const dialect = region?.qualified_code || (region?.id != null && String(region.id));
  const kind = variant ? readingStratumOf(variant) : '';
  const marker = [entry.id ?? index, variant?.id ?? null];
  const base = clean(variant?.base_romanization);
  const surface = clean(variant?.surface_romanization);
  const connectedSpelling = base && surface && base !== surface ? surface : null;
  let evidence = ['separate', ...marker];
  if (dialect && !sound.disputed) {
    if (sound.ipa) {
      evidence = ['ipa', sound.context, sound.ipa];
      if (sound.context === 'connected') evidence.push(sound.separate ? null : sound.reading);
    } else if (!sound.separate && sound.reading.split(/[\s-]+/u).every((item) => (
      /\p{L}/u.test(item) && /[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]$/u.test(item)
    ))) {
      evidence = ['spelling', sound.reading, variant?.plan_version || ''];
    }
  }
  return [
    clean(entry.display_writing), dialect || null, kind, evidence,
    sound.context === 'connected' && sound.ipa ? null : connectedSpelling,
  ];
}

// One public card can represent several books. Resolve the recordings on
// each original entry before grouping so an ambiguous recording stays unassigned.
export function compactReadings(entries) {
  const found = new Map();
  entries.forEach((entry) => {
    groupEntryPhonetics(entry, {
      recordings: entry.public_recordings || entry.recordings,
    }).forEach((group) => {
      if (!group.variant) return;
      const variant = group.stratum ? { ...group.variant, stratum: group.stratum } : group.variant;
      const reading = variant.base_romanization || variant.romanization || variant.pinyin
        || variant.surface_romanization;
      const key = JSON.stringify(sameReadingKey({ entry, variant, reading }));
      const previous = found.get(key);
      if (!previous) {
        found.set(key, { ...group, senses: group.senses.slice(0, 1) });
      } else {
        if (!previous.senses.length) previous.senses = group.senses.slice(0, 1);
        group.recordings.forEach((voice) => {
          if (!previous.recordings.some((row) => row.id === voice.id)) {
            previous.recordings.push(voice);
          }
        });
      }
    });
  });
  return [...found.values()];
}

function sounds(items) {
  return groupRows(
    items.filter((item) => item.ipa),
    (item) => [item.context, item.ipa],
    ({ ipa, context }) => ({ ipa, context }),
  )
    .map((sound) => ({ ...sound, rows: sound.rows.map((item) => item.row) }));
}

export function definitions(rows) {
  return groupRows(rows, (row, index) => {
    const gloss = glossKey(row.gloss);
    const indexedExamples = row.readingOnly && !gloss && row.indexed?.examples?.length;
    const unspecified = (!gloss && !indexedExamples) || /(?:\.\.\.|…)$/u.test(gloss);
    return [
      gloss, row.meaningScope || '',
      unspecified ? [row.entry.id ?? index, row.sense?.id, row.variant?.id] : null,
    ];
  }, (row) => ({ text: clean(row.gloss) }));
}

// A read-only projection over public records for one spelling and accent.
// Keep every source pointer on its own row. Subgroups must NOT imply that all
// meanings, dialects and recordings can be paired with every pronunciation.
export function mergeAccentReadings(rows, { exactSound = false } = {}) {
  const groups = groupRows(rows.map(pronunciation), (sound, index) => (
    exactSound ? [sound.row.meaningScopeId, ...sameReadingKey(sound.row, index)] : [
      sound.row.entry.display_writing, sound.dialect, sound.kind, sound.disputed,
      sound.reading, sound.separate,
    ]
  ), ({ kind, reading, disputed }) => ({ kind, reading, disputed }));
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
