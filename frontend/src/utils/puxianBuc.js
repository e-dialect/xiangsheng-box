import materials from 'station-materials.json';

/**
 * One-way spelling of verified Puxian citation syllables, never a lookup by
 * character or a claim about a particular speaker's historical pronunciation.
 *
 * Coverage is limited to the supplied station material.
 * For each final, one base-32 digit per initial, in the order below. Set bit
 * (tone - 1) for open/nasal syllables or (tone - 6) for checked syllables.
 * Include a bit only for a unique forward spelling that the rules reproduce.
 * Two different inputs can share a spelling.
 */
const initials = ['', 'b', 'p', 'm', 'd', 't', 'n', 'l', 'z', 'c', 's', 'g', 'k', 'ng', 'h'];
const tones = materials.bucToneMasks || {};

const marks = ['', '', '\u0301', '\u0302', '\u030d', '\u0304', '', '\u030d'];

function writeFinal(final, tone) {
  // Syllabic ng uses a marked n and the single-storey g in the source.
  if (final === 'ng') return tone === 1 ? 'ng' : 'nɡ';
  if (final === 'ae') return 'e';
  if (final === 'ao') return 'au';
  if (final === 'ou') return 'o';
  if (final === 'e') return 'a\u0324';
  if (final === 'eih') return 'a\u0324h';
  if (final === 'o' || final === 'ong' || final === 'oh') {
    return tone === 1 ? final : `e${final}`;
  }
  return final.replace(/^ieo/u, 'a\u0324u')
    .replace(/^oe/u, 'e\u0324')
    .replace(/^or/u, 'o\u0324')
    .replace(/^yo/u, 'io\u0324')
    .replace(/^y/u, 'u\u0324');
}

function syllable(value) {
  const match = /^([a-z]+ⁿ?)([1-7])$/u.exec(value);
  if (!match) return '';
  const stem = match[1];
  const tone = Number(match[2]);
  const onset = stem === 'ng' ? '' : stem.match(/^(ng|[bpmdtnlzcsgkh]?)/u)[0];
  const final = stem.slice(onset.length);
  const mask = tones[final];
  if (typeof mask !== 'string' || !/^[0-9a-v]{15}$/u.test(mask)) return '';
  const offset = tone - (final.endsWith('h') ? 6 : 1);
  const digit = parseInt(mask[initials.indexOf(onset)], 32);
  if (offset < 0 || Math.floor(digit / (2 ** offset)) % 2 !== 1) return '';

  const initial = { z: 'c', c: 'ch' }[onset] || onset;
  const nasal = final.endsWith('ⁿ') ? 'ⁿ' : '';
  const rime = writeFinal(final.replace(/ⁿ$/u, ''), tone);
  const after = /^(ia|iu|ua|eo|io)/u.test(rime) ? 2 : 1;
  return (initial + rime.slice(0, after) + marks[tone] + rime.slice(after) + nasal).normalize('NFC');
}

export function toPuxianBuc(spelling) {
  if (typeof spelling !== 'string' || !/^[A-Za-z1-7ⁿ\s]+$/u.test(spelling)) return '';
  const result = spelling.trim().toLowerCase().split(/\s+/u).map(syllable);
  return result.every(Boolean) ? result.join(' ') : '';
}

export default toPuxianBuc;
