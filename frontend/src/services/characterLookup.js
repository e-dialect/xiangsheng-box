// A tap on the search result explicitly requests annotation. Keep that
// intent in memory only. A pasted link with extra text must not do so.
let pending;

export function requestAnnotation(text) {
  pending = text ? { text, until: Date.now() + 30000 } : null;
}

export function takeAnnotation(text) {
  const chosen = pending;
  pending = null;
  return Boolean(chosen && chosen.text === text && chosen.until > Date.now());
}

export async function readCharacterBatches(text, read, isCurrent) {
  const characters = Array.from(text);
  const result = [];
  // The lookup endpoint accepts at most 32 Unicode code points. Never
  // split a supplementary Han character, or carry on after an edit.
  for (let start = 0; start < characters.length && isCurrent(); start += 32) {
    const batch = characters.slice(start, start + 32);
    const part = batch.join('');
    if (part.trim()) {
      // eslint-disable-next-line no-await-in-loop
      result.push(...await read(part));
    } else {
      result.push(...batch.map((character) => ({ character, kind: 'space', entries: [] })));
    }
  }
  return result;
}
