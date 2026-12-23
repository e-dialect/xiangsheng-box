const FLATTEN_LIMIT = 7;

function codeOf(dialect) {
  const code = typeof dialect === 'string' ? dialect : dialect?.qualified_code;
  return typeof code === 'string' && /^[^./\s]+(?:\.[^./\s]+)*$/u.test(code) ? code : '';
}

export function matchesDialect(dialect, prefix = '') {
  if (prefix === '') return true;
  const code = codeOf(dialect);
  return typeof prefix === 'string' && Boolean(codeOf(prefix))
    && (code === prefix || code.startsWith(`${prefix}.`));
}

function pathOf(code) {
  const segments = code.split('.');
  return segments.map((_, index) => segments.slice(0, index + 1).join('.'));
}

function dialectLabels(dialects) {
  const labels = new Map();
  dialects.forEach((dialect) => {
    const code = codeOf(dialect);
    if (!code) return;
    const parts = pathOf(code);
    if (dialect.path_names?.length === parts.length && Array.isArray(dialect.path_names)) {
      parts.forEach((part, index) => {
        const name = dialect.path_names[index];
        if (name && !labels.has(part)) labels.set(part, { name });
      });
    }
    if (dialect.name) labels.set(code, dialect);
  });
  return labels;
}

function makeNode(code = '', labels = new Map()) {
  const metadata = labels.get(code);
  return {
    code,
    name: metadata?.name || code.split('.').pop() || '全部',
    sortOrder: metadata?.sort_order ?? 0,
    id: metadata?.id ?? 0,
    rows: [],
    children: new Map(),
  };
}

function indexBranches(rows, getDialect, catalog = []) {
  const dialects = rows.map((row) => getDialect(row));
  const labels = dialectLabels([...dialects, ...catalog]);
  const root = makeNode();
  const nodes = new Map([['', root]]);
  const unclassified = [];

  rows.forEach((row, index) => {
    const code = codeOf(dialects[index]);
    const entry = { row, index };
    if (!code) {
      unclassified.push(entry);
      return;
    }
    const node = pathOf(code).reduce((parent, part) => {
      if (!nodes.has(part)) {
        const child = makeNode(part, labels);
        nodes.set(part, child);
        parent.children.set(part, child);
      }
      return nodes.get(part);
    }, root);
    node.rows.push(entry);
  });

  return {
    root, nodes, labels, unclassified,
  };
}

function orderedChildren(node) {
  return [...node.children.values()].sort((left, right) => (
    left.sortOrder - right.sortOrder || left.id - right.id
  ));
}

function countPlaces(node) {
  return Number(node.rows.length > 0) + [...node.children.values()]
    .reduce((count, child) => count + countPlaces(child), 0);
}

function effectivePlaces(node) {
  const children = orderedChildren(node).flatMap(effectivePlaces);
  return node.rows.length ? [node, ...children] : children;
}

export function createDialectFilterTree(dialects, catalog = []) {
  const { root, nodes, labels } = indexBranches(dialects, (dialect) => dialect, catalog);
  function labelFor(code) {
    return nodes.get(code)?.name || labels.get(code)?.name || code.split('.').pop();
  }

  return {
    view(activePrefix = '') {
      const scope = nodes.get(activePrefix);
      // At a leaf keep the other nearby choices one action away.
      let branch = scope;
      if (scope && !scope.children.size && activePrefix) {
        const ancestors = ['', ...pathOf(activePrefix).slice(0, -1)];
        branch = ancestors.map((code) => nodes.get(code))
          .find((node) => countPlaces(node) <= FLATTEN_LIMIT && countPlaces(node) > 1) || scope;
      }
      while (branch && !branch.rows.length && branch.children.size === 1) {
        [branch] = branch.children.values();
      }

      let choices = [];
      if (branch) {
        const flatten = countPlaces(branch) <= FLATTEN_LIMIT;
        choices = flatten ? effectivePlaces(branch) : orderedChildren(branch);
        // A skipped branch with its own rows is still a selectable scope.
        if (!flatten && branch !== scope && branch.rows.length) {
          choices.unshift(branch);
        }
      }
      choices = choices.filter((node) => node !== scope);
      const byName = new Map();
      choices.forEach(({ name }) => byName.set(name, (byName.get(name) || 0) + 1));

      return {
        breadcrumbs: [
          { code: '', name: root.name },
          ...(codeOf(activePrefix)
            ? pathOf(activePrefix).map((code) => ({ code, name: labelFor(code) }))
            : []),
        ],
        choices: choices.map(({ code, name, children }) => {
          const path = pathOf(code).map(labelFor).join(' · ');
          return {
            code,
            name: byName.get(name) > 1 ? path : name,
            path,
            hasChildren: children.size > 0,
          };
        }),
      };
    },
  };
}

function text(value) {
  return typeof value === 'string' ? value.trim().normalize('NFC') : '';
}

function comparisonReading({ row }, getPronunciation) {
  const evidence = getPronunciation(row);
  if (evidence?.verified !== true || evidence.disputed) return null;
  const spelling = text(evidence.spelling);
  const scope = text(evidence.scope);
  const ipa = text(evidence.ipa).replace(/^\/(.+)\/$|^\[(.+)\]$/u, '$1$2')
    .trim().replace(/\s+/gu, ' ');
  if (!spelling || !scope || !ipa) return null;
  return {
    spelling, ipa, scope, signature: JSON.stringify([spelling, ipa, scope]),
  };
}

function rowGroup({ row, index }) {
  return { index, group: { kind: 'row', members: [row] } };
}

function homophoneGroup(node, readings, nodes) {
  const entries = readings.flatMap(({ entries: members }) => members).sort((a, b) => (
    a.index - b.index
  ));
  const placeCodes = [...new Set(readings.flatMap(({ places }) => places))];
  const { spelling, ipa, signature } = readings[0].reading;
  return {
    index: entries[0].index,
    group: {
      kind: 'homophones',
      key: JSON.stringify([node.code, signature]),
      qualified_code: node.code,
      name: node.name,
      spelling,
      ipa,
      places: placeCodes.map((code) => ({ qualified_code: code, name: nodes.get(code).name })),
      members: entries.map(({ row }) => row),
    },
  };
}

function rollUpBranch(node, getPronunciation, nodes) {
  const own = node.rows.map((entry) => comparisonReading(entry, getPronunciation));
  const children = orderedChildren(node).map((child) => (
    rollUpBranch(child, getPronunciation, nodes)
  ));
  const entries = [...node.rows, ...children.flatMap((child) => child.entries)];
  const places = [...(node.rows.length ? [node.code] : []),
    ...children.flatMap((child) => child.places)];
  const readings = [...own, ...children.map((child) => child.reading)];
  const first = readings[0];
  const reading = first && readings.every((item) => item?.signature === first.signature)
    ? first : null;
  const groups = node.rows.map(rowGroup);
  const siblings = new Map();

  children.forEach((child) => {
    if (!node.code || !child.reading) {
      groups.push(...child.groups);
      return;
    }
    const { signature } = child.reading;
    if (!siblings.has(signature)) siblings.set(signature, []);
    siblings.get(signature).push(child);
  });
  siblings.forEach((sameReading) => {
    if (sameReading.length === 1) groups.push(...sameReading[0].groups);
    else groups.push(homophoneGroup(node, sameReading, nodes));
  });
  return {
    entries, places, reading, groups,
  };
}

// The caller must explicitly attest that all pages in this comparison scope
// are present. Extractors must provide verified, comparable IPA only.
export function rollUpHomophonousSubtrees(rows, {
  getDialect, getPronunciation, complete = false, catalog = [],
} = {}) {
  const individual = (items) => items.map((row) => ({ kind: 'row', members: [row] }));
  if (complete !== true || !getDialect || !getPronunciation) return individual(rows);

  const { root, nodes, unclassified } = indexBranches(rows, getDialect, catalog);
  const { groups } = rollUpBranch(root, getPronunciation, nodes);
  return [...groups, ...unclassified.map(rowGroup)]
    .sort((left, right) => left.index - right.index).map(({ group }) => group);
}
