# v5.6 unified Pages portal and pre-publish preflight (Item 768)

Academic entry `luohu-arch`. Offline only: 0 network, 0 browser, 0 GPU, USD 0, 0 uploads.

## What it adds

- `web/v56_portal/index.html`: one static judge landing page with no JavaScript, no inline handlers or styles,
  no forms, no images, no fonts and no third-party content. Its CSP meta is
  `default-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'`.
  It links, by exact-case relative paths, to `../v56/index.html` (shelter workflow),
  `../v56_share_studio/index.html` (share studio) and, since Item 801, `../v56_photo_enhancer/index.html`
  (zero-upload photo enhancer).
- `web/v56_portal/app.css`: a small offline stylesheet (no `url(`, no imports, no at-rules, no comments).
- `web/v56_portal/MANIFEST.json`: byte length and SHA-256 of the two files above, in the `web/v56` style.
- `scripts/v56_pages_preflight.py`: the single-command pre-publish verifier (stdlib only, no regular
  expressions, no subprocess, no network, nothing written).
- `tests/test_v56_pages_preflight.py`: unit tests (temporary directories only under `/private/tmp`).

Nothing in `web/v56/`, `web/v56_share_studio/` or `web/v56_photo_enhancer/` changes; all are pinned byte for byte.

## Honest status shown on the portal

- Video: `MP4_HOLD_PENDING_KOKORO`. There is no narrated v5.6 video yet.
- BM and ZH copy: `NEEDS_NATIVE_REVIEW`.
- v5.2.2 demo reference: `docs/v521_launch_card.md` pins the demo MP4 `8e29b8774057` (172.5 s, Kokoro-82M
  narration), and its v5.2.2 section says the video stays byte-identical. The card keeps only the placeholder for
  the Unlisted video link, which is filled in on Kaggle only. The repository holds no v5.2.2 video link, so the
  portal names the MP4 hash and does not link to any video. The verifier checks that every demo fact and every
  12-hex hash on the portal also appears in the frozen launch card (or is the model slice pin `bf84f90a4bc8`).

## Commands

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B -W error scripts/v56_pages_preflight.py <cmd>`.
Exit codes: `0` pass, `1` a check failed (JSON report on stdout), `2` refused (bad command line or unsafe path;
stdout empty, one `error:` line on stderr). There is no `--help`.

| Command | Arguments | Pass condition |
|---|---|---|
| `verify` | `[--root <abs dir>] [--train-csv <abs file>]` | `PAGES_PREFLIGHT_GO`, same digest on every run |
| `simulate-matrix` | `[--root <abs dir>]` | `MATRIX_GO`: every mutation is caught with exactly the expected codes |
| `redos-bench` | none | `REDOS_OK`: every probe `<= 25.0 ms` (median of 3 runs, GC on and off, wall and CPU) |

`--root` defaults to the competition directory that holds the script. `--train-csv` must be the real
`train.csv` (RescuerID and PetID, 20,588 IDs); it is read in place and never copied.

### What `verify` checks

1. Frozen pins: all 7 `web/v56/*` files (`MANIFEST.json` `1dd9ac582f8a`, the `model_v51.js` inner slice
   `bf84f90a4bc8`), all 4 `web/v56_share_studio/*` files (`MANIFEST.json` `b8631d3ac1ef`), the two earlier v5.6
   verifier scripts, the launch card and the Writeup submission pack doc; since Item 801 also all 4
   `web/v56_photo_enhancer/*` files (`MANIFEST.json` `825fc1d03652`, 649 B) and the layer-2 verifier
   `scripts/v56_photo_enhancer.py` (20 pins in total).
2. Manifests: `web/v56/MANIFEST.json`, `web/v56_share_studio/MANIFEST.json` and
   `web/v56_photo_enhancer/MANIFEST.json` describe the published bytes (the last two must also carry both
   labels); the
   portal manifest is exactly the canonical bytes for the portal files.
3. Listings: each of the four published directories lists exactly its expected names, exact case. Paths must be
   absolute and normalised; symlinked components, wrong-case names, non-regular files (FIFOs, devices) and hard
   links are refused, and every open uses `O_NOFOLLOW | O_NONBLOCK`. The exact case of every path component is
   proven from its parent's listing; a parent that cannot be listed (no read permission, or more than 4,096
   entries) is refused (`FILE_UNSAFE`, `SITE_LISTING`, or exit `2` for `--root` / `--train-csv`).
4. Portal HTML: whitelisted tags and attributes only, no `on*` handlers, no `style`, no `<script>`, no comments, no
   duplicate attribute on a tag, balanced tags (at most 32 deep; `html`, `head`, `body` exactly once, `head` before
   `body`, `meta`, `link`, `title` only in `head`, everything else in `body`), the exact CSP line once and inside
   `head`, only the whitelisted `meta` tags (`charset="utf-8"`, `name="referrer" content="no-referrer"`, the
   viewport line, the CSP line; `HTML_META` otherwise), exactly one `<link rel="stylesheet" href="app.css">`, all
   three relative links exactly once as `<a href>` and resolving to listed files (checked on the parsed `href` list), no
   external URLs, bare domains (`.com`, `.net`, `.org`, `t.me`, `wa.me`, `vimeo`, ...) or CDN names, only `&amp;`,
   `&lt;`, `&gt;`, `&quot;` references.
5. Portal CSS: ASCII only, no comments, no forbidden token (`url(`, `content`, `image-set`, `src`, `var(`, ...),
   also checked with all whitespace removed, no at-rules, balanced braces at most two deep.
6. Text gates on portal and own files: ASCII, LF, one trailing LF, lines `<= 120` columns (the CSP line is the
   one allowed exception), no at sign in any encoding (numeric, percent or the named HTML5 entity), no phone-like
   digit runs (single separators space, `-`, `.`, `+`, `/` or LF; a run of parentheses is one separator, so a
   parenthesised run glued to a word still counts), no commercial identity handle (also on the
   letters-and-digits-only and tag-stripped views), no payment tokens or honesty-tamper phrases on the portal (raw,
   tag-stripped, and with LF, hyphens, underscores, other punctuation, non-ASCII and repeated spaces folded), and
   both labels present. The tag-stripped view removes only complete `<...>` spans: text after a `<` that has no
   `>` before the next `<` (such as a `<=` in this doc) stays in the view, so it cannot hide a split token.
7. Honesty: every free-standing hex run of 12 or more characters on the portal, in any case, inside or outside a
   `<code>` span, on the raw page and on its tag-stripped view (so a run split across tags is joined), with a
   leading `0x` / `0X` dropped (any other `x` inside the run is removed), must be a 12-hex pin found in the launch
   card (or the model slice pin). The page is capped at
   16 KiB and the card at 256 KiB, and the card's pins are read once, so the check is linear.
8. With `--train-csv`: 0 train IDs in the portal and own files. The CSV is read with a hard 8 MiB byte cap. Each
   scanned text is capped at 128 KiB, also after casefolding (a direct `id_hits` call whose casefolded text grows
   past the cap is refused); when more than 1,024 windows share a train-ID prefix the scan stops and reports 1,025
   windows (`TRAIN_ID_LEAK`, fail closed).

The public helpers (`scan_html`, `scan_css`, `scan_common`, `phone_like`, `hygiene`, `honesty`, `manifest_obj`,
`code_values`, `id_hits`, `load_train_ids`, `simulate_matrix`, `redos_bench`) check exact argument types and raise
the module's `Refusal` instead of a built-in error; `ids_ok` never raises and only accepts a table exactly as
`build_ids` makes it; `simulate_matrix` uses the default root only for `None`. `scan_common` refuses text over
128 KiB (also after lower-casing), and `CappedReader` refuses a `cap` that is not an exact non-negative `int`.

`redos-bench` runs 68 probes at or beyond each scanner's cap, including the R0 cases
`f27_honesty_16k_codes_vs_256k_a_card`, `f28_id_hits_128k_overlap_9char_all_hit` and
`f07_id_hits_128k_short_m1_all_hit`, the Delta-1 review cases `id_hits_128k_casefold_3x` (refused),
`scan_common_128k_ascii_1char_words` and `scan_common_128k_non_ascii`, a 20,588-ID synthetic hex table, tag,
unterminated `<`, `0x`, parenthesis, phrase, nesting and attribute floods. The phrase and compact views are built
with C-level bytes passes, and the tag-stripped views are scanned only when they differ from the raw ones.

## Item 801 DAG layer 3

The pins form one acyclic graph. Layer 0 is the frozen pages (`web/v5`, `web/v51`, `web/v52`, `web/v56`,
`web/v56_share_studio`, `web/v56_photo_enhancer`, top-level `web/`); layer 1 is this portal; layer 2 is
`scripts/v56_photo_enhancer.py`, which pins the portal git tree `2d8837965257` and no downstream script; layer 3
is this verifier, which pins layers 0 and 2 by SHA-256 and checks layer 1 on disk: `verify` reports
`portal_tree` and `portal_tree_matches_layer2_pin`, and holds with `PORTAL_TREE` when the on-disk portal tree id
differs from `PORTAL_TREE` (the value the layer-2 verifier pins; a unit test reads it from that file with `ast`).
The `PORTAL_TREE` gate runs in `verify_tree` only, so the in-memory `simulate-matrix` rows keep their exact codes.
Layer 4 (`scripts/v56_pages_release_reconcile.py`) pins upward and is not pinned here. `simulate-matrix` gained 7
Item 801 rows (79 in total); `redos-bench` is unchanged.

v5.7 (C-DEM-3 + C-DEM-4): the portal gains an `Earlier versions` panel linking `../`, `../v5/`, `../v51/` and
`../v52/` (`EARLIER_HREFS`), each exactly once. `read_tree` reads the 4 target index pages as existence-only
members (regular, one link, no symlink); their bytes stay locked by the reconcile `PRESERVE_ROUTES`, so no new
content pin is added here, and a missing target holds with `LINK_TARGET`. `simulate-matrix` gained 3 rows (82 in
total); the report lists `earlier_links`.

v5.8 (Item 863 re-pin of the Item 860 promotion): the portal gains a `New in v5.8` panel that links
`../v58_shelter_posters/index.html` (`V58_HREFS`) exactly once. `read_tree` reads the target index page as an
existence-only member, like the earlier routes; its bytes stay pinned by `tests/test_v58_promote_readiness.py`
and `tests/test_v58_impact_wire.py`, so no new content pin is added here, and a missing target holds with
`LINK_TARGET`. `PORTAL_TREE` moves `bea98e1106a3` -> `c0ab7dc089f4` (index.html 3,678 B `c774d69fcc46`), the
layer-2 verifier pin moves with it and its `FROZEN` sha256 here is now `2b955db1552c`. `simulate-matrix` gained
3 rows (85 in total), and `native_label_removed` now strips every `<code>NEEDS_NATIVE_REVIEW</code>` because
the new panel repeats that label (the `HONESTY` gate itself is unchanged); the report lists `v58_links`.

v5.9 (Item 890 promote/re-pin): the portal gains a `New in v5.9` panel linking
`../v59_mondrian_triage/index.html` (`V59_HREFS`) exactly once. `read_tree` reads the target index page as an
existence-only member; its bytes stay pinned by `tests/test_v59_promote_readiness.py` and
`tests/test_v59_mondrian_wire.py`, and a missing target holds with `LINK_TARGET`. `PORTAL_TREE` moves
`c0ab7dc089f4` -> `536bd9bf5ad8` (index.html 4,173 B `86354055de40`), the layer-2 verifier pin moves with it
and its `FROZEN` sha256 here is now `da201bdda01b`. `simulate-matrix` gained 3 rows (88 in total); the report
lists `v59_links`.

v6.0 (Item 989 PR1 portal wire, local unpushed staging): the portal applies PR1 P1..P5 and gains a `New in v6.0`
panel linking `../v60_action_bridge/index.html`, `../v60_photo_coach/index.html`, and
`../v60_fundraising_poster/index.html` (`V60_HREFS`) once each. `read_tree` reads the three target index pages
as existence-only members; their bytes stay locked 40/40 by `tests/test_v60_routes_wire.py` and
`tests/test_v60_pr1_portal_wire.py`, and a missing target holds with `LINK_TARGET`. `PORTAL_TREE` moves
`536bd9bf5ad8` -> `2d8837965257` (index.html 5,050 B `3b9d7869b1b0`, MANIFEST.json 425 B `1580877503fd`), the
layer-2 verifier pin moves with it and its `FROZEN` sha256 here is now `565023dc66fc`. `simulate-matrix` gained
9 rows (97 in total); the report lists `v60_links`. Merge hold applies per PR1 spec Section 0 (`merge == publish`:
push/merge to `main` triggers `.github/workflows/pages.yml` and publishes all of `web/`) until BM/ZH native review,
real-phone/desktop smoke test, and Item 968 N1/N4 sign-off.

Item 801 Delta-1 (R0 `I-1`, `I-2`, `N-1`, `N-3`):

- File modes. `read_tree` records each portal file's executable bit (`st_mode & 0o111`) and `verify_tree` passes
  those modes to `check_portal_tree` and to the report, so `portal_tree_id` encodes `100755` for an executable
  file and `100644` otherwise, exactly as git and the layer-2 verifier do. A `chmod 0o755` on
  `web/v56_portal/index.html` gives tree `9ebd0fbef676...` (Item 989 PR1; was `2a1e6d40edcd...` at Item 890),
  `portal_tree_matches_layer2_pin` false and a `PORTAL_TREE` hold (the layer-2 verifier holds with `FROZEN_TREE`
  on the same disk).
- Extra entries. When any `SITE_LISTING` or `FILE_UNSAFE` finding targets `web/v56_portal` or a path inside it
  (an extra file, a subdirectory, a symlink, a missing or wrong-case file), the report sets `portal_tree` to
  `null` and `portal_tree_matches_layer2_pin` to false: the three portal files alone no longer describe the
  directory's git tree.
- Exact types. `portal_tree_id(portal, modes=None)` never raises: it returns `null` unless `portal` is an exact
  `dict` of the three portal names (exact `str` keys) to `bytes` and `modes` is `None` or an exact
  `{portal name: bool}` map. `check_portal_tree(files, modes=None)` raises `Refusal` when `files` is not a
  `dict` or `modes` is not `None` / such a map.
- Pure vs disk. `verify_files` is a pure in-memory check and never emits `PORTAL_TREE`: a `{path: bytes}` map has
  no file modes, and the 97 `simulate-matrix` rows reseal the portal on purpose, so every row would also gain
  `PORTAL_TREE`. The layer-1 pin is enforced on disk by `verify_tree` only. A report built directly from
  `verify_files` findings can therefore read `PAGES_PREFLIGHT_GO` next to `portal_tree_matches_layer2_pin`
  false; only `verify` (that is, `verify_tree`) output is a publish decision.

## Publish runbook

1. `verify --train-csv <abs path to train.csv>` twice: both `PAGES_PREFLIGHT_GO`, identical output.
2. `simulate-matrix`: `MATRIX_GO`. 3. `redos-bench`: `REDOS_OK`.
4. The owner reviews the commit and decides when to push; the portal is then published next to `v56/` and
   `v56_share_studio/` and `v56_photo_enhancer/`.

## Limits

- The verifier makes no network call: it cannot see the live site, the Pages deploy state or any video link.
- It does not start a browser; layout and contrast are by design only (44 px link targets, focus outline).
- This item makes no push, no deploy, no upload and no billing change. MP4 and native-review labels stay until
  the Kokoro re-render and a native review happen.
