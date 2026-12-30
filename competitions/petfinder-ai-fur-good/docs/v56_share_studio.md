# v5.6 browser share studio (EN/BM/ZH, Item 763)

`web/v56_share_studio/` is an offline page for judges: edit a synthetic shelter card live, preview it as an SVG,
and download EN / BM / ZH adoption or fundraising cards in 1:1 WhatsApp (`1080x1080`) or 4:5 Instagram
(`1080x1350`) format as SVG or PNG, then copy the trilingual caption deck. It adds files only; `web/v56/` and the
Item 754 share kit (`scripts/v56_shelter_share_kit.py`) are unchanged and pinned by the verifier. A banner links
back to `../v56/index.html`.

## Honesty labels

- `MP4_HOLD_PENDING_KOKORO`: there is no narrated demo video yet. The page status line, the caption deck and the
  `MANIFEST.json` `video_status` always carry this label; the card badge can be toggled for preview only.
- `NEEDS_NATIVE_REVIEW`: BM and ZH copy has not been checked by a native speaker. No reviewer is named. The page
  status line, the caption deck and `translation_status` always carry it; the card badge can be toggled.
- Every card carries the client-side triage disclaimer of Item 754 in its own language. Nothing here changes the
  live `v5.2.2` model weights or metrics.

## Using the page

Open `web/v56_share_studio/index.html` in a browser (no server needed). Fields: shelter name (`<= 40`), pet name,
age/sex and city (`<= 24` each), campaign (adoption or fundraising), goal in MYR (integer `1..100,000`, shown on
fundraising cards with `[simulated]`), per-language rescue note (`<= 200`) and call to action (`<= 32`), format,
language and one of three preset palettes (each passes WCAG 2.x `4.5:1` for text and the CTA band).

Invalid input is refused, not repaired: the findings list names each problem, the preview is cleared and the
download and copy buttons are disabled until the fields pass.

## Offline safety model

- One CSP meta line, byte-identical to `web/v56/index.html`: `default-src 'none'`, scripts and styles from the
  page itself only, no network (`connect-src 'none'`). No CDN, font, image or other external URL anywhere.
- `share_studio.js` is ES2020 strict mode with no dependencies. The preview is built with `createElementNS` and
  `textContent` only; downloads use a pure-string serializer with full XML escaping (`& < > " '`), a `Blob`, and
  `URL.createObjectURL` revoked right after the click. PNG export draws the same layout natively on a 2D
  `<canvas>`; if `getContext("2d")` or `toBlob` is missing the page says so and the SVG download remains.
- No `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, `javascript:`
  URIs, timers, storage, `fetch` or inline event handlers; all listeners use `addEventListener`.
- Text rules follow Item 754: only letters, marks, numbers, punctuation, symbols and single ASCII spaces (no
  control, format, bidi, zero-width or other invisible character); length caps; greedy wrap within per-role line
  budgets (EN/BM at spaces, ZH between characters with no closing punctuation at a line start), and a card that
  does not fit is `TEXT_OVERFLOW`. Personal data is refused on an NFKC + lowercase per-character view: any at
  sign (`PII_EMAIL`), link tokens or `name.tld` dots (`PII_URL`; the synthetic URL allowlist is empty), 7+ digit
  runs (`PII_NUMBER`) and payment handles (the Item 754 word list of wallet apps, bank transfers and account
  references, or a dollar-sign cashtag; `PII_PAYMENT`). Every combining mark (`Mn`, `Mc`, `Me`) is dropped from
  that view, and the payment view also drops spaces, dashes, dots, underscores, slashes, commas, colons, plus signs
  and brackets, so a spacing mark or a separator cannot split a handle.
- Width estimate: ASCII `0.72 em`, combining marks `0`, every other character a full `1.0 em` (more conservative
  than Item 754 for non-wide non-ASCII letters, because a browser has no East Asian width table).
- Pure logic is exported through a guarded CommonJS `module.exports` so `node --check` and a plain Node require
  work without a browser.

## Verifier

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B -W error scripts/v56_share_studio.py <cmd>`.
There is no `--help`. Exit codes: `0` GO, `1` HOLD (sorted-key JSON report on stdout), `2` refused (stdout empty,
one ASCII `error:` line on stderr). Paths must be absolute, printable ASCII, normalised, symlink-free and in the
exact case of the directory listing.

| Command | Does |
|---|---|
| `verify [--comp-dir <dir>] [--train-csv <train.csv>]` | full gate; report has a deterministic `digest` |
| `simulate-matrix [--comp-dir <dir>]` | 100+ in-memory valid and adversarial scenarios, each must give its codes |
| `redos-bench` | dual-GC timing probes at each scanner's size cap, each must stay `<= 25.0 ms` |

`verify` checks: the studio directory holds exactly the four files (regular, one link, no symlink, size caps);
`MANIFEST.json` is the canonical sorted-key byte/SHA-256 list with `identity: "academic"`,
`video_status: "MP4_HOLD_PENDING_KOKORO"` and `translation_status: "NEEDS_NATIVE_REVIEW"`; the seven `web/v56/*`
files, the `model_v51.js` inner slice and the Item 754 script match their SHA-256 pins; ASCII, LF, one trailing LF
and `<= 120` columns (the CSP line is the only exempt line); HTML structure, allowed tags, `href`/`src`
allowlist, no inline handler, style or comment, the exact status line and back link (a quote-aware attribute
scanner: every value is double-quoted, `name="..."` must be followed by a space or the tag end, so glued forms
such as `id="x"onclick=` are refused and the glued attribute is checked too; `name= "v"` and self-closing tags
such as `<h1/>` are refused); CSS without `url(`,
`@import`, `@font-face` or comments and with `:focus-visible` and `@media`; JS strict mode, guarded export, label
constants and revoked object URLs (only the exact `SVG_NS` and `URL_TOKENS` declarations, each present once, may
hold URL-like policy literals; no `/*` block comment; `setAttribute` is checked case-insensitively across
whitespace and across `//` line comments, script and other loading elements are refused in `createElement` and
`createElementNS` in EVERY argument of the call (a quote-aware balanced-parenthesis scan; `+` joins and `prefix:`
names such as `svg:script` do not hide them), and a bare `Function` word is a sink); zero sinks, timers,
external URLs (also a quoted `//` after spaces), at signs (also as a decimal, hex or named character reference
with any number of leading zeros), payment handles in the page and docs (semicolons do not split them), the
commercial identity handle in any of the seven files, and 7+ digit runs (spaces, dashes, and one of
`. / ( ) + _ :` per gap keep a run, or a `)(`, `).` or `.(` pair); this document must carry both honesty
labels verbatim; no claim that the video or a native check is done; and with `--train-csv` (5,595
RescuerIDs + 14,993 PetIDs = 20,588) zero casefolded ID windows in the studio files, this script, its tests and this
document.

Codes: `STUDIO_LISTING`, `FILE_UNSAFE`, `FILE_OVERSIZE`, `FROZEN_DRIFT`, `OWN_MISSING`, `MANIFEST_MALFORMED`,
`MANIFEST_MISMATCH`, `HYGIENE`, `HTML_STRUCTURE`, `HTML_TAG`, `HTML_ATTR`, `HTML_CSP`, `HTML_IDS`, `BACK_LINK`,
`INLINE_HANDLER`, `INLINE_STYLE`, `CSS_FORBIDDEN`, `CSS_SYNTAX`, `JS_INTEGRITY`, `XSS_SINK`, `EXTERNAL_URL`,
`PII_EMAIL`, `PII_NUMBER`, `PII_PAYMENT`, `IDENTITY_LEAK`, `HONESTY`, `TRAIN_ID_LEAK`.

## Limits

- The verifier is a token scanner, not a JavaScript parser; obfuscated sinks it cannot name are caught only by
  review. Blind review should still read `share_studio.js`.
- PNG export depends on the browser canvas; headless browsers without `toBlob` get the fallback notice.
- The width estimate is not a font metric; a very wide font could still overflow a little.
- Cards are synthetic demo material. No real pet, shelter, person or contact appears, and nothing is posted.

## Tests

`python3 -I -B -W error tests/test_v56_share_studio.py` (stdlib `unittest`; temp dirs `/private/tmp/i763_d1.*`).
`Delta1Tests` pin the R0 repros and `Delta2Tests` pin the Delta-1 blind-review repros (on disk, via the CLI).
