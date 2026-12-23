import wordRegister from '@/utils/wordRegister';
import { readingLocation } from '@/utils/dialectTree';
import { zoneOrder, zonePath } from '@/utils/puxianTaxonomy';
import { readingPlace } from '@/utils/readingContext';
import { atlasPointId } from '@/utils/dialectAtlas';
import { sameReadingKey } from '@/utils/lexicalReadings';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { hanCharacters, pronunciationSummary, schemeSpelling } from '@/utils/pronunciationAlignment';
import { selectionPriority } from '@/utils/regionalReadings';
import { readingFamilies } from '@/utils/readingFamilies';
import { accentRank } from '@/utils/readingPreference';
import { sameRecordingDialect } from '@/utils/entryPhoneticGrouper';
import expressionVoices from './expressionVoices';

function attestedForms(items, primary) {
  // Keep Unicode compatibility characters and variation selectors intact.
  const texts = items.flatMap((item) => [item.writing, ...(item.writings || [])]);
  return [...new Set(texts.filter((text) => typeof text === 'string' && text && text !== primary))]
    .sort((a, b) => Number(a.includes('□')) - Number(b.includes('□')));
}

export function groupExpressions(expressions, local) {
  const entries = new Map();
  expressions.forEach((row) => {
    if (!row.entry_id) return;
    const id = String(row.entry_id);
    if (!entries.has(id)) {
      entries.set(id, {
        id,
        writing: row.writing,
        canonical_entry_id: row.canonical_entry_id,
        region: row.region,
        pronunciations: new Map(),
        writings: new Set(),
        senses: new Map(),
        recordings: new Map(),
      });
    }
    const group = entries.get(id);
    attestedForms([row], group.writing).forEach((text) => group.writings.add(text));
    (row.pronunciations || []).forEach((item) => {
      if (item.plan_romanization || item.plan_version || item.romanization
        || item.base_romanization || item.surface_romanization || item.ipa) {
        group.pronunciations.set(item.id ?? JSON.stringify(item), item);
      }
    });
    if (!group.senses.has(row.id)) group.senses.set(row.id, { ...row, relations: [] });
    const { relations } = group.senses.get(row.id);
    if (row.relation_label && !relations.includes(row.relation_label)) {
      relations.push(row.relation_label);
    }

    (row.recordings || []).forEach((recording) => {
      if (!group.recordings.has(recording.id)) {
        group.recordings.set(recording.id, { ...recording, senses: new Set() });
      }
      const item = group.recordings.get(recording.id);
      if (recording.sense_specific) item.senses.add(row.sense_number);
      else item.sense_specific = false;
    });
  });
  const rank = (x) => accentRank(x.region, local);
  const preferredFirst = (a, b) => rank(b) - rank(a);
  return [...entries.values()].map((group) => {
    const senses = [...group.senses.values()];
    const alternateWritings = attestedForms([group], group.writing);
    const readings = [...group.pronunciations.values()].sort(preferredFirst);
    const recordings = [...group.recordings.values()].map((recording) => ({
      ...recording, senses: [...recording.senses],
    })).sort(preferredFirst);
    return {
      ...group,
      senses,
      alternateWritings,
      writings: [group.writing, ...alternateWritings],
      recordings,
      pronunciations: readings,
      priority: Math.max(rank(group), rank(readings[0] || {}), rank(recordings[0] || {})),
    };
  }).sort((a, b) => b.priority - a.priority);
}

function withPreview(item) {
  const glosses = item.senses.map((row) => briefBookGloss(row.gloss, row.sources));
  const gloss = [...new Set(glosses.filter(Boolean))].join('  ');
  const first = item.pronunciations[0];
  const preview = { pronunciation_variants: first ? [first] : [] };
  const planView = item.pronunciations.some((row) => row.plan_version || row.plan_romanization);
  let spelling = '';
  if (planView && first) {
    const plan = schemeSpelling(first.plan_romanization);
    const chars = hanCharacters(item.writing).length;
    const aligned = plan.text && (!chars || plan.text.split(' ').length === chars);
    spelling = aligned ? plan.text : '本调待核';
  } else if (first) {
    spelling = pronunciationSummary(item.writing, first) || first.romanization || '';
  }
  const documented = item.senses.some((sense) => sense.sources?.some(
    (record) => record.source?.source !== 'hinghwa-legacy',
  ));
  const priority = Number(Boolean(spelling && spelling !== '本调待核')) * 4
    + Number(documented) + Number(Boolean(gloss)) * 2
    + Number(schemeSpelling(first?.plan_romanization).complete) * 4;
  return {
    ...item, preview, planView, spelling, gloss, priority,
  };
}

export function splitByAccent(groups, showRecordings, local) {
  // Use spoken accents, never recording addresses. One entry can have readings
  // at two points. Keep its ID, and give each panel independent disclosure state.
  const places = new Map();
  groups.forEach((group) => {
    const items = new Map();
    function bucket(region) {
      const dialect = region || group.region;
      const label = readingLocation(dialect);
      const key = dialect?.qualified_code || dialect?.id || label;
      if (!places.has(key)) {
        const branch = label.split(' · ')[0];
        const order = zoneOrder.indexOf(zonePath(dialect)[0]);
        places.set(key, {
          key: String(dialect?.id || `a${places.size}`),
          label,
          dialect,
          items: [],
          priority: accentRank(dialect, local),
          branch: order < 0 ? zoneOrder.length : order,
          order: !label || branch === label ? 10000 : Number(dialect?.sort_order || 0),
        });
      }
      if (!items.has(key)) {
        const section = places.get(key);
        const item = {
          ...group,
          rowKey: `${section.key}-${group.id}`,
          location: label,
          region: dialect,
          pronunciations: [],
          recordings: [],
        };
        items.set(key, item);
        section.items.push(item);
      }
      return items.get(key);
    }
    group.pronunciations.forEach((row) => {
      bucket(row.region).pronunciations.push({ ...row, dialect: row.region });
    });
    if (showRecordings) {
      group.recordings.forEach((row) => bucket(row.region).recordings.push(row));
    }
    if (!items.size) bucket(group.region);
  });
  return [...places.values()].map((section) => {
    const items = section.items.map(withPreview).sort((a, b) => b.priority - a.priority);
    const voices = new Map();
    items.forEach((item) => item.recordings.forEach((voice) => voices.set(voice.id, voice)));
    return {
      ...section, items, lead: items[0], recordings: [...voices.values()],
    };
  }).sort((a, b) => (
    b.priority - a.priority
      || Number(a.order === 10000) - Number(b.order === 10000)
      || a.branch - b.branch
      || a.order - b.order
  ));
}

// Resolve within a single meaning and reading family before ranking the
// previews for one spelling. A local record outranks a projected reading.
function preferredPreview(places, local, conceptId) {
  const candidates = places.flatMap((place) => place.items.flatMap((item) => (
    item.pronunciations.map((variant, index) => ({
      key: `${item.rowKey}-${index}`,
      dialect: item.region,
      region: item.location,
      writing: item.writing,
      variant,
      item,
      reading: schemeSpelling(variant.plan_romanization).text,
      senseIds: item.senses.map((sense) => sense.id).filter(Boolean),
      exactConcepts: conceptId && item.senses.some((s) => s.relation_type === 'exact')
        ? [conceptId] : [],
      disputed: variant.status === 'disputed',
      questionable: !item.senses.some((sense) => sense.id)
        || item.senses.some((sense) => sense.revision?.questionable || sense.questionable),
    }))
  )));
  const ranked = candidates.sort((a, b) => {
    const ready = (row) => Number(row.variant.status === 'reviewed') * 2
      + Number(schemeSpelling(row.variant.plan_romanization).complete);
    return ready(b) - ready(a);
  });
  return readingFamilies(ranked, local)[0]?.selection;
}

const hues = ['--accent-color', '--gilt-color', '--text-secondary-color', '--success-color'];

const clean = (value) => String(value || '').normalize('NFC').trim().replace(/\s+/gu, ' ');
const normalizedTone = (value) => clean(value)
  .replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹]/gu, (digit) => String('⁰¹²³⁴⁵⁶⁷⁸⁹'.indexOf(digit)));

// Use the same evidence as the written form, retaining distinct sandhi forms.
export function soundKey(writing, dialect, variant, index) {
  const id = variant.canonical_entry_id || variant.entry_id;
  const key = sameReadingKey({
    entry: { id: variant.entry_id, display_writing: writing, usage_dialect: dialect },
    variant: {
      ...variant,
      dialect,
      id: variant.variant_id,
      ipa: normalizedTone(variant.ipa),
      plan_romanization: normalizedTone(variant.plan_romanization),
      base_romanization: normalizedTone(variant.base_romanization),
      surface_romanization: normalizedTone(variant.surface_romanization),
    },
    reading: normalizedTone(variant.base_romanization || variant.pinyin || variant.romanization),
  }, index);
  // Remove only the writing from the sound identity. An otherwise identical
  // pronunciation at this point is not evidence that two entries are aliases.
  return JSON.stringify([id ? String(id) : ['unknown', index], ...key.slice(1)]);
}

// Keep the original entry and variant pointers when collapsing confirmed aliases.
export function groupByWriting(groups, showRecordings, local, conceptId) {
  const words = new Map();
  const matched = expressionVoices(groups.flatMap((group) => group.senses));
  groups.forEach((group) => {
    const sounds = group.pronunciations.map((reading) => soundKey(group.writing, reading.region, {
      ...reading,
      entry_id: group.id,
      canonical_entry_id: group.canonical_entry_id,
      variant_id: reading.id,
    }));
    const key = sounds.length && group.pronunciations.every((reading) => (
      !reading.inferred && !reading.questionable && reading.status === 'reviewed'
    )) ? JSON.stringify(sounds.sort()) : `entry:${group.id}`;
    if (!words.has(key)) words.set(key, []);
    words.get(key).push(group);
  });
  return [...words.values()].map((entries) => {
    const canonical = String(entries[0].canonical_entry_id || entries[0].id);
    const representative = entries.find((entry) => entry.id === canonical) || entries[0];
    const places = splitByAccent(entries, showRecordings, local);
    const selection = preferredPreview(places, local, conceptId);
    const source = selection?.source;
    const recordings = showRecordings && source && !selection.inferred
      ? matched(source.item.id, source.variant) : [];
    const primary = source ? withPreview({
      ...source.item, pronunciations: [source.variant], recordings,
    }) : { ...places[0].lead, recordings: [] };
    const location = readingPlace(
      selection?.dialect || primary.region,
      selection?.region || primary.location,
      local,
    );
    const writing = representative.writing || '';
    const alternateWritings = attestedForms(entries, writing);
    const { length } = Array.from(writing);
    return {
      key: entries[0].id,
      writing: writing || '未标写法',
      places,
      primary: { ...primary, writing, writings: [writing, ...alternateWritings] },
      alternateWritings,
      location,
      projection: selection?.inferred ? selection : null,
      long: length >= 3 || (selection?.spelling || primary.spelling).length > 14,
      hasAudio: Boolean(recordings.length),
      priority: selectionPriority(selection, local),
      singleChar: Number(length === 1),
    };
  }).sort((a, b) => b.priority - a.priority || a.singleChar - b.singleChar);
}

// Annotate only otherwise identical labels. A spelling from a different book
// does not establish a different sound when a connected IPA is already given.
function soundDifferences(rows) {
  const differences = new Map();
  const groups = new Map();
  rows.forEach((row) => {
    if (!row.place || !row.writing || !row.pinyin) return;
    const key = JSON.stringify([row.place, row.writing, row.pinyin, row.stratum || 'general']);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  });
  groups.forEach((group) => {
    if (group.length < 2) return;
    const labels = group.map((row) => {
      if (row.connected && row.ipa) return `连读 ${row.ipa}`;
      if (row.sandhi) return `连读 ${row.sandhi}`;
      if (!row.ipa) return '';
      return `${row.citation ? '本调' : '原记'} ${row.ipa}`;
    });
    if (new Set(labels).size < 2) return;
    group.forEach((row, index) => differences.set(row, labels[index]));
  });
  return differences;
}

export function comparisonRows(points, expressions, prefix) {
  const rows = new Map();
  const matched = expressionVoices(expressions);
  const mapped = new Set();
  const colors = new Map();
  const variants = new Map();
  const codes = new Map();
  const remember = (dialect) => {
    if (dialect?.qualified_code && dialect.id) codes.set(dialect.qualified_code, dialect.id);
  };
  expressions.forEach((item) => {
    remember(item.region);
    (item.pronunciations || []).forEach((reading) => {
      remember(reading.region);
      if (reading.id) variants.set(`${item.entry_id}:${reading.id}`, reading);
    });
  });
  points.forEach((point) => (point.expressions || []).forEach((row) => remember(row.dialect)));

  function append(item, pointId = '', clips = []) {
    if (!item.entry_id) return;
    const dialect = item.dialect || {};
    const dialectId = dialect.id || codes.get(dialect.qualified_code);
    const place = String(dialectId || dialect.qualified_code || '');
    const writing = item.writing?.trim() || '';
    const plan = item.plan_romanization || item.pinyin;
    const pinyin = item.plan_version?.startsWith('pxm-')
      ? schemeSpelling(plan).text : plan || item.romanization || item.base_romanization
        || item.surface_romanization || '';
    const region = dialectId ? { id: dialectId } : dialect;
    const confirmed = !item.inferred && !item.questionable
      && (!item.status || item.status === 'reviewed');
    const identity = soundKey(writing, region, { ...item, pinyin });
    const key = confirmed ? identity : `${identity}:${item.entry_id}:${item.variant_id}`;
    if (!colors.has(key)) colors.set(key, `var(${hues[colors.size % hues.length]})`);
    if (!rows.has(key)) {
      rows.set(key, {
        uid: `${prefix}${key}`,
        location: readingLocation(dialect),
        pointIds: [],
        pointId,
        writing,
        place,
        color: colors.get(key),
        writings: [],
        entryId: item.entry_id,
        dialectId,
        dialectCode: dialect.qualified_code,
        variantId: item.variant_id,
        stratum: wordRegister(writing, item)?.stratum ?? item.reading_type,
        register: item.register_annotation,
        variant: { ...item, dialect },
        disputed: false,
        comparable: true,
        pinyin,
        ipa: item.ipa,
        planned: !!item.plan_version?.startsWith('pxm-'),
        glosses: new Set(),
        connected: item.ipa_context === 'connected',
        citation: item.ipa_context === 'citation',
        sandhi: item.base_romanization && item.base_romanization !== item.surface_romanization
          ? clean(item.surface_romanization) : '',
        recordingId: null,
        recordingIds: new Map(),
        pointRecordings: new Map(),
        targets: new Map(),
      });
    }
    const row = rows.get(key);
    if (String(item.entry_id) === String(item.canonical_entry_id)
      || row.variant.canonical_entry_id === item.entry_id) row.writing = writing;
    row.writings = [row.writing, ...attestedForms([row, item], row.writing)];
    // All contributing records must be comparable. A more certain duplicate
    // must never vouch for a disputed, inferred or ambiguously labelled one.
    if (!confirmed || item.status !== 'reviewed' || !item.variant_id || !item.ipa
      || !['citation', 'connected'].includes(item.ipa_context)
      || row.variant.ipa_context !== item.ipa_context || row.ipa !== item.ipa
      || /推导|推测|拟音|待核|未核|跨书异注/u.test(item.plan_note || '')) row.comparable = false;
    if (item.gloss) row.glosses.add(item.gloss);
    if (pointId && !row.pointIds.includes(pointId)) row.pointIds.push(pointId);
    if (item.status === 'disputed') row.disputed = true;
    if (!row.pinyin && pinyin) row.pinyin = pinyin;
    if (item.shared_contour && !row.variant.shared_contour) row.variant = { ...item, dialect };
    if (!row.register && item.register_annotation) row.register = item.register_annotation;
    const target = { entry: item.entry_id, reading: item.variant_id, sense: item.sense_id };
    row.targets.set(JSON.stringify(target), target);
    if (!place || !/^[1-9]\d*$/u.test(item.variant_id) || !confirmed || (!pinyin && !item.ipa)) return;
    clips.forEach((id) => {
      if (!/^[1-9]\d*$/u.test(id)) return;
      if (pointId) {
        if (!row.pointRecordings.has(pointId)) row.pointRecordings.set(pointId, new Set());
        row.pointRecordings.get(pointId).add(String(id));
      }
      if (!row.recordingId) {
        row.recordingId = id;
        row.entryId = item.entry_id;
        row.variantId = item.variant_id;
      }
      if (!row.recordingIds.has(String(id))) row.recordingIds.set(String(id), id);
    });
  }
  points.forEach((point) => {
    (point.expressions || []).forEach((item) => {
      const key = `${item.entry_id}:${item.variant_id}`;
      const reading = variants.get(key);
      mapped.add(key);
      // Point-level IDs include unrelated recordings. Only the explicit
      // variant/point association can be used by a bubble or tour.
      const compatible = (!reading || sameRecordingDialect(reading.region, item.dialect))
        && (!point.dialects?.length || point.dialects.some((dialect) => (
          sameRecordingDialect(dialect, item.dialect)
        )));
      const clips = compatible && reading?.status !== 'disputed'
        ? [item.recording_id, ...(Array.isArray(item.recording_ids) ? item.recording_ids : [])]
        : [];
      append({ ...(compatible && reading), ...item }, atlasPointId(point), clips);
    });
  });
  expressions.forEach((item) => {
    const base = {
      writing: item.writing,
      writings: item.writings,
      canonical_entry_id: item.canonical_entry_id,
      entry_id: item.entry_id,
      sense_id: item.id,
      gloss: briefBookGloss(item.gloss, item.sources),
    };
    (item.pronunciations || []).forEach((reading) => {
      const clips = mapped.has(`${item.entry_id}:${reading.id}`)
        ? [] : matched(item.entry_id, reading).map(({ id }) => id);
      append({
        ...base, ...reading, dialect: reading.region, variant_id: reading.id,
      }, '', clips);
    });
    if (!item.pronunciations?.length) append({ ...base, dialect: item.region });
  });
  const differences = soundDifferences(rows);
  const rank = (row) => 2 * Number(!!row.recordingId) + Number(!!(row.pinyin || row.ipa));
  const regionOrder = (dialect) => {
    const path = zonePath(dialect);
    const index = zoneOrder.indexOf(path[path.length - 1]);
    return index < 0 ? zoneOrder.length : index;
  };
  return [...rows.values()].map((row) => ({
    ...row,
    alternateWritings: row.writings.slice(1),
    soundDifference: differences.get(row) || '',
    glosses: [...row.glosses],
    recordingIds: [...row.recordingIds.values()],
    pointRecordings: Object.fromEntries([...row.pointRecordings].map(([point, ids]) => [
      point, [...ids].map((id) => row.recordingIds.get(id)),
    ])),
    targets: [...row.targets.values()],
  })).sort((a, b) => (
    Number(!a.place) - Number(!b.place)
    || regionOrder(a.variant.dialect) - regionOrder(b.variant.dialect)
    || (a.variant.dialect.sort_order || 0) - (b.variant.dialect.sort_order || 0)
    || a.location.localeCompare(b.location, 'zh')
    || rank(b) - rank(a)
  ));
}
