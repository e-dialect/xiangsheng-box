import { readingLocation } from '@/utils/dialectTree';

// The comparison table covers a particular collection of village samples.
// Never infer a missing sample from the other branch, a nearby town, or a
// reference/fallback dialect. More than one sample can share a dialect code.
export function observedSurvey(catalog) {
  const data = catalog?.phonology;
  if (!Array.isArray(data?.points) || !Array.isArray(data?.pairs)) return null;
  const authorized = new Set(catalog.dialects.map(({ code }) => code));
  const sites = new Map();
  data.points.forEach((item) => {
    if (authorized.has(item?.code) && typeof item.sample === 'string' && item.sample.trim()
      && typeof item.key === 'string' && /^[a-z0-9-]+$/.test(item.key)) {
      sites.set(item.key, {
        ...item, name: readingLocation({ qualified_code: item.code }),
      });
    }
  });
  const pairs = [];
  const seen = new Set();
  data.pairs.forEach((row) => {
    if (!row || row.a === row.b || !sites.has(row.a) || !sites.has(row.b)) return;
    const { common, identical, segmental } = row;
    if (![common, identical, segmental].every(Number.isSafeInteger)
      || common <= 0 || identical < 0 || identical > segmental || segmental > common) return;
    const key = [row.a, row.b].sort().join('|');
    if (seen.has(key)) return;
    seen.add(key);
    pairs.push({
      key, a: sites.get(row.a), b: sites.get(row.b), common, identical, segmental,
    });
  });
  return pairs.length ? { pairs, source: data.source || '实测字音对照表' } : null;
}

function measured(pair, position, field) {
  const count = field === 'segmental' ? pair.segmental : pair.identical;
  const ratio = count / pair.common;
  const anchor = pair[position];
  const other = position === 'a' ? pair.b : pair.a;
  return {
    key: pair.key,
    anchor,
    other,
    count,
    common: pair.common,
    ratio,
    percent: `${(100 * ratio).toFixed(1)}%`,
  };
}

export function pairMeasurements(survey, left, right, field) {
  if (!left || !right || left === right) return [];
  const rows = [];
  survey?.pairs.forEach((pair) => {
    if (pair.a.code === left && pair.b.code === right) {
      rows.push(measured(pair, 'a', field));
    } else if (pair.b.code === left && pair.a.code === right) {
      rows.push(measured(pair, 'b', field));
    }
  });
  return rows;
}

// Offer pairs that split at one survey site first. Missing observations
// must never be presented as evidence of two different pronunciations.
export function readingExamples(rows) {
  const contrast = [];
  const agreement = [];
  const pairs = new Set(rows.flatMap(({ anchor, other }) => [
    ...Object.keys(anchor.examples || {}), ...Object.keys(other.examples || {}),
  ]));
  pairs.forEach((text) => {
    const characters = Array.from(text);
    if (characters.length !== 2) return;
    const candidates = rows.filter(({ anchor, other }) => [anchor, other]
      .every((point) => typeof point.examples?.[text] === 'boolean'));
    const split = candidates.find(
      ({ anchor, other }) => anchor.examples[text] !== other.examples[text],
    );
    const row = split || candidates[0];
    if (!row) return;
    const { anchor, other } = row;
    (split ? contrast : agreement).push({
      text,
      first: characters[0],
      second: characters[1],
      samples: [anchor, other].map((point) => ({
        key: point.key, label: point.sample, same: point.examples[text],
      })),
    });
  });
  return [...contrast, ...agreement];
}

export function nearestMeasurements(survey, code, field) {
  const rows = new Map();
  if (!code) return [];
  survey?.pairs.forEach((pair) => {
    ['a', 'b'].forEach((position) => {
      const site = pair[position];
      if (site.code !== code) return;
      if (!rows.has(site.key)) rows.set(site.key, { site, neighbors: [], sameTown: [] });
      const value = measured(pair, position, field);
      const group = rows.get(site.key);
      if (value.other.code !== code) group.neighbors.push(value);
      else if (position === 'a') group.sameTown.push(value);
    });
  });
  return Array.from(rows.values(), ({ site, neighbors, sameTown }) => ({
    site,
    sameTown,
    neighbors: neighbors
      .sort((a, b) => b.ratio - a.ratio || b.common - a.common)
      .slice(0, 3),
  }));
}
