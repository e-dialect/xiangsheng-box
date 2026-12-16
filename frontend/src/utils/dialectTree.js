import materials from 'station-materials.json';
import { productProfile } from '@/services/productProfile';

function sortDialects(items) {
  return items.sort((left, right) => (
    (left.sort_order || 0) - (right.sort_order || 0) || left.id - right.id
  ));
}

const hinghwaDisplayNames = new Map(Object.entries(materials.displayNames || {
  莆仙: '莆仙话', 莆仙方言: '莆仙话', 莆仙片: '莆仙话', '莆仙片（兴化方言）': '莆仙话',
}));
const hinghwaAccentNotes = new Map(Object.entries(materials.accentNotes || {}));
const hinghwaCodeAliases = new Map(Object.entries(materials.codeAliases || {}));
const sliceNames = new Set(materials.sliceNames || []);

let dialectCatalog = [];

export function registerDialectCatalog(dialects = []) {
  dialectCatalog = Array.isArray(dialects) ? [...dialects] : [];
  return dialectCatalog;
}

export function buildDialectTree(dialects = []) {
  const nodesByCode = new Map(dialects.map((dialect) => [
    dialect.qualified_code,
    { ...dialect, children: [] },
  ]));
  const roots = [];

  nodesByCode.forEach((node) => {
    const segments = node.qualified_code.split('.');
    const parentCode = segments.slice(0, -1).join('.');
    const parent = nodesByCode.get(parentCode);
    if (parent) parent.children.push(node);
    else roots.push(node);
  });

  nodesByCode.forEach((node) => sortDialects(node.children));
  return sortDialects(roots);
}

export function canonicalDialectCode(code = '') {
  if (typeof code !== 'string') return '';
  const oldPath = [...hinghwaCodeAliases.keys()].find((path) => (
    code === path || code.startsWith(`${path}.`)
  ));
  return oldPath ? `${hinghwaCodeAliases.get(oldPath)}${code.slice(oldPath.length)}` : code;
}

export function findDialectByCode(dialects, code) {
  if (!code) return undefined;
  const exact = dialects.find((item) => item.qualified_code === code);
  if (exact) return exact;
  const declared = dialects.filter((item) => item.aliases?.includes(code));
  if (declared.length) return declared.length === 1 ? declared[0] : undefined;
  const currentPath = canonicalDialectCode(code);
  return dialects.find((item) => item.qualified_code === currentPath);
}

export function isHinghwaDialect(dialect) {
  const code = typeof dialect === 'string' ? dialect : dialect?.qualified_code;
  return code === '闽.莆仙' || Boolean(code?.startsWith('闽.莆仙.'));
}

export function dialectAccentNote(dialect) {
  if (productProfile.key !== 'pxm') return '';
  return hinghwaAccentNotes.get(dialect?.qualified_code) || '';
}

export function findDialectPath(nodes, dialectId, path = []) {
  let matchedPath = [];
  nodes.some((node) => {
    const nextPath = [...path, node];
    if (String(node.id) === String(dialectId)) {
      matchedPath = nextPath;
      return true;
    }
    const childPath = findDialectPath(node.children, dialectId, nextPath);
    if (!childPath.length) return false;
    matchedPath = childPath;
    return true;
  });
  return matchedPath;
}

export function naturalDialectName(name = '') {
  const value = String(name || '').trim();
  if (!value) return '';
  if (productProfile.key === 'pxm' && hinghwaDisplayNames.has(value)) {
    return hinghwaDisplayNames.get(value);
  }
  if (value === '莆仙片（兴化方言）') return '莆仙方言';
  if (sliceNames.has(value)) return value;
  if (value.endsWith('片')) return `${value.slice(0, -1)}方言`;
  return value;
}

function pathFromNames(dialect = {}) {
  if (!Array.isArray(dialect.path_names)) return [];
  return dialect.path_names.map(naturalDialectName).filter(Boolean);
}

function pathFromCatalog(dialect = {}, dialects = dialectCatalog) {
  if (!dialects.length) return [];
  const tree = buildDialectTree(dialects);
  const exact = findDialectPath(tree, dialect.id);
  if (exact.length) return exact.map((item) => naturalDialectName(item.name));
  const codeMatch = dialects.find((item) => (
    item.qualified_code && item.qualified_code === dialect.qualified_code
  ));
  return codeMatch
    ? findDialectPath(tree, codeMatch.id).map((item) => naturalDialectName(item.name))
    : [];
}

function pathFromQualifiedCode(dialect = {}) {
  const segments = canonicalDialectCode(dialect.qualified_code).split('.').filter(Boolean);
  if (!segments.length) return [];
  return segments.map((segment, index) => {
    if (index === segments.length - 1 && dialect.name) return naturalDialectName(dialect.name);
    if (index === 0 && segment === '闽') return '闽语';
    if (segment === '莆仙') return naturalDialectName('莆仙方言');
    return naturalDialectName(segment);
  });
}

export function dialectPathNames(dialect = {}, dialects = dialectCatalog) {
  if (!dialect) return [];
  const code = dialect.qualified_code;
  if (code && canonicalDialectCode(code) !== code) return pathFromQualifiedCode(dialect);
  const namedPath = pathFromNames(dialect);
  if (namedPath.length) return namedPath;
  const catalogPath = pathFromCatalog(dialect, dialects);
  if (catalogPath.length) return catalogPath;
  const codePath = pathFromQualifiedCode(dialect);
  if (codePath.length) return codePath;
  return [naturalDialectName(dialect.name)].filter(Boolean);
}

export function dialectBreadcrumb(dialect = {}, dialects = dialectCatalog) {
  const path = dialectPathNames(dialect, dialects);
  return path.length ? path.join(' › ') : '地区待补充';
}

export function dialectCardLabel(dialect = {}, dialects = dialectCatalog) {
  const path = dialectPathNames(dialect, dialects);
  if (!path.length) return '地区待补充';
  // Any ancestor can identify the language or distinguish a locality.
  return path.join(' · ');
}

// Accent labels are not recording addresses. A branch without a town does not
// inherit its representative map point. Some older cards only supply a name.
export function readingLocation(dialect, unclassified = false) {
  if (!dialect) return '';
  const row = typeof dialect === 'string' ? { name: dialect } : dialect;
  const code = canonicalDialectCode(row.qualified_code);
  const localCode = isHinghwaDialect(code);
  const path = localCode ? [] : dialectPathNames(row);
  const root = path.findIndex((name) => ['莆仙话', '莆仙方言', '莆仙'].includes(name));
  if (!localCode && root < 0 && (productProfile.key !== 'pxm' || code || path.length > 1)) {
    return path.join(' · ');
  }
  let branch = localCode ? code.split('.').slice(2) : path.slice(root + 1);
  if (branch.length === 1 && !code) {
    // Only use unambiguous legacy aliases inside the Puxian station.
    const parent = materials.placeParents?.[branch[0]];
    if (parent) branch = [parent, branch[0]];
  }
  if (!branch.length && !localCode && root < 0) return '';
  if (unclassified && (branch.length === 0
      || (branch.length === 1 && materials.branchNames?.includes(branch[0])))) {
    return `${branch[0] || '莆仙话'} · 未分类`;
  }
  return branch.join(' · ') || '莆仙话';
}
