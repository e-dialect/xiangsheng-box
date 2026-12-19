import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { wordReadings } from './wordPresentation';

// Adapt entry endpoints to the same sound/meaning model as written forms.
// Resolve clips against the full original entry before merging any readings.
export default function entrySounds(entries, local) {
  const voices = new Map();
  const key = (id, variant) => [id, variant].join('/');
  const rows = entries.flatMap((entry) => {
    const groups = groupEntryPhonetics(entry, {
      recordings: entry.public_recordings || entry.recordings,
    });
    groups.forEach((group) => {
      if (group.variant?.id != null) {
        voices.set(key(entry.id, group.variant.id), group.recordings);
      }
    });
    const pronunciations = (entry.pronunciation_variants || []).map((variant) => ({
      ...variant,
      region: variant.dialect || variant.region || entry.usage_dialect,
      romanization: variant.romanization || variant.pinyin,
    }));
    const senses = entry.senses?.length ? entry.senses : [{}];
    return senses.map((sense) => ({
      ...sense,
      entry_id: entry.id,
      writing: entry.display_writing || entry.writing,
      region: entry.usage_dialect,
      pronunciations,
      recordings: [],
    }));
  });
  return wordReadings(rows, {}, local)
    .filter((sound) => sound.variant || sound.meanings.length)
    .map((sound) => ({
      ...sound,
      matchedRecordings: sound.originals.flatMap(({ id, reading }) => (
        voices.get(key(id, reading)) || []
      )),
    }));
}
