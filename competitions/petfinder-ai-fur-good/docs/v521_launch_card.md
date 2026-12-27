# v5.2.1 launch card: Kokoro re-voice, final Writeup draft, hard gates

Academic entry `luohu-arch`. 0 GPU, 0 network at check time, $0. Machine check:
`scripts/v521_launch_preflight.py` (it reads this card, the draft and the render folder, and fails closed if they
disagree). This card is byte-pinned in the preflight: any edit is a reviewed pin bump.

## What v5.2.1 is

A docs and video release on top of the live v5.2 app. The app, the model bundle and every v5.2 file stay as they
are; only the Kaggle Writeup text (pasted from `writeup/WRITEUP_V521_DRAFT.md`) and the demo video change. The
v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged and stays the record of the v5.2 launch.

## Pin set

| Pin | Current (v5.2.1) | Superseded value |
|---|---|---|
| Writeup text for the Kaggle paste | `writeup/WRITEUP_V521_DRAFT.md` `c5b0608aeec8` (1,490 words, limit 1,500; v5.2.2 P0 successor) | superseded: `3a222087eca2` (v5.2.1 draft before the P0 fix) and superseded: `97dedcfb770a` (v5.2 Writeup, kept unedited in the repository) |
| Demo MP4 (Kokoro-82M narration) | `8e29b8774057` (6,514,193 B, 172.5 s, 5,175 frames) | superseded: `ecbeb7cb2e03` (v5.2 video) and superseded: `897b10162eab` (macOS voice render, never publishable) |
| Captions (SRT) | `ecaa5cdbbd94` (3,696 B, 40 cues) | superseded: `1b13d02b16ee` (41 cues) |
| Render QA JSON | `254c719f5f0f` (15,681 B, `V521_RENDER_QA_GO` 22/0/0, `ASR_PASS` WER 2.60%) | none |
| Contact sheet | `f53d911de353` (769,359 B, owner look only, not uploaded) | none |
| Release pack manifest | `f6d686fe0667` | superseded: `7f437249da4e` |
| Model bundle `web/data/model_weights_v51.json` | `bf84f90a4bc8` (unchanged since v5.1) | none |

Any superseded value above may appear in this card only with the word "superseded" just before it.

## Voice

The narration is Kokoro-82M (Apache-2.0, voice `am_michael`), run offline on the CPU through `onnxruntime` with
pinned weights. No GPL phonemizer is installed and no LGPL number speller is called. The end card says "Narration:
offline synthetic voice (Kokoro-82M, Apache-2.0)". An offline ASR round trip of the speech scores WER 2.60% (12 of
461 words), within the 3% bar, so the render QA sets `upload_gate` to `UPLOAD_READY_AFTER_BLIND_REVIEW`.

## Hard launch gates

The preflight exits 5 (`HOLD`) until every gate below is attested on its command line, and 0 (`LAUNCH_GO`) only
when all machine checks pass and all gates are given:

1. Blind review: a cross-model blind review of this delta and of the MP4 passed (`--blind-review-pass <ref>`).
2. Pages /v52/ green: the live `/v52/` page loads and its GitHub Pages deploy is green
   (`--pages-v52-green`). This is a hard gate: no Writeup paste and no video link before it.
3. Video URL: the MP4 `8e29b8774057` is uploaded Unlisted and its link fills `[[PENDING_V521_VIDEO_URL]]`
   (`--video-url https://youtu.be/<11>`).
4. Code commit: the reviewed commit fills `[[PENDING_V521_CODE_COMMIT]]` (`--code-commit <hex>`); the
   v5.2.2 branch base `50f6e47e07eb`, every earlier v5.2.1 commit and the v5.2 commits are refused.

If a later render only reaches `UPLOAD_READY_PENDING_OWNER_LISTEN` (no ASR ran), the owner must also listen to the
whole MP4 (`--owner-listen-signoff <mp4 sha12>`).

## Launch order

1. Preflight with no gates: exit 5 `HOLD`, 0 failed machine checks.
2. Blind review of this delta and the MP4.
3. Confirm Pages /v52/ green.
4. Upload the MP4 Unlisted; fill the two placeholders on Kaggle only (never commit the filled Writeup back).
5. Preflight with all four gates: exit 0 `LAUNCH_GO`.

## v5.2.2 P0 Writeup successor (Item 560 B-1, I-1, I-2)

The paste text is now the v5.2.2 P0 draft: SHA-256 `c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b`,
1,490 words (limit 1,500), 1,470 words of diff from the v5.2 Writeup. It changes only Writeup text; the app, the
model bundle, `web/data/cost_summary.json` and the video stay byte-identical.

- B-1: section 8 is a 5-row money flow and abuse table. Donors pay on the shelter's own existing payment page (never
  through the app); the sponsor match is labelled [simulated]; the 1,000 MAU line quotes `cost_summary.json` (25
  donors, $300 gross, $16.20 fees, $282.30 net, 94.1% margin, break-even at 1 donor; with a 15% match $325.69
  net, 94.4%); the three abuse controls are campaign rules C1-C7, the similar-text duplicate flag and text-only QR
  and WhatsApp links, with screenshot `04_anti_abuse_audit.png`.
- I-1: section 9 maps only to the real awards (Main, Budget Deployment, Community Engagement, Premium Feature
  Award). The Premium Feature scope is the shipped `rm_sponsorship` sponsor card; the sponsor match is simulated.
- I-2: section 7 has one cost source with 3 rows (GitHub Pages $0, paid CDN $0.0847 per 1,000 MAU, the
  `cost_summary.json` conservative budget line $1.50 per 1,000 MAU) and says the margin uses the $1.50 line.

The preflight checks all three (`draft:p0`) and pins `cost_summary.json` (`cost:sha`). The video narrates none
of the changed text, so the release manifest `f6d686fe0667` still records the render-time draft (superseded:
`3a222087eca2`, 1,489 words); the video pack checks every spoken number against the current draft.

## v5.3

v5.3 is held back: neither attempt passed its pre-registered gate, so v5.3 has 0 export bytes and nothing of it is
in the app, the Writeup bundle or the video.
