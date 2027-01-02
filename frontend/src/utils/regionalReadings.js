import { productProfile } from '@/services/productProfile';
import { canonicalDialectCode, readingLocation } from './dialectTree';
import { hanCharacters, schemeSpelling } from './pronunciationAlignment';
import { derivePuxianReading, projectCitation, surveyFor } from './puxianDerivation';
import { inZone, isZone, taxonomyFor } from './puxianTaxonomy';

// Point-specific rules live outside the selector. A region without rules
// participates in the same ancestry and evidence selection as any other.
export const readingProfiles = [{
  root: '闽.莆仙',
  representatives: {
    '闽.莆仙': '闽.莆仙.莆田.城里',
    '闽.莆仙.莆田': '闽.莆仙.莆田.城里',
    '闽.莆仙.仙游': '闽.莆仙.仙游.城关',
    '闽.莆仙.山里': '闽.莆仙.山里.游洋',
  },
  areaFor: (code) => taxonomyFor(code)?.qualified_code,
  zoneDefault: (area) => ({
    '闽.莆仙.洋面.城里.荔城': '闽.莆仙.莆田.城里',
    '闽.莆仙.仙溪.城关.鲤城': '闽.莆仙.仙游.城关',
    '闽.莆仙.洋面.城里': '闽.莆仙.莆田.城里',
    '闽.莆仙.仙溪.城关': '闽.莆仙.仙游.城关',
  }[area] || surveyFor(area)),
  derive: derivePuxianReading,
  projectCitation,
  groupByReading: true,
}];

const codeOf = (dialect) => canonicalDialectCode(dialect?.qualified_code);
const inside = (code, parent) => code && parent && (code === parent || code.startsWith(`${parent}.`));

function profileFor(code, profiles) {
  return profiles.filter((p) => inside(code, p.root))
    .sort((a, b) => b.root.length - a.root.length)[0];
}

export function groupsByReading(dialect) {
  return Boolean(profileFor(codeOf(dialect), readingProfiles)?.groupByReading);
}

export function readingRoot(local, profiles = readingProfiles) {
  const code = codeOf(local);
  const root = profileFor(code, profiles)?.root;
  if (root) return root;
  const declared = canonicalDialectCode(local?.reading_root);
  if (inside(code, declared)) return declared;
  const station = canonicalDialectCode(productProfile.default_dialect);
  if (station !== 'all' && inside(code, station)) return station;
  // A shared parent of a configured language is not itself that language.
  // Siblings such as 闽.闽东 and 闽.闽南 need independent fallback ladders.
  const parts = code.split('.');
  const depth = profiles.reduce((n, profile) => {
    const parent = profile.root.split('.').slice(0, -1);
    return parent.length && inside(code, parent.join('.'))
      ? Math.max(n, parent.length + 1) : n;
  }, 1);
  return parts.slice(0, depth).join('.');
}

function scopePath(code, profile) {
  const result = [];
  for (let node = code; node; node = node.split('.').slice(0, -1).join('.')) {
    result.push(node);
    if (node === profile?.root) break;
  }
  return result;
}

function exact(candidates, code, target) {
  return candidates.find(({ dialect }) => {
    const point = codeOf(dialect);
    if (point && code) return point === code;
    return dialect?.id && target?.id && String(dialect.id) === String(target.id);
  });
}

function projection(rows, profile, to, onPath) {
  if (!profile?.derive || !inside(to, profile.root)) return null;
  const outputs = new Map();
  rows.forEach((row) => {
    const { variant: v, dialect, writing } = row;
    const from = codeOf(dialect);
    if (!inside(from, profile.root) || from === to || !v || row.questionable
      || row.disputed || row.stratumConflict
      || v.status !== 'reviewed' || v.questionable || !v.plan_version
      || /推导|推测|拟音|待核|未核|跨书异注/u.test(v.plan_note || '')) return;
    const parse = profile.parse || schemeSpelling;
    const plan = parse(v.plan_romanization, writing);
    if (!plan?.complete || !plan.text) return;
    const count = profile.unitCount ? profile.unitCount(writing) : hanCharacters(writing).length;
    if (plan.text.split(' ').length !== count) return;
    // A rule at an ancestor speaks only for that ancestor. Never use a
    // representative survey or another branch as the listener's own accent.
    const citation = onPath
      && profile.projectCitation?.(plan.text, from, to, row, productProfile.key);
    const spelling = citation?.spelling || profile.derive(plan.text, from, to);
    if (typeof spelling !== 'string' || !spelling || spelling.split(' ').length !== count) return;
    const key = JSON.stringify([spelling, citation?.ipa || '']);
    if (!outputs.has(key)) outputs.set(key, { spelling, source: row, citation });
  });
  if (outputs.size !== 1) return null;
  const [{ spelling, source, citation }] = outputs.values();
  const dialect = { qualified_code: to, name: to.split('.').pop() };
  return {
    source, dialect, region: readingLocation(dialect), spelling, inferred: true, ...citation,
  };
}

// Every reader-facing view uses the same ladder. A default child represents
// a branch only when its profile explicitly identifies that point.
function ladder(local, profiles) {
  const target = codeOf(local);
  const profile = profileFor(target, profiles);
  // Old point IDs remain immutable. Their reading parent is the phonological
  // microzone, not the administrative branch embedded in the legacy code.
  const area = profile?.areaFor?.(target);
  const path = scopePath(area || target, profile || { root: readingRoot(local, profiles) });
  if (area && target !== area) path.unshift(target);
  const levels = [];
  path.forEach((code) => {
    if (!levels.includes(code)) levels.push(code);
    const point = profile?.zoneDefault?.(code) || profile?.representatives?.[code];
    if (point && (inside(point, code) || inZone(point, code))
      && !levels.includes(point)) levels.push(point);
  });
  return { levels, path, profile };
}

// Compare independent families by proximity without implying that they are
// synonyms. Exact evidence precedes a projection at each level.
export function selectionPriority(selection, local, profiles = readingProfiles) {
  if (!selection || !local) return 0;
  const { levels, path } = ladder(local, profiles);
  const code = codeOf(selection.dialect);
  if (!code || !levels.length) return Number(Boolean(exact([selection], codeOf(local), local)));
  const index = levels.findIndex((level) => code === level || (
    taxonomyFor(level)?.level === 'micro' && inZone(code, level)
    && !levels.includes(code)
  ));
  if (index >= 0) {
    return path.length + 2 * (levels.length - index) - Number(Boolean(selection.inferred));
  }
  const ancestor = path.findIndex((node) => inside(code, node) || inZone(code, node));
  return ancestor === -1 ? 0 : path.length - ancestor;
}

// Candidates belong to one written form and one evidenced reading family.
// A projection has a source pointer, never an invented ID, recording or IPA.
export function resolveRegionalReading(rows, local, profiles = readingProfiles) {
  if (!rows?.length) return null;
  function actual(source) {
    const region = source.region || readingLocation(source.dialect);
    return { source, dialect: source.dialect, region };
  }
  const sample = exact(rows, codeOf(local), local);
  if (sample) return actual(sample);
  const { levels, path, profile } = ladder(local, profiles);
  for (let i = 0; i < levels.length; i += 1) {
    const point = levels[i];
    const node = exact(rows, point);
    if (node) return actual(node);
    // A real reading anywhere in this microzone outranks a derived survey
    // sound. It keeps the precise source point, including for village IDs.
    if (isZone(point) && taxonomyFor(point)?.level === 'micro') {
      const representative = profile?.zoneDefault?.(point);
      const sampleHere = (representative && inZone(representative, point)
        && exact(rows, representative)) || rows.find((row) => inZone(row.dialect, point));
      if (sampleHere) return actual(sampleHere);
    }
    const derived = projection(rows, profile, point, path.includes(point));
    // A preferred subregion may have direct records at one of its points.
    // Keep that point's actual identity. Never promote a neighbouring survey.
    if (derived?.speech && point === codeOf(local)) {
      const documented = rows.find((row) => (inside(codeOf(row.dialect), point)
        || inZone(row.dialect, point)) && row.variant?.status === 'reviewed'
        && !row.disputed && !row.questionable && !row.stratumConflict);
      if (documented) return actual(documented);
    }
    if (derived) return derived;
  }
  // A neighbouring record is a comparison, never an assumed local reading.
  for (let i = 0; i < path.length; i += 1) {
    const nearby = rows.find((row) => inside(codeOf(row.dialect), path[i])
      || inZone(row.dialect, path[i]));
    if (nearby) return actual(nearby);
  }
  return actual(rows[0]);
}

export function preferVariant(writing, variants, local) {
  const rows = (variants || []).filter(Boolean).map((variant) => ({
    variant, writing, dialect: variant.dialect || variant.region,
  }));
  return resolveRegionalReading(rows, local);
}
