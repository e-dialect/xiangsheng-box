import { canonicalDialectCode, dialectPathNames } from './dialectTree';
import { publicName, publicDialectNames } from './dialectPublicNames';
import { readingRoot } from './regionalReadings';
import { isZone, taxonomyFor } from './puxianTaxonomy';

function codeOf(point) {
  return canonicalDialectCode(point?.qualified_code);
}

// Use only public dialect references. In particular, neither the name nor the
// coordinates of a recording location describe the speaker's accent.
function pathFor(point, code) {
  const root = readingRoot(point);
  const depth = root.split('.').length;
  const parts = code.split('.');
  const actual = code === point.qualified_code ? point : code;
  const zone = taxonomyFor(actual);
  const { common, regions } = publicDialectNames(point);
  const named = Array.isArray(point.path_names) && point.path_names.length === parts.length;
  // A code alone can identify a node, but does not supply a public label.
  if (!zone && !common && !named && !point.name) return [];
  const full = dialectPathNames(point);
  const names = full.length === parts.length ? full : [];
  const nameAt = (index) => {
    const name = names[index];
    const explicit = named || name === point.name || name !== parts[index];
    return explicit || /\p{Script=Han}/u.test(name || '') ? publicName(name) : '';
  };
  const path = [{ key: root, name: common || nameAt(depth - 1) }];
  if (zone) {
    ['macro', 'sub', 'micro'].forEach((level) => {
      const key = zone[`${level}_code`];
      const label = publicName(zone[`${level}_2char`]);
      if (key) path.push({ key, name: label && level === 'micro' ? `${label}微片` : label });
    });
    if (!isZone(actual)) {
      path.push({ key: code, name: publicName(point.name) || nameAt(parts.length - 1) });
    }
    return path;
  }
  for (let index = depth; index < parts.length; index += 1) {
    const label = common && regions.length === parts.length - depth && regions[index - depth];
    path.push({ key: parts[index], name: label || nameAt(index) });
  }
  return path;
}

function branch() {
  return { children: new Map(), terminal: false };
}

function caption(parts) {
  return [...new Set(parts.map((item) => item.name).filter(Boolean))].join(' · ');
}

// Each fork marks a lowest common ancestor with at least one peer. Keep the
// first fork for orientation and the deepest for distinction, skipping chains
// with no alternatives. Identical points with multiple readings count once.
function distinguish(path, tree) {
  let node = tree;
  const forks = [];
  path.forEach(({ key }, index) => {
    if (node.children.size > 1 || node.terminal) forks.push(index);
    node = node.children.get(key);
  });
  if (node.children.size) forks.push(path.length - 1);
  if (!forks.length) return '';
  const first = forks[0];
  const last = forks.at(-1);
  if (last !== first) return caption([path[first], path[last]]);
  const here = path[first].name;
  const next = path[first + 1]?.name;
  if (next && here !== next && here !== `${next}微片`) return caption(path.slice(first, first + 2));
  if (next) return caption(path.slice(Math.max(1, first - 1), first + 1)) || here;
  return caption(path.slice(Math.max(1, first - 1))) || caption(path);
}

// This index is local to the visible comparison. Never use its output as an
// identity, a grouping key, an access decision or a destination for writes.
export default function readingLabels(points) {
  if (points.length < 2) return () => '';
  const paths = new Map();
  const tree = branch();
  points.forEach((point) => {
    const code = codeOf(point);
    if (!code || paths.has(code) || code.split('.').some((part) => !part)) return;
    const path = pathFor(point, code);
    if (!path.length || !path.some((item) => item.name)) return;
    paths.set(code, path);
    let node = tree;
    path.forEach(({ key }) => {
      if (!node.children.has(key)) node.children.set(key, branch());
      node = node.children.get(key);
    });
    node.terminal = true;
  });
  const labels = new Map();
  const counts = new Map();
  if (paths.size > 1) {
    paths.forEach((path, code) => {
      const text = distinguish(path, tree);
      if (!text) return;
      labels.set(code, text);
      counts.set(text, (counts.get(text) || 0) + 1);
    });
  }
  // Homonymous branches must keep the public ancestors that separate them.
  labels.forEach((text, code) => {
    if (counts.get(text) > 1) labels.set(code, caption(paths.get(code)));
  });
  // Public filtering can leave even full paths identical. Let the caller
  // use its normal place label instead of showing an ambiguous caption.
  counts.clear();
  labels.forEach((text) => counts.set(text, (counts.get(text) || 0) + 1));
  labels.forEach((text, code) => {
    if (counts.get(text) > 1) labels.delete(code);
  });
  return (point) => labels.get(codeOf(point)) || '';
}
