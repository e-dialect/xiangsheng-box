import { alignedSyllables, legacyIpaKey } from './pronunciationAlignment';

export const CITY_DIALECT = '闽.莆仙.莆田.城里';

// Normalize the notation used by the provider, never infer a different
// contour from a spelling. Only the server can authorize a book conversion.
export function observedCityIpa(writing, ipa) {
  if (typeof ipa !== 'string') return '';
  const normalized = ipa.normalize('NFC').replace(/(^|[0-9\s])[ǾØ](?=[^0-9\s])/gu, '$1');
  const parts = alignedSyllables(writing, normalized).map(
    (syllable) => legacyIpaKey(syllable).normalize('NFC'),
  );
  const token = /^(?:[a-zæøœŋĩỹãũẽɐ-ʯʰ-ˤⁿ]|[\u0300-\u036f])+[1-5]{1,3}$/u;
  return parts.length && parts.every((part) => token.test(part)) ? parts.join(' ') : '';
}

export function cityReference(variant, writing, spelling) {
  return Number.isSafeInteger(variant.id) && variant.id > 0
    ? { variant_id: variant.id, writing, spelling } : null;
}

// null rejects a broken claim. An empty string is the ordinary, unconverted
// contract, which still needs the caller's original exact IPA comparison.
export function cityPlanIpa(result, {
  reference, expectedIpa, notation, text,
}) {
  if (result?.reason === 'source_conflict'
    || (result?.dialect_code && result.dialect_code !== CITY_DIALECT)) return null;
  if (result?.source_ipa === undefined && result?.city_ipa === undefined) return '';
  const writing = reference?.writing || (notation === 'text' && !expectedIpa ? text : '');
  const source = observedCityIpa(writing, result.source_ipa);
  const city = observedCityIpa(writing, result.city_ipa);
  if (!source || !city || (reference && source !== observedCityIpa(writing, expectedIpa))
    || (result.ipa !== undefined && result.ipa !== city)) return null;
  return city;
}
