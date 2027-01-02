// A concept groups meanings, never their pronunciations, media or sources.
// Only exact links on this sense count. A neighbouring sense or a gloss
// with the same spelling cannot supply a missing link.
export default function exactMeaning(sense) {
  if (!sense || sense.reading_only || sense.revision?.questionable) return null;
  const links = (sense.concepts || []).filter((link) => link.relation_type === 'exact');
  const ids = new Set(links.map((link) => link.id));
  const [id] = ids;
  return ids.size === 1 && Number.isSafeInteger(id) && id > 0 ? id : null;
}
