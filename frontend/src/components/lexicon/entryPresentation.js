import { readingLocation } from '@/utils/dialectTree';
import { publicConceptNote, sourceLocator, sourceTitle } from '@/utils/lexiconPresentation';
import { schemeSpelling } from '@/utils/pronunciationAlignment';

// Only collapse a note if its full public text is already in the citation.
// Retain notes on differences in use, even when they mention the same book.
export function senseConcepts(links, books) {
  if (!Array.isArray(links)) return [];
  if (!books?.length) return links;
  const normalize = (text) => String(text || '').replace(/\s/gu, '');
  const citations = new Set();
  books.forEach(({ title, locator }) => {
    const name = sourceTitle(title);
    if (!name) return;
    citations.add(normalize(name));
    const place = sourceLocator(locator);
    if (place) citations.add(normalize(`${name}·${place}`));
  });
  return links.map((link) => {
    if (typeof link?.note !== 'string' || !link.note) return link;
    const trimmed = link.note.replace(/\bPDF\s*/giu, '').trim();
    return citations.has(normalize(trimmed))
      && citations.has(normalize(publicConceptNote(trimmed))) ? { ...link, note: '' } : link;
  });
}

// One source record can supply many meanings. Preserve the local scope of a
// citation if it only supports some of the numbered meanings on this page.
export function groupCitations(senses, sourcesFor) {
  const groups = new Map();
  senses.forEach((sense) => {
    sourcesFor(sense).forEach((row) => {
      const key = JSON.stringify([row.id, row.regional_note]);
      if (!groups.has(key)) groups.set(key, { row, senses: new Set() });
      groups.get(key).senses.add(sense.sense_number);
    });
  });
  return [...groups.values()].map(({ row, senses: numbers }) => ({
    ...row,
    scopeLabel: numbers.size < senses.length ? `第 ${[...numbers].join('、')} 义` : '',
  }));
}

export function entryReadingOptions(variants, dialect) {
  const unique = new Map();
  variants.forEach((variant) => {
    if (variant.status !== 'reviewed' || !variant.id) return;
    const region = readingLocation(variant.dialect || dialect, true);
    const plan = schemeSpelling(variant.plan_romanization);
    const label = [region, plan.complete ? plan.text : '本调待核', variant.reading_label]
      .filter(Boolean).join('  ');
    const key = JSON.stringify([variant.dialect?.id, label, variant.ipa, variant.ipa_context]);
    if (!unique.has(key)) unique.set(key, { id: variant.id, label, ipa: variant.ipa });
  });
  const options = [...unique.values()];
  const labels = new Set();
  const repeated = new Set();
  options.forEach(({ label }) => {
    if (labels.has(label)) repeated.add(label);
    labels.add(label);
  });
  return options.map(({ id, label, ipa }) => ({
    id, label: repeated.has(label) && ipa ? `${label}  IPA ${ipa}` : label,
  }));
}
