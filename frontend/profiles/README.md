# Station configuration

The checked-in station profiles use reserved DNS names and invented mini program IDs. Replace the example settings in a deployment copy. For a fixed environment the API and H5 values must agree with the catalog. The regional build command also accepts the environment variables listed by `scripts/build-station.mjs --help`.

The application can run with an empty accent catalog. To supply material that a particular deployment owns, set `STATION_MATERIALS_FILE` to a JSON file path when building the front end. Its contents are shipped to clients of that deployment. The default `empty-materials.json` contains no records.

All fields are optional. Set `accentRoot` to the exact qualified root of the corresponding survey. A catalog with another root cannot reuse its point keys, even if the local place names match. Older packs without this field cover `闽.莆仙`. This setting does not publish a backend survey or grant access to one. `questions` is an array of objects with `key`, `title`, `prompt`, `options` (each with a key and label), and `sources` (an array of public labels). `pointOptions`, `pointNotes`, `clueNotes` and `missingClueNotes` are keyed by local accent code without the regional prefix. `sliceOptions` is keyed by the catalog's slice key. `samples` maps a question key to its sample spelling. `exampleForms` maps a question key and an answer key to an array of allowed transcriptions. Readings still require matching evidence for the selected accent. `defaultLeft` and `defaultRight` can select initial comparison points by qualified code.

Regional display settings may supply `displayNames`, `accentNotes`, `codeAliases`, `placeParents`, and `sliceNames`. A `codeAliases` pair may use full paths or omit the common `闽.莆仙.` prefix on both sides. `searchSuggestions` is an optional list of starting queries. For a deployment with a licensed rare-character font, set `VITE_RARE_HAN_FONT_PATH` to its root-relative WOFF path on the API origin.

Account recovery and feedback require an operator-provided `VITE_ORIGINAL_RECOVERY_URL`, `VITE_FEEDBACK_URL` or `VITE_FEEDBACK_MINI_APPID` for the respective link. The public builds do not send user records to another site by default.

## Puxian reading materials

See [station registration](../../docs/stations/README.md), [export options](../../docs/stations/build.md) and the [Hinghwa example](../../docs/stations/pxm/README.md).

The [zone index](../src/utils/puxianTaxonomy.js) provides the broad Puxian division names. The public dialect directory supplies more specific zone names and point memberships through `taxonomy_v2`. For operation before the directory loads or without an external connection, the station material file can also contain the following optional fields.

- `puxianZones` accepts the object produced by `tools/materials/dialect_seed/build_reading_zones.py`. Its `names` map uses zone IDs as keys and short labels as values. Its `points` map connects point codes without the `闽.莆仙.` prefix to microzone IDs. Directory tags take precedence when the full catalog loads.
- `puxianRules` accepts the output of `tools/materials/derive_puxian_rules.py`. It contains a qualified `source` and `targets` keyed by qualified dialect code. Without a rule, the interface keeps the recorded form and skips the projected spelling.
- `bucToneMasks` controls the optional BUC transcription. Each final maps to a mask with one encoded character per initial. See the [transcription code](../src/utils/puxianBuc.js) for the expected order and encoding. Missing coverage falls back to the default spelling.

Set `VITE_PINYIN_AUDIO_BASE_URL` to a public HTTPS directory of authorized samples for the Puxian city spelling guide. Supply the variable to the **web container at startup** for a shared H5 image, or at **build time** for standalone exports and mini programs. The web container accepts a DNS host, an optional port and simple path segments such as `https://media.example.invalid/guide/city/`. This URL is visible to users. Keep credentials, signed parameters and private recordings out of the directory. Allow the host in the mini program's media configuration.

The player appends the URL-encoded symbol and `.mp3`. Check a consonant and a tone on the published page after replacing the image. If a sample is missing, the player can offer an exact public recording or a separately identified synthetic reading. Without an explicit directory it only uses those alternatives.

## Listening challenge

The optional `challengePack` belongs to the material file's `accentRoot`. Set
`challengePack.root` to that same qualified code and provide at least three
unique entries in `challengePack.mishearings`. A supplied pack replaces the
built-in questions, including when the supplied list is empty. For each
question use a short stable string `id`, original `scene`, `speaker` and
`misheard` text, three distinct short `options` and their exact `answer`
string. Check `headword`, `spelling`, `ipa` and `explanation` against the
station's authorized material before publishing. An optional positive integer
`recordingId` must identify a public reading of that word by the indicated
speaker or locality in this station. Never substitute a random town sample.
When no matching recording is provided, supported IPA receives a labelled
synthetic illustration.

To supply a verified reference for a survey contrast, set
`challengePack.demos[qualifiedPointCode][questionKey][observedOption]` to
the exact IPA. Only observed point-to-point differences produce cards.
The default empty materials file has no point evidence. Browsing a Puxian
scope can still load the six city questions in
[the seed file](../src/utils/puxianChallengeSeed.js). Fixed non-Puxian builds
exclude this file. A shared build checks the current station and scope before use.

## Citation previews

An operator may include an optional public `citationProjections` object in
`STATION_MATERIALS_FILE`. See the [invented example](../tests/unit/ProjectedCitation.test.js).
Use a unique versioned `projection-…` identifier per rule. Each rule declares
`station`, exact source codes in `sources`, a `target` code, `register` (文 or 白),
`sourcePlan`, accepted `sourceIpa` values, projected `spelling` and `ipa`, and a
short public `basis`. Only a unique match on a reviewed citation may provide a
preview. No connected speech or inherited projection is inferred from this pack.

For playback, provide the same public object under `citationProjections` in
[`citation-projections.json`](../../backend/guantou/PUBLIC_MATERIALS.md).
The existing regional speech service must already be available to the station.
Missing or mismatched playback configuration leaves the source readable.
Use only material cleared for distribution in the client bundle.
