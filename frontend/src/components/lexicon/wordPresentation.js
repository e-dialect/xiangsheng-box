import { definitions, glossKey, mergeAccentReadings } from '@/utils/lexicalReadings';
import {
  distributeUnassignedSenses, expressionRecordings, groupEntryPhonetics,
  phoneticSenseGloss, readingStratumOf, withinSenseRegion,
} from '@/utils/entryPhoneticGrouper';
import { briefBookGloss, bookSourceLine } from '@/utils/lexiconPresentation';
import { inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import exactMeaning, { hasSourceSense } from '@/utils/senseIdentity';
import wordRegister from '@/utils/wordRegister';
import { schemeSpelling } from '@/utils/pronunciationAlignment';
import { groupExpressions, splitByAccent } from './conceptExpressionGroups';

export function correctedSpelling(revision) {
  if (!revision?.corrected || !revision.corrected_form) return '';
  return revision.initial_form
    ? `初校「${revision.initial_form}」 → 正字「${revision.corrected_form}」`
    : `校作「${revision.corrected_form}」`;
}

function visibleRow(item, sense, variant, indexed) {
  const originalGloss = indexed?.gloss?.text ?? sense.gloss;
  const gloss = phoneticSenseGloss({ gloss: originalGloss }, variant && readingStratumOf(variant));
  const readingOnly = Boolean(sense.reading_only);
  const scope = [readingOnly, glossKey(sense.usage_note), sense.revision];
  const entry = {
    writings: item.writings,
    id: item.id,
    display_writing: item.writing,
    usage_dialect: item.region,
    planView: item.planView,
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

function sourceLine(rows) {
  return bookSourceLine(rows.flatMap(({ sense }) => (sense.sources || []).map((link) => ({
    ...link.source, locator: link.locator,
  }))));
}

function uniqueExamples(items) {
  const examples = new Map();
  items.forEach((item) => {
    const key = JSON.stringify([
      glossKey(item.text || item.content), item.type, item.translation, item.note, item.explain,
      item.romanization, item.pinyin, item.ipa, item.headword_ranges,
    ]);
    const previous = examples.get(key);
    if (!previous) {
      examples.set(key, { ...item });
      return;
    }
    const links = [
      ...(previous.sources || (previous.source ? [previous.source] : [])),
      ...(item.sources || (item.source ? [item.source] : [])),
    ];
    if (links.length) {
      previous.sources = unique(links, (link) => JSON.stringify([
        link?.source?.id, link?.locator, link?.source_sense_number,
      ]));
    }
  });
  return [...examples.values()];
}

function definition(row) {
  const [first] = row.rows;
  const examples = uniqueExamples(
    row.rows.flatMap((item) => item.indexed?.examples || item.sense.examples || [])
      .map((item) => (typeof item === 'string' ? { text: item } : item))
      .filter(Boolean),
  );
  let { text } = row;
  if (first.readingOnly && !first.indexed && text && text.includes('～')) {
    const restored = text.split('～').join(first.entry.display_writing);
    if (!examples.some((item) => glossKey(item.text) === glossKey(restored))) {
      examples.push({ text: restored, original_text: text, type: '字例' });
    }
    text = '';
  }
  return {
    key: row.key,
    entryId: first.entry.id,
    sourceSenseIds: [...new Set(row.rows.map((item) => item.sense.id).filter(Boolean))],
    entries: [...new Set(row.rows.map((item) => item.entry.id))],
    text,
    tokens: text === first.indexed?.gloss?.text ? first.indexed.gloss.tokens || [] : [],
    examples,
    readingOnly: first.readingOnly,
    revision: first.sense.revision,
    concepts: unique(
      row.rows.flatMap((item) => item.sense.concepts || []), (
        (link) => JSON.stringify([link.id, link.relation_type])
      ),
    ),
    compounds: unique(row.rows.flatMap((item) => item.sense.compounds || []), JSON.stringify),
    sourceLine: sourceLine(row.rows),
    note: first.sense.usage_note,
    hint: briefBookGloss(text, first.sense.sources),
  };
}

function displaySound(sound, place) {
  const candidates = unique(sound.rows, (row) => [row.entry.id, row.variant?.id].join('/'));
  const checked = candidates.filter(({ variant, sense }) => variant?.status === 'reviewed'
    && variant.plan_version && schemeSpelling(variant.plan_romanization).complete
    && !sense.revision?.questionable && !/待核|未核|推导|推测|拟音/u.test(variant.plan_note || ''));
  // Keep the annotation bound to its own spelling, reading and source.
  const sample = checked.find(({ entry, variant }) => wordRegister(entry.display_writing, variant))
    || checked[0];
  // Prefer the reviewed transcription over an older, unreviewed record for
  // the same sound. Never move audio or examples between the source records.
  const first = sample || candidates.find(({ variant }) => variant?.status === 'reviewed')
    || candidates[0];
  const points = [first, ...candidates.filter((item) => item !== first)];
  const records = points.map(({ entry, variant }) => ({
    id: entry.id,
    reading: variant?.id,
    writing: entry.display_writing,
    writings: entry.writings,
    key: [entry.id, variant?.id].join('-'),
    variant,
    title: sourceLine(sound.rows.filter((row) => row.entry.id === entry.id
      && row.variant?.id === variant?.id)),
  }));
  const originals = records.map((original, index) => {
    const matches = records.filter((row) => row.title === original.title);
    if (!original.title || matches.length === 1) return original;
    const gloss = sound.rows.find((row) => row.entry.id === original.id)?.gloss;
    const hint = briefBookGloss(gloss);
    return { ...original, title: [original.title, hint || `记录 ${index + 1}`].join(' · ') };
  });
  const actualMeanings = sound.meanings.filter(({ rows }) => (
    rows.some(({ sense }) => sense.id != null)
  ));
  // Long unsplit dictionary passages with in-line examples stay accessible,
  // after the short definitions. Keep the same numbering for attached audio.
  const fullPassage = (item) => /[|△①②]/u.test(item.text) || /[：:].*～/u.test(item.text);
  actualMeanings.sort((a, b) => Number(fullPassage(a)) - Number(fullPassage(b)));
  const meanings = actualMeanings.map((item, index) => ({
    ...definition(item),
    supplementary: index > 0 && fullPassage(item) && !fullPassage(actualMeanings[0]),
  }));
  const stratumConflict = sound.rows.some((row) => row.stratumConflict);
  // Only project ambiguous senses after sounds and their evidence are fixed.
  // An independently attested identical gloss takes precedence on this sound.
  const attested = new Set(actualMeanings.map(({ key }) => key));
  const candidatesForDisplay = definitions(unique(
    sound.rows.flatMap((row) => row.possibleMeanings),
    (row) => JSON.stringify([row.entry.id, row.sense.id]),
  )).filter(({ key }) => !attested.has(key));
  const recordings = new Map();
  (stratumConflict ? [] : sound.meanings).forEach((meaning) => {
    const index = actualMeanings.indexOf(meaning);
    const { rows } = meaning;
    rows.forEach(({ sense, matchedRecordings }) => {
      matchedRecordings.forEach(({ entry_links: links, ...voice }) => {
        if (!links.some(({ sense_id: id }) => !id || String(id) === String(sense.id))) return;
        const specific = links.every(({ sense_id: id }) => Boolean(id));
        if (!recordings.has(voice.id)) {
          recordings.set(voice.id, { ...voice, sense_specific: specific, senses: [] });
        }
        const recording = recordings.get(voice.id);
        recording.sense_specific = recording.sense_specific && specific;
        if (index !== -1 && meanings.length > 1 && !recording.senses.includes(index + 1)) {
          recording.senses.push(index + 1);
        }
      });
    });
  });
  const contexts = { connected: '实际连读', citation: '单读', original: '原记' };
  return {
    key: JSON.stringify([place.key, sound.key]),
    meaningId: first.meaningId,
    point: first.entry.usage_dialect?.id,
    dialect: place.dialect,
    accentPriority: place.priority,
    writing: first.entry.display_writing,
    questionable: meanings.some((item) => item.revision?.questionable),
    stratumConflict,
    senseIds: [...new Set(sound.rows.map((row) => row.sense.id).filter(Boolean))],
    exactConcepts: first.meaningId ? [first.meaningId] : [],
    planView: first.entry.planView,
    region: place.label,
    kind: sound.kind,
    disputed: sound.disputed,
    reading: sample?.reading || sound.reading,
    variant: first.variant,
    entry: first.entry,
    sample: sample?.variant,
    originals,
    meanings: [
      ...meanings,
      ...candidatesForDisplay.map((item) => ({ ...definition(item), readingUncertain: true })),
    ],
    recordings: [...recordings.values()],
    forms: [...sound.connected, ...sound.other].map(({
      key, ipa, context, rows,
    }) => ({
      key,
      ipa,
      label: contexts[context] || '原记',
      // Retain the association when only a subset of recordings of this
      // headword attests a particular connected sound.
      meanings: meanings.length > 1 ? actualMeanings.map((meaning, index) => (
        meaning.rows.some((row) => rows.includes(row)) ? index + 1 : null
      )).filter(Boolean) : [],
    })),
    variants: points.map(({ variant }) => variant).filter(Boolean),
    // A correspondence belongs to one identified, attested sound. It never
    // moves with a guessed meaning, an example, or a projected pronunciation.
    correspondences: sound.rows.flatMap(({ sense, variant }) => {
      const link = sense.reading_correspondence;
      return variant?.status === 'reviewed' && link?.variant_id > 0
        && link.variant_id === variant.id && !sense.revision?.questionable
        && !variant.inferred && !/待核|未核|推导|推测|拟音/u.test(variant.plan_note || '')
        ? [link] : [];
    }),
    readingOnly: sound.rows.every((row) => row.readingOnly),
  };
}

function commonSenseTargets(sense, variants) {
  if (sense.pronunciation_id || sense.pronunciation_variant_id || sense.pronunciation?.id
    || sense.pronunciation_key || sense.reading_key || sense.reading_only) return [];
  const note = sense.usage_note?.trim();
  if (!note) return variants;
  return variants.filter((group) => withinSenseRegion(sense, group, false));
}

function entryGroup(entry, indexedSenses) {
  const groups = groupEntryPhonetics({
    id: entry.id,
    display_writing: entry.writing,
    usage_dialect: entry.region,
    pronunciation_variants: entry.pronunciations.map((variant) => ({
      ...variant, dialect: variant.region || variant.dialect,
    })),
    senses: entry.senses.map((sense) => ({
      ...sense, examples: indexedSenses[sense.id]?.examples || sense.examples,
    })),
  }, { recordings: expressionRecordings(entry.id, entry.senses) });
  // An entry may supply one regional rendering per accent and one shared
  // definition. This is display-only and never assigns a recording or a new
  // sense relationship. Multiple readings at one point remain ambiguous.
  const unassigned = groups.find((item) => !item.variant);
  const variants = groups.filter((item) => item.variant);
  if (!unassigned || variants.length < 2 || variants.some((item) => (
    !item.dialect?.id || item.stratumConflict || item.variant.status === 'disputed'
      || item.stratum !== variants[0].stratum
  )) || new Set(variants.map((group) => group.dialect.id)).size !== variants.length) {
    return distributeUnassignedSenses(groups);
  }
  unassigned.senses = unassigned.senses.filter((sense) => {
    const applicable = commonSenseTargets(sense, variants);
    applicable.forEach((group) => group.senses.push(sense));
    return !applicable.length;
  });
  return distributeUnassignedSenses(groups);
}

function samePlace(left, right) {
  return left?.id != null && right?.id != null ? left.id === right.id
    : Boolean(left?.qualified_code && left.qualified_code === right?.qualified_code);
}

// Resolve recordings on each original entry before identical sounds merge.
export function wordReadings(expressions, indexedSenses, preferred, { bySense = false } = {}) {
  const entries = groupExpressions(expressions, preferred);
  const places = splitByAccent(entries, false, preferred);
  const byEntry = new Map(entries.map((entry) => [entry.id, {
    region: entry.region, groups: entryGroup(entry, indexedSenses),
  }]));
  const homePlaces = new Map();
  places.forEach((place) => place.items.forEach((item) => {
    const home = byEntry.get(item.id).region;
    if (!homePlaces.has(item.id) || samePlace(item.region, home)) homePlaces.set(item.id, place);
  }));
  const rows = places.flatMap((place) => (
    place.items.flatMap((item) => {
      const variants = new Map(item.pronunciations.map((variant) => [variant.id, variant]));
      return byEntry.get(item.id).groups.flatMap((group) => {
        const variant = group.variant ? variants.get(group.variant.id) : null;
        if (group.variant ? !variant : homePlaces.get(item.id) !== place) return [];
        const senses = group.senses.length ? group.senses : [{}];
        const annotated = variant && group.stratum
          ? { ...variant, stratum: group.stratum } : variant;
        return senses.map((sense) => ({
          ...visibleRow(item, sense, annotated, indexedSenses[sense.id]),
          // Candidates travel beside the evidence. A provisional meaning must not
          // drive grouping, shared IDs, word registers, synthesis or audio binding.
          possibleMeanings: (group.uncertainSenses || []).map((candidate) => (
            visibleRow(item, candidate, null, indexedSenses[candidate.id])
          )),
          placeKey: place.key,
          meaningId: exactMeaning(sense),
          // Split before collating same-place homophones. Keep unlinked senses
          // apart on the detail page, including two meanings on one variant.
          meaningScopeId: exactMeaning(sense) || (bySense && sense.id && !sense.reading_only
            ? `sense:${sense.id}` : null),
          senseIds: group.senses.map(({ id }) => id).filter(Boolean),
          exactConcepts: group.senses.flatMap((row) => (row.concepts || [])
            .filter(({ relation_type: relation }) => relation === 'exact').map(({ id }) => id)),
          meaningKeys: group.senses.map(({ gloss }) => glossKey(gloss)).filter(Boolean),
          questionable: group.senses.some(({ revision }) => revision?.questionable),
          stratumSource: group.stratumSource,
          stratumConflict: group.stratumConflict,
          matchedRecordings: group.recordings,
        }));
      });
    })
  ));
  const byPlace = new Map();
  inheritReadingRegisters(rows).forEach((row) => {
    if (!byPlace.has(row.placeKey)) byPlace.set(row.placeKey, []);
    byPlace.get(row.placeKey).push(row);
  });
  const sounds = places.flatMap((place) => {
    const evidence = byPlace.get(place.key) || [];
    return mergeAccentReadings(evidence, { exactSound: true })
      .map((sound) => displaySound(sound, place));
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
  if (preferred.sense) {
    const match = sounds.find((sound) => hasSourceSense(sound, preferred.sense)
      && sound.originals.some((row) => (
        (!preferred.reading || Number(row.reading) === preferred.reading)
        && (!preferred.entry || Number(row.id) === preferred.entry)
      )));
    if (match) return match;
  }
  if (preferred.reading) {
    const matched = sounds.find((sound) => sound.originals.some((row) => (
      Number(row.reading) === preferred.reading
      && (!preferred.entry || Number(row.id) === preferred.entry)
    )));
    if (matched) return matched;
  }
  if (preferred.entry) {
    if (preferred.point || preferred.dialect) {
      const sound = sounds.find((item) => (Number(item.point) === preferred.point
        || item.dialect?.qualified_code === preferred.dialect)
        && item.originals.some((row) => Number(row.id) === preferred.entry));
      if (sound) return sound;
    }
    const named = sounds.find((sound) => sound.originals.some(
      (row) => Number(row.id) === preferred.entry,
    ));
    if (named) return named;
  }
  return sounds.find((sound) => (
    (preferred.point && Number(sound.point) === preferred.point)
    || (preferred.dialect && sound.dialect?.qualified_code === preferred.dialect)
  )) || sounds[0] || null;
}
