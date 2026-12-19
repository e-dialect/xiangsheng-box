// A comparison is a path through public words, not a filter on their senses.
// Keep a bounded snapshot of the visible spellings. The reader always asks
// the server for the actual word. No recording, definition or draft is cached.
const groups = new Map();

export function writingContext(conceptId, options) {
  const id = Number(conceptId);
  if (!Number.isSafeInteger(id) || id <= 0) return {};
  const words = [...new Set(options.map((value) => value?.trim())
    .filter((word) => word && Array.from(word).length <= 160))];
  if (words.length < 2) return {};
  groups.delete(id);
  if (groups.size >= 8) groups.delete(groups.keys().next().value);
  groups.set(id, words.slice(0, 120));
  return { fromConcept: id };
}

export function writingTabs(conceptId, current) {
  const words = groups.get(Number(conceptId));
  return words?.includes(current) ? words.map((word) => ({
    key: word, label: word, value: word, units: [{ text: word }],
  })) : [];
}
