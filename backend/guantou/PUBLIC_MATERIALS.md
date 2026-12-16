# Public backend without datasets

A fresh Django migration creates the schema and broad dialect categories. Search, entries, audio, source records, topics and local tools populate as operators add material through existing review and publication workflows.

For optional site materials, set `BOX_PUBLIC_MATERIALS_DIR` to a directory outside the checkout. Restart the backend after updates to these files. Each may be omitted and uses an empty default.

| Filename | Payload |
| --- | --- |
| `accent-directory.json` | Named groups, membership, place mappings and historical aliases consumed by `guantou.hinghwa_accents` |
| `places.json` | Object with a `places` array for the administrative directory |
| `phonology.json` | Object with `source`, `points` and `pairs` |
| `character-sites.json` | Object with `CHARACTER_SITES` mapping source locality labels to qualified codes |
| `character-register.json` | Object keyed by original source row, with the fields of `RegisterEvidence` |
| `reading-scheme.json`, `citation-tones.json` | Lookup tables consumed by the reading and citation algorithms |
| `atlas-background.json` | Bounds, basemap filenames and attributions. Set `BOX_ATLAS_ASSET_BASE_URL` to the operator's separately hosted assets |
| `editorial-index.json` | Object with `CONCEPTS`, `TOPICS` and `GRAPH` checked against imported book evidence |
| `kinship-index.json`, `kinship-import-metadata.json` | External kinship evidence anchors and optional import metadata |
| `redirect-exclusions.json` | Optional `SUBSTANTIVE_EXCLUSIONS` for operator-reviewed source redirects |
| `accent-examples.json` | Object keyed by site code, each with a label, qualified dialect code and optional citations |
| `wordcard.ttf`, `codepoints.txt` | Licensed TrueType font and hexadecimal Unicode coverage list for shareable word cards |
| `phone-model.json` | SHA-256 manifest for both external runtime files, with the runtime directory set separately by `HINGHWA_PHONE_MODEL_DIR` |

After provisioning a directory, run `python manage.py load_hinghwa_accents` to preview database changes. Use `--apply` after inspecting the preview. The remaining source, recording and local-tool import commands accept explicit external inputs.

Station host and origin mappings are configurable through `BOX_STATION_HOSTS`, `BOX_MINI_API_HOSTS`, `BOX_PRODUCT_PROFILE_ORIGINS` or the station registry. Public object storage additionally uses `COS_PUBLIC_HOST`. Legacy sign-in requires explicit preview and issuer configuration and starts disabled. Example domains use the reserved `.invalid` suffix.

Archive projection tools require explicit operator-supplied `HINGHWA_ARCHIVE_BOOK_SOURCE_ID` and
`HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID`. These identify separate archive system roles.
