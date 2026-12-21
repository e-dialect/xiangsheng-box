import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import {
  createLocalLexicon,
  encodeTermFeatures,
  FEATURE_DIMENSIONS,
  MAX_GRAPH_BYTES,
  MAX_MANIFEST_BYTES,
  SCHEMA_VERSION,
  SCOPE,
  SOURCE,
  validateManifest,
} from './runtime.mjs';

const MANIFEST_FILE = 'manifest.json';
const GRAPH_FILE = 'lexicon_graph.v1.json.gz';
const FEATURES_FILE = 'term_features.v1.int8.bin';
const FIXTURE = new URL('./lexicon-fixture.json', import.meta.url);

function digest(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function decode(bytes) {
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}

function createFixtureGraph() {
  const fixture = JSON.parse(readFileSync(FIXTURE, 'utf8'));
  const entries = fixture.entries.filter(({ source, visibility, status }) => (
    source === 'synthetic' && visibility === 'public' && status === 'approved'
  )).map(({
    id, headword, gloss, visibility, status,
  }) => ({
    id, headword, gloss, visibility, status,
  }));
  const ids = new Set(entries.map(({ id }) => id));
  return {
    source: SOURCE,
    scope: SCOPE,
    revision: fixture.revision,
    entries,
    relations: fixture.relations.filter(([left, right]) => ids.has(left) && ids.has(right)),
  };
}

function fixtureBundle(withFeatures) {
  const graph = createFixtureGraph();
  const graphJson = JSON.stringify(graph);
  const decoded = Buffer.from(graphJson);
  if (decoded.length > MAX_GRAPH_BYTES) throw new Error('Graph exceeds decoded size limit');
  const compressed = gzipSync(decoded);
  const features = withFeatures ? Buffer.from(graph.entries.flatMap(({ headword, gloss }) => (
    [...encodeTermFeatures(`${headword} ${gloss}`)]
  ))) : undefined;
  const manifest = {
    schemaVersion: SCHEMA_VERSION,
    revision: graph.revision,
    source: graph.source,
    scope: graph.scope,
    graph: {
      bytes: compressed.length,
      decodedBytes: decoded.length,
      sha256: digest(compressed),
    },
    features: features ? {
      bytes: features.length,
      dimensions: FEATURE_DIMENSIONS,
      sha256: digest(features),
    } : null,
  };
  createLocalLexicon({ manifest, graphJson, features });
  return { manifest, compressed, features };
}

function build(directory, withFeatures) {
  const { manifest, compressed, features } = fixtureBundle(withFeatures);
  // The output directory must be new. The manifest marks a completed bundle.
  mkdirSync(directory);
  writeFileSync(join(directory, GRAPH_FILE), compressed);
  if (features) writeFileSync(join(directory, FEATURES_FILE), features);
  writeFileSync(join(directory, MANIFEST_FILE), `${JSON.stringify(manifest, null, 2)}\n`);
  console.log(JSON.stringify(manifest, null, 2));
}

// Self-contained inspection page. Only the built-in fixture can be packaged.
function demo(file) {
  const { manifest, compressed, features } = fixtureBundle(true);
  const template = readFileSync(new URL('./demo.html', import.meta.url), 'utf8');
  const runtime = readFileSync(new URL('./runtime.mjs', import.meta.url));
  const html = template
    .replace('__LEXICON_MODULE__', runtime.toString('base64'))
    .replace('__LEXICON_MANIFEST__', Buffer.from(JSON.stringify(manifest)).toString('base64'))
    .replace('__LEXICON_GRAPH__', compressed.toString('base64'))
    .replace('__LEXICON_FEATURES__', features.toString('base64'));
  writeFileSync(file, html, { flag: 'wx' });
}

function readBounded(directory, file, maxBytes) {
  const path = join(directory, file);
  const stat = statSync(path);
  if (!stat.isFile() || stat.size > maxBytes) throw new Error(`Invalid size: ${file}`);
  const bytes = readFileSync(path);
  if (bytes.length > maxBytes) throw new Error(`Invalid size: ${file}`);
  return bytes;
}

function readVerified(directory, file, descriptor) {
  const bytes = readBounded(directory, file, descriptor.bytes);
  if (bytes.length !== descriptor.bytes || digest(bytes) !== descriptor.sha256) {
    throw new Error(`Invalid size or checksum: ${file}`);
  }
  return bytes;
}

function query(directory, text) {
  const manifest = JSON.parse(decode(readBounded(directory, MANIFEST_FILE, MAX_MANIFEST_BYTES)));
  validateManifest(manifest);
  const compressed = readVerified(directory, GRAPH_FILE, manifest.graph);
  const graphJson = decode(gunzipSync(compressed, {
    maxOutputLength: Math.min(manifest.graph.decodedBytes, MAX_GRAPH_BYTES),
  }));
  const features = manifest.features
    ? readVerified(directory, FEATURES_FILE, manifest.features)
    : undefined;
  const lexicon = createLocalLexicon({ manifest, graphJson, features });
  console.log(JSON.stringify(lexicon.search(text), null, 2));
}

try {
  const [command, directory, option, ...extra] = process.argv.slice(2);
  if (directory && !extra.length && command === 'build'
    && (option === undefined || option === '--features')) {
    build(directory, option === '--features');
  } else if (directory && !extra.length && command === 'query' && typeof option === 'string') {
    query(directory, option);
  } else if (directory && !extra.length && command === 'demo' && option === undefined) {
    demo(directory);
  } else {
    throw new Error('Usage: lexicon.mjs build NEW_DIRECTORY [--features] | query DIRECTORY TEXT | demo NEW_FILE');
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
