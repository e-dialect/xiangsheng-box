import {
  alignedSyllables, hanCharacters, pronunciationLayout, readingText, schemeSpelling,
} from './pronunciationAlignment';
import { CITY_DIALECT, cityReference, observedCityIpa } from './cityReading';
import { canonicalDialectCode } from './dialectTree';

const STRATA = new Map([
  ['colloquial', 'colloquial'], ['白', 'colloquial'], ['白读', 'colloquial'],
  ['literary', 'literary'], ['文', 'literary'], ['文读', 'literary'],
  ['sandhi', 'sandhi'], ['连读变调', 'sandhi'],
  ['loan', 'loan'], ['训读', 'loan'],
  ['both', 'both'], ['文白同读', 'both'], ['other', 'other'],
]);
const GLOSS_MARK = /^\s*(?:【(白读?|文读?|文白同读|连读变调|训读)】|\[(白读?|文读?|文白同读|连读变调|训读)\])\s*/u;
const list = (value) => (Array.isArray(value) ? value : []);
const clean = (value) => readingText(value).normalize('NFC');
const keyOf = (value) => (typeof value === 'number' ? String(value) : clean(value));
const stratumOf = (value) => STRATA.get(clean(value).toLowerCase()) || '';

function readingStrata(row) {
  return [row.stratum, row.register, row.reading_type, row.reading_label, row.kind]
    .map(stratumOf).filter(Boolean);
}

export function readingStratumOf(row) {
  return readingStrata(row)[0] || '';
}

function glossMark(gloss) {
  const match = typeof gloss === 'string' && gloss.match(GLOSS_MARK);
  return match ? stratumOf(match[1] || match[2]) : '';
}

export function phoneticSenseGloss(sense, stratum) {
  const { gloss } = sense;
  if (stratum && glossMark(gloss) === stratum) {
    return gloss.replace(GLOSS_MARK, '').trim() || gloss;
  }
  return gloss || '';
}

export function citationSpeechPayload(variant, writing, dialect) {
  if (variant?.status !== 'reviewed' || !variant.plan_version
    || /待核|未核|跨书异注/u.test(variant.plan_note || '')) return null;
  const { text, complete } = schemeSpelling(variant.plan_romanization);
  if (!complete || text.split(' ').length !== hanCharacters(writing).length) return null;
  const expectedIpa = variant.ipa_context === 'citation'
    ? alignedSyllables(writing, variant.ipa).join(' ') : '';
  if (variant.ipa_context === 'citation' && variant.ipa && !expectedIpa) return null;
  const base = {
    dialect, notation: 'pinyin', style: 'citation', text, expectedIpa,
  };
  if (dialect !== CITY_DIALECT) return base;
  const reference = cityReference(variant, writing, text);
  if (!reference) return base;
  if (expectedIpa) return { ...base, reference };
  if (variant.ipa_context !== 'connected') return base;
  const connected = observedCityIpa(writing, variant.ipa);
  if (!connected) return base;
  return {
    dialect,
    notation: 'ipa',
    style: 'citation',
    text: connected,
    expectedIpa: connected,
    reference,
    citationFallback: base,
  };
}

function renderedPronunciation(entry, variant, writing) {
  const displayVariant = entry.planView === false
    ? { ...variant, plan_romanization: '', plan_version: '' } : variant;
  return pronunciationLayout(writing, displayVariant);
}

function pronunciationIds(row) {
  if (row.bound_pronunciation_id != null) return [keyOf(row.bound_pronunciation_id)];
  return [row.pronunciation_id, row.pronunciation_variant_id, row.pronunciation?.id]
    .map(keyOf).filter(Boolean);
}

function pronunciationKeys(row) {
  return [row.pronunciation_key, row.reading_key].map(keyOf).filter(Boolean);
}

function exactReference(row, groups) {
  const ids = pronunciationIds(row);
  const keys = pronunciationKeys(row);
  if (!ids.length && !keys.length) return undefined;
  const matches = groups.filter(({ variant }) => ids.every((id) => id === keyOf(variant.id))
    && keys.every((key) => [variant.key, ...pronunciationKeys(variant)].map(keyOf).includes(key)));
  return matches.length === 1 ? matches[0] : null;
}

function sameDialect(left, right) {
  if (!left || !right) return false;
  const leftId = keyOf(left.id);
  const rightId = keyOf(right.id);
  if (leftId && rightId) return leftId === rightId;
  const code = clean(left.qualified_code);
  return Boolean(code && code === clean(right.qualified_code));
}

export function sameRecordingDialect(left, right) {
  if (!left || !right) return false;
  const ids = [keyOf(left.id), keyOf(right.id)];
  const codes = [left.qualified_code, right.qualified_code].map(canonicalDialectCode);
  if (ids.every(Boolean) && ids[0] !== ids[1]) return false;
  if (codes.every(Boolean) && codes[0] !== codes[1]) return false;
  return ids.every(Boolean) || codes.every(Boolean);
}

export function isPublicWordRecording(recording) {
  if (!recording || !/^[1-9]\d*$/u.test(keyOf(recording.id))
      || ('visibility' in recording && recording.visibility !== true)
      || ('status' in recording && recording.status !== 'published')
      || (recording.recording_type && recording.recording_type !== 'word')
      || (recording.link_role && recording.link_role !== 'primary')
      || ['playable', 'audio_available', 'has_audio'].some((key) => recording[key] === false)) {
    return false;
  }
  // Slim public records omit their media fields. A full record can explicitly
  // report that it has neither a file reference nor a legacy audio source.
  return !('media_id' in recording && 'audio_url' in recording
    && !recording.media_id && ['', 'null'].includes(clean(recording.audio_url)));
}

export function expressionRecordings(entryId, senses) {
  const clips = new Map();
  const conflicting = new Set();
  list(senses).forEach((sense) => list(sense.recordings).forEach((recording) => {
    if (!isPublicWordRecording(recording) || recording.link_role !== 'primary') return;
    if (recording.sense_specific && sense.id == null) return;
    const id = keyOf(recording.id);
    if (!clips.has(id)) clips.set(id, { ...recording, entry_links: [] });
    const clip = clips.get(id);
    const firstPoint = clip.usage_dialect || clip.region;
    const nextPoint = recording.usage_dialect || recording.region;
    if (!sameRecordingDialect(firstPoint, nextPoint)
        || readingStratumOf(clip) !== readingStratumOf(recording)) conflicting.add(id);
    clip.entry_links.push({
      entry_id: entryId,
      sense_id: recording.sense_specific ? sense.id : null,
      role: 'primary',
      status: 'accepted',
      is_current: true,
    });
  }));
  return [...clips.values()].filter(({ id }) => !conflicting.has(keyOf(id)));
}

function romanizations(row) {
  return [row.base_romanization, row.plan_romanization, row.romanization, row.pinyin]
    .map(clean).filter(Boolean);
}

// This is a spelling match, not a transcription or a reconstruction of tones.
// Keep syllable boundaries and diacritics and never use a tone-free search key.
function syllables(romanization) {
  return clean(romanization).toLowerCase().split(/[\s-]+/u).filter(Boolean);
}

function hasSpellingPrefix(writing, row, variant) {
  const characterCount = hanCharacters(writing).length;
  const text = clean(row?.content || row?.text || row?.writing);
  if (!characterCount || !text.startsWith(writing)) return false;
  const attested = romanizations(variant).map(syllables).filter((parts) => (
    parts.length === characterCount && parts.every((part) => /\p{L}/u.test(part) && /[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]$/u.test(part))
  ));
  return romanizations(row).map(syllables).some((parts) => attested.some(
    (prefix) => prefix.every((part, index) => parts[index] === part),
  ));
}

function inferredSenseGroup(sense, groups, writing) {
  const clues = [...list(sense.examples), ...list(sense.compounds)].map((row) => (
    groups.filter(({ variant }) => hasSpellingPrefix(writing, row, variant))
  )).filter((matches) => matches.length);
  if (!clues.length) return null;
  const matches = clues[0].filter((group) => clues.every((rows) => rows.includes(group)));
  return matches.length === 1 ? matches[0] : null;
}

// Project only from one original entry. Keep uncertain glosses out of the
// evidence used by audio, meaning, register and cross-accent matching.
const regionNotes = new Map([
  ['〔莆〕', '莆田'], ['〔莆田〕', '莆田'], ['〔仙〕', '仙游'], ['〔仙游〕', '仙游'], ['〔山里〕', '山里'],
  ['〔新县〕', '新县'], ['〔游洋〕', '游洋'],
]);

export function withinSenseRegion(sense, group, allowUnknown = true) {
  const branch = regionNotes.get(sense.usage_note?.trim());
  if (!branch) return allowUnknown;
  const place = group.dialect || {};
  const path = place.path_names || place.qualified_code?.split('.') || [];
  return (path.includes('莆仙话') || path.includes('莆仙')) && path.includes(branch);
}

function possibleReadings(sense, original, groups) {
  if (sense.bound_pronunciation_id === null) return [];
  // A reference that points outside this result is not a missing reference.
  if (pronunciationIds(sense).length || pronunciationKeys(sense).length) return [];
  const mark = glossMark(sense.gloss);
  return groups.filter((group) => {
    if (group.entryId !== original.entryId || group.writing !== original.writing
      || !group.variant || group.variant.status === 'rejected') return false;
    if (mark && group.stratum && mark !== 'both' && group.stratum !== 'both'
      && mark !== group.stratum) return false;
    return withinSenseRegion(sense, group);
  });
}

export function distributeUnassignedSenses(groups) {
  const result = groups.map((group) => ({ ...group, uncertainSenses: [] }));
  result.forEach((original, i) => {
    if (original.variant) return;
    result[i].senses = original.senses.filter((sense) => {
      const targets = possibleReadings(sense, original, result);
      if (!targets.length) return true;
      targets.forEach((group) => {
        group.uncertainSenses.push({ ...sense, readingUncertain: true });
      });
      return false;
    });
  });
  return result.filter((group) => group.variant || group.senses.length || group.recordings?.length);
}

function registerRows(register, writing) {
  const scoped = register?.[writing];
  if (scoped) {
    return (Array.isArray(scoped) ? scoped : [scoped])
      .map((row) => ({ character: writing, ...row }));
  }
  return Array.isArray(register) ? register : list(register?.rows);
}

function sameRegisterReading(row, variant, writing, dialect) {
  if (clean(row.character) !== writing && clean(row.traditional) !== writing) return false;
  const variantId = keyOf(row.variant_id);
  if (variantId) return variantId === keyOf(variant.id);
  const sourceId = keyOf(row.source_id);
  if (sourceId && sourceId === keyOf(variant.source_id)) return true;
  const rowDialect = row.dialect || { id: row.dialect_id, qualified_code: row.dialect_code };
  const locality = clean(row.locality);
  const samePlace = locality ? locality === clean(variant.locality || dialect?.name)
    : sameDialect(rowDialect, dialect);
  if (!samePlace) return false;
  const spelling = syllables(row.pinyin || row.romanization).join(' ');
  const ipa = clean(row.ipa || row.legacy_ipa);
  if (!spelling && !ipa) return false;
  return (!spelling || romanizations(variant).some((form) => syllables(form).join(' ') === spelling))
    && (!ipa || (variant.ipa_context !== 'connected' && clean(variant.ipa) === ipa));
}

function readingStratum(group, rows) {
  const {
    variant, writing, dialect, senses,
  } = group;
  const stratum = readingStratumOf(variant);
  const material = rows.filter((row) => row && readingStratumOf(row)
    && sameRegisterReading(row, variant, writing, dialect));
  const annotations = new Set(material.map(readingStratumOf));
  if (stratum) {
    return {
      stratum,
      stratumSource: 'variant',
      stratumEvidence: clean(
        variant.stratum_evidence || variant.register_evidence || variant.reading_type_evidence,
      ),
      stratumConflict: [...annotations, ...readingStrata(variant)]
        .some((label) => label !== stratum),
    };
  }

  if (annotations.size > 1) return { stratumConflict: true };
  if (annotations.size === 1) {
    return {
      stratum: readingStratumOf(material[0]),
      stratumSource: 'character-register',
      stratumEvidence: [...new Set(material.map((row) => (
        clean(row.evidence || row.reading_type_evidence)
      )).filter(Boolean))].join(' · '),
    };
  }

  const marks = new Set(senses.filter((sense) => !sense.readingUncertain)
    .map(({ gloss }) => glossMark(gloss)).filter(Boolean));
  if (marks.size > 1) return { stratumConflict: true };
  return marks.size === 1 ? { stratum: [...marks][0], stratumSource: 'gloss' } : {};
}

// Only the clip's own published transcript can support an unreviewed paper
// variant. Matching the word and the dialect alone is insufficient. This is
// evidence for playback and mapping, not a status change or a TTS source.
export function recordedDraft(variant, clip) {
  const claim = clip?.pronunciation;
  if (variant?.status !== 'draft' || claim?.source !== 'legacy_recording'
    || clip.recording_type !== 'word' || !isPublicWordRecording(clip)
    || !sameRecordingDialect(variant.dialect || variant.region, clip.usage_dialect || clip.region)
    || variant.inferred || variant.questionable
    || /推导|推测|拟音|待核|未核/u.test(variant.plan_note || '')) return false;
  const cited = syllables(claim.pinyin).join(' ');
  const ipa = clean(claim.ipa);
  return Boolean(cited || ipa)
    && cited === syllables(variant.base_romanization || variant.romanization).join(' ')
    && ipa === clean(variant.ipa)
    && (!ipa || claim.ipa_context === variant.ipa_context);
}

function recordingGroup(recording, groups, entryId, linkedSenses) {
  if (!isPublicWordRecording(recording)) return null;
  if (new Set(readingStrata(recording)).size > 1) return null;
  const exact = exactReference(recording, groups);
  if (exact === null) return null;
  const links = list(recording.entry_links).filter((row) => row.is_current
    && row.status === 'accepted' && row.role === 'primary'
    && entryId && keyOf(row.entry?.id ?? row.entry_id) === entryId);
  if (!links.length && (!exact || list(recording.entry_links).length)) return null;
  const point = recording.usage_dialect || recording.region || recording.dialect;
  const region = recording.usage_dialect && recording.region;
  if (region && !sameRecordingDialect(point, region)) return null;
  const regional = (exact ? [exact] : groups).filter(({ variant }) => (
    sameRecordingDialect(variant.dialect || variant.region, point)
  ));
  const senseIds = links.map((row) => keyOf(row.sense_id)).filter(Boolean);
  const stratum = readingStratumOf(recording);
  const { ipa, pinyin, ipa_context: context } = recording.pronunciation || {};
  const clipSpelling = syllables(pinyin).join(' ');
  const matches = regional.filter((group) => {
    const { variant } = group;
    const spellings = [...romanizations(variant), clean(variant.surface_romanization)];
    return (!senseIds.length || senseIds.every((id) => linkedSenses.get(id) === group))
      && (!stratum || stratum === group.stratum)
      && (!clean(ipa) || clean(ipa) === clean(variant.ipa))
      && (!context || context === variant.ipa_context)
      && (!clipSpelling || spellings.some((form) => syllables(form).join(' ') === clipSpelling));
  });
  if (matches.length !== 1) return null;
  const [match] = matches;
  const { variant } = match;
  const forms = [variant.ipa, variant.surface_romanization, ...romanizations(variant)];
  // A word-level link can be repeated on every sense in the slim response.
  const oneLink = links.length && new Set(links.map((link) => keyOf(link.sense_id))).size === 1;
  if (match.stratumConflict || variant.inferred || variant.questionable
    || (variant.status && variant.status !== 'reviewed'
      && !(oneLink && recordedDraft(variant, recording)))
    || match.senses.some((sense) => sense.revision?.questionable)
    || !forms.some((form) => /\p{L}/u.test(clean(form)))) return null;
  return match;
}

/**
 * Build one section per returned variant. Keep source objects intact, including relations,
 * example provenance and review status. An unresolved sense belongs to the final section.
 * The optional register is keyed by character or a list of attested reading rows.
 */
export function groupEntryPhonetics(entry, options = {}) {
  if (!entry) return [];
  const { characterRegister, recordings = entry.recordings } = options;
  const entryId = keyOf(entry.id);
  const writing = readingText(entry.display_writing || entry.writing);
  const base = {
    writing, entryId: entry.id, stratum: '', stratumSource: '', stratumEvidence: '', stratumConflict: false,
  };
  const groups = list(entry.pronunciation_variants).filter(Boolean).map((variant, index) => ({
    ...base,
    key: `reading-${entryId}-${variant.id ?? index}`,
    variant,
    dialect: variant.dialect || variant.region || entry.usage_dialect,
    layout: renderedPronunciation(entry, variant, writing),
    senses: [],
    recordings: [],
  }));
  const unassigned = {
    ...base, key: `unassigned-${entryId}`, variant: null, senses: [], recordings: [],
  };
  const linkedSenses = new Map();
  list(entry.senses).filter(Boolean).forEach((sense) => {
    const direct = exactReference(sense, groups);
    let group = direct;
    if (group === undefined) {
      // Explicit null means the sense applies to the whole entry. Only older
      // payloads without this field can use the legacy inferred association.
      if (groups.length === 1) [group] = groups;
      else if (sense.bound_pronunciation_id !== null) {
        group = inferredSenseGroup(sense, groups, writing);
      }
    }
    (group || unassigned).senses.push(sense);
    if (group && !sense.readingUncertain && (direct || groups.length === 1) && sense.id != null) {
      linkedSenses.set(keyOf(sense.id), group);
    }
  });

  const rows = hanCharacters(writing).length === 1 ? registerRows(characterRegister, writing) : [];
  groups.forEach((group) => Object.assign(group, readingStratum(group, rows)));
  list(recordings).forEach((recording) => {
    const group = recordingGroup(recording, groups, entryId, linkedSenses);
    const id = keyOf(recording?.id);
    if (group && !group.recordings.some((row) => id && id === keyOf(row.id))) {
      group.recordings.push(recording);
    }
  });
  return unassigned.senses.length ? [...groups, unassigned] : groups;
}
