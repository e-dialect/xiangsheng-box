// A station can ship an optional index for offline use. The public directory
// also supplies these tags, so a code-only build can browse a configured site.
import materials from 'station-materials.json';

const prefix = '闽.莆仙.';
const macros = {
  I: '洋面', II: '山海', III: '仙溪', IV: '北山', V: '下路',
};
const levels = ['macro', 'sub', 'micro'];
const byPath = new Map();
const byId = new Map();
const points = new Map();
export const zoneOrder = [];
export const microzones = [];

function identifier(node) {
  return typeof node === 'string' ? node : node?.qualified_code || node?.code || '';
}

function tagOf(node) {
  return node?.taxonomy_v2 || node?.external_refs?.taxonomy_v2;
}

function addZone(id, name) {
  const parts = /^(I|II|III|IV|V)(?:-(\d+)([a-z])?)?$/u.exec(id);
  if (!parts || typeof name !== 'string' || !name.trim() || name.includes('.')) return;
  let level = 'macro';
  if (parts[2]) level = parts[3] ? 'micro' : 'sub';
  const parent = byId.get(parts[3] ? id.slice(0, -1) : parts[1]);
  if (level !== 'macro' && !parent) return;
  const qualified = [parent?.qualified_code || '闽.莆仙', name].join('.');
  if (byPath.has(qualified) || byId.has(id)) return;
  const row = {
    ...parent, level, qualified_code: qualified, [`${level}_code`]: id, [`${level}_2char`]: name,
  };
  byId.set(id, row);
  byPath.set(qualified, row);
  zoneOrder.push(name + { macro: '大片', sub: '小片', micro: '微片' }[level]);
  if (level === 'micro') microzones.push(row);
}

// Rebuild on each complete directory change. Never persist these labels as
// recording locations or use them to decide who may post in a region.
export function registerPuxianDirectory(dialects = []) {
  byPath.clear();
  byId.clear();
  points.clear();
  zoneOrder.length = 0;
  microzones.length = 0;
  const { names, points: links } = materials.puxianZones || {};
  const labels = new Map(Object.entries(names || {}));
  Object.entries(links || {}).forEach(([code, id]) => points.set(prefix + code, id));
  dialects.forEach((dialect) => {
    const code = identifier(dialect);
    const tag = tagOf(dialect);
    if (!code.startsWith(prefix) || !tag) return;
    levels.forEach((level) => {
      const id = tag[`${level}_code`];
      const name = tag[`${level}_2char`];
      if (id && name) labels.set(id, name);
    });
    if (tag.micro_code) points.set(code, tag.micro_code);
  });
  Object.entries(macros).forEach(([id, name]) => addZone(id, name));
  // The input JSON and paginated directory need not be parent-first.
  const entries = [...labels].sort(([a], [b]) => a.localeCompare(b, 'en', { numeric: true }));
  entries.forEach(([id, name]) => addZone(id, name));
}
registerPuxianDirectory();

// Detail responses may arrive before the full directory. Use an explicit
// complete tag on that row only. Never infer a point from an unrelated code.
function inlineZone(tag) {
  if (!tag || !Object.prototype.hasOwnProperty.call(macros, tag.macro_code)) return null;
  const parts = [macros[tag.macro_code]];
  let level = 'macro';
  if (tag.sub_code || tag.micro_code) {
    if (typeof tag.sub_code !== 'string' || !tag.sub_2char
      || !tag.sub_code.startsWith(`${tag.macro_code}-`)) return null;
    parts.push(tag.sub_2char);
    level = 'sub';
  }
  if (tag.micro_code) {
    if (typeof tag.micro_code !== 'string' || !tag.micro_2char
      || tag.micro_code.slice(0, -1) !== tag.sub_code) return null;
    parts.push(tag.micro_2char);
    level = 'micro';
  }
  if (parts.some((part) => typeof part !== 'string' || part.includes('.'))) return null;
  return {
    ...tag, level, macro_2char: parts[0], qualified_code: prefix + parts.join('.'),
  };
}

export function taxonomyFor(node) {
  const code = identifier(node);
  if (code && !code.startsWith(prefix)) return null;
  if (byPath.has(code)) return byPath.get(code);
  const area = byPath.get(code.split('.').slice(0, 5).join('.'));
  if (area?.level === 'micro') return area;
  const tag = tagOf(node);
  const id = points.get(code) || tag?.micro_code || tag?.sub_code || tag?.macro_code;
  return byId.get(id) || inlineZone(tag);
}

export function zonePath(node) {
  const tag = taxonomyFor(node);
  if (!tag) return [];
  return [
    `${tag.macro_2char}大片`,
    tag.sub_code && `${tag.sub_2char}小片`,
    tag.micro_code && `${tag.micro_2char}微片`,
  ].filter(Boolean);
}

export function isZone(node) {
  const code = identifier(node);
  return byPath.has(code) || Boolean(code && code === inlineZone(tagOf(node))?.qualified_code);
}

// Read-only membership. Never use this for posting, grants or recording links.
export function inZone(point, scope) {
  const target = identifier(scope);
  if (!isZone(scope)) return false;
  const area = taxonomyFor(point)?.qualified_code;
  return area === target || Boolean(area?.startsWith(`${target}.`));
}
