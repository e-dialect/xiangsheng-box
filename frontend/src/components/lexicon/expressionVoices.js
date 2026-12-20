import {
  expressionRecordings, groupEntryPhonetics, sameRecordingDialect,
} from '@/utils/entryPhoneticGrouper';

// Resolve public expression summaries before a preview narrows the list to
// one dialect, one sense or one variant. Filtering first hides ambiguities.
export default function expressionVoices(rows) {
  const entries = new Map();
  rows.forEach((row) => {
    const id = row.entry_id ?? row.entry?.id;
    if (!id) return;
    const key = String(id);
    if (!entries.has(key)) entries.set(key, { id, senses: [], variants: new Map() });
    const entry = entries.get(key);
    entry.senses.push(row);
    (row.pronunciations || []).forEach((variant) => {
      if (!variant.id) return;
      entry.variants.set(String(variant.id), {
        ...variant, dialect: variant.region || variant.dialect,
      });
    });
  });
  const matches = new Map();
  entries.forEach(({ id, senses, variants }) => {
    const recordings = expressionRecordings(id, senses);
    if (!recordings.length) return;
    groupEntryPhonetics({
      id,
      display_writing: senses[0].writing,
      pronunciation_variants: [...variants.values()],
      senses,
    }, { recordings }).forEach(({ variant, stratumConflict, recordings: clips }) => {
      if (!variant?.dialect || stratumConflict || variant.status === 'disputed'
        || variant.questionable || !clips.length) return;
      matches.set(`${id}:${variant.id}`, { region: variant.dialect, clips });
    });
  });
  return (entryId, variant) => {
    const match = matches.get(`${entryId}:${variant?.id}`);
    if (!match || !sameRecordingDialect(match.region, variant.region || variant.dialect)) return [];
    return match.clips;
  };
}
