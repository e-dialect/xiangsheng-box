const correctionSuffix = /[（(](?:双源)?校对版[）)]/gu;
const engineeringTerms = /(?:底本版本|校对工程)/u;

export function sourceTitle(value = '') {
  return String(value || '').replace(correctionSuffix, '').trim();
}

export function sourceLocator(value = '') {
  const locator = String(value || '').trim();
  const page = locator.match(/第\s*([^\s·]+)\s*页/u);
  if (page) return `第 ${page[1]} 页`;
  const entry = locator.match(/^(?:entry|record)\s*#\s*([0-9]+)$/u);
  if (entry) return `条目 ${entry[1]}`;
  if (engineeringTerms.test(locator)) return '';
  return locator.replace(/\bPDF\b/giu, '').trim();
}

export function publicLexiconNote(value = '') {
  const note = sourceTitle(value);
  if (engineeringTerms.test(note)) return '';
  return note.replace(/\bPDF\s*/giu, '').trim();
}

export function publicConceptNote(value = '') {
  const note = publicLexiconNote(value);
  return note;
}

export function bookSourceLine(sources) {
  if (!Array.isArray(sources)) return '';
  return [...new Set(sources.filter((row) => row?.title).map((row) => {
    const title = sourceTitle(row.title);
    return [title, row.credit_note, sourceLocator(row.locator)].filter(Boolean).join(' ');
  }))].join('、');
}

// △ introduces quoted examples in these archives. Only shorten previews.
// The full sense, restored example, and original stay available to the reader.
export function briefBookGloss(text, sources) {
  const gloss = typeof text === 'string' ? text.trim() : '';
  if (!gloss.includes('△') || !Array.isArray(sources)) return gloss;
  const archive = sources.some((link) => (link?.source || link)?.example_separator === '△');
  return archive ? gloss.split('△', 1)[0].trim() || gloss : gloss;
}
