# v5.6 unified Pages portal and pre-publish preflight (Item 768)

Academic entry `luohu-arch`. Offline only: 0 network, 0 browser, 0 GPU, USD 0, 0 uploads.

## What it adds

- `web/v56_portal/index.html`: one static judge landing page with no JavaScript, no inline handlers or styles,
  no forms, no images, no fonts and no third-party content. Its CSP meta is
  `default-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'`.
  It links, by exact-case relative paths, to `../v56/index.html` (shelter workflow) and
  `../v56_share_studio/index.html` (share studio).
- `web/v56_portal/app.css`: a small offline stylesheet (no `url(`, no imports, no at-rules, no comments).
- `web/v56_portal/MANIFEST.json`: byte length and SHA-256 of the two files above, in the `web/v56` style.
- `scripts/v56_pages_preflight.py`: the single-command pre-publish verifier (stdlib only, no regular
  expressions, no subprocess, no network, nothing written).
- `tests/test_v56_pages_preflight.py`: unit tests (temporary directories only under `/private/tmp`).

Nothing in `web/v56/` or `web/v56_share_studio/` changes; both are pinned byte for byte.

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
| `redos-bench` | none | `REDOS_OK`: every probe `<= 25.0 ms` wall and CPU, GC on and off |

`--root` defaults to the competition directory that holds the script. `--train-csv` must be the real
`train.csv` (RescuerID and PetID, 20,588 IDs); it is read in place and never copied.

### What `verify` checks

1. Frozen pins: all 7 `web/v56/*` files (`MANIFEST.json` `1dd9ac582f8a`, the `model_v51.js` inner slice
   `bf84f90a4bc8`), all 4 `web/v56_share_studio/*` files (`MANIFEST.json` `b8631d3ac1ef`), the two earlier v5.6
   verifier scripts, the launch card and the Writeup submission pack doc.
2. Manifests: `web/v56/MANIFEST.json` and `web/v56_share_studio/MANIFEST.json` describe the published bytes; the
   portal manifest is exactly the canonical bytes for the portal files.
3. Listings: each of the three published directories lists exactly its expected names, exact case. Paths must be
   absolute and normalised; symlinked components, wrong-case names, non-regular files (FIFOs, devices) and hard
   links are refused, and every open uses `O_NOFOLLOW | O_NONBLOCK`.
4. Portal HTML: whitelisted tags and attributes only, no `on*` handlers, no `style`, no `<script>`, no comments,
   the exact CSP line once, both relative links exactly once and resolving to listed files, no external URLs or
   CDN names, only `&amp;`, `&lt;`, `&gt;`, `&quot;` references.
5. Text gates on portal and own files: ASCII, LF, one trailing LF, lines `<= 120` columns (the CSP line is the
   one allowed exception), no at sign in any encoding, no phone-like digit runs, no commercial identity handle,
   no payment tokens or honesty-tamper phrases on the portal, and both labels present.
6. With `--train-csv`: 0 train IDs in the portal and own files.

## Publish runbook

1. `verify --train-csv <abs path to train.csv>` twice: both `PAGES_PREFLIGHT_GO`, identical output.
2. `simulate-matrix`: `MATRIX_GO`. 3. `redos-bench`: `REDOS_OK`.
4. The owner reviews the commit and decides when to push; the portal is then published next to `v56/` and
   `v56_share_studio/`.

## Limits

- The verifier makes no network call: it cannot see the live site, the Pages deploy state or any video link.
- It does not start a browser; layout and contrast are by design only (44 px link targets, focus outline).
- This item makes no push, no deploy, no upload and no billing change. MP4 and native-review labels stay until
  the Kokoro re-render and a native review happen.
