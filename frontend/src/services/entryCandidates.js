// Match only whole hints. A sound skeleton is a search aid, never a reading
// and never an instruction to merge homographs. Free text stays on device.
function spelling(text) {
  const value = text.toLowerCase().normalize('NFC')
    .replace(/ⁿ/gu, 'n').replace(/’/gu, "'")
    .replace(/ü/gu, 'y')
    .replace(/ɡ/gu, 'g')
    .replace(/ɑ/gu, 'a')
    .normalize('NFD')
    .replace(/[\u0300-\u0304\u0306\u030c\u030d\u030f]/gu, '');
  return /^[a-z][a-z0-9 '·.-]*$/u.test(value) ? value.replace(/[^a-z]/gu, '') : '';
}

export default function rankEntryCandidates(items, body) {
  const hints = String(body).split(/[\n\t，,。;；、：:/]+/u)
    .map((text) => text.trim().normalize('NFKC')).filter(Boolean);
  const meanings = new Set(hints);
  const sounds = new Set(hints.map(spelling).filter(Boolean));
  if (!Array.isArray(items)) return [];
  return items.filter((item) => item && Number.isSafeInteger(item.id) && item.id > 0
    && typeof item.writing === 'string' && item.writing.trim()
    && Array.isArray(item.sounds) && Array.isArray(item.concepts))
    .map((item) => {
      const sound = item.sounds.some((key) => sounds.has(key));
      const meaning = item.concepts.find((word) => typeof word === 'string'
        && meanings.has(word.normalize('NFKC')));
      return {
        id: item.id,
        writing: item.writing,
        dialect: item.dialect,
        concept: meaning || item.concepts[0] || '',
        sound,
        score: Number(sound) + 2 * Number(Boolean(meaning)),
      };
    }).sort((a, b) => b.score - a.score);
}
