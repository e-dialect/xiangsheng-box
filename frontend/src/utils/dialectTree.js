import { shallowRef } from 'vue';
import materials from 'station-materials.json';
import { productProfile } from '@/services/productProfile';
import { browsingCode } from '@/services/browsingContext';
import { mappedDialectLabel } from './dialectPublicNames';
import {
  inZone, isZone, registerPuxianDirectory, taxonomyFor, zonePath,
} from './puxianTaxonomy';

function sortDialects(items) {
  return items.sort((left, right) => (
    (left.sort_order || 0) - (right.sort_order || 0) || left.id - right.id
  ));
}

const hinghwaDisplayNames = new Map(Object.entries({
  莆仙: '莆仙话',
  莆仙方言: '莆仙话',
  莆仙片: '莆仙话',
  '莆仙片（兴化方言）': '莆仙话',
  ...materials.displayNames,
}));
const hinghwaAccentNotes = new Map(Object.entries(materials.accentNotes || {}));
const localPrefix = '闽.莆仙.';
const hinghwaCodeAliases = new Map();
Object.entries(materials.codeAliases || {}).forEach(([oldPath, newPath]) => {
  if (!oldPath || !newPath || typeof newPath !== 'string') return;
  hinghwaCodeAliases.set(oldPath, newPath);
  if (!oldPath.startsWith(localPrefix) && !newPath.startsWith(localPrefix)) {
    hinghwaCodeAliases.set(localPrefix + oldPath, localPrefix + newPath);
  }
});
const sliceNames = new Set(materials.sliceNames || []);

const dialectCatalog = shallowRef([]);

// Published group nodes may coexist with older physical points. Treat a
// branch as a replacement only when the public directory actually contains it.
// The exact picker and write targets continue to use the original IDs.
export function publicDialectBranches(rows) {
  const roots = new Map();
  rows.filter(isZone).forEach((row) => {
    const area = taxonomyFor(row);
    if (area?.level !== 'macro') return;
    const branch = row.qualified_code;
    const root = branch.slice(0, branch.lastIndexOf('.'));
    if (!roots.has(root)) roots.set(root, []);
    roots.get(root).push(branch);
  });
  return rows.filter(({ qualified_code: code }) => (
    [...roots].every(([root, branches]) => !code?.startsWith(`${root}.`)
      || branches.some((branch) => code === branch || code.startsWith(`${branch}.`)))
  ));
}

export function belongsToReadingBranch(dialect, code) {
  return Boolean(code && (inZone(dialect, code)
    || dialect?.qualified_code?.startsWith(`${code}.`)));
}

export function registerDialectCatalog(dialects = []) {
  const next = Array.isArray(dialects) ? [...dialects] : [];
  dialectCatalog.value = next;
  registerPuxianDirectory(next);
  return next;
}

export function findDialectById(dialectId, dialects = dialectCatalog.value) {
  const id = Number(dialectId);
  if (!Number.isSafeInteger(id) || id <= 0 || !Array.isArray(dialects)) return undefined;
  return dialects.find((item) => Number(item?.id) === id);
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
  if (hinghwaDisplayNames.has(value)) {
    return hinghwaDisplayNames.get(value);
  }
  if (sliceNames.has(value) || /(?:大|小|微)片$/u.test(value)) return value;
  if (value.endsWith('片')) return `${value.slice(0, -1)}方言`;
  return value;
}

function pathFromNames(dialect = {}) {
  if (!Array.isArray(dialect.path_names)) return [];
  return dialect.path_names.map(naturalDialectName).filter(Boolean);
}

function pathFromCatalog(dialect = {}, dialects = dialectCatalog.value) {
  if (!dialects.length) return [];
  // The home feed can load its directory after the recording. Never replace
  // a supplied code or a legacy name just because a numeric ID also matches.
  const match = dialect.qualified_code
    ? dialects.find((item) => item.qualified_code === dialect.qualified_code)
    : dialects.find((item) => dialect.id != null && item.id === dialect.id
      && (!dialect.name || naturalDialectName(item.name) === naturalDialectName(dialect.name)));
  if (!match) return [];
  return findDialectPath(buildDialectTree(dialects), match.id)
    .map((item) => naturalDialectName(item.name));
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

export function dialectPathNames(dialect = {}, dialects = dialectCatalog.value) {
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

function accentPath(dialect, dialects) {
  const code = canonicalDialectCode(dialect?.qualified_code);
  const point = code === dialect?.qualified_code ? dialect : code;
  const names = zonePath(point);
  if (!names.length) return dialectPathNames(dialect, dialects);
  // A point's name can itself end in 片. Do not rename it as a dialect.
  if (!isZone(point)) names.push(code.split('.').pop());
  return ['莆仙话', ...names];
}

export function dialectBreadcrumb(dialect = {}, dialects = dialectCatalog.value) {
  const path = accentPath(dialect, dialects);
  return path.length ? path.join(' › ') : '地区待补充';
}

export function dialectCardLabel(dialect = {}, dialects = dialectCatalog.value) {
  const mapped = mappedDialectLabel(dialect);
  if (mapped) return mapped;
  const path = accentPath(dialect, dialects);
  if (!path.length) return '地区待补充';
  // Any ancestor can identify the language or distinguish a locality.
  return path.join(' · ');
}

// Accent labels are not recording addresses. A branch without a town does not
// inherit its representative map point. Some older cards only supply a name.
export function readingLocation(dialect, options = {}) {
  if (!dialect) return '';
  const row = typeof dialect === 'string' ? { name: dialect } : dialect;
  if (options !== true && !options.detailed) {
    const mapped = mappedDialectLabel(row, options.scope);
    if (mapped) return mapped;
  }
  const code = canonicalDialectCode(row.qualified_code);
  const point = code === row.qualified_code ? row : code;
  const zone = taxonomyFor(point);
  if (zone) {
    const proper = isZone(point) ? '' : code.split('.').pop();
    const names = [zone.macro_2char, zone.sub_2char, zone.micro_2char, proper].filter(Boolean);
    const scope = options.scope || browsingCode.value;
    const branch = isZone(scope) ? taxonomyFor(scope) : null;
    const relative = branch && (zone.qualified_code === scope
      || zone.qualified_code.startsWith(`${scope}.`));
    const skip = relative ? zonePath(scope).length : 0;
    const details = options === true || options.detailed;
    if (details && zone.micro_code) {
      const micro = `${zone.micro_2char}微片`;
      return proper && proper !== zone.micro_2char ? [micro, proper].join(' · ') : micro;
    }
    const visible = names.slice(skip, skip + 2);
    if (visible.length > 1) return [...new Set(visible)].join(' · ');
    if (proper && skip >= 2) return proper;
    return zonePath(point).slice(-1)[0];
  }
  const localCode = isHinghwaDialect(code);
  const path = localCode ? [] : dialectPathNames(row);
  const root = path.findIndex((name) => ['莆仙话', '莆仙方言', '莆仙'].includes(name));
  if (!localCode && root < 0
    && (!isHinghwaDialect(productProfile.default_dialect) || code || path.length > 1)) {
    return path.filter((part) => part && part !== '未分类').join(' · ');
  }
  let branch = localCode ? code.split('.').slice(2) : path.slice(root + 1);
  if (branch.length === 1 && !code) {
    // Only use unambiguous legacy aliases inside the Puxian station.
    const parent = materials.placeParents?.[branch[0]];
    if (parent) branch = [parent, branch[0]];
  }
  if (!branch.length && !localCode && root < 0) return '';
  return branch.filter((part) => part && part !== '未分类').join(' · ') || '莆仙话';
}

export function atlasAccentLabel(dialect, fallback = '') {
  return taxonomyFor(dialect) ? readingLocation(dialect, true)
    : fallback || readingLocation(dialect);
}
