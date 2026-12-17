import materials from 'station-materials.json';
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

export default derivePuxianReading;
