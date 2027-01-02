import materials from 'station-materials.json';
import { attestedReadingMarks } from './wordRegister';
import { taxonomyFor } from './puxianTaxonomy';

// A microzone may have no survey at all, or several different surveys.
// Only a unique rule target can represent it, and it keeps the survey ID.
const rules = materials.puxianRules || {};
const targets = rules.targets || {};
const surveys = Object.keys(targets);
export function surveyFor(zone) {
  const matches = surveys.filter((code) => taxonomyFor(code)?.qualified_code === zone);
  return matches.length === 1 ? matches[0] : '';
}

// The compiled tables contain only unanimous correspondences. An omitted
// category is unknown, even if the source spelling seems plausible locally.
function lookup(table, value) {
  if (!Array.isArray(table)) return undefined;
  const [unchanged, changed] = table;
  if (Array.isArray(unchanged) && unchanged.includes(value)) return value;
  if (!changed || typeof changed !== 'object') return undefined;
  return Object.prototype.hasOwnProperty.call(changed, value) ? changed[value] : undefined;
}

function deriveSyllable(token, target) {
  const match = /^(ng|[bpmdtnlzcsgkhw]?)([a-z]+)([1-7])$/u.exec(token);
  if (!match) return '';
  const [, onset, rime, tone] = match;
  if (rime.endsWith('h') !== '67'.includes(tone)) return '';
  const initial = lookup(target.initial, onset);
  if (typeof initial !== 'string') return ''; // An attested zero onset is valid.
  const pair = lookup(target.joint, rime + tone);
  if (typeof pair === 'string' && /^[a-z]+[1-7]$/u.test(pair)) return initial + pair;
  const final = lookup(target.final, rime);
  const number = lookup(target.tone, tone);
  if (typeof final !== 'string' || !final || !/^[1-7]$/u.test(number)
    || final.endsWith('h') !== '67'.includes(number)) return '';
  return initial + final + number;
}

// Only feed verified citation-tone plans here. This display aid is not a
// connected-speech transcription, a lexical attestation or an audio match.
export function derivePuxianReading(plan, sourceCode, targetCode) {
  if (!rules.source || sourceCode !== rules.source || typeof targetCode !== 'string'
    || !Object.prototype.hasOwnProperty.call(targets, targetCode) || !targets[targetCode]
    || typeof plan !== 'string') return '';
  const text = plan.trim();
  if (!/^[a-z]+[1-7](?:\s*[a-z]+[1-7])*$/u.test(text)) return '';
  const tokens = text.match(/[a-z]+[1-7]/gu);
  const result = tokens.map((token) => deriveSyllable(token, targets[targetCode]));
  return result.every(Boolean) ? result.join(' ') : '';
}

// Optional public rules are separate from survey correspondences. They can
// supply a *preview* IPA only when source IPA, spelling and register all match.
const citations = Object.entries(materials.citationProjections || {});
export function projectCitation(plan, from, to, row, station) {
  const { variant, writing } = row;
  if (!station || variant.ipa_context !== 'citation' || variant.inferred || row.inferred
    || !variant.ipa || variant.status !== 'reviewed') return null;
  const [mark] = attestedReadingMarks(writing, variant);
  if (!['白', '文'].includes(mark) || (variant.reading_type === 'literary' && mark !== '文')
    || (variant.reading_type === 'colloquial' && mark !== '白')) return null;
  const matches = citations.filter(([id, rule]) => (
    /^projection-[a-z0-9-]{1,65}$/u.test(id) && rule?.station === station
    && rule.target === to
    && Array.isArray(rule.sources) && rule.sources.includes(from)
    && rule.register === mark && rule.sourcePlan === plan
    && Array.isArray(rule.sourceIpa) && rule.sourceIpa.includes(variant.ipa)
    && typeof rule.basis === 'string' && rule.basis.trim()
    && typeof rule.ipa === 'string' && /^[^0-9\s]+[1-5]{1,3}$/u.test(rule.ipa)
    && typeof rule.spelling === 'string' && /^[a-z]+ⁿ?[1-7]$/u.test(rule.spelling)
  ));
  if (matches.length !== 1) return null;
  const [[id, { spelling, ipa, basis }]] = matches;
  return {
    spelling,
    ipa,
    basis,
    speech: {
      site: {
        id, dialect_code: to, styles: ['citation'], notations: ['ipa'],
      },
      dialect: to,
      text: ipa,
      notation: 'ipa',
      style: 'citation',
      expectedIpa: ipa,
    },
  };
}

export default derivePuxianReading;
