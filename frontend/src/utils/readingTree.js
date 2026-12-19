import { canonicalDialectCode, readingLocation } from './dialectTree';
import { readingPlace } from './readingContext';
import { microzones, taxonomyFor } from './puxianTaxonomy';

function paths(dialect) {
  const code = canonicalDialectCode(dialect?.qualified_code);
  const area = taxonomyFor(code === dialect?.qualified_code ? dialect : code);
  if (!area) return [];
  return [
    [area.macro_code, area.macro_2char],
    [area.sub_code, area.sub_2char],
    [area.micro_code, `${area.micro_2char}微片`],
  ].filter(([id]) => id);
}

// A single row remains a one-tap target. Forks get disclosures; chains of
// one child collapse into one caption. Flatten the visible nodes so H5 and
// mini programs use the same DOM order and need no recursive components.
export default function readingTree(items, {
  dialect, key, activeKey, expanded = {},
}) {
  const order = new Map();
  microzones.forEach((zone, index) => {
    [zone.macro_code, zone.sub_code, zone.micro_code].forEach((id) => {
      if (!order.has(id)) order.set(id, index);
    });
  });
  const leaves = items.map((item, index) => {
    const point = dialect(item);
    const id = key(item);
    const code = canonicalDialectCode(point?.qualified_code);
    return {
      item,
      index,
      key: id,
      branch: false,
      selected: id === activeKey,
      point,
      path: paths(point),
      place: code || point?.id || id,
    };
  });
  const rows = [];
  function walk(list, level, depth, trail, solo = true) {
    const groups = new Map();
    list.forEach((leaf) => {
      const part = leaf.path[level];
      const id = part?.[0] || '';
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(leaf);
    });
    const rank = (id) => order.get(id) ?? Number.MAX_SAFE_INTEGER;
    const ids = [...groups.keys()].sort((a, b) => rank(a) - rank(b));
    ids.forEach((id) => {
      const children = groups.get(id);
      const count = new Set(children.map((row) => row.place)).size;
      if (!id || count < 2) {
        children.forEach((leaf) => {
          const label = depth && leaf.path.length
            ? readingLocation(leaf.point, { detailed: true })
            : readingPlace(leaf.point, leaf.item?.location);
          rows.push({ ...leaf, depth, label });
        });
        return;
      }
      const path = [...trail, children[0].path[level][1]];
      const next = new Set(children.map((leaf) => leaf.path[level + 1]?.[0]));
      if (level === 0 && next.size === 1 && !next.has(undefined)) {
        walk(children, level + 1, depth, path, ids.length === 1);
        return;
      }
      // A lone microzone already appears beside its individual points.
      if (level === 2 && ids.length === 1) {
        walk(children, level + 1, depth, []);
        return;
      }
      const node = `zone-${id}`;
      const selected = children.some((leaf) => leaf.selected);
      const open = expanded[node] ?? (selected || (solo && ids.length === 1) || count <= 2);
      rows.push({
        key: node, label: path.join(' · '), depth, branch: true, open, count, selected,
      });
      if (open) walk(children, level + 1, depth + 1, []);
    });
  }
  walk(leaves, 0, 0, []);
  return rows;
}
