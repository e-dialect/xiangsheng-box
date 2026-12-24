import { shallowRef, triggerRef } from 'vue';
import { isHinghwaDialect } from '@/utils/dialectTree';
import { hanCharacters, observedSyllables, schemeSpelling } from '@/utils/pronunciationAlignment';
import { toPuxianBuc } from '@/utils/puxianBuc';
import { readAppSession } from './session';

export const spellingOptions = [
  { value: 'default', label: '默认拼音', description: '各地本调拼音，调号 1–7。' },
  { value: 'contour', label: '大词典方案', description: '保留原书调值，同一标音可能对应不同地方读法。' },
  { value: 'buc', label: '平话字', description: '用已核本调转写，不代表历史实读。' },
];
const overrides = shallowRef(new Map());
function preferenceKey() {
  const { id } = readAppSession();
  return `box:spelling:闽.莆仙:${id ? `user-${id}` : 'guest'}`;
}
function known(value) { return spellingOptions.some((item) => item.value === value); }

function readScheme(key) {
  const fallback = overrides.value.get(key);
  if (fallback) return fallback;
  try {
    const stored = uni.getStorageSync(key);
    return known(stored) ? stored : 'default';
  } catch { return 'default'; }
}

function storeScheme(key, value) {
  let stored = false;
  try {
    uni.setStorageSync(key, value);
    overrides.value.delete(key);
    stored = true;
  } catch {
    overrides.value.set(key, value);
  }
  return stored;
}

export function puxianSpelling() {
  return readScheme(preferenceKey());
}

export function previousPuxianSpelling() {
  return readScheme(`${preferenceKey()}:previous`) === 'contour' ? 'contour' : 'default';
}

export function setPuxianSpelling(value) {
  if (!known(value)) return false;
  const key = preferenceKey();
  const current = readScheme(key);
  if (value === 'buc' && current !== 'buc') storeScheme(`${key}:previous`, current);
  const stored = storeScheme(key, value);
  triggerRef(overrides);
  return stored;
}

// Change only the visible line. Keys, dialect matching, speech, corrections,
// citation evidence and shared links continue to use the underlying reading.
export function alternateSpelling(writing, variant, requested = puxianSpelling()) {
  if (!variant || !known(requested) || requested === 'default') return null;
  const dialect = variant.dialect || variant.region;
  const scoped = dialect?.qualified_code ? isHinghwaDialect(dialect)
    : variant.plan_version?.startsWith('pxm-');
  if (!scoped) return null;
  const count = hanCharacters(writing).length;
  const base = schemeSpelling(variant.plan_romanization);
  const unavailable = base.text ? { fallback: true, label: '默认' } : null;
  if (!count || variant.status !== 'reviewed') return unavailable;
  if (requested === 'contour' && variant.shared_contour === true) {
    const syllables = observedSyllables(variant.surface_romanization, count);
    if (syllables.length && syllables.every((part) => /[0-9⁰¹²³⁴⁵]$/u.test(part))) {
      return { text: syllables.join(' '), syllables, label: '原书调值' };
    }
  }
  if (requested === 'buc' && base.complete && !variant.questionable
      && !/推导|推测|拟音|待核|未核|跨书异注/u.test(variant.plan_note || '')) {
    const text = toPuxianBuc(base.text);
    if (text && text.split(' ').length === count) {
      return { text, syllables: text.split(' '), label: '平话字转写' };
    }
  }
  return unavailable;
}
