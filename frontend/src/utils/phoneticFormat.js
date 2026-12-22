import { formatIpa as slashIpa, observedSyllables, readingText } from './pronunciationAlignment';

// Display only. Keep the source for copying, identity, audio and citation checks.
// Require a complete parse, including a tone for each proposed internal break.
function formatGroup(group, superscript) {
  const count = group.match(/[0-9０-９⁰¹²³⁴⁵⁶⁷⁸⁹˥˦˧˨˩]+/gu)?.length;
  const syllables = observedSyllables(group, count);
  if (!syllables.length) return group;
  const text = syllables.join(' ');
  return superscript
    ? text.replace(/[0-9０-９]/gu, (digit) => '⁰¹²³⁴⁵⁶⁷⁸⁹'[digit.normalize('NFKC')]) : text;
}

export function formatSpelling(value) {
  return readingText(value).replace(/[^\s-]+/gu, (group) => formatGroup(group, false));
}

export function formatIpa(value) {
  const ipa = slashIpa(value);
  if (!ipa) return '';
  return `/${ipa.slice(1, -1).replace(/[^\s-]+/gu, (group) => formatGroup(group, true))}/`;
}
