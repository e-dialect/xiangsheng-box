import {
  canonicalDialectCode, dialectPathNames, isHinghwaDialect, naturalDialectName, readingLocation,
} from './dialectTree';
import { readingRoot } from './regionalReadings';
import { mappedDialectLabel } from './dialectPublicNames';

export function languageLabel(dialect) {
  if (!dialect) return '';
  const root = readingRoot(dialect);
  const depth = root ? root.split('.').length : 0;
  const path = dialectPathNames(dialect);
  const complete = path.length === (dialect.qualified_code || '').split('.').length;
  return (complete && path[depth - 1]) || naturalDialectName(root.split('.').pop()) || '';
}

// A name identifies an accent only relative to the reader's current language.
// Leave catalog, address, station and attribution labels unchanged.
export function readingPlace(dialect, fallback = '', local = null, detailed = false) {
  const mapped = !detailed && mappedDialectLabel(dialect);
  if (mapped) return mapped;
  const code = canonicalDialectCode(dialect?.qualified_code);
  const root = readingRoot(dialect);
  const home = readingRoot(local);
  if (!code) {
    const label = readingLocation(dialect) || fallback;
    const inContext = !home || isHinghwaDialect(home);
    if (label === '未分类' || label === languageLabel(local)
      || (inContext && naturalDialectName(label) === '莆仙话')) return '';
    return label;
  }
  const outside = Boolean(home && root !== home);
  if (code === root) return outside ? languageLabel(dialect) : '';
  if (isHinghwaDialect(code)) {
    const label = readingLocation(dialect, { detailed });
    return outside ? [languageLabel(dialect), label].join(' · ') : label;
  }
  const path = dialectPathNames(dialect);
  const depth = root.split('.').length;
  const names = path.length === code.split('.').length
    ? path.slice(depth).filter((name) => name && name !== '未分类') : [];
  const point = names.join(' · ') || fallback || readingLocation(dialect);
  return outside ? [languageLabel(dialect), point].filter(Boolean).join(' · ') : point;
}
