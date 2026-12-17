import { browsingCode, browsingDialect } from '@/services/browsingContext';
import { productProfile } from '@/services/productProfile';

// These are display labels from the public dialect projection only. Historical
// aliases can be qualified codes, and recording addresses never identify an accent.
export function publicName(value) {
  if (typeof value !== 'string') return '';
  const text = value.trim();
  if (!text || text.length > 40 || /[<>/\\.›@#\r\n]|[0-9]/u.test(text)
    || /(?:村|社区|乡|镇|街道|门牌|巷|弄|号|组)$/u.test(text)) return '';
  return text;
}

function displayName(value) {
  const label = publicName(value);
  return label.length <= 24 && /^[\p{L}· ʼ-]+$/u.test(label) ? label : '';
}

export function publicDialectNames(dialect) {
  const common = displayName(dialect?.common_name);
  const raw = dialect?.region_name;
  const values = typeof raw === 'string' ? [raw] : raw;
  const regions = [];
  if (Array.isArray(values)) {
    // A malformed parent must not promote its child into the first slot.
    values.slice(0, 2).every((item) => {
      const name = displayName(item);
      if (!name) return false;
      if (name !== common && !regions.includes(name)) regions.push(name);
      return true;
    });
  }
  return { common, regions };
}

function knownPrefix(dialect, scope, common) {
  const code = typeof scope === 'string' ? scope : scope?.qualified_code;
  const target = dialect.qualified_code;
  if (!code || code === 'all' || typeof code !== 'string' || typeof target !== 'string') return false;
  if (code !== target && !target.startsWith(`${code}.`)) return false;
  if (scope?.common_name && scope.common_name !== common) return false;
  return code === target || code === productProfile.default_dialect
    || code === dialect.reading_root || scope?.common_name === common || scope?.name === common
    || code.split('.').some((name) => name === common || `${name}话` === common);
}

export function mappedDialectLabel(dialect, scope) {
  const { common, regions } = publicDialectNames(dialect);
  if (!common) return '';
  const selected = scope ?? browsingDialect.value ?? browsingCode.value;
  return regions.length && knownPrefix(dialect, selected, common)
    ? regions.join(' · ') : [common, regions[0]].filter(Boolean).join(' · ');
}
