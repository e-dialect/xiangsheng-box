// Only share identifiers resolved by a public catalog. A valid spelling alone
// does not establish that the dialect is available in this station.
export function publicAccentCode(code) {
  return typeof code === 'string' && code.length <= 120
    && /^[\p{L}\p{N}][\p{L}\p{N}_-]*(?:\.[\p{L}\p{N}][\p{L}\p{N}_-]*)*$/u.test(code);
}

export function readAccentCode(value) {
  if (typeof value !== 'string' || value.length > 1080) return '';
  try {
    const code = decodeURIComponent(value);
    return publicAccentCode(code) ? code : '';
  } catch {
    return '';
  }
}
