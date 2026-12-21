import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import {
  mkdtempSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { createLocalLexicon, encodeTermFeatures, MAX_GRAPH_BYTES, SOURCE } from './runtime.mjs';

const cliPath = fileURLToPath(new URL('./lexicon.mjs', import.meta.url));
const temp = mkdtempSync(join(tmpdir(), 'local-lexicon-'));
const featured = join(temp, 'with-features');
const plain = join(temp, 'plain');
let bundle;

function command(...args) {
  return [cliPath, ...args];
}

function run(...args) {
  return JSON.parse(execFileSync(process.execPath, command(...args), { encoding: 'utf8' }));
}

function readBundle(directory) {
  const manifest = JSON.parse(readFileSync(join(directory, 'manifest.json'), 'utf8'));
  const compressed = readFileSync(join(directory, 'lexicon_graph.v1.json.gz'));
  const graphJson = gunzipSync(compressed).toString('utf8');
  const features = manifest.features
    ? readFileSync(join(directory, 'term_features.v1.int8.bin'))
    : undefined;
  return { manifest, compressed, graphJson, features };
}

function withGraphChange(change) {
  const graph = JSON.parse(bundle.graphJson);
  change(graph);
  const graphJson = JSON.stringify(graph);
  const manifest = structuredClone(bundle.manifest);
  manifest.graph.decodedBytes = Buffer.byteLength(graphJson);
  return { ...bundle, manifest, graphJson };
}

before(() => {
  run('build', featured, '--features');
  run('build', plain);
  bundle = readBundle(featured);
});

after(() => rmSync(temp, { recursive: true, force: true }));

test('writes repeatable gzip, manifest and keyword-feature bytes', () => {
  const replay = join(temp, 'repeat');
  run('build', replay, '--features');
  assert.deepEqual(readBundle(replay), bundle);
});

test('offline demo embeds only the filtered bundle and refuses to overwrite a file', () => {
  const file = join(temp, 'demo.html');
  execFileSync(process.execPath, command('demo', file));
  const html = readFileSync(file, 'utf8');
  assert.ok(html.includes(bundle.compressed.toString('base64')));
  assert.ok(html.includes(bundle.features.toString('base64')));
  assert.match(html, /connect-src 'none'/);
  assert.doesNotMatch(html, /__LEXICON_|夹具标记|demo-(private|retracted|pending|unknown)/);
  assert.notEqual(spawnSync(process.execPath, command('demo', file)).status, 0);
  assert.equal(readFileSync(file, 'utf8'), html);
});

test('exports only allow-listed approved public rows and edges', () => {
  const graph = JSON.parse(bundle.graphJson);
  assert.equal(graph.entries.length, 5);
  assert.deepEqual(graph.relations, [
    ['demo-star-cup', 'demo-lamp-tray'],
    ['demo-lamp-tray', 'demo-tool-box'],
  ]);
  assert.doesNotMatch(bundle.graphJson, /夹具标记|demo-(private|retracted|pending|unknown)/);
  assert.equal(bundle.features.length, 5 * bundle.manifest.features.dimensions);
});

test('CLI loads verified package and returns a direct hit and exactly one hop', () => {
  const { notice, matches, related } = run('query', featured, '星灯盏');
  assert.match(notice, /临时参考，未入库/);
  assert.deepEqual(matches.map(({ id }) => id), ['demo-star-cup']);
  assert.deepEqual(related, [{
    id: 'demo-lamp-tray', headword: '托灯盘', gloss: '安放灯盏的灯架',
    relatedTo: 'demo-star-cup', relation: 'fixture-direct', source: SOURCE,
  }]);
  const empty = run('query', featured, '私有夹具标记');
  assert.deepEqual(empty.matches, []);
  assert.deepEqual(empty.related, []);
});

test('client accepts normalized input and produces no related guesses without hits', () => {
  const { search } = createLocalLexicon(bundle);
  assert.equal(search('　晨铃　').matches[0].id, 'demo-morning-bell');
  [null, ' ', '···', '独立空查询', '字'.repeat(121)].forEach((query) => {
    assert.deepEqual(search(query).matches, []);
    assert.deepEqual(search(query).related, []);
  });
});

test('BM25F favors headwords, retrieves unspaced Han and preserves single-character lookups', () => {
  const { search } = createLocalLexicon(readBundle(plain));
  assert.deepEqual(search('灯盏').matches.map(({ id }) => id), [
    'demo-river-cup', 'demo-star-cup', 'demo-lamp-tray',
  ]);
  assert.equal(search('夜间照明').matches[0].id, 'demo-star-cup');
  assert.equal(search('灯').matches.length, 3);
  assert.equal(search('河灯盏').matches[0].id, 'demo-river-cup');
});

test('neighbor links are attached to their immediate source and do not expand transitively', () => {
  const { neighbors } = createLocalLexicon(bundle);
  assert.deepEqual(neighbors('demo-star-cup').map(({ id }) => id), ['demo-lamp-tray']);
  assert.deepEqual(neighbors('demo-lamp-tray').map(({ id }) => id), ['demo-star-cup', 'demo-tool-box']);
  assert.deepEqual(neighbors('demo-private'), []);
});

test('optional INT8 feature dot product reranks lexical ties only', () => {
  const rows = [
    { id: 'demo-left', headword: '甲案', gloss: '浑浊间照' },
    { id: 'demo-right', headword: '乙案', gloss: '书刊照明' },
  ].map((row) => ({ ...row, status: 'approved', visibility: 'public' }));
  const variant = withGraphChange((graph) => {
    graph.entries = rows;
    graph.relations = [];
  });
  const features = Buffer.concat(rows.map(({ headword, gloss }) => (
    Buffer.from(encodeTermFeatures(`${headword} ${gloss}`))
  )));
  variant.manifest.features.bytes = features.length;
  const plainManifest = { ...variant.manifest, features: null };
  const lexical = createLocalLexicon({ ...variant, manifest: plainManifest, features: undefined });
  const ranked = createLocalLexicon({ ...variant, features });
  assert.deepEqual(lexical.search('夜间照明').matches.map(({ id }) => id), ['demo-left', 'demo-right']);
  assert.deepEqual(ranked.search('夜间照明').matches.map(({ id }) => id), ['demo-right', 'demo-left']);
  assert.deepEqual(ranked.search('甲案 夜间照明').matches.map(({ id }) => id), ['demo-left', 'demo-right']);
});

test('client rejects unsupported headers, wrong sources and inconsistent sizes', () => {
  [
    (manifest) => { manifest.schemaVersion = 2; },
    (manifest) => { manifest.source = 'unapproved-data'; },
    (manifest) => { manifest.scope = 'other-dialect'; },
    (manifest) => { manifest.revision = 2; },
    (manifest) => { manifest.graph.decodedBytes += 1; },
    (manifest) => { manifest.graph.decodedBytes = MAX_GRAPH_BYTES + 1; },
  ].forEach((mutate) => {
    const manifest = structuredClone(bundle.manifest);
    mutate(manifest);
    assert.throws(() => createLocalLexicon({ ...bundle, manifest }), /Invalid synthetic lexicon/);
  });
});

test('client rejects unknown fields, withdrawn/private rows and invalid graph links', () => {
  [
    (graph) => { graph.entries[0].mediaUrl = 'fixture-private-audio'; },
    (graph) => { graph.entries[0].visibility = 'private'; },
    (graph) => { graph.entries[0].status = 'withdrawn'; },
    (graph) => { graph.entries[0].id = graph.entries[1].id; },
    (graph) => { graph.relations.push(['demo-star-cup', 'demo-missing']); },
    (graph) => { graph.relations.push(['demo-star-cup', 'demo-star-cup']); },
  ].forEach((mutate) => {
    assert.throws(() => createLocalLexicon(withGraphChange(mutate)), /Invalid synthetic lexicon/);
  });
});

test('client rejects missing, truncated, changed or unexpected feature bytes', () => {
  const altered = Buffer.from(bundle.features);
  altered[0] ^= 1;
  [undefined, altered.subarray(1), altered].forEach((features) => {
    assert.throws(() => createLocalLexicon({ ...bundle, features }), /feature/);
  });
  assert.throws(() => createLocalLexicon({
    ...readBundle(plain),
    features: bundle.features,
  }), /unexpected features/);
});

test('CLI rejects altered gzip bytes and bounds decompression before lookup', () => {
  const changed = join(temp, 'corrupt');
  run('build', changed);
  const { manifest, compressed } = readBundle(changed);
  const binary = join(changed, 'lexicon_graph.v1.json.gz');
  const altered = Buffer.from(compressed);
  altered[0] ^= 1;
  writeFileSync(binary, altered);
  const invalidChecksum = spawnSync(process.execPath, command('query', changed, '星灯盏'));
  assert.equal(invalidChecksum.status, 1);
  assert.match(invalidChecksum.stderr.toString(), /checksum/);
  writeFileSync(binary, compressed);
  manifest.graph.decodedBytes = 10;
  writeFileSync(join(changed, 'manifest.json'), JSON.stringify(manifest));
  const capped = spawnSync(process.execPath, command('query', changed, '星灯盏'));
  assert.equal(capped.status, 1);
  assert.equal(capped.stdout.length, 0);
  assert.match(capped.stderr.toString(), /10 bytes/);
});

test('CLI does not overwrite an existing bundle or accept a substitute fixture', () => {
  const exists = spawnSync(process.execPath, command('build', featured));
  assert.equal(exists.status, 1);
  assert.deepEqual(readBundle(featured), bundle);
  const unexpectedInput = spawnSync(process.execPath, command('build', join(temp, 'other'), 'fixture.json'));
  assert.equal(unexpectedInput.status, 1);
  assert.match(unexpectedInput.stderr.toString(), /Usage/);
});
