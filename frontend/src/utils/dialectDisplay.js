import { canonicalDialectCode, readingLocation } from './dialectTree';
import { mappedDialectLabel, publicDialectNames, publicName } from './dialectPublicNames';
import { isZone, zonePath } from './puxianTaxonomy';
import { recordingAccent } from './recordingPresentation';

// Accept a public dialect reference, a recording or an entry. Do not treat
// arbitrary place, address or speaker fields on a parent row as dialect data.
export function formatDialectLabel(item, currentScope) {
  if (!item || typeof item !== 'object') return '';
  const wrapped = 'usage_dialect' in item;
  const dialect = wrapped ? item.usage_dialect : item;
  if (!dialect || typeof dialect !== 'object') return '';
  if (!wrapped && !dialect.qualified_code
    && ('place' in item || 'recording_type' in item || 'media_id' in item)) return '';
  const mapped = mappedDialectLabel(dialect, currentScope);
  if (mapped) return mapped;
  // A public agreement for one known microzone must not read as an
  // agreement for its two larger parent divisions.
  if (!wrapped && isZone(dialect)) {
    const zones = zonePath(dialect);
    if (zones.length === 3) return publicName(zones[2]);
  }
  const label = wrapped ? recordingAccent(dialect, item.pronunciation)
    : readingLocation(dialect, { scope: currentScope?.qualified_code || currentScope });
  const parts = [];
  label.split(' · ').slice(0, 2).every((part) => {
    const name = publicName(part);
    if (!name) return false;
    parts.push(name);
    return true;
  });
  return parts.join(' · ');
}

export function dialectDisplayDetail(dialect) {
  const { common, regions } = publicDialectNames(dialect);
  if (!common) return null;
  const name = [common, ...regions].join(' › ');
  const zones = zonePath(dialect);
  const hierarchy = zones.length ? zones : zonePath(canonicalDialectCode(dialect?.qualified_code));
  const names = hierarchy.length ? hierarchy : dialect.path_names;
  const academic = Array.isArray(names) ? names.map(publicName)
    .filter((part) => part && part !== common && !regions.includes(part)).join(' · ') : '';
  return { name, academic };
}

// Limit shortcuts to the caller's real selectable rows. A city may span
// multiple dialects, so its public language label is part of the group key.
export function dialectRegionGroups(dialects) {
  const groups = new Map();
  dialects.forEach((dialect) => {
    const { common, regions } = publicDialectNames(dialect);
    if (!common || !regions.length || !dialect.id || !dialect.qualified_code) return;
    const label = [common, regions[0]].join(' · ');
    if (!groups.has(label)) groups.set(label, { label, members: [] });
    groups.get(label).members.push(dialect);
  });
  return [...groups.values()];
}

// The directory's links are suggestions only. A town can cover multiple
// accents, and a caller may allow just a subset of those accent IDs.
export function placeDialectIds(places, query, dialects) {
  if (!Array.isArray(places) || !query) return [];
  const allowed = new Set(dialects.map((row) => String(row.id)));
  const hits = new Set();
  places.forEach((place) => {
    if (!['city', 'district', 'town'].includes(place?.level)) return;
    if (![place.name, place.full_name].some((name) => typeof name === 'string' && name.includes(query))) return;
    if (!Array.isArray(place.dialect_ids)) return;
    place.dialect_ids.forEach((id) => {
      if (['number', 'string'].includes(typeof id) && allowed.has(String(id))) hits.add(String(id));
    });
  });
  return [...hits];
}
