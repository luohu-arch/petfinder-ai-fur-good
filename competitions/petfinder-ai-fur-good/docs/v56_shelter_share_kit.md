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
| `render-share-kit --input <profile.json> --out-dir <empty dir>` | validate, render, write 9 files; HOLD: none |
| `verify-share-kit --pack-dir <dir> [--train-csv <train.csv>]` | independent fail-closed check of a pack |
| `simulate-share-matrix [--fs-dir <empty dir>]` | 171 pure scenarios (+28 file-system ones with `--fs-dir`) |
| `redos-bench` | 48 dual-GC timing probes, each must stay `<= 25.0 ms` |

Oversized input: the CLI checks that `--input` is a regular one-link file of at most `65,536 B` before reading
it, so a larger file is refused (`rc=2`, stdout empty, one `error:` line). The pure API (`validate_profile(bytes)`,
`render_pack(bytes)`) has no file to refuse and reports the same size problem as a `PROFILE_MALFORMED` HOLD
finding (`rc=1` semantics, nothing written).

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
format, bidi or zero-width characters, no other `C*`/`Z*` character, and no invisible joiner, selector or filler:
`U+034F`, `U+115F`/`U+1160`, `U+17B4`/`U+17B5`, `U+180B..U+180F`, `U+2800`, `U+3164`, `U+FE00..U+FE0F`,
`U+FFA0`, `U+1D159` (null notehead), `U+E0100..U+E01EF`; no leading/trailing/double spaces). Combining marks
(`Mn`/`Me`) are allowed, so accented text such as `Caf\u00e9 cre\u0300me` renders.

Personal data and links are refused. The PII rules run on a per-character view: every character whose NFKC +
casefold form is ASCII (at most 8 characters) is replaced by it, the ideographic full stop becomes `.`, hidden
characters and combining marks (`Mn`/`Me`, e.g. `U+0307`, `U+0301`, `U+20DD`) are dropped, and every other
character stays one character, so an NFKC expansion bomb such as `U+FDFA` is never expanded and a combining mark
cannot split a link or a number. Any at sign is `PII_EMAIL`; scheme, `www.`, `tel:`, `sms:` or `whatsapp:` tokens
(`http`, `://`, `javascript:`, `data:`, `mailto:` ..., also fullwidth) or a dot between an ASCII letter or digit
and an ASCII
letter (`paws.my`, `pet99.com`, also with a fullwidth or ideographic full stop) is `PII_URL`; seven or more
digits in a run that spaces, dashes (including `U+2212` minus and `U+2015` horizontal bar), plus signs,
brackets, dots, slashes, underscores, commas, colons and semicolons (also fullwidth) do not break is `PII_NUMBER`
(phones, IC numbers, bank accounts). `<`, `>`, `&`, `"`
and `'` are allowed and always escaped.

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
others `0.72 em`); EN/BM wrap at spaces (linear: the line width is a running sum), ZH wraps between characters
and never starts a line with closing punctuation: a run of up to 8 closing marks moves down together with the
character before it, and a text that cannot be wrapped that way is `TEXT_OVERFLOW`.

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
values compared with exact types, so `1`, `1.0` and `true` differ; recomputed contrast checked unrounded;
`MP4_HOLD_PENDING_KOKORO`), the full text rules on every copy-deck text, and each SVG: header and root
dimensions, the element and attribute whitelist, entity escaping (every `&` starts `&amp; &lt; &gt; &quot;
&apos;`, no raw `>`, `"` or `'`), a forbidden-token scan of the markup (escaped text content such as the word
`href` in a sentence is not markup and renders and verifies GO), safe-margin geometry, the contrast of each text
against every earlier rect under any part of it (and the canvas unless one rect covers the whole text), no rect
drawn over a text, the character and spacing rules on every text line, no ZH continuation line starting with
closing punctuation (`SVG_LINE_BREAK`: every second or later line of a role, whatever rects or other texts come
between, so an inserted rect or a reordered text cannot hide it), fills from the manifest palette, EN/BM/ZH
parity of every text role with the copy deck, the disclaimer, and the PII rules. A card over the 160-line cap is
refused before the markup view is built (its raw forbidden-token hits stand), so 65,530 newlines cost well under
1 ms. A symlinked, FIFO, hard-linked or oversized pack file is `FILE_UNSAFE`/`FILE_OVERSIZE`; `PACK_LISTING` is
still reported whenever the directory also has an extra or a missing name.

With `--train-csv` it loads the `5,595` RescuerIDs and `14,993` PetIDs (`20,588`; any other count is refused) and
counts ID windows in every pack file (JSON string values included) three ways: `cs` case-sensitive, `ci`
casefolded, and `nf` extra hits that appear only in a per-character NFKC view (characters whose NFKC + casefold
form is ASCII letters/digits are replaced by it, at most 4 characters each; hidden characters such as ZWSP,
`U+034F`, variation selectors, Hangul fillers and `U+1D159`, and combining marks (`Mn`/`Me`), are dropped;
`U+FDFA` stays one character). Any hit is
`TRAIN_ID_LEAK`. The sample pack reports `cs/ci/nf = 0/0/0`.

The public Python API fails closed: wrong argument types or domains for `verify_files`, `check_svg`, `contrast`,
`luminance`, `pii_codes`, `text_codes`, `wrap`, `id_hits`, `esc`, `escape_ok`, `pii_view`,
`chars_spacing_codes`, `text_width`, `unesc`, `build_ids` and `verify_pack` raise `Refusal` (never a stray
`TypeError`, `KeyError` or silent result). An ID table must pass `ids_ok`: exact types, `n >= 0`, every length
key an int `> 0`, and each prefix filter equal to (shortest length or 0, prefixes empty exactly when the table is),
so a forged table with a negative or mismatched shortest length is refused in microseconds instead of missing IDs
or scanning `500,000` windows; `verify_pack` checks the table before it opens the pack directory.

Verifier codes: `PACK_DIR_UNSAFE`, `PACK_LISTING`, `FILE_UNSAFE`, `FILE_OVERSIZE`, `SUMS_FORMAT`, `SUMS_MISMATCH`,
`MANIFEST_MALFORMED`, `MANIFEST_MISMATCH`, `DECK_MALFORMED`, `LANG_PARITY`, `VIDEO_STATUS`, `DISCLAIMER_MISSING`,
`SVG_HEADER`, `SVG_SYNTAX`, `SVG_ELEMENT`, `SVG_ATTR`, `SVG_DIMENSIONS`, `SVG_ESCAPE`, `SVG_FORBIDDEN`,
`SVG_MARGIN`, `SVG_CONTRAST`, `SVG_LINE_BREAK`, `SVG_TEXT_PARITY`, `TEXT_LENGTH`, `TEXT_CHARS`, `TEXT_SPACING`,
`PII_EMAIL`, `PII_URL`, `PII_NUMBER`, `TRAIN_ID_LEAK`.

## Limits and honesty

- The width estimate is conservative but not a font metric; a very wide font could still overflow a little.
- The PII rules are deliberately blunt: `e.g.`, `pet99.com`-like tokens and long year ranges such as `2019-2026`
  or `2019, 2020` are refused too; ZH `Milo\u3002Luna` (ASCII on both sides of the ideographic full stop) as well.
- Contrast is checked for text; the decorative accent bar carries no text.
- Exact-case path checks (`_listing_has`) read the parent directory listing. If the listing cannot be read (for
  example a `0o111` parent) or has more than 65,536 entries, the case check is skipped for that component (the
  `lstat` symlink/type checks and `O_NOFOLLOW` still apply). This is a documented trade-off, not a refusal.
- Cards are synthetic demo material. No real pet, shelter, person or contact appears, and nothing is posted.

## Tests

`python3 -I -B -W error tests/test_v56_shelter_share_kit.py` (58 tests including 18 `Delta1Tests` and 10
`Delta2Tests`, no stdout; temp dirs `/private/tmp/i754.*`).
