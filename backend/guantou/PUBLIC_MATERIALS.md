# Public backend without datasets

A fresh Django migration creates the schema and the existing dialect categories and initial points. Search, entries, audio, source records, topics and local tools populate as operators add material through existing review and publication workflows.

For optional site materials, set `BOX_PUBLIC_MATERIALS_DIR` to a directory outside the checkout. Restart the backend after updates to these files. Web endpoints start with empty datasets. Each import command that needs a dataset identifies the files to supply.

| Filename | Payload |
| --- | --- |
| `accent-directory.json` | Named groups, membership, place mappings and historical aliases consumed by `guantou.hinghwa_accents` |
| `places.json` | Object with a `places` array for the administrative directory |
| `phonology.json` | Object with `source`, `points` and `pairs` |
| `character-sites.json` | Object with `CHARACTER_SITES` mapping source locality labels to qualified codes |
| `character-register.json` | Object keyed by original source row, with the fields of `RegisterEvidence` |
| `reading-scheme.json`, `citation-tones.json` | Lookup tables consumed by the reading and citation algorithms |
| `atlas-background.json` | Bounds, basemap filenames and attributions, plus optional administrative overlay metadata. Set `BOX_ATLAS_ASSET_BASE_URL` to the operator's separately hosted assets |
| `atlas-boundaries.geojson` | Optional GeoJSON with administrative label coordinates. Host the downloadable boundaries separately and set their relative filename in the overlay metadata |
| `putian-place-directory.json` | Official division codes and village/community names grouped by dated public government sources |
| `puxian-taxonomy-v2.json`, `puxian-profiles-v2.json` | Public-only zone hierarchy and matching dialect introductions with qualified-code anchors |
| `editorial-index.json` | Object with `CONCEPTS`, `TOPICS` and `GRAPH` checked against imported book evidence |
| `kinship-index.json`, `kinship-import-metadata.json` | External kinship evidence anchors and optional import metadata |
| `redirect-exclusions.json` | Optional `SUBSTANTIVE_EXCLUSIONS` for operator-reviewed source redirects |
| `citation-projections.json` | Optional public [citation preview rules](../../frontend/profiles/README.md#citation-previews). The regional speech service checks the current station, rule ID, target and exact IPA before rendering a single citation. These previews stay outside the attested catalog. |
| `accent-examples.json` | Object keyed by site code, each with a label, qualified dialect code and optional citations |
| `wordcard.ttf`, `codepoints.txt` | Licensed TrueType font and hexadecimal Unicode coverage list for shareable word cards |
| `phone-model.json` | SHA-256 manifest for both external runtime files, with the runtime directory set separately by `HINGHWA_PHONE_MODEL_DIR` |

After provisioning a directory, run `python manage.py load_hinghwa_accents` to preview database changes. Use `--apply` after inspecting the preview. The remaining source, recording and local-tool import commands accept explicit external inputs.

Atlas overlays use an optional `administrative` object in `atlas-background.json` containing
`light`, `dark` and `source_url` paths relative to the asset base URL, plus pixel `width` and
`height`. Include a `label` object with longitude and latitude in the GeoJSON feature
properties to display each label alongside its name, level and tier.

Preview `python manage.py load_putian_place_directory --file /path/to/place-directory.json`
after loading the administrative points. Apply with `--apply` after review.
Preview `python manage.py sync_puxian_profiles_v2 --taxonomy /path/to/taxonomy.json --seed /path/to/profiles.json`
to update the descriptions of existing dialects. Add `--include-zones` to install the separate
classification tree. To apply, repeat the preview parameters with `--apply --confirm <digest>`.
Both commands can obtain their input paths from the material directory instead.
The five macrozones are 洋面清口片, 山海古鼻片, 仙溪圆唇片, 北山咬舌片, and 下路展唇片.

Station host and origin mappings are configurable through `BOX_STATION_HOSTS`, `BOX_MINI_API_HOSTS`, `BOX_PRODUCT_PROFILE_ORIGINS` or the station registry. Public object storage additionally uses `COS_PUBLIC_HOST`. Legacy sign-in requires explicit preview and issuer configuration and starts disabled. Example domains use the reserved `.invalid` suffix.

Archive projection tools require explicit operator-supplied `HINGHWA_ARCHIVE_BOOK_SOURCE_ID` and
`HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID`. These identify separate archive system roles.
For approved legacy avatars, configure `HINGHWA_ARCHIVE_MEDIA_HOST` and optionally
`HINGHWA_ARCHIVE_MEDIA_ALIAS` as bare DNS names on both sides of the projection.
The importer accepts HTTPS paths on the configured host only. These options do not
authorize private storage reads or configure the public upload host.
