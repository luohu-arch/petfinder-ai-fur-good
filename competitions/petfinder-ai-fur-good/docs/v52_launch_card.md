# v5.2 launch card: successor pins, one notebook, zero contradictions

Academic entry `luohu-arch`. 0 GPU, 0 network, $0. Machine check: `scripts/v52_launch_preflight.py` (it reads this
card and fails closed if the card and the code disagree).

## Successor pin set

These values replace the pins of the earlier v5.2 launch-bundle kit (v1.1.0, `SHA256SUMS` `c788718c98e1`), which
stays sealed and unedited.

| Pin | Current (launch) | Superseded value |
|---|---|---|
| Release-candidate commit | `fb9a08d6fccb` | superseded: `98bddabe2d60` |
| Demo MP4 (V10 coherence render) | `ecbeb7cb2e03` (9,974,660 B, 168.4 s) | superseded: `707a92c7775b` |
| Owner audio sign-off value (H0) | `ecbeb7cb2e03` | superseded: `707a92c7775b` |
| Video kit `SHA256SUMS` | `0c757cf55a38` (v1.1.0, 29 entries) | superseded: `ace0ea99109b` |
| `writeup/WRITEUP_V52.md` | `97dedcfb770a` (1,484 words) | superseded: `e9031e4d5e4d` (false line 5) |
| Model bundle `web/data/model_weights_v51.json` | `bf84f90a4bc8` (249,087 B, unchanged since v5.1) | none |
| Rollback base (live v5.1) | `11b49a27979a`, 27 `/v51/` byte pins | none |

Zero-contradiction RC lineage: `fb9a08d6fccb` (v5.2 coherence RC) -> `7c36f0e1dc9c` and `f77461eeaa53` (launch
preflight; their Writeup line 5 still said "later commits docs only") -> the launch commit that fixes line 5. A
commit cannot pin its own hash, so the launch commit is passed with `--code-commit`. The preflight refuses the
live v5.1 commit, the superseded release candidate and the three lineage commits above as the fill for
`[[PENDING_V52_CODE_COMMIT]]`.

Any superseded value from the table above, and the earlier zip and notebook hashes named under Staging bundle,
may appear in this card only with the word "superseded" just before it (case and width are ignored). The v5.3
section must say default-off and nothing here may say it is on.

## Writeup line 5

Line 5 now reads "(model bundle `bf84f90a4bc8` unchanged since v5.1 `bb04c28c3c21`)". The earlier text added
"later commits docs only", which is false: the v5.2 app, its tools and its tests changed after v5.1. The new line
keeps the true half and drops the false half. `check_writeup_v52.py` passes before launch and with `--launched`.

## The one Kaggle notebook

The canonical notebook is the public, green v5.1 CPU notebook:
https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro

The model bundle is byte-identical in v5.2, so this notebook reproduces what `/v52/` ships. It is the only Kaggle
notebook named by the Writeup, by the video closing card and by this card. No v5.2 notebook and no v5.2 dataset
is published or linked for this launch, so the earlier checklist steps that published them (Q-10, Q-11) do not
apply, and rollback has nothing to unpublish on Kaggle.

The preflight reads this card and the Writeup in folded form (NFKC, `%XX` escapes decoded, zero-width and bidi
characters removed, lower case). Every Kaggle reference in either text, under any scheme or host and with any path,
query, fragment or trailing slash, must be exactly the URL above, and the two unpublished v5.2 slugs may not appear
in any spelling. This card is byte-pinned in the preflight: any edit is a reviewed pin bump.

## Staging bundle

`v52_launch_preflight.py stage --repo-root <dir> --out-zip <new.zip>` writes a deterministic zip (stored entries,
fixed 1980-01-01 timestamps, sorted names) of the 9 pinned `web/v52` files, the bundle, the Writeup and the v5.1
CPU notebook. It re-reads the zip and requires the `/v51/` rollback banner in English, Bahasa Melayu and Chinese,
0 stale launch wording and 0 visible "preview" wording. It replaces the earlier v5.2 source zip (superseded:
`7e57a97d8253`) and notebook (superseded: `561f769fc565`), whose banner still said "Preview build: the judged
version stays at /v51/". The staged zip is `a2fe02195812` (389,961 B, 12 members), the same bytes on Python
3.9, 3.12 and 3.13. It is for local review only and is not published.

## Launch order

1. Preflight with no human gates: exit 5 `HOLD_H0_AND_H1`, 0 failed machine gates.
2. H0: the owner listens to the whole MP4 `ecbeb7cb2e03`.
3. L-1 fast-forward `main` from `11b49a27979a` to the launch commit (never a force-push); L-2 Pages `/v52/` green.
4. L-3 YouTube Unlisted upload of MP4 `ecbeb7cb2e03` (H1); L-4 fill and paste the Writeup on Kaggle only (never
   commit the filled Writeup back); L-5 no Kaggle notebook change; L-6 leak scan of the live surfaces.
5. Preflight with `--owner-audio-signoff ecbeb7cb2e03 --youtube-url https://youtu.be/<11> --code-commit <HEAD>`:
   exit 0 `LAUNCH_GO`.

Rollback: `v52_launch_preflight.py rollback` (R-1 reverts `11b49a27979a..HEAD`; `/v51/`, `/v5/`, the site root
and `web/data` were never changed).

## v5.3

The v5.3 tools stay default-off: not imported under `web/`, not staged, not in the Writeup or the video. They ship
later only as a separate reviewed release with its own Writeup change and video decision.

## Notes carried forward

- The sealed video kit pin file still says `blind_review: "PENDING"`; both reviews have since passed. Recorded
  here, the sealed file is not edited.
- The video runs 168.4 s (the earlier checklist said "about 170 s").
- Fill `[[PENDING_V52_KEY_COUNT]]` from the build count at the launch commit (the preflight accepts only 402).
