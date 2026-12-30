# v5.6 trilingual shelter share kit (EN/BM/ZH, Item 754)

`scripts/v56_shelter_share_kit.py` turns one synthetic shelter profile into a small share pack a Malaysian
shelter can post: six poster cards as safe SVG files (1:1 WhatsApp `1080x1080` and 4:5 Instagram `1080x1350`, each
in English, Bahasa Melayu and Simplified Chinese), a copy deck, a manifest and `SHA256SUMS`. It is stdlib-only,
offline and text-only: no network, no subprocess, no ffmpeg, no TTS, no downloads, no regular expressions, no
dynamic code. Python 3.9 grammar; tested on Python 3.9.6, 3.12.14 and 3.13.18.

The share kit does not touch the demo video: every report, the manifest and the copy deck keep
`video_status: "MP4_HOLD_PENDING_KOKORO"`. BM and ZH copy is marked `NEEDS_NATIVE_REVIEW` in the manifest; no
native reviewer is named.

## Commands

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B -W error scripts/v56_shelter_share_kit.py <cmd>`
(the `petfinder-ai-fur-good` directory name has hyphens, so the file is run as a script, not with `-m`). There is
no `--help` (`--help`/`-h` are refused). Exit codes: `0` GO, `1` HOLD (canonical sorted-key single-line JSON on
stdout), `2` refused (stdout empty, one ASCII `error:` line on stderr). Paths must be absolute, printable ASCII,
normalised, without symlink components and in the exact case of the directory listing.

| Command | Does |
|---|---|
| `render-share-kit --input <profile.json> --out-dir <empty dir>` | validate, render, write 9 files; HOLD writes nothing |
| `verify-share-kit --pack-dir <dir> [--train-csv <train.csv>]` | independent fail-closed check of a pack |
| `simulate-share-matrix [--fs-dir <empty dir>]` | 112 pure scenarios (+27 file-system ones with `--fs-dir`) |
| `redos-bench` | 39 dual-GC timing probes, each must stay `<= 25.0 ms` |

## Profile (input)

A JSON object with exactly these keys (strict JSON: no duplicate keys, no NaN/Infinity, UTF-8, `<= 65,536 B`,
depth `<= 64`, `< 16,384` nodes, `<= 262,144` cumulative string characters, ints `<= 64` digits, no lone
surrogates):

| Key | Rule |
|---|---|
| `schema` | `"petfinder-v56-shelter-profile/1"` |
| `synthetic` | exactly `true` |
| `shelter_name`, `pet_name` | text, `<= 40` / `<= 24` characters |
| `species` | `"cat"` or `"dog"` |
| `campaign` | `"adoption"` or `"fundraising"` (sets the fixed label: ADOPT ME / AMBIL SAYA / ... ) |
| `palette` | `{"background", "foreground", "accent"}`, each lowercase `#rrggbb` |
| `copy` | exactly `en`, `bm`, `zh`, each `{"headline" <= 60, "body" <= 200, "cta" <= 32}` |

Text rules: only Unicode letters, marks, numbers, punctuation, symbols and single ASCII spaces (no control,
format, bidi or zero-width characters, no leading/trailing/double spaces). Personal data and links are refused:
any at sign (also fullwidth) is `PII_EMAIL`; scheme or `www.` tokens (`http`, `://`, `javascript:`, `data:`,
`mailto:` ...) or a dot between two ASCII letters (`paws.my`) is `PII_URL`; seven or more digits in a run that
spaces, dashes, plus signs, brackets, dots and slashes do not break (phones, IC numbers, bank accounts, also
fullwidth digits) is `PII_NUMBER`. `<`, `>`, `&`, `"` and `'` are allowed and always escaped.

Contrast is WCAG 2.x from exact relative luminance (sRGB linearisation, `0.2126/0.7152/0.0722`):
foreground on background and background-coloured CTA text on the accent band must both be `>= 4.5:1`
(`#767676` on white passes at `4.54`, `#777777` fails at `4.48`).

Every content problem is a HOLD finding (`rc=1`, nothing written): `PROFILE_MALFORMED`, `SCHEMA_KEYS`,
`SCHEMA_TYPE`, `SCHEMA_VALUE`, `SYNTHETIC_FLAG`, `LANG_MISSING`, `LANG_EXTRA`, `TEXT_LENGTH`, `TEXT_CHARS`,
`TEXT_SPACING`, `PII_EMAIL`, `PII_URL`, `PII_NUMBER`, `COLOR_FORMAT`, `CONTRAST_TEXT`, `CONTRAST_CTA`,
`TEXT_OVERFLOW`.

## Pack (output)

| File | Content |
|---|---|
| `card_{en,bm,zh}_whatsapp_1x1.svg`, `card_{en,bm,zh}_instagram_4x5.svg` | poster cards |
| `copy_deck.json` | per-language label, headline, body, CTA, disclaimer, `xml:lang`; shared names |
| `MANIFEST.json` | sizes and SHA-256 of the 6 cards and the deck, palette, contrast, policy flags |
| `SHA256SUMS` | sorted ASCII LF `<sha256>  <name>` lines for the other 8 files |

Each card is one element per line: the XML declaration, a fixed `<svg>` root (only the SVG namespace, `role="img"`,
`aria-labelledby="t d"`, `xml:lang` `en`/`ms`/`zh-Hans`), `<title>` (the headline), `<desc>`, a full-canvas
background `<rect>`, an accent bar, the text blocks (shelter, label, headline, pet, body), the CTA band and the
disclaimer. Only `title`, `desc`, `rect` and `text` occur, with fixed attribute sets, `font-family="sans-serif"`
and no scripts, handlers, links, foreign objects, iframes, images, styles or external URIs. All text sits inside a
`72 px` safe margin, measured with a conservative width estimate (wide/fullwidth/ambiguous characters `1.0 em`,
others `0.72 em`); EN/BM wrap at spaces, ZH wraps between characters and never starts a line with closing
punctuation.

Every card carries the client-side triage honesty disclaimer in its own language:

- EN: "Client-side triage aid only: estimates run in your browser, are not a vet diagnosis and can be wrong.
  Synthetic demo poster."
- BM: "Bantuan triaj di peranti sahaja: anggaran dikira dalam pelayar anda, bukan diagnosis doktor haiwan dan
  boleh silap. Poster demo sintetik."
- ZH: the same statement in Simplified Chinese (see `DISCLAIMER["zh"]` in the script).

## Verifier

`verify-share-kit` trusts nothing from the renderer. It checks the directory (real, exact case, no symlink), the
exact 9-name listing, each file (`O_NOFOLLOW | O_NONBLOCK` so a FIFO never blocks, regular, `st_nlink == 1`,
`<= 65,536 B`), `SHA256SUMS` format and hashes, canonical `MANIFEST.json` and `copy_deck.json` (exact keys, fixed
values, recomputed contrast, `MP4_HOLD_PENDING_KOKORO`), and each SVG: header and root dimensions, the element and
attribute whitelist, entity escaping (every `&` starts `&amp; &lt; &gt; &quot; &apos;`, no raw `>`, `"` or `'`), a
forbidden-token scan, safe-margin geometry, the contrast of each text against the rect it sits on, fills from the
manifest palette, EN/BM/ZH parity of every text role with the copy deck, the disclaimer, and the PII rules.

With `--train-csv` it loads the `5,595` RescuerIDs and `14,993` PetIDs (`20,588`; any other count is refused) and
counts ID windows in every pack file (JSON string values included) three ways: `cs` case-sensitive, `ci`
casefolded, and `nf` extra hits that appear only after NFKC + casefold (fullwidth look-alikes). Any hit is
`TRAIN_ID_LEAK`. The sample pack reports `cs/ci/nf = 0/0/0`.

Verifier codes: `PACK_DIR_UNSAFE`, `PACK_LISTING`, `FILE_UNSAFE`, `FILE_OVERSIZE`, `SUMS_FORMAT`, `SUMS_MISMATCH`,
`MANIFEST_MALFORMED`, `MANIFEST_MISMATCH`, `DECK_MALFORMED`, `LANG_PARITY`, `VIDEO_STATUS`, `DISCLAIMER_MISSING`,
`SVG_HEADER`, `SVG_SYNTAX`, `SVG_ELEMENT`, `SVG_ATTR`, `SVG_DIMENSIONS`, `SVG_ESCAPE`, `SVG_FORBIDDEN`,
`SVG_MARGIN`, `SVG_CONTRAST`, `SVG_TEXT_PARITY`, `PII_EMAIL`, `PII_URL`, `PII_NUMBER`, `TRAIN_ID_LEAK`.

## Limits and honesty

- The width estimate is conservative but not a font metric; a very wide font could still overflow a little.
- The PII rules are deliberately blunt: `e.g.` and long year ranges such as `2019-2026` are refused too.
- Contrast is checked for text; the decorative accent bar carries no text.
- Cards are synthetic demo material. No real pet, shelter, person or contact appears, and nothing is posted.

## Tests

`python3 -I -B -W error tests/test_v56_shelter_share_kit.py` (30 tests, no stdout; temp dirs `/private/tmp/i754.*`).
