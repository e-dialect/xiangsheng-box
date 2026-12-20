const correctionSuffix = /[（(](?:双源)?校对版[）)]/gu;
const engineeringTerms = /(?:底本版本|校对工程)/u;

export function sourceTitle(value = '') {
  return String(value || '').replace(correctionSuffix, '').trim();
}

export function sourceLocator(value = '') {
  const locator = String(value || '').trim();
  const page = locator.match(/第\s*([^\s·]+)\s*页/u);
  if (page) return `第 ${page[1]} 页`;
  const entry = locator.match(/^(?:entry|record|gmsh|word_word)\s*#\s*([0-9]+)$/u);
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
  if (/^(?:简明词汇原词转录|书证简名索引|跨书同释义索引|辞书明示义同|亲属称谓词义核对|辞书明确转指|编辑核对|来源核对) · /u.test(note)) return '';
  if (/^[^·]+(?:词典|字典|字汇|词汇|旧词条)(?: · |$)/u.test(note)) {
    const page = note.match(/第\s*[^\s·]+\s*页/u);
    return [note.split(' · ')[0], page && sourceLocator(page[0])].filter(Boolean).join(' · ');
  }
  return note;
}

export function bookSourceLine(sources) {
  if (!Array.isArray(sources)) return '';
  return [...new Set(sources.filter((row) => row?.title).map((row) => {
    const title = sourceTitle(row.title);
    const label = /(?:词典|字典|字汇|词汇)$/u.test(title) ? `《${title}》` : title;
    return [label, row.credit_note, sourceLocator(row.locator)].filter(Boolean).join(' ');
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
