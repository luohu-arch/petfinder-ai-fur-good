# AI Fur Good v5.6 photo enhancer (Item 786)

A static, offline page that helps a shelter volunteer make a pet photo clearer before it goes into an adoption
listing. It runs entirely in the browser tab: zero upload, zero network, zero storage. A built-in synthetic sample
lets a judge try every control without opening any real pet photo.

Files (all new, nothing else in the repository changes):

| Path | Role |
| --- | --- |
| `web/v56_photo_enhancer/index.html` | Page shell, strict CSP, controls, before/after canvases, score table |
| `web/v56_photo_enhancer/app.css` | Layout and contrast-safe styles (no media queries, no URLs) |
| `web/v56_photo_enhancer/enhancer.js` | Vanilla ES2020 canvas pipeline and readiness score |
| `web/v56_photo_enhancer/MANIFEST.json` | Exact bytes + SHA-256 of the three files above, flags and holds |
| `scripts/v56_photo_enhancer.py` | Stdlib-only fail-closed verifier (`verify`, `simulate-matrix`, `redos-bench`) |
| `tests/test_v56_photo_enhancer.py` | Unit tests for the verifier (stdlib unittest, prints nothing to stdout) |
| `docs/v56_photo_enhancer.md` | This note |

## What the page does

1. Pick a photo: a local PNG, JPEG or WebP (max 25 MB) is decoded by `createImageBitmap` on this device, or press
   "Make synthetic sample" (seed 1 to 999) for a deterministic dim, blue-cast scene with a centred silhouette and
   cluttered side stripes.
2. Adjust: brightness and contrast (-100 to 100), RGB gain sliders (50 to 200 percent) with a one-click gray-world
   auto white balance, a centred crop (`original`, `1:1`, `4:3`, `16:9`) and reset.
3. Before and after canvases (the source is scaled so its long edge is at most 1280 px).
4. Readiness table, before / after / delta, computed from pixels only on a luminance grid of at most 256 px:
   - exposure: 100 minus the distance of mean light from mid gray, minus a clipping penalty;
   - contrast: standard deviation of light, 60 maps to 100;
   - sharpness: Laplacian variance proxy `100 * v / (v + 150)`;
   - framing: share of edge energy inside the centre 60 percent box, 0.6 maps to 100;
   - composite: weighted mix 30 / 25 / 25 / 20, rounded. Delta is after minus before.
   The score uses integer rounding, no clock and no randomness, so the same pixels always give the same numbers.
   It is a pixel heuristic, not a promise of adoption.
5. Download the enhanced PNG: `canvas.toBlob` plus a temporary object URL on a local anchor. Nothing is sent.

## Security and hygiene rules (checked by the verifier)

- CSP meta: `default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'`. No
  `unsafe-inline`, no `unsafe-eval`, no external origin, and no `img-src` widening (canvas preview and
  `createImageBitmap` need none).
- HTML: tag and attribute whitelists, exactly one deferred `enhancer.js` script and one `app.css` stylesheet, no
  inline script body, no inline handler attributes, no `style` attributes, no comments, one relative link to the
  frozen v5.6 judge portal.
- JavaScript: no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `Function`, `fetch`,
  `XMLHttpRequest`, `WebSocket`, `sendBeacon`, storage, timers, clock or randomness; no global object access; no
  backslash, backtick or line comment; no URL text. DOM output uses `createElement` and `textContent` only.
- CSS: no `url(`, imports, escapes, comments or URL text.
- All seven files: ASCII, LF, max 120 columns, zero literal or encoded at-signs, zero commercial words, and zero
  real train IDs when `--train-csv` is given.

## Verifier

```
python3 -I -B -W error scripts/v56_photo_enhancer.py verify [--root DIR] [--train-csv FILE] [--out FILE]
python3 -I -B -W error scripts/v56_photo_enhancer.py simulate-matrix [--root DIR]
python3 -I -B -W error scripts/v56_photo_enhancer.py redos-bench
```

Exit 0 means GO (`PHOTO_ENHANCER_GO`, `MATRIX_GO`, `REDOS_OK`), 1 means HOLD with a JSON report, 2 means the
input was refused: stdout is empty and stderr holds one ASCII line. There is no `--help`.

`verify` reads the four page files, the three own code files, 11 frozen files (9 prior `scripts/v56_*.py`, the
v5.2.1 writeup draft and launch card; bytes + SHA-256) and six frozen web trees. Each frozen tree is pinned by its
git tree object id, recomputed from the files on disk, so any added, removed or edited file fails:
`web/v56` `6d8d897e6ca9`, `web/v56_share_studio` `768d2b05ed1b`, `web/v56_portal` `2d8837965257`, `web/v5`
`c7160e0d2f69`, `web/v51` `093cdffaa9cb`, `web/v52` `d5bc3311421d`. With `--train-csv` the file must match the
frozen `data/raw/train.csv` pin (6,690,166 B, `589f0edc5cac`) and its 20,588 RescuerID and PetID values are
searched for in all seven own files. `--out` writes the same report to a new file outside the root.

Paths must be absolute and normalised. Symlinks, wrong-case names, FIFOs, hard links and oversize files are
refused; every open uses `O_NOFOLLOW | O_NONBLOCK`. MANIFEST parsing refuses duplicate keys, NaN, Infinity, any
float (including `1e309`), long integers and deep or large documents.

`simulate-matrix` applies in-memory mutations (DOM sinks, network calls, URLs, inline handlers and scripts, CSP
weakening, encoded at-signs, commercial words, train IDs, MANIFEST tampering, frozen-tree edits) and expects each
to be caught with its exact finding codes. `redos-bench` times every scanner on adversarial inputs at its size cap
(median of three runs, GC on and off) against a 20 ms limit.

## Delta-1 verifier hardening (Item 786 R0 review)

Only the verifier, its tests and this note changed; the four page files are frozen byte for byte.

- I-1 HTML structure: exactly one `head` directly inside `html`, closed before exactly one `body`; every `meta`,
  `link`, `title` and `script` must sit directly in `head` (not in `body`, `noscript` or `title`); the CSP meta
  must come before the stylesheet link and the script; the title text may hold no markup. New code `HTML_HEAD`.
- I-2 MANIFEST JSON: the bracket-depth pre-scan now tracks string and escape state and refuses a closing bracket
  below depth 0, and the parsed tree depth is checked again (iteratively). `cap` must be an `int` in
  `(0, OWN_CAP]` (a `bool` is refused).
- I-3 JavaScript: more banned names (`defaultView`, `ownerDocument`, `setHTMLUnsafe`, `parseHTMLUnsafe`,
  `crypto`, `BroadcastChannel`, `MessageChannel`, `Request`, `Response`, `Headers`, `FontFace`, `Audio`,
  `Navigation`, `HTMLElement`, `Element`, `Node`, `Document`). Required features and `"use strict";` are now
  looked for in a code-only view with block and line comments removed (an unclosed block comment is refused),
  while sinks, URLs, encoded at-signs, commercial words and train IDs are still searched in the full text. A
  computed member access with a string literal (an identifier, `)`, `]` or `.` followed by `[` and a quote,
  whitespace ignored) is refused as `JS_SINK`.
- N-1 at-sign forms: a CSS escape is read as at most six hex digits with leading zeros kept, so a six-digit
  escape followed by a hex letter is caught; the eight-digit Python escape, the zero-padded octal escape and
  the bracketed word with spaces or newlines inside the brackets are caught too.
- N-2 direct API: `verify_files(files, trees, ids=None)` has no unused flag and refuses an own file over
  `OWN_CAP` (no silent truncation); `ids_ok` refuses a negative count and more than 16 ID lengths;
  `scan_html` refuses `src` on a link, needs a set of present paths and returns one finding, without
  parsing, for text over the 16 KiB `index.html` cap.

`simulate-matrix` gained 19 Delta-1 scenarios (72 in total) and `redos-bench` 13 Delta-1 probes (37 in total,
still 20 ms per probe with GC on and off).

## Delta-2 verifier hardening (Item 786 D1 re-review)

Again only the verifier, its tests and this note changed; the four page files stay frozen byte for byte.

- D1-I-1 JavaScript code view: strings are now tracked. With backslash and backtick banned, a single- or
  double-quoted string simply ends at the next quote on its line, so the code view is cut at quote positions.
  It is refused (`JS_PUNCT`) for an odd number of quotes, a string closed by the other quote kind, a string
  holding a newline or a comment marker, or a comment that is unclosed or holds a quote. A regex literal such
  as `/[/*]/` or a string such as `"/*"` therefore can no longer open a fake comment that hides live code.
- D1-I-1 computed index: an index bracket is a `[` after an identifier character, `)`, `]` or `.` (whitespace
  skipped; after a keyword such as `return` or `typeof` it is an array literal, unless the keyword is itself a
  property name as in `x.of[...]`). Any quote or slash anywhere inside a balanced index bracket, at any depth,
  is refused as `JS_SINK`, so `x[("a" + "b")]`, `x[0 || "k"]`, `x[1 ? "k" : "j"]`, `x[["k"][0]]` and
  `x[/k/.source]` are all caught; unbalanced brackets are refused too.
- Static-analysis boundary (stated on purpose): indirect variable keys such as `const k = ...; obj[k] = v` are
  not traced, because the frozen page itself indexes with plain variables (`CROPS[key]`, `a[pair[0]]`). The
  banned-name list still covers every sink name written out in full anywhere in the file.
- D1-I-2 and D1-N-2 HTML shape: directly in `head` only `meta`, `link`, `title` and `script` may start; there
  must be exactly one `html` and one `title`; no tag may sit outside `html`, between `head` and `body`, or after
  `</html>`; and only whitespace text may appear outside `title` and `body`. Any of these is `HTML_HEAD`, so a
  browser can never be pushed out of the head before the CSP meta.
- D1-I-3 CSS hex escape: the six-digit at-sign escape is now one substring test (backslash plus `000040`), with
  no split and no list, so a 128 KiB backslash flood stays far below the 20 ms limit on every Python.
- D1-N-1 per-asset caps: `verify_files` refuses an app file over its own cap (`index.html` 16 KiB, `app.css`
  8 KiB, `enhancer.js` 64 KiB, `MANIFEST.json` 4 KiB), and `scan_js` and `scan_css` return one finding without
  scanning for text over their caps, matching `scan_html`.

`simulate-matrix` gained 10 Delta-2 scenarios (82 in total) and `redos-bench` 10 Delta-2 probes (47 in total,
still 20 ms per probe with GC on and off).

## Delta-3 verifier hardening (Item 786 D2 re-review)

Only the verifier, its tests and this note changed; the four page files stay frozen byte for byte. These are
token-level invariants on the code view, not a JavaScript parser.

- D2-I-1 and D2-N-1 division-only slash: after strings and comments are removed, every remaining `/` must be
  binary division. The nearest non-whitespace character before it must be `)` or `]`, or an identifier or
  number character whose whole word is not one of the keywords below. Anything else (an operator, `(`, `=`,
  `,`, `{`, `}`, another `/`, a string literal, start of text, or a keyword such as `return`) could start a
  regex literal, so the code view is refused (`JS_PUNCT`). This closes `/[/*]/ ... /[*/]/` (a fake comment
  between two regex literals), `/"/` (a regex that flips quote parity) and `return /a/`. The frozen page keeps
  its 37 division slashes in live code (four more slashes sit inside `"image/..."` strings). A side effect:
  `x[/k/.source]` is now refused as `JS_PUNCT` instead of `JS_SINK`; it is still a HOLD.
- D2-I-2 keywords: the array-literal keyword list is now `return`, `typeof`, `in`, `case`, `void`, `delete`,
  `throw`, `else`, `do`, `new` and `instanceof`. `of`, `await` and `yield` were removed: a strict-mode script
  that is not async may bind `of` and `await` as names, so `of["inner" + "HTML"]` is an index bracket and is
  refused. The frozen `for (const r of [ui.bright, ...])` still passes because that bracket holds no quote or
  slash.
- D2-I-3 brackets: a `[` is also an index bracket after `}`, `/` or a quote, so `function () {}["k"]`,
  `{}["k"]`, `""["k"]`, `/a/["k"]` and `class {}["k"]` are refused. Any `]` whose next non-whitespace
  character is `:` is refused unconditionally as `JS_SINK` (a computed object key `{ [k]: v }`, whatever `k`
  is). This test runs on the whole code view after deleting whitespace, so a ternary `a ? b[0] : c` and the
  text `]:` inside a string literal are refused too (fail closed; the frozen page has neither).
- D2-N-2 banned names: `assign`, `defineProperty`, `defineProperties`, `getOwnPropertyDescriptor`,
  `getOwnPropertyDescriptors`, `getPrototypeOf` and `setPrototypeOf` join the banned list. The frozen page only
  calls `Object.keys`.
- Still not claimed: indirect variable keys (`const k = ...; obj[k] = v`), aliasing through plain assignment,
  and any property reached without writing its name, a computed string key or a computed object key. The
  verifier does not build a JavaScript AST.

`simulate-matrix` gained 7 Delta-3 scenarios (89 in total) and `redos-bench` 15 Delta-3 probes (62 in total, all
64 KiB inputs, still 20 ms per probe with GC on and off).

## Delta-4 verifier hardening (Item 786 D3 re-review)

Only the verifier, its tests and this note changed; the four page files stay frozen byte for byte. Still
token-level invariants on the code view, not a JavaScript parser.

- D3-I-1 and D3-I-2 division-only slash, both operands: `_division_only()` now checks each `/` on both sides.
  Left: only spaces and tabs are skipped. A newline before the `/` is refused, so every ASI shape (`break`,
  `continue`, `do {} while (0)` or a plain name, then a newline, then `/r/`) is refused. The character found
  must be `]`, a `)` that does not close a statement header, or an identifier or number character whose whole
  word is not in `_JS_DIV_KEYWORDS`. Right: after one optional `=` (for `/=`), only spaces and tabs are skipped,
  and the next character must be an identifier or number character or `(`. A word there must not be in
  `_JS_DIV_KEYWORDS` either. So `[`, a quote, `/`, `;`, `)`, `]`, `}`, a newline or the end of the text after a
  slash are all refused.
- `_JS_DIV_KEYWORDS` is the array-literal list plus `of`, `await`, `yield`, `break`, `continue`, `default`,
  `export`, `import`, `async`, `class`, `const`, `debugger`, `enum`, `extends`, `finally`, `function`, `let`,
  `static`, `super`, `switch`, `try`, `var`, `while`, `with`, `if`, `for` and `catch`. So `await /r/`,
  `yield /r/` and `for (x of /r/)` are refused, and so are `of / 2` and `await / 2`, which were accepted in
  Delta-3 (fail closed). The index-bracket list `_JS_KEYWORDS` is unchanged: `of[...]` and `await[...]` are
  still index brackets.
- Header parens: when the code holds a `/`, one stack pass over the `(` and `)` positions refuses unbalanced
  parens. When `if`, `while`, `for`, `with`, `switch` or `catch` is a word of the code, each `(` whose
  preceding word (any whitespace, newlines included, skipped) is one of them is a header open. A `)` whose next
  non-whitespace character is `/` and that closes a header open is refused. That closes `if (1) /[/*]/`,
  `while (0) /r/`, `for (;0;) /r/` and `if (1) /"a/`. Any `x.if(...)` method call also counts as a header
  (fail closed), and `if (x) (y) / 2` still passes, because the `)` before the `/` closes a plain paren.
- D3-N-1 computed methods and class fields: `js_string_index()` now also refuses any `]` whose next
  non-whitespace character is `(` (a computed method `{ ["k"]() {} }`). It also refuses a non-index `[...]`
  that holds a quote or slash when the next non-whitespace character after it is a single `=`, not `==` (a
  computed class field `class C { ["k"] = v }`). The `](` test runs on the whole code view with whitespace
  deleted, so a call on an indexed value such as `a[0](x)` is refused too (fail closed; the frozen page has no
  `](`). `lut[v] = ...`, `a[0] = 1` and plain `[a, b] = [b, a]` destructuring stay clean.
- Cost: the operand checks are C-level translate, split, strip, join, replace and substring tests. The paren
  pass is one Python loop over the paren bytes only. The `[...] =` test uses a bisect over the quote and slash
  positions, built once on first need. Every 64 KiB flood stays under 20 ms.
- Still not claimed: the limits listed for Delta-3, plus regex literals or ASI forms that these token rules do
  not model. Such forms are refused only when they also break one of the rules above.

`simulate-matrix` gained 5 Delta-4 scenarios (94 in total) and `redos-bench` 12 Delta-4 probes (74 in total, all
64 KiB inputs, still 20 ms per probe with GC on and off).

## Delta-5 verifier hardening (Item 786 D4 re-review)

Only the verifier, its tests and this note changed; the four static files under `web/v56_photo_enhancer/` are
byte-for-byte the Delta-4 files.

- D4-I-1 `for await (...)`: in `for await (const x of y) /r/` the word before the header `(` is `await`, not
  `for`, so the `)` was not marked as a header close. `await` is now in `_PAREN_HEADER_KEYWORDS`, which closes
  the regex-comment and quote-parity smuggling forms. Any `await (x) / 2` is refused too (fail closed; the
  frozen page has no `await`).
- D4-I-2 multiline block comments: ECMA-262 12.4 treats a block comment that holds a line terminator (LF, CR,
  U+2028, U+2029) as a line terminator for ASI. `_strip_comments()` now leaves a newline, not a space, in place
  of such a comment, so `break lbl /*<newline>*/ /r/` and the `continue` form keep the newline in front of the
  `/`, and `_division_only()` refuses it. The frozen page has one multiline block comment (the file header);
  its code view still has 37 slashes and passes.
- Line comments (found while fixing D4-I-2): a line comment now ends at the first LF, CR, U+2028 or U+2029,
  not only at LF, so a direct `scan_js()` call can no longer hide live code after a CR or U+2028 inside a line
  comment. Through `verify`, `hygiene()` already refuses CR and non-ASCII bytes.
- D4-N-1 vertical tab: VT is now whitespace for the paren pass (`_ALL_WS_B`), the `]:` / `](` squeeze
  (`_WS_BYTES`) and the bracket scans (new `_JS_WS`). `_HWS_B` stays space and tab, so a VT right before a `/`
  is still refused. The HTML parser keeps `_WS` without VT, because VT is not HTML whitespace; this deviates
  from the letter of the Delta-5 spec, which asked for VT in `_WS` as well. Through `verify`, `hygiene()`
  already refuses VT; this makes direct `scan_js()` calls self-contained.
- D4-N-2 non-claim: an uninitialised computed class field such as `class C { ["k"]; }` is not refused. It
  only defines an own property whose value is `undefined` on each new instance. It cannot assign to a DOM sink
  or reach `Function`, and refusing every `];` would also refuse plain array literals such as
  `const a = ["x"];`. This is a stated static-analysis boundary.
- Cost: the block comment body is scanned once per terminator, and each line-comment terminator position is
  searched for once and cached until passed, so both stay linear. When the text holds no CR, U+2028 or U+2029
  (three C-level scans up front), LF is the only terminator and the Delta-4 single-find path is used.

`redos-bench` gained 10 Delta-5 probes (84 in total, all 64 KiB inputs, still 20 ms per probe with GC on and
off). `simulate-matrix` is unchanged.

## Delta-6 verifier hardening (Item 786 D5 re-review)

Only the verifier, its tests and this note changed; the four static files under `web/v56_photo_enhancer/` are
byte-for-byte the Delta-5 files.

- D5-I-1 HTML-like comments: `index.html` loads `enhancer.js` as a classic script, where ECMA-262 Annex B.1.3
  reads `<!--` (anywhere outside strings and comments) and `-->` (at a line start, or after a multiline block
  comment) as line comments, even in strict mode. `<!-- /*` therefore hid a block comment opener from the
  browser while `_strip_comments()` erased the live code up to `<!-- */` or `--> */`. `<!--` and `-->` are now
  in `JS_FORBIDDEN` (`JS_PUNCT`), and `js_code_view()` returns `None` for either token, so direct callers fail
  closed as well. A hashbang first line (`#!`) is refused the same way. The frozen page holds none of the three.
- D5-N-1 non-ASCII whitespace: `js_code_view()` returns `None` (so a direct `scan_js()` call reports
  `JS_PUNCT`) and `js_string_index()` returns `True` for any non-ASCII text. NBSP, BOM, U+2000..U+200A, U+202F,
  U+205F and U+3000 are JS whitespace but became `#` in the byte passes. Through `verify`, `hygiene()` already
  refused non-ASCII; this makes direct calls self-contained. `_strip_comments()` stays Unicode-aware (CR,
  U+2028, U+2029) for its own direct callers and tests.
- D5-N-2 bench: `_strip_comments()` now finds terminators in a same-length copy of the text with CR, U+2028 and
  U+2029 replaced by LF (three C-level `replace` calls, skipped when none is present), so every line comment end
  and every block comment body test is one C-level `find`. This is used instead of the regular expression the
  Delta-6 spec suggested: the verifier has no `re` import and no regular expressions by design, and the spec
  also asked for zero new imports. Every `redos-bench` probe on a JS entry point (`scan_js`, `_division_only`,
  `js_string_index`, `_strip_comments`) is now at least 64 KiB (65,536 characters; shorter inputs are padded
  with trailing spaces, `scan_js` inputs stay within the 65,536-character cap). The non-ASCII probes time
  `_strip_comments()` directly, since `scan_js()` now refuses them up front. HTML, CSS and MANIFEST probes keep
  their own smaller file caps (16 KiB, 8 KiB, 4 KiB): a longer input would only time the over-cap exit.

`redos-bench` gained 7 Delta-6 probes (91 in total), including the tight 3-character `//<U+2028>` flood.
`simulate-matrix` is unchanged.

## Item 801 DAG integration (pin layering)

The portal hub now links this page, so the pins form one acyclic graph in five layers:

- Layer 0 (frozen, `0 B` diff): `web/v5`, `web/v51`, `web/v52`, `web/v56`, `web/v56_share_studio`, the four
  `web/v56_photo_enhancer/*` files and the top-level `web/` files.
- Layer 1: `web/v56_portal/` (`index.html` gained the third link `../v56_photo_enhancer/index.html`; the
  canonical `MANIFEST.json` was resealed; `app.css` is unchanged). New git tree id `bea98e1106a3` (was
  `baaa0d23af05`).
- Layer 2: this verifier. `FROZEN_TREES["web/v56_portal"]` is re-pinned to `bea98e1106a3`, and the two
  downstream verifiers `scripts/v56_pages_preflight.py` and `scripts/v56_pages_release_reconcile.py` were dropped
  from `FROZEN_FILES` (13 -> 11 frozen files), because they now pin this file.
- Item 863 (v5.8 re-pin): Item 860 added the "New in v5.8" panel to layer 1 (`index.html` 3,678 B
  `c774d69fcc46`), so `FROZEN_TREES["web/v56_portal"]` moved again, `bea98e1106a3` -> `c0ab7dc089f4`.
- Item 890 (v5.9 promote/re-pin): added the "New in v5.9" panel to layer 1 (`index.html` 4,173 B
  `86354055de40`), so `FROZEN_TREES["web/v56_portal"]` moved `c0ab7dc089f4` -> `536bd9bf5ad8`.
- Item 989 (PR1 v6.0 portal wire, local unpushed staging): applied PR1 P1..P5 to layer 1 (`index.html` 5,050 B
  `3b9d7869b1b0`, `MANIFEST.json` 425 B `1580877503fd`), so `FROZEN_TREES["web/v56_portal"]` moved
  `536bd9bf5ad8` -> `2d8837965257`. Merge hold applies per PR1 spec Section 0 (`merge == publish`: push/merge to
  `main` triggers `.github/workflows/pages.yml` and publishes all of `web/`) until BM/ZH native review,
  real-phone/desktop smoke test, and Item 968 N1/N4 sign-off.
- Layer 3: `scripts/v56_pages_preflight.py` pins layers 0, 1 and 2.
- Layer 4: `scripts/v56_pages_release_reconcile.py` pins the four deploy routes and the four preserved routes.

No scanner, AST rule or bench probe changed: `simulate-matrix` and `redos-bench` are unchanged.

## Holds and identity

Holds are unchanged: `MP4_HOLD_PENDING_KOKORO` (the only demo video stays the v5.2.2 baseline) and
`NEEDS_NATIVE_REVIEW` for the BM and ZH copy elsewhere in v5.6. Academic identity only. No GPU, no ffmpeg, no
Kokoro, no network and no browser were used to build or check this page; the JavaScript was checked with
`node --check` only, so on-screen behaviour still needs a manual look in a browser.
