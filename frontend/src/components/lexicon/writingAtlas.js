import { withReadingLabels } from '@/utils/dialectAtlas';
import expressionVoices from './expressionVoices';

function rowDialects(row) {
  const readings = (row.pronunciations || [])
    .map((reading) => reading.region)
    .filter(Boolean);
  return readings.length ? readings : [row.region].filter(Boolean);
}

function addExpression(forms, row, pointDialectIds, conceptId, voices) {
  const writings = String(row.writing || '').trim();
  const entryId = row.entry_id ?? row.entry?.id;
  if (!writings || !entryId) return;
  const readings = (row.pronunciations || []).filter((reading) => (
    pointDialectIds.has(String(reading.region?.id))
  ));
  const hasRegionalReading = readings.length > 0;
  const belongsByRegion = rowDialects(row).some((dialect) => (
    pointDialectIds.has(String(dialect.id))
  ));
  if (!belongsByRegion) return;

  const targets = hasRegionalReading ? readings : [null];
  targets.forEach((reading) => {
    const key = `${entryId}:${writings}`;
    if (!forms.has(key)) {
      forms.set(key, {
        key,
        writing: writings,
        entryId,
        readingIds: new Set(),
        conceptId,
        dialect: reading?.region || row.region || null,
        glosses: new Set(),
        recordings: [],
      });
    }
    const form = forms.get(key);
    if (reading?.id) form.readingIds.add(reading.id);
    if (row.gloss) form.glosses.add(String(row.gloss).trim());
    // The link always opens the first reading. A later homograph, even
    // at the same point, cannot supply the recording for this link.
    const first = form.readingIds.values().next().value;
    if (reading?.id && !form.recordings.length && first === reading.id) {
      form.recordings = voices(entryId, reading);
    }
  });
}

export function buildWritingAtlas(points = [], expressions = [], conceptId = null) {
  const rows = Array.isArray(expressions) ? expressions : [];
  const voices = expressionVoices(rows);
  return withReadingLabels(Array.isArray(points) ? points : [], rows).map((point) => {
    const dialects = Array.isArray(point.dialects) ? point.dialects : [];
    const dialectIds = new Set(dialects.map(({ id }) => String(id)));
    const forms = new Map();
    rows.forEach((row) => {
      addExpression(forms, row, dialectIds, conceptId, voices);
    });

    // Atlas summaries are intentionally small. Keep their public preview when
    // an expression page has not arrived yet, then replace it with richer rows.
    (point.entries || []).forEach((entry) => {
      if (!entry?.writing || forms.has(`${entry.id}:${entry.writing}`)) return;
      if ([...forms.values()].some((form) => String(form.entryId) === String(entry.id))) return;
      const key = `${entry.id}:${entry.writing}`;
      forms.set(key, {
        key,
        writing: entry.writing,
        entryId: entry.id,
        readingIds: new Set(),
        conceptId,
        dialect: null,
        glosses: new Set(entry.gloss ? [String(entry.gloss).trim()] : []),
        recordings: [],
      });
    });

    return {
      ...point,
      forms: [...forms.values()].map((form) => ({
        ...form,
        readingIds: [...form.readingIds],
        gloss: [...form.glosses].filter(Boolean).join('；'),
      })),
    };
  });
}

export function filterWritingAtlas(points, selectedWritings = []) {
  const selected = new Set(selectedWritings);
  if (!selected.size) return points;
  return points.filter((point) => point.forms.some((form) => selected.has(form.writing)));
}

export function writingAtlasOptions(points = []) {
  const options = new Set();
  points.forEach((point) => point.forms.forEach(({ writing }) => {
    if (writing) options.add(writing);
  }));
  return [...options].sort((first, second) => first.localeCompare(second, 'zh-Hans'));
}

// Several publications can describe the same word in the same place. The
// map links to the word once. Its reader retains the individual attestations.
export function pointWritings(point, selected = []) {
  const result = new Map();
  point.forms.forEach((form) => {
    if (selected.length && !selected.includes(form.writing)) return;
    const old = result.get(form.writing);
    const best = old?.readingIds.length ? old : form;
    result.set(form.writing, best);
  });
  return [...result.values()];
}

// The limited marker text favours a local name over a spelling shared by all
// points. This does not claim that unrecorded expressions are absent there.
export function markerWritings(points, selected, key) {
  const occurrences = new Map();
  const rows = points.map((point) => {
    const names = pointWritings(point, selected).map((form) => form.writing);
    names.forEach((name) => occurrences.set(name, (occurrences.get(name) || 0) + 1));
    return { point, names };
  });
  return Object.fromEntries(rows.map(({ point, names }) => {
    names.sort((a, b) => occurrences.get(a) - occurrences.get(b));
    return [key(point), names[0] || point.name];
  }));
}
