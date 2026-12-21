import rawRequest from '@/utils/rawRequest';
import { dialectDisplayDetail } from '@/utils/dialectDisplay';
import { isHinghwaDialect, naturalDialectName } from '@/utils/dialectTree';
import { isZone, taxonomyFor, zonePath } from '@/utils/puxianTaxonomy';
import { loadAccentCatalog } from './accentCatalog';

function lines(input) {
  const values = Array.isArray(input) ? input : [input];
  return [...new Set(values.filter((line) => typeof line === 'string')
    .map((line) => line.trim()).filter(Boolean))];
}

function branchFor(branches, code) {
  return (branches || []).reduce((match, branch) => (
    match || (branch.dialect_code === code ? branch : branchFor(branch.children, code))
  ), null);
}

// Place suggestions are not evidence of a dialect's geographical boundaries.
function relatedTowns(places, code) {
  return lines((places || []).flatMap((place) => {
    if (place.level !== 'town' || !place.full_name) return [];
    if (!place.sub_areas?.length) return place.default_dialect === code ? [place.full_name] : [];
    return place.sub_areas.filter((part) => part.dialect_leaf === code)
      .map((part) => (part.key === 'unsure' || !part.label
        ? place.full_name : `${place.full_name} · ${part.label}`));
  }));
}

export function dialectProfile(dialect, catalog) {
  const metadata = dialect.external_refs?.profile;
  const code = dialect.qualified_code;
  const point = code && catalog?.dialects?.find((item) => (
    item.code === code && String(item.id) === String(dialect.id)
  ));
  const accent = point || (code && branchFor(catalog?.branches, code));
  const children = dialect.children || [];
  const divisions = code === '闽.莆仙' ? children.filter((child) => (
    isZone(child) && taxonomyFor(child)?.level === 'macro'
  )) : children;
  const features = lines(metadata?.features);
  const description = lines(dialect.description);
  const hints = accent?.is_unsplit || taxonomyFor(dialect) ? [] : lines(accent?.hint);
  return {
    description,
    display: dialectDisplayDetail(dialect),
    distribution: lines(metadata?.distribution),
    features: features.length ? features : lines(accent?.features),
    notes: hints.filter((line) => !description.includes(line)),
    sources: lines(metadata?.sources),
    towns: point ? relatedTowns(catalog.places, code) : [],
    branches: lines(divisions.map((child) => (
      isZone(child) ? zonePath(child).pop() : naturalDialectName(child.name)
    ))),
  };
}

export async function fetchDialectProfile(dialect, catalog) {
  const id = Number(dialect.id);
  if (!Number.isSafeInteger(id) || id <= 0) throw new Error('方言编号无效');
  const detail = await rawRequest.get(`/dialects/${id}/`, { expand: 'children' }, {
    auth: false, visitor: false, loading: false,
  });
  if (Number(detail?.id) !== id || (dialect.qualified_code && detail.qualified_code
    && dialect.qualified_code !== detail.qualified_code)) throw new Error('方言资料不匹配');
  let accents = catalog;
  if (!accents && isHinghwaDialect(detail) && detail.qualified_code !== '闽.莆仙' && !isZone(detail)) {
    accents = await loadAccentCatalog().catch(() => null);
  }
  return dialectProfile(detail, accents);
}
