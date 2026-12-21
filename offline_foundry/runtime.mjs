// This prototype accepts the synthetic bundle format only.
export const SCHEMA_VERSION = 1;
export const SOURCE = 'repository-synthetic-lexicon';
export const SCOPE = 'synthetic-demo';
export const MAX_GRAPH_BYTES = 1024 * 1024;
export const MAX_COMPRESSED_BYTES = 512 * 1024;
export const MAX_MANIFEST_BYTES = 4096;
export const MAX_ENTRIES = 2000;
const MAX_RELATIONS = 6000;
const MAX_QUERY_LENGTH = 120;
const RESULT_LIMIT = 8;
const ACCESS = 'public';
const STATUS = 'approved';
export const RESULT_NOTICE = '合成示例 · 本机检索建议 · 临时参考，未入库';

// These are explicit demo features. They carry no model weights or audio.
const TERMS = ['夜间', '照明', '灯具', '清晨', '传递', '灯架', '工具', '收纳'];
export const FEATURE_DIMENSIONS = TERMS.length;

function requireValid(condition, field) {
  if (!condition) throw new Error(`Invalid synthetic lexicon bundle: ${field}`);
}

function hasFields(value, fields) {
  return value && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).length === fields.length
    && fields.every((field) => Object.prototype.hasOwnProperty.call(value, field));
}

function validCount(value, max) {
  return Number.isInteger(value) && value > 0 && value <= max;
}

function validSyntheticId(value) {
  return typeof value === 'string' && /^demo-[a-z0-9-]{1,40}$/.test(value);
}

function validText(value, limit) {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= limit;
}

function validDigest(value) {
  return typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
}

export function utf8Length(value) {
  let bytes = 0;
  for (let index = 0; index < value.length; index += 1) {
    const codePoint = value.codePointAt(index);
    if (codePoint > 0xffff) {
      bytes += 4;
      index += 1;
    } else if (codePoint > 0x7ff) {
      bytes += 3;
    } else {
      bytes += codePoint > 0x7f ? 2 : 1;
    }
  }
  return bytes;
}

export function validateManifest(manifest) {
  requireValid(hasFields(manifest, [
    'schemaVersion', 'revision', 'source', 'scope', 'graph', 'features',
  ]), 'manifest shape');
  const {
    schemaVersion, revision, source, scope, graph, features,
  } = manifest;
  requireValid(schemaVersion === SCHEMA_VERSION && validCount(revision, 999999), 'version');
  requireValid(source === SOURCE && scope === SCOPE, 'source or scope');
  requireValid(hasFields(graph, ['bytes', 'decodedBytes', 'sha256'])
    && validCount(graph.bytes, MAX_COMPRESSED_BYTES)
    && validCount(graph.decodedBytes, MAX_GRAPH_BYTES)
    && validDigest(graph.sha256), 'graph descriptor');
  requireValid(features === null || (
    hasFields(features, ['bytes', 'dimensions', 'sha256'])
    && features.dimensions === FEATURE_DIMENSIONS
    && validCount(features.bytes, MAX_ENTRIES * FEATURE_DIMENSIONS)
    && validDigest(features.sha256)
  ), 'feature descriptor');
}

function parseGraph(manifest, graphJson) {
  requireValid(typeof graphJson === 'string'
    && graphJson.length <= MAX_GRAPH_BYTES
    && utf8Length(graphJson) === manifest.graph.decodedBytes, 'decoded graph size');
  const graph = JSON.parse(graphJson);
  requireValid(hasFields(graph, ['source', 'scope', 'revision', 'entries', 'relations'])
    && graph.source === manifest.source
    && graph.scope === manifest.scope
    && graph.revision === manifest.revision, 'graph header');
  requireValid(Array.isArray(graph.entries) && validCount(graph.entries.length, MAX_ENTRIES)
    && Array.isArray(graph.relations) && graph.relations.length <= MAX_RELATIONS, 'graph counts');
  return graph;
}

function normalize(text) {
  return text.normalize('NFKC').toLowerCase().trim().replace(/\s+/gu, ' ');
}

function indexGraph(graph) {
  const byId = new Map();
  graph.entries.forEach((entry, row) => {
    requireValid(hasFields(entry, ['id', 'headword', 'gloss', 'visibility', 'status'])
      && validSyntheticId(entry.id) && !byId.has(entry.id)
      && validText(entry.headword, 48) && validText(entry.gloss, 160)
      && entry.visibility === ACCESS && entry.status === STATUS, 'entry shape or access');
    byId.set(entry.id, {
      id: entry.id,
      headword: entry.headword,
      gloss: entry.gloss,
      row,
      neighbors: new Set(),
      headwordKey: normalize(entry.headword),
      glossKey: normalize(entry.gloss),
    });
  });
  graph.relations.forEach((relation) => {
    requireValid(Array.isArray(relation) && relation.length === 2, 'relation shape');
    const [left, right] = relation.map((id) => byId.get(id));
    requireValid(left && right && left !== right, 'relation endpoints');
    left.neighbors.add(right.id);
    right.neighbors.add(left.id);
  });
  return byId;
}

export function encodeTermFeatures(text) {
  const key = normalize(text);
  return Int8Array.from(TERMS, (term) => (key.includes(term) ? 127 : 0));
}

function readFeatures(manifest, features, entries) {
  if (manifest.features === null) {
    requireValid(features === undefined, 'unexpected features');
    return null;
  }
  requireValid(features instanceof Uint8Array
    && features.byteLength === manifest.features.bytes
    && features.byteLength === entries.length * FEATURE_DIMENSIONS, 'feature size');
  const rows = Int8Array.from(features);
  entries.forEach(({ headword, gloss }, row) => {
    const expected = encodeTermFeatures(`${headword} ${gloss}`);
    requireValid(
      expected.every((value, index) => rows[row * FEATURE_DIMENSIONS + index] === value),
      'features must match the public graph',
    );
  });
  return rows;
}

const FIELDS = [
  { key: 'headwordKey', weight: 3.0, normalization: 0.25 },
  { key: 'glossKey', weight: 1.0, normalization: 0.75 },
];
const SATURATION = 1.2;
const HAN = /\p{Script=Han}/u;
const TERMS_PATTERN = /\p{Script=Han}+|(?:(?!\p{Script=Han})[\p{L}\p{M}\p{N}])+/gu;

function tokens(text, indexing = false) {
  return (text.match(TERMS_PATTERN) || []).flatMap((part) => {
    if (!HAN.test(part)) return [part];
    const characters = [...part];
    const pairs = characters.slice(1).map((character, index) => characters[index] + character);
    return indexing || !pairs.length ? [...characters, ...pairs] : pairs;
  });
}

function fieldVector(text) {
  const terms = tokens(text, true);
  const counts = new Map();
  for (const term of terms) counts.set(term, (counts.get(term) || 0) + 1);
  return { counts, length: terms.length };
}

function createRanking(entries) {
  const documentFrequency = new Map();
  const lengths = FIELDS.map(() => 0);
  const vectors = entries.map((entry) => {
    const documentTerms = new Set();
    const fields = FIELDS.map(({ key }, index) => {
      const field = fieldVector(entry[key]);
      lengths[index] += field.length;
      for (const term of field.counts.keys()) documentTerms.add(term);
      return field;
    });
    for (const term of documentTerms) {
      documentFrequency.set(term, (documentFrequency.get(term) || 0) + 1);
    }
    return fields;
  });
  const averages = lengths.map((length) => length / entries.length || 1);

  return (row, terms) => terms.reduce((score, term) => {
    const frequency = documentFrequency.get(term);
    if (!frequency) return score;
    const weightedFrequency = FIELDS.reduce((total, field, index) => {
      const { counts, length } = vectors[row][index];
      const normalization = 1 - field.normalization
        + field.normalization * length / averages[index];
      return total + field.weight * (counts.get(term) || 0) / normalization;
    }, 0);
    const idf = Math.log1p((entries.length - frequency + 0.5) / (frequency + 0.5));
    return score + idf * (SATURATION + 1) * weightedFrequency / (SATURATION + weightedFrequency);
  }, 0);
}

function featureScore(row, queryFeatures, features) {
  if (!features) return 0;
  return queryFeatures.reduce((sum, value, index) => (
    sum + value * features[row * FEATURE_DIMENSIONS + index]
  ), 0);
}

function identify({ id, headword, gloss }) {
  return { id, headword, gloss };
}

// Storage, decompression and transport stay outside the search runtime.
export function createLocalLexicon({ manifest, graphJson, features }) {
  validateManifest(manifest);
  const graph = parseGraph(manifest, graphJson);
  const byId = indexGraph(graph);
  const featureRows = readFeatures(manifest, features, graph.entries);
  const entries = [...byId.values()];
  const rank = createRanking(entries);

  function neighbors(id) {
    const entry = byId.get(id);
    return entry ? [...entry.neighbors].slice(0, RESULT_LIMIT).map((neighbor) => ({
      ...identify(byId.get(neighbor)),
      relatedTo: id,
      relation: 'fixture-direct',
      source: SOURCE,
    })) : [];
  }

  return {
    neighbors,
    search(text) {
      const matches = [];
      const related = [];
      const result = { notice: RESULT_NOTICE, matches, related };
      if (typeof text !== 'string' || text.length > MAX_QUERY_LENGTH) return result;
      const query = normalize(text);
      if (!query || query.length > MAX_QUERY_LENGTH) return result;
      const terms = [...new Set(tokens(query))];
      if (!terms.length) return result;

      const exact = entries.filter(({ headwordKey }) => headwordKey === query);
      const queryFeatures = encodeTermFeatures(query);
      const top = (exact.length ? exact : entries).map((entry) => ({
        entry,
        score: rank(entry.row, terms),
        featureScore: featureScore(entry.row, queryFeatures, featureRows),
      })).filter(({ score }) => exact.length || score > 0)
        .sort((left, right) => right.score - left.score || right.featureScore - left.featureScore)
        .slice(0, RESULT_LIMIT);

      const seen = new Set(top.map(({ entry }) => entry.id));
      top.forEach(({ entry }) => {
        matches.push(identify(entry));
        for (const node of neighbors(entry.id)) {
          if (!seen.has(node.id) && related.length < RESULT_LIMIT) {
            seen.add(node.id);
            related.push(node);
          }
        }
      });
      return result;
    },
  };
}
