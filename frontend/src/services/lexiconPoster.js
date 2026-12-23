import rawRequest from '@/utils/rawRequest';
import { readingLocation } from '@/utils/dialectTree';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { posterUrl, shorten, wordFields } from '@/utils/posterCanvas';
import { miniPosterBase } from '@/utils/recordingPoster';
import { entryShareMessage } from './contentShare';
import { pageUrl, ROUTES } from './navigation';

function cardUrl(path, origin) {
  if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')) return null;
  if (origin && typeof URL === 'function') return posterUrl(path, origin);
  const base = origin ? miniPosterBase(origin) : miniPosterBase();
  return base ? `${base}${path}` : null;
}

const anonymous = { auth: false, visitor: false, loading: false };
const validId = (id) => Number.isSafeInteger(id) && id > 0;
const publicRow = (row) => validId(row?.id) && !row.is_test && row.visibility !== false
  && (row.publication_state == null || row.publication_state === 'public')
  && (row.status == null || row.status === 'reviewed');
const approved = (row) => publicRow(row) && row.status === 'reviewed'
  && !row.inferred && !row.questionable;
const spellingOf = (row) => row?.plan_romanization || (!row?.plan_version && row?.base_romanization) || '';
const placeOf = (region) => shorten(readingLocation(region, { detailed: true }), 16);

export function eligibleEntry(entry, reading, sense) {
  return approved(entry) && entry.visibility === true && Boolean(entry.display_writing?.trim())
    && (entry.in_writing_index ?? entry.senses?.some(approved))
    && (!reading || entry.pronunciation_variants?.some((v) => v.id === reading && approved(v)))
    && (!sense || entry.senses?.some((row) => row.id === sense && approved(row)));
}

function entryFields(entry, { id, reading, sense }, origin) {
  if (!eligibleEntry(entry, reading, sense) || entry.id !== id) return null;
  const variants = entry.pronunciation_variants?.filter(approved) || [];
  const selected = variants.find((row) => row.id === reading);
  const meaning = entry.senses?.find((row) => row.id === sense);
  const variant = selected || (!sense && variants.length === 1 ? variants[0] : null);
  const message = entryShareMessage(entry, variant?.id, false, sense);
  const url = message && cardUrl(message.path, origin);
  if (!url) return null;
  // Don't attach a general gloss to a single reading of a polyphonic word.
  const summary = variant && variants.length > 1 ? '' : entry.summary;
  const gloss = shorten(briefBookGloss(meaning ? meaning.gloss : summary, entry.book_sources), 32);
  return {
    url,
    ...wordFields(entry.display_writing, spellingOf(variant)),
    gloss: gloss === entry.display_writing ? '' : gloss,
    dialect: placeOf(variant?.dialect || entry.usage_dialect),
    caption: '扫码查词条',
  };
}

// Public expressions include broader/related senses and character references.
// Use only exact links and the actual, reviewed regional readings of each word.
export function comparisonRows(expressions) {
  const candidates = [];
  expressions.forEach((row) => {
    if (!publicRow(row) || !validId(row.entry_id) || row.relation_type !== 'exact'
      || row.revision?.questionable || !row.writing?.trim()) return;
    row.pronunciations?.filter(approved).forEach((variant) => {
      const dialect = placeOf(variant.region);
      const spelling = spellingOf(variant).trim();
      if (dialect && spelling && !spelling.includes('□')) {
        candidates.push({ dialect, writing: row.writing.trim(), spelling });
      }
    });
  });
  // Prefer a new word and a new region, then fill unused regions in source order.
  const result = [];
  [true, false].forEach((newWord) => {
    candidates.forEach((item) => {
      if (result.length === 5 || result.some((row) => row.dialect === item.dialect
        || (newWord && row.writing === item.writing))) return;
      result.push(item);
    });
  });
  return result;
}

export default async function lexiconPosterFields(target, origin) {
  const { kind, id } = target;
  if (!validId(id)) return null;
  if (kind === 'entry') {
    const entry = await rawRequest.get(`/entries/${id}/`, { include_writing_index: 1 }, anonymous);
    return entryFields(entry, target, origin);
  }
  if (kind !== 'concept') return null;
  const [concept, expressions] = await Promise.all([
    rawRequest.get(`/lexicon/concepts/${id}/`, null, anonymous),
    rawRequest.get(`/concepts/${id}/expressions/`, { page: 1, page_size: 100 }, anonymous),
  ]);
  if (!publicRow(concept) || concept.id !== id || !concept.label?.trim()) return null;
  const regions = comparisonRows(expressions.results);
  const url = cardUrl(pageUrl(ROUTES.conceptDetail, { id, view: 'map' }), origin);
  if (!url || regions.length < 3) return null;
  return {
    url, regions, title: shorten(concept.label, 12), dialect: '各地说法', caption: '扫码看各地说法',
  };
}
