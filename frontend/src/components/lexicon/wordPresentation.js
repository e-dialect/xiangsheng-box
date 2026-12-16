import { glossKey, mergeAccentReadings } from '@/utils/lexicalReadings';
import { briefBookGloss, bookSourceLine } from '@/utils/lexiconPresentation';
import { schemeSpelling } from '@/utils/pronunciationAlignment';
import { groupExpressions, splitByAccent } from './conceptExpressionGroups';

function visibleRow(item, sense, variant, indexed) {
  const gloss = indexed?.gloss?.text || sense.gloss || '';
  const concepts = (sense.concepts || []).map((link) => [link.id, link.relation_type]);
  const readingOnly = Boolean(sense.reading_only);
  const scope = [readingOnly, sense.usage_note || '', concepts, sense.relations];
  const entry = {
    id: item.id, display_writing: item.writing, usage_dialect: item.region, planView: item.planView,
  };
  const reading = item.planView
    ? schemeSpelling(variant?.plan_romanization).text
    : variant?.base_romanization || variant?.romanization || variant?.surface_romanization || '';
  return {
    entry,
    sense,
    indexed,
    variant,
    reading,
    gloss,
    readingOnly,
    meaningScope: JSON.stringify(scope),
  };
}

function unique(items, key) {
  const seen = new Map();
  items.forEach((item) => {
    const id = key(item);
    if (!seen.has(id)) seen.set(id, item);
  });
  return [...seen.values()];
}

function definition(row) {
  const [first] = row.rows;
  const examples = unique(
    row.rows.flatMap((item) => item.indexed?.examples || []),
    (x) => JSON.stringify([
      glossKey(x.text || x.content), x.type, x.translation, x.note, x.explain,
    ]),
  );
  let { text } = row;
  if (first.readingOnly && text && text.includes('～')) {
    const restored = text.split('～').join(first.entry.display_writing);
    if (!examples.some((item) => glossKey(item.text) === glossKey(restored))) {
      examples.push({ text: restored, original_text: text, type: '字例' });
    }
    text = '';
  }
  return {
    key: row.key,
    entryId: first.entry.id,
    entries: row.rows.map((item) => item.entry.id),
    text,
    tokens: first.indexed?.gloss?.tokens || [],
    examples,
    readingOnly: first.readingOnly,
    concepts: first.sense.concepts || [],
    note: first.sense.usage_note,
    hint: briefBookGloss(text, first.sense.sources),
  };
}

function displaySound(sound, place) {
  const first = sound.rows[0];
  const points = unique(sound.rows, (row) => [row.entry.id, row.variant?.id].join('/'));
  const sample = points.find(({ variant }) => variant?.status === 'reviewed'
    && variant.plan_version && !/待核|未核/u.test(variant.plan_note || ''));
  const originals = points.map(({ entry, variant, sense }) => ({
    id: entry.id,
    reading: variant?.id,
    key: [entry.id, variant?.id].join('-'),
    variant,
    title: bookSourceLine(sense.sources?.map((link) => ({
      ...link.source, locator: link.locator,
    }))),
  }));
  const meanings = sound.meanings.map(definition);
  const placeRecordingIds = new Set(place.recordings.map(({ id }) => id));
  const recordings = new Map();
  sound.meanings.forEach(({ rows }, index) => {
    rows.forEach(({ sense }) => {
      (sense.recordings || []).forEach((voice) => {
        if (!placeRecordingIds.has(voice.id)) return;
        if (!recordings.has(voice.id)) recordings.set(voice.id, { ...voice, senses: [] });
        const recording = recordings.get(voice.id);
        recording.sense_specific = recording.sense_specific && voice.sense_specific;
        if (meanings.length > 1 && !recording.senses.includes(index + 1)) {
          recording.senses.push(index + 1);
        }
      });
    });
  });
  const contexts = { connected: '实际连读', citation: '单读', original: '原记' };
  return {
    key: JSON.stringify([place.key, sound.key]),
    point: first.entry.usage_dialect?.id,
    dialect: place.dialect,
    accentPriority: place.priority,
    planView: first.entry.planView,
    region: place.label,
    kind: sound.kind,
    disputed: sound.disputed,
    reading: sound.reading,
    variant: first.variant,
    entry: first.entry,
    sample: sample?.variant,
    originals,
    meanings,
    recordings: [...recordings.values()],
    forms: [...sound.connected, ...sound.other].map(({
      key, ipa, context, rows,
    }) => ({
      key,
      ipa,
      label: contexts[context] || '原记',
      // Retain the association when only a subset of recordings of this
      // headword attests a particular connected sound.
      meanings: meanings.length > 1 ? sound.meanings.map((meaning, index) => (
        meaning.rows.some((row) => rows.includes(row)) ? index + 1 : null
      )).filter(Boolean) : [],
    })),
    variants: points.map(({ variant }) => variant).filter(Boolean),
    readingOnly: sound.rows.every((row) => row.readingOnly),
  };
}

// Readings are grouped only within an accent. A contact recording with no
// attested spelling remains a separate listening opportunity at that point.
export function wordReadings(expressions, indexedSenses, preferred) {
  const entries = groupExpressions(expressions, preferred);
  const places = splitByAccent(entries, true, preferred);
  const sounds = places.flatMap((place) => {
    const evidence = place.items.flatMap((item) => {
      const variants = item.pronunciations.length ? item.pronunciations : [null];
      return variants.flatMap((variant) => item.senses.map((sense) => (
        visibleRow(item, sense, variant, indexedSenses[sense.id])
      )));
    });
    return mergeAccentReadings(evidence).map((sound) => displaySound(sound, place));
  });
  // Keeping single-character readings separately avoids treating a paper
  // transcription as proof of meaning. Order remains stable within each group.
  return sounds.sort((left, right) => right.accentPriority - left.accentPriority
    || Number(left.readingOnly) - Number(right.readingOnly));
}

export function chooseSound(sounds, preferred = {}) {
  if (preferred.key) {
    const same = sounds.find((sound) => sound.key === preferred.key);
    if (same) return same;
  }
  if (preferred.reading) {
    const matched = sounds.find((sound) => sound.originals.some((row) => (
      row.reading === preferred.reading && (!preferred.entry || Number(row.id) === preferred.entry)
    )));
    if (matched) return matched;
  }
  if (preferred.entry) {
    if (preferred.point) {
      const sound = sounds.find((item) => item.point === preferred.point
        && item.originals.some((row) => Number(row.id) === preferred.entry));
      if (sound) return sound;
    }
    const named = sounds.find((sound) => sound.originals.some(
      (row) => Number(row.id) === preferred.entry,
    ));
    if (named) return named;
  }
  return sounds[0] || null;
}
