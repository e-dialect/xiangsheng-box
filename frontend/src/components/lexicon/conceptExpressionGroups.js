import { readingLocation } from '@/utils/dialectTree';
import { productProfile } from '@/services/productProfile';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { hanCharacters, pronunciationSummary, schemeSpelling } from '@/utils/pronunciationAlignment';
import { accentRank } from '@/utils/readingPreference';

export function groupExpressions(expressions, local) {
  const entries = new Map();
  expressions.forEach((row) => {
    const id = String(row.entry_id);
    if (!entries.has(id)) {
      entries.set(id, {
        id,
        writing: row.writing,
        region: row.region,
        pronunciations: (row.pronunciations || []).filter((item) => (
          item.plan_romanization || item.plan_version || item.romanization
          || item.base_romanization || item.surface_romanization || item.ipa
        )),
        senses: new Map(),
        recordings: new Map(),
      });
    }
    const group = entries.get(id);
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
    const readings = [...group.pronunciations].sort(preferredFirst);
    const recordings = [...group.recordings.values()].map((recording) => ({
      ...recording, senses: [...recording.senses],
    })).sort(preferredFirst);
    return {
      ...group,
      senses: [...group.senses.values()],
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
  const point = first?.region || item.region;
  const code = point?.qualified_code;
  const planView = (!code && productProfile.key === 'pxm')
    || code === '闽.莆仙' || code?.startsWith('闽.莆仙.')
    || item.pronunciations.some((row) => row.plan_version || row.plan_romanization);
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
      const label = readingLocation(dialect, true) || '未分类';
      const key = dialect?.qualified_code || dialect?.id || label;
      if (!places.has(key)) {
        const branch = label.split(' · ')[0];
        const order = ['莆田', '仙游', '山里'].indexOf(branch);
        places.set(key, {
          key: String(dialect?.id || `a${places.size}`),
          label,
          dialect,
          items: [],
          priority: accentRank(dialect, local),
          branch: order < 0 ? 3 : order,
          order: label.endsWith('未分类') ? 10000 : Number(dialect?.sort_order || 0),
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

// A spelling is only a display group. Every source entry and every regional
// reading keeps its own target, even if the visible text is identical.
export function groupByWriting(groups, showRecordings, local) {
  const words = new Map();
  groups.forEach((group) => {
    const key = group.writing?.trim() ? `written:${group.writing.trim()}` : `entry:${group.id}`;
    if (!words.has(key)) words.set(key, []);
    words.get(key).push(group);
  });
  return [...words.values()].map((entries) => {
    const places = splitByAccent(entries, showRecordings, local);
    const primary = places[0].lead;
    const writing = primary.writing || '未标写法';
    const { length } = Array.from(writing);
    const remaining = places.slice(1).map(({ label }) => label);
    const others = remaining.length > 2 ? `${remaining.slice(0, 2).join('、')}等` : remaining.join('、');
    return {
      key: entries[0].id,
      writing,
      places,
      primary,
      others,
      long: length > 3 || primary.spelling.length > 18,
      hasAudio: Boolean(showRecordings && places[0].recordings.length),
      priority: places[0].priority,
      singleChar: Number(length === 1),
    };
  }).sort((a, b) => b.priority - a.priority || a.singleChar - b.singleChar);
}
