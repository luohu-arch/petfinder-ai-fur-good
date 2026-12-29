"""Fail-closed, read-only gate for the PetFinder v5.6 K1-K2 page (offline fast first load, 360 px touch layout,
3-step flag -> poster hand-off, lazy loading). Stdlib only. Never writes anything and never opens a socket.

The hardened v5.5 gate is reused, not copied: scripts/v55_verify.py is read with a symlink-refusing reader, its
bytes are checked against a SHA-256 pin and exactly those bytes are executed as a private module (which in turn
loads the pinned v5.4 poster verifier). Its CSV reader, path/symlink/FIFO guards, hygiene check, train-ID,
URL, host, privacy, phone, handle, denylist, money, network/storage, DOM-sink and timer scanners, the donor
sensitivity and reproducibility checks and its >= 72 KiB bench registry are called directly. This file adds
the v5.6 gates only (contract: docs/v56_ux_contract.md, from the frozen Item 673 blueprint):

- G1 exact file set: the 191 files tracked at BASE are byte-identical (aggregate SHA-256) and the component
  directory holds exactly those files plus the 10 allowed new files (no symlink, no bytecode, nothing else).
- G2 budgets: per-file caps; first load (index.html + app.css + core.js) <= 65,536 B; full page (6 web
  assets) <= 327,680 B; model_v51.js is exactly the 28 B prefix + the frozen 249,087 B bundle + 2 B suffix.
- G3 manifest: web/v56/MANIFEST.json is the sorted-key byte/sha list of the 6 web assets.
- G4 hygiene: LF only, single trailing LF, no CR/TAB, pure ASCII; <= 120 columns for docs, scripts and tests.
- G5 HTML: CSP meta line byte-identical to web/v55/index.html, the only CSP and the only http-equiv on every
  view (case-insensitive, decoded) and placed before the style sheet, the script and </head>; only app.css and
  core.js load on first load; noscript block; the 14 contract element IDs; allowed tags only; no inline
  handler, style or comment; <html>, <head>, </head>, <body>, </body>, </html> once each (any case), in the order
  <html> < <head> < CSP < style sheet < script < </head> < <body> < </body> < </html>, only meta, title, link
  and script tags and no stray text inside the head, no "<" in the title body (RCDATA) and one </script (any
  white space or text before its ">").
- G6 CSS (no CSS comment at all; every check on the comment-stripped sheet): 44 px touch targets that no later
  min-width/min-height (other than .panel min-width 0), zoom, transform, scale or all overrides; min(100%,
  300px) grid, <= 400 px single column, max-width/box-sizing and overflow-wrap rules; width-like properties use
  px <= 336, % <= 100, fr or 0 only (min/max/clamp/calc allowed); no other horizontal length over 336 px in any
  unit; no custom property or var(); no overflow(-x|-inline): hidden or clip. Width values: no "+" or "/", no
  double negation ("--", "-(" or "-" before a function), no negative or subtracted number anywhere inside
  min/max/clamp/minmax/repeat/fit-content, balanced parentheses, at most one min()/clamp() call and no counted
  length beside it, fixed px sum <= 336 and percent sum <= 100 outside min()/clamp() (each top-level track
  clamped at 0); other values: no math function, no overlong digit/exponent run, sum of lengths <= 336 px
  (vh/dvh/cq*, sv*/lv*/dv*, r* font units and % included); no display: inline, contents, run-in or ruby*.
- G7 network, sinks and timers: 0 external URLs, hosts, network/storage APIs, banned APIs, DOM/eval sinks
  and ABSOLUTE ZERO timer names (setTimeout, setInterval, requestIdleCallback, setImmediate,
  requestAnimationFrame) on every view of index.html, app.css, core.js, triage.js and extras.js; model_v51.js
  is proven to be one strict-JSON data literal and its frozen vocabulary keys are pinned (MODEL_TOKEN_PINS).
- G8 lazy loader: one constant, frozen allowlist {extras.js, model_v51.js, triage.js}, one
  createElement("script"), one guarded src assignment; the identifiers LAZY and lazy are pinned to their
  declaration, guard and three literal calls. Checked on every view (raw, decoded, concat-folded,
  comment-stripped): no other src assignment, no "src" key or setAttribute, no aliased or bracket createElement
  in core.js; triage.js and extras.js hold no "script", no "src" and only literal, allowlisted element tags.
  Every use of document and of self continues with a pinned text (exact counts per file; no method on self),
  this occurs only in three core.js prose strings inside the I18N block (raw, decoded and comment-stripped
  views alike), parent and top never occur, every Object and Array use continues with a pinned text (exact
  counts per file on the raw, decoded and comment-stripped views; never deleted, assigned, chained into a write
  or used as a for-of/for-in target), extras.js cell is its declaration plus
  literal-tag calls, and join/defineProperty/prototype writes and global aliases are refused.
- G9 hand-off (wiring checked on comment-stripped code): STEPS lists <= 4 required actions (3), each wired to
  a real control; the 12 synthetic listings SIM-0001..SIM-0012 (typed fields, plus TYPED-1), the in-memory
  prefill call and blob-URL revocation (next download, inside the toBlob callback and on pagehide).
- G10 i18n: EN/BM/ZH parity (v54 check_i18n), the 14 new Item 673 keys, NEEDS_NATIVE_REVIEW on BM/ZH only,
  UNMEASURED_PENDING_PILOT on M11, lang codes en | ms | zh-Hans, [untranslated] fallback, per-character ZH wrap,
  no native-review claim; every data-i18n and data-i18n-aria key of index.html (digits allowed) exists in EN
  and every data-i18n occurrence (any case or quoting, every view) is such a matched attribute.
- G11 honesty: money only next to [simulated]; donor sensitivity and repro card as pinned by v5.5; labels in the
  contract doc.
- G12 train leak: --train-csv is required; 0 PetID/RescuerID values, case-insensitive and case-sensitive.
- G13 identity: 0 privacy tokens, phones, at-handles (the single CSS media rule excepted) and denylisted terms.
- G14 bench registry: every v5.5 scanner and every v5.6 scanner has a >= 72 KiB input (timing only in bench).

Usage:
    python3.12 -I -B scripts/v56_verify.py check --train-csv P
    python3.12 -I -B scripts/v56_verify.py bench [--train-csv P]
    python3.12 -I -B scripts/v56_verify.py manifest

check prints one sorted ASCII JSON document: exit 0 = V56_GO, 1 = V56_NO_GO. bench prints one sorted document:
exit 0 = V56_BENCH_GO (every case <= 25.0 ms CPU and wall, best of 5, GC off and on), 1 = V56_BENCH_NO_GO.
A refusal prints nothing on stdout, one line starting with REFUSED on stderr, and exits 2.
"""

import gc
import hashlib
import json
import os
import re
import stat
import sys
import types
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
ROOT = COMP.parent.parent
KIT = "petfinder-v56-ux-handoff"
VERSION = "1.0.0"
BASE = "0a6e13e0a68eb2f2ea2b220cc260f35b3992bf5e"
V55_REL = "scripts/v55_verify.py"
V55_SHA256 = "3d49c88f399b21844065e188bf903b1a4de67b25937abe426d70385ca63ce951"
BASE_COUNT = 191
BASE_AGGREGATE = "08ea7df75977f9cb66fbdc93dff659a45149468f71814cd5f4409c7695fd0045"
WEIGHTS_REL = "web/data/model_weights_v51.json"
WEIGHTS_SHA256 = "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d"
WEIGHTS_BYTES = 249087
V55_INDEX_REL = "web/v55/index.html"
BUNDLE_REL = "web/v56"
WEB_FILES = ("index.html", "app.css", "core.js", "triage.js", "model_v51.js", "extras.js")
FIRST_LOAD = ("index.html", "app.css", "core.js")
LAZY_FILES = ("extras.js", "model_v51.js", "triage.js")
JS_SCANNED = ("core.js", "triage.js", "extras.js")
MANIFEST_REL = BUNDLE_REL + "/MANIFEST.json"
DOC_REL = "docs/v56_ux_contract.md"
VERIFY_REL = "scripts/v56_verify.py"
TEST_REL = "tests/test_v56_bundle.py"
NEW_FILES = tuple(sorted([BUNDLE_REL + "/" + n for n in WEB_FILES] + [MANIFEST_REL, DOC_REL, VERIFY_REL, TEST_REL]))
COL_LIMITED = (DOC_REL, VERIFY_REL, TEST_REL, MANIFEST_REL)
MAX_COL = 120
CAPS = {"index.html": 8192, "app.css": 3584, "core.js": 40960, "triage.js": 12288, "model_v51.js": 249117,
        "extras.js": 10240, "MANIFEST.json": 1024}
FIRST_CAP = 65536
FULL_CAP = 327680
MODEL_PREFIX = b'"use strict";self.V56_MODEL='
MODEL_SUFFIX = b";\n"
MODEL_BYTES = 249117
# The frozen bundle's text model vocabulary holds two English words that the reused scanners read as API
# names ("fe" + "tch" and "loca" + "tion", as JSON object keys). model_v51.js is gated structurally instead
# (exact prefix + pinned bytes + suffix, one strict-JSON literal), and these exact counts are pinned so any
# drift fails closed.
MODEL_TOKEN_PINS = {"banned": 2, "network": 4, "sinks": 0, "timers": 0, "timer_sink": 0, "urls": 0, "hosts": 0}
MAX_REQUIRED_STEPS = 4
WIDTH_LIMIT_PX = 336
LIMIT_MS = 25.0
REQUIRED_IDS = ("nav-poster", "nav-triage", "triage-view", "triage-list", "typed-name", "typed-go", "model-status",
                "poster-view", "photo", "pet-name", "shelter", "badge", "dl-poster", "prefill-banner")
NEW_KEYS = ("nav_poster", "nav_triage", "triage_h", "triage_note", "to_poster", "typed_label", "typed_go",
            "model_absent", "model_loading", "model_ready", "model_failed", "prefill_banner", "untranslated",
            "noscript")
LANG_CODES = 'langs={en:"en",ms:"ms",zh:"zh-hans"}'
ALLOWED_TAGS_EXTRA = frozenset(("noscript", "ul"))
LINK_TAG = '<link rel="stylesheet" href="app.css">'
SCRIPT_TAG = '<script src="core.js" defer></script>'
MEDIA_RULE = "@" + "media (max-width: 400px) {"
CSS_RULES = (
    "button,select,input,[role=tab],.lang{min-height:44px;min-width:44px;",
    "main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));",
    "img,canvas,input,select,table{max-width:100%;box-sizing:border-box;}",
    ".kvdiv:last-child,.senstd{",
    "overflow-wrap:anywhere;",
)
CSS_MEDIA_BODY = "main{grid-template-columns:1fr;padding:12px;}.top{padding:12px;}"
TIMER_TOKENS = ("settime" + "out", "setinter" + "val", "requestidle" + "callback", "setimme" + "diate",
                "requestanimation" + "frame")
EXTRA_NET_TOKENS = ("hist" + "ory", "push" + "state", "replace" + "state", "urlsearch" + "params", "open" + "er",
                    "window." + "name", "self." + "name", "cook" + "ie", "web" + "rtc", "work" + "er",
                    "beac" + "on", "xmlhttp", "sock" + "et", "local" + "storage", "session" + "storage")
HONEST_LABELS = ("NEEDS_NATIVE_REVIEW", "UNMEASURED_PENDING_PILOT", "NOT_YET_RUN", "[simulated]")
SIM_IDS = tuple("SIM-%04d" % i for i in range(1, 13))
DOC_REQUIRED = ("65,536", "327,680", "249,117", "bf84f90a4bc8", "44px", "360", "336", "triage.js", "model_v51.js",
                "extras.js", "pagehide") + HONEST_LABELS
# CSS (G6, checked on the comment-stripped, compacted, lowercase style sheet). Width-like properties take only
# px, %, fr and zero, the functions min/max/clamp/calc (plus repeat/minmax for grid columns) and a few keywords;
# every other declaration may not exceed 336 px in any absolute or font-relative unit. Touch targets: a
# min-width/min-height below 44 px (or a keyword reset) is refused, except the frozen ".panel { min-width: 0 }".
CSS_WIDTH_PROPS = frozenset(("width", "min-width", "inline-size", "min-inline-size", "flex-basis", "column-width",
                             "grid-template-columns", "grid-auto-columns"))
CSS_VERTICAL_PROPS = frozenset(("height", "min-height", "max-height", "block-size", "min-block-size",
                                "max-block-size", "max-width", "max-inline-size"))
CSS_MIN_PROPS = frozenset(("min-width", "min-height", "min-inline-size", "min-block-size"))
CSS_FORBIDDEN_PROPS = frozenset(("zoom", "transform", "scale", "all"))
CSS_OVERFLOW_PROPS = frozenset(("overflow", "overflow-x", "overflow-inline"))
CSS_WIDTH_FUNCS = frozenset(("min", "max", "clamp", "calc", "repeat", "minmax"))
CSS_WIDTH_WORDS = frozenset(("auto", "none", "initial", "inherit", "unset", "revert", "important", "auto-fit",
                             "auto-fill"))
CSS_UNIT_PX = {"px": 1.0, "rem": 16.0, "em": 16.0, "pt": 4.0 / 3, "pc": 16.0, "in": 96.0, "cm": 37.8, "mm": 3.78,
               "q": 0.945, "ch": 8.0, "ex": 8.0, "vw": 3.6, "vi": 3.6, "vmin": 3.6, "vmax": 3.6, "svw": 3.6,
               "lvw": 3.6, "dvw": 3.6, "cqw": 3.6, "lh": 24.0, "rlh": 24.0, "cap": 16.0, "ic": 16.0,
               "vh": 10.0, "svh": 10.0, "lvh": 10.0, "dvh": 10.0, "vb": 10.0, "cqh": 10.0, "cqi": 10.0,
               "cqb": 10.0, "cqmin": 10.0, "cqmax": 10.0, "%": 3.6, "svi": 3.6, "lvi": 3.6, "dvi": 3.6,
               "svb": 10.0, "lvb": 10.0, "dvb": 10.0, "svmin": 10.0, "lvmin": 10.0, "dvmin": 10.0, "svmax": 10.0,
               "lvmax": 10.0, "dvmax": 10.0, "rcap": 16.0, "ric": 16.0, "rch": 8.0, "rex": 8.0}
# Viewport-height and container units are taken at 10 px per unit (a phone up to 1,000 px tall), so 34vh is
# already over 336 px; a percentage outside the width-like properties is taken at 3.6 px (of a 360 px box).
# Margin/padding/inset shorthands may repeat one length on both inline sides: their lengths count twice in the
# per-declaration sum.
CSS_SHORTHAND_X2 = frozenset(("margin", "padding", "margin-inline", "padding-inline", "inset", "inset-inline",
                              "border-width", "border-inline-width"))
CSS_DISPLAY_BAD = frozenset(("inline", "contents", "run-in", "ruby", "ruby-base", "ruby-text"))
CSS_SUM_EXCLUDED = frozenset(("min", "clamp"))
CSS_MATH_FUNCS = frozenset(("calc", "max"))
# No negative or subtracted number anywhere inside these (a minmax(336px, calc(0px - 336px)) track is a fixed
# 336 px column per CSS Grid 7.2.1, and a subtraction inside repeat() would cancel a later track).
CSS_BOUND_FUNCS = frozenset(("min", "max", "clamp", "minmax", "repeat", "fit-content"))
CSS_MAX_VALUE = 160
MIN_TOUCH_PX = 44
_CSS_BRACE_RE = re.compile(r"[{}]")
# Spaces and tabs match no alternative, so finditer skips them without yielding a token (a "-" operator stays
# pending across them).
_CSS_TOK_RE = re.compile(r"([+\-]?)((?:[0-9]{1,12}(?:\.[0-9]{0,12})?|\.[0-9]{1,12})(?:e[+\-]?[0-9]{1,4})?)"
                         r"([a-z%]{0,8})|([a-z][a-z\-]{0,30})(\(?)|([()*/,+\-!])|([^ \t])")
# Compaction glues "500px solid" into "500pxsolid", so the unit is matched as a known prefix (hex colours hold
# no unit letter after a digit except the exponent "e", which needs a digit after it).
_CSS_NUM_RE = re.compile(r"((?:[0-9]{1,12}(?:\.[0-9]{0,12})?|\.[0-9]{1,12})(?:e[+\-]?[0-9]{1,4})?)"
                         r"(svmin|lvmin|dvmin|svmax|lvmax|dvmax|cqmin|cqmax|vmin|vmax|rcap|rem|rlh|rch|rex|ric"
                         r"|cap|svw|lvw|dvw|svh|lvh|dvh|svi|lvi|dvi|svb|lvb|dvb|cqw|cqh|cqi|cqb|px|em|pt|pc"
                         r"|in|cm|mm|ch|ex|vw|vi|vh|vb|lh|ic|q|%)?")
# Overlong digit or exponent runs that the bounded number patterns would split (fail closed).
_CSS_LONG_RE = re.compile(r"[0-9]{13}|[0-9.]e[+\-]?[0-9]{5}")
# HTML head structure (lowercase text): every html/head/body start or end tag, whatever follows the name.
_HB_RE = re.compile(r"</?(?:html|head|body)(?![a-z0-9\-])")
HB_MARKS = ["<html", "<head", "</head", "<body", "</body", "</html"]
_HTML_TAG_RE = re.compile(r"<[^<>]{0,4096}>")
HEAD_TAGS = frozenset(("!doctype", "html", "head", "meta", "title", "link", "script"))
HEAD_INNER_TAGS = frozenset(("meta", "title", "link", "script"))
_OVERFLOW_RE = re.compile(r"overflow(?:-x|-inline)?:(?:hidden|clip)")
_SRC_RE = re.compile(r"[a-z0-9_$]{1,64}\.src=[a-z0-9_$\"']{1,64}")
_SRC_ANY_RE = re.compile(r"\.src(?![a-z0-9_$])")
_CE_ARG_RE = re.compile(r"createelement\(([^)]{0,24})\)")
_CE_SAFE_RE = re.compile(r'document\.createelement\(("[a-z0-9]{1,8}"|tag)\)')
_CELL_RE = re.compile(r'cell\(("[a-z0-9]{1,8}"|tag),')
_ID_RE = re.compile(r'\sid="([a-z][a-z0-9\-]{0,30})"')
_CLAIM_RE = re.compile(r"reviewed by|review(?:ed)? (?:complete|done|passed)|verified by|native[- ]speaker approved"
                       r"|checked by a native", re.I)
_I18N_ATTR_RE = re.compile(r'data-i18n(?:-aria)?="([a-z0-9_]{1,40})"')
_LAZY_AT = r"(?:(?<![a-z0-9_$.])|(?<=function))lazy\("
_LAZY_ANY_RE = re.compile(_LAZY_AT)
_LAZY_CALL_RE = re.compile(_LAZY_AT + r'("[a-z0-9_.]{1,20}"(?=,function\()|name,done(?=\)\{))')
# Case-sensitive identifier counts on the comment-stripped (not compacted) core.js views and their decoded views.
_ID_LAZY_RE = re.compile(r"(?<![A-Za-z0-9_$])lazy(?![A-Za-z0-9_$])")
_ID_LAZY_CONST_RE = re.compile(r"(?<![A-Za-z0-9_$])LAZY(?![A-Za-z0-9_$])")
_LAZY_LIT_RE = re.compile(r'(?<![A-Za-z0-9_$.])lazy\("([a-z0-9_.]{1,20})",function\(')
LAZY_DECL = 'varLAZY=["extras.js","model_v51.js","triage.js"];Object.freeze(LAZY);'
LAZY_GUARD = "if(LAZY.indexOf(name)<0){done(false);return;}"
LAZY_FN = "functionlazy(name,done){"
LAZY_ID_COUNTS = (3, 4)
SAFE_TAGS = frozenset(('"button"', '"div"', '"h3"', '"li"', '"p"', '"table"', '"td"', '"th"', '"tr"'))
CORE_CREATE = ['"a"', '"canvas"', '"script"']
# Forbidden on every view (raw, decoded, folded, comment-stripped) of the named JS files.
CORE_FORBIDDEN = ('"src"', "'src'", "`src`", '"createelement"', "'createelement'", "`createelement`",
                  "createelementns", "clonenode", "importnode", "adoptnode", "currentscript", "setattributens",
                  "setattributenode", "fromcharcode", "fromcodepoint", "atob", "string.raw", "document.scripts",
                  "src:", "implementation", ".join(", "defineproperty", "defineproperties", "object.assign",
                  "setprototypeof", "__proto__", "reflect.", "getownpropertydescriptor", "ownerdocument",
                  "defaultview", "getrootnode", "globalthis", "self[", "parent[", "top[", "frames")
# Forbidden on the comment-stripped code views only (the raw text may hold these words in comments).
CODE_FORBIDDEN = ("window",)
# The only "prototype" use allowed in any JS file; any other one (Array.prototype.x = ...) is refused.
PROTO_OK = "object.prototype.hasownproperty.call("
# Every use of the identifier document (case-preserving comment-stripped and decoded views, white space
# squeezed after the name) must continue with one of these, exactly this many times per file.
DOC_USES = {"core.js": {".getElementById(id);": 1, ".documentElement.lang=LANGS[loc];": 1, '.querySelectorAll("': 4,
                        '.createElement("': 3, ".head.appendChild(s);": 1, ".body.appendChild(a);": 1,
                        ".body.removeChild(a);": 1, '.addEventListener("DOMContentLoaded",init);': 1},
            "triage.js": {'.createElement("': 3},
            "extras.js": {".createElement(": 6}}
_DOC_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])document(?![A-Za-z0-9_$])")
# The globals Object and Array may only be read as Object.x / Array.x (no shadowing or reassignment).
_GLOBAL_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])(?:Object|Array)(?![A-Za-z0-9_$])")
# ... and a member Object.x / Array.x may only be called or read further (x( or x.), never assigned, updated or
# used as a destructuring target; no ++/-- before Object/Array either.
_GLOBAL_WRITE_RE = re.compile(r"(?<![A-Za-z0-9_$])(?:Object|Array)\s*\.\s*[A-Za-z_$][A-Za-z0-9_$]*\s*"
                              r"(?![\s(.A-Za-z0-9_$])|(?:\+\+|--)\s*(?:Object|Array)(?![A-Za-z0-9_$])"
                              r"|(?<![A-Za-z0-9_$])delete\s+(?:Object|Array)(?![A-Za-z0-9_$])"
                              r"|(?<![A-Za-z0-9_$])(?:Object|Array)(?:\s{0,8}\.\s{0,8}[A-Za-z_$][A-Za-z0-9_$]{0,63}"
                              r"(?![A-Za-z0-9_$])){1,8}\s{0,8}(?:(?:of|in)(?![A-Za-z0-9_$])|=(?!=)|[-+*/%&|^]="
                              r"|\*\*=|<<=|>>>?=|&&=|\|\|=|\?\?=|\+\+|--)")
# ... and on top of that every use of Object / Array (raw, decoded and comment-stripped views) continues with
# one of these pinned texts (squeezed), exactly this many times per file: a for-of / for-in target, a chained
# write (Object.freeze.x = 1), delete, a comment between the name and its member or any new syntax fails.
_OBJECT_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])Object(?![A-Za-z0-9_$])")
_ARRAY_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])Array(?![A-Za-z0-9_$])")
OBJECT_USES = {"core.js": {".freeze(LAZY);": 1, ".prototype.hasOwnProperty.call(obj,key)": 1},
               "triage.js": {".prototype.hasOwnProperty.call(obj,key)": 1}, "extras.js": {}}
ARRAY_USES = {"core.js": {}, "triage.js": {".isArray(m.": 3}, "extras.js": {}}
# Every use of the global self must continue with one of these, exactly this many times per file (squeezed, as
# DOC_USES): no other V56_ name, no method defined on self (a call self.f() would bind this to the global
# object); parent and top never occur.
_SELF_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])self(?![A-Za-z0-9_$])")
SELF_USES = {"core.js": {".V56_TRIAGE;": 1, ".V56_TRIAGE&&": 1, ".V56_TRIAGE.render(api);": 3, ".V56_TRIAGE){": 1,
                         ".V56_TRIAGE.useModel(self.V56_MODEL)": 1, ".V56_MODEL)": 1, ".V56_EXTRAS&&": 1,
                         ".V56_EXTRAS.render(api);": 2, ".V56_EXTRAS){": 1, ".V56_CORE=api;": 1,
                         '.addEventListener("pagehide",revokePending);': 1},
             "triage.js": {".V56_TRIAGE={render:render,useModel:useModel,treeCount:treeCount};})();": 1},
             "extras.js": {".V56_EXTRAS={render:render};})();": 1}}
# The keyword this never occurs in code: in core.js only inside the English i18n strings "this device", "this
# page" and "this browser" (one space, raw text, so no ASI line break), exactly this many times; 0 elsewhere.
_THIS_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])this(?![A-Za-z0-9_$])")
_THIS_PROSE_RE = re.compile(r" (device|page|browser)(?![A-Za-z0-9_$])")
# Checked on the raw and decoded text too (a stripped /*\n*/ comment between this and the word would end the
# statement by ASI), and in core.js every match lies inside the strict-JSON /*I18N-BEGIN*/../*I18N-END*/ block,
# inside its string literals (the raw count there equals the count over its parsed strings).
THIS_USES = {"core.js": {"device": 5, "page": 2, "browser": 1}, "triage.js": {}, "extras.js": {}}
I18N_MARKS = ("/*I18N-BEGIN*/", "/*I18N-END*/")
_PARENT_TOP_RE = re.compile(r"(?<![A-Za-z0-9_$])(?:parent|top)(?![A-Za-z0-9_$])")
# extras.js: the identifier cell is its declaration plus direct literal-tag calls only (no alias, no .call).
_CELL_ID_RE = re.compile(r"(?<![A-Za-z0-9_$])cell(?![A-Za-z0-9_$])")
_CELL_CALL_RE = re.compile(r'(?<![A-Za-z0-9_$])cell\(("[a-z0-9]{1,8}"|tag),')
CELL_DECL = "function cell(tag, text) {"
# Every setAttribute in each JS file (any view, incl. .call/.apply forms) must name one of these literal attributes.
SET_ATTRIBUTE_OK = {"core.js": ('setattribute("aria-',),
                    "triage.js": ('setattribute("data-sim-id",',),
                    "extras.js": ('setattribute("aria-live",', 'setattribute("scope",')}
LAZY_JS_FORBIDDEN = CORE_FORBIDDEN + ("script", "src", ".concat(", ".reverse(")

V = None
M = None


class Refuse(Exception):
    pass


def _read_pinned(rel, pin):
    """Bytes of COMP/rel read without following a symlink in any component, checked against the pin."""
    p = Path(os.path.abspath(str(COMP / rel)))
    cur = Path(p.anchor)
    for part in p.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(str(cur))
        except OSError:
            raise Refuse("missing " + rel)
        if stat.S_ISLNK(st.st_mode):
            raise Refuse("symlink " + rel)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(p), flags)
    except OSError:
        raise Refuse("open " + rel)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 1 << 21:
            raise Refuse("not regular " + rel)
        chunks, total = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
            total += len(b)
            if total > 1 << 21:
                raise Refuse("oversize " + rel)
    except OSError:
        raise Refuse("read " + rel)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if hashlib.sha256(data).hexdigest() != pin:
        raise Refuse("pin mismatch " + rel)
    return data, str(p)


def v55():
    """The pinned v5.5 gate module (loaded once, read-only) and its v5.4 helper module."""
    global V, M
    if V is None:
        data, path = _read_pinned(V55_REL, V55_SHA256)
        mod = types.ModuleType("v55_verify_for_v56")
        mod.__file__ = path
        exec(compile(data, path, "exec"), mod.__dict__)
        V, M = mod, mod.v54()
    return V


def base_paths():
    """The 191 repository paths tracked at BASE (the v5.5 frozen list plus the 8 v5.5 files)."""
    v = v55()
    return tuple(sorted(set(v.FROZEN_PATHS) | {v.COMP_PREFIX + n for n in v.NEW_FILES}))


def manifest_text(web):
    """Sorted-key JSON of the 6 web assets (bytes and full SHA-256)."""
    doc = {"files": {n: {"bytes": len(web[n]), "sha256": hashlib.sha256(web[n]).hexdigest()} for n in WEB_FILES},
           "identity": "academic", "kit": KIT, "version": VERSION}
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def max_col(text):
    return max(len(line) for line in text.split("\n"))


def compact(text):
    return M.compact(text).lower()


def block(text, name):
    """Strict JSON between /*NAME-BEGIN*/ and /*NAME-END*/ (None when missing or invalid)."""
    try:
        return M.extract_json_block(text, name)
    except ValueError:
        return None


def code_views(text):
    """Lowercase compacted comment-stripped views of JS text (M.js_scan: the JS-aware strip, its flipped-ambiguity
    strip when a slash was ambiguous, and the literal-unaware strip). Empty when the scan refuses the text, so
    every wiring check on it then fails closed."""
    vs, refused = M.js_scan(text)
    out = []
    if not refused:
        for v in vs:
            c = compact(v)
            if c not in out:
                out.append(c)
    return out


def case_code_views(text):
    """Case-preserving comment-stripped views of JS text (not compacted) and their decoded views ([] if refused)."""
    vs, refused = M.js_scan(text)
    out = []
    if not refused:
        for v in vs:
            for w in (v, M.decoded_view(v)):
                if w not in out:
                    out.append(w)
    return out


def once(cvs, tok):
    """tok occurs exactly once in every code view (False when there is no view)."""
    return bool(cvs) and all(v.count(tok) == 1 for v in cvs)


def present(cvs, tok):
    return bool(cvs) and all(tok in v for v in cvs)


def strip_css_comments(css):
    """(css with every /*...*/ comment replaced by one space, comment count, unclosed); linear (str.find)."""
    out, i, n = [], 0, 0
    while True:
        j = css.find("/*", i)
        if j < 0:
            out.append(css[i:])
            return "".join(out), n, False
        out.append(css[i:j])
        out.append(" ")
        n += 1
        k = css.find("*/", j + 2)
        if k < 0:
            return "".join(out), n, True
        i = k + 2


def css_normal(css):
    """Lowercase CSS with every white-space run turned into one space (kept so "1 336px" stays two numbers)."""
    return " ".join(css.lower().split())


def css_rules(c):
    """([(selector, body)], ok) for normalized CSS (css_normal), in one linear pass over the braces; selectors
    are stripped and compacted. Nesting is only allowed one level deep inside the media rule; unbalanced braces
    or trailing text set ok to False."""
    rules, stack, start, ok = [], [], 0, True
    for mm in _CSS_BRACE_RE.finditer(c):
        seg = c[start:mm.start()]
        start = mm.end()
        if mm.group(0) == "{":
            sel = "".join(seg.split())
            if len(stack) >= 2 or (stack and not stack[0].startswith(MEDIA_RULE[:6])):
                return rules, False
            stack.append(sel)
        elif not stack:
            return rules, False
        else:
            rules.append((stack.pop(), seg))
    if stack or c[start:].strip():
        ok = False
    return rules, ok


def css_value_errors(prop, value):
    """Reasons a width-like declaration value is not allowed (empty list when it is)."""
    if len(value) > CSS_MAX_VALUE:
        return ["long"]
    errs = []
    if _CSS_LONG_RE.search(value):
        errs.append("long_number")
    squeezed = "".join(value.split())
    # No "+" at all (a sum inside calc/min/max/clamp, or a signed second track) and no double negation.
    if "+" in value:
        errs.append("plus")
    if "/" in value:
        errs.append("slash")
    if "--" in squeezed or "-(" in squeezed:
        errs.append("double_negation")
    grid = prop.startswith("grid-")
    # Signed sums of the fixed px lengths and of the percentages outside min()/clamp(); a "-" operator only
    # subtracts inside calc()/max() (anywhere else a length counts with its absolute value). A bare "(" frame
    # takes the name of the function around it. math_depth / excl_depth count the open calc|max and min|clamp
    # frames, so no per-number scan of the stack is needed. bound_depth counts the open CSS_BOUND_FUNCS frames: no
    # negative or subtracted number anywhere inside them (also inside a nested calc). Each top-level track (a
    # number, or a function call up to its closing ")") adds its px and percent parts clamped at 0, so a negative
    # track cannot cancel another one; saw_unbounded records any counted px/percent length beside min()/clamp().
    stack, px_sum, pct_sum, minus = [], 0.0, 0.0, False
    math_depth = excl_depth = bounded = bound_depth = 0
    track_px = track_pct = 0.0
    saw_unbounded = False
    for mm in _CSS_TOK_RE.finditer(value):
        sign, num, unit, word, call, punct, other = mm.groups()
        if num is not None:
            v = float(num)
            negative = minus != (sign == "-")
            if (sign == "-" or minus) and bound_depth:
                errs.append("negative_bound_arg")
            neg = math_depth > 0 and negative
            if unit == "px":
                if v > WIDTH_LIMIT_PX:
                    errs.append("px")
                if not excl_depth:
                    track_px += -v if neg else v
                    saw_unbounded = True
            elif unit == "%":
                if v > 100:
                    errs.append("percent")
                if not excl_depth:
                    track_pct += -v if neg else v
                    saw_unbounded = True
            elif unit == "fr" and grid:
                pass
            elif unit or v != 0:
                errs.append("unit")
            minus = False
            if not stack:
                px_sum += max(0.0, track_px)
                pct_sum += max(0.0, track_pct)
                track_px = track_pct = 0.0
        elif word is not None:
            if call:
                if word not in CSS_WIDTH_FUNCS:
                    errs.append("word")
                if minus:
                    errs.append("double_negation")
                stack.append(word)
                if word in CSS_MATH_FUNCS:
                    math_depth += 1
                elif word in CSS_SUM_EXCLUDED:
                    excl_depth += 1
                    bounded += 1
                if word in CSS_BOUND_FUNCS:
                    bound_depth += 1
            elif word not in CSS_WIDTH_WORDS:
                errs.append("word")
            minus = False
        elif punct is not None:
            if punct == "(":
                if minus:
                    errs.append("double_negation")
                f = stack[-1] if stack else "("
                stack.append(f)
                if f in CSS_MATH_FUNCS:
                    math_depth += 1
                elif f in CSS_SUM_EXCLUDED:
                    excl_depth += 1
                if f in CSS_BOUND_FUNCS:
                    bound_depth += 1
                minus = False
            elif punct == ")":
                if stack:
                    f = stack.pop()
                    if f in CSS_MATH_FUNCS:
                        math_depth -= 1
                    elif f in CSS_SUM_EXCLUDED:
                        excl_depth -= 1
                    if f in CSS_BOUND_FUNCS:
                        bound_depth -= 1
                    if not stack:
                        px_sum += max(0.0, track_px)
                        pct_sum += max(0.0, track_pct)
                        track_px = track_pct = 0.0
                else:
                    errs.append("paren")
                minus = False
            elif punct == "-":
                minus = True
            else:
                minus = False
        else:
            errs.append("char")
    if stack:
        errs.append("paren")
        px_sum += max(0.0, track_px)
        pct_sum += max(0.0, track_pct)
    if px_sum > WIDTH_LIMIT_PX:
        errs.append("px_sum")
    if pct_sum > 100 or (pct_sum > 0 and px_sum > 0):
        errs.append("percent_sum")
    # min()/clamp() lengths are not summed, so such a call must be the only length source of the value.
    if bounded > 1 or (bounded and saw_unbounded):
        errs.append("bounded_track")
    return errs


def css_px_over(value, prop=""):
    """Whether value may exceed the 336 px limit: a math function (calc/min/max/clamp), an overlong digit or
    exponent run, or a sum of its lengths (absolute or font/viewport/container-relative units, absolute values;
    margin/padding/inset shorthands counted twice) over 336 px. The whole value is always scanned."""
    if "calc(" in value or "min(" in value or "max(" in value or "clamp(" in value or _CSS_LONG_RE.search(value):
        return True
    total = 0.0
    for mm in _CSS_NUM_RE.finditer(value):
        f = CSS_UNIT_PX.get(mm.group(2))
        if f is not None:
            total += float(mm.group(1)) * f
    if prop in CSS_SHORTHAND_X2:
        total *= 2
    return total > WIDTH_LIMIT_PX


def css_decl_errors(rules):
    """(errors, offending width declarations) for the parsed rules."""
    errs, wide = set(), []
    for sel, body in rules:
        if ";" in sel or "}" in sel:
            errs.add("css_selector")
        for raw in body.split(";"):
            prop, sep, value = raw.partition(":")
            prop, value = prop.strip(), value.strip()
            if not raw.strip():
                continue
            if not sep or not prop or " " in prop:
                errs.add("css_declaration")
                continue
            decl = prop + ":" + value
            if prop.startswith("--") or "var(" in value or "env(" in value or "attr(" in value:
                errs.add("css_custom_property")
            if prop in CSS_FORBIDDEN_PROPS:
                errs.add("css_forbidden_property")
            if prop in CSS_OVERFLOW_PROPS and ("hidden" in value or "clip" in value):
                errs.add("overflow_hidden")
            if prop in CSS_WIDTH_PROPS:
                if css_value_errors(prop, value):
                    wide.append(decl)
            elif prop not in CSS_VERTICAL_PROPS and css_px_over(value, prop):
                wide.append(decl)
            if prop == "display" and any(w in CSS_DISPLAY_BAD or w.startswith("ruby")
                                         for w in value.replace("!important", " ").split()):
                errs.add("display_inline")
            if prop in CSS_MIN_PROPS and not (sel == ".panel" and decl == "min-width:0"):
                px = value[:-2] if value.endswith("px") else ""
                if not (px.isdigit() and len(px) <= 4 and int(px) >= MIN_TOUCH_PX):
                    errs.add("touch_target_override")
    if wide:
        errs.add("width_over_limit")
    return sorted(errs), wide


# ------------------------------------------------------------------------------------------- v5.6 gates


def check_budget(web):
    errs = []
    for n in WEB_FILES:
        if len(web[n]) > CAPS[n]:
            errs.append("cap_" + n)
    first = sum(len(web[n]) for n in FIRST_LOAD)
    full = sum(len(web[n]) for n in WEB_FILES)
    if first > FIRST_CAP:
        errs.append("first_load")
    if full > FULL_CAP:
        errs.append("full_load")
    return first, full, errs


def check_model(model, weights):
    """Errors for model_v51.js: exact size, prefix, suffix, inner slice equal to the pinned frozen bundle and one
    strict-JSON literal (data only, no executable token outside it)."""
    errs = []
    if len(model) != MODEL_BYTES:
        errs.append("model_bytes")
    if not model.startswith(MODEL_PREFIX) or not model.endswith(MODEL_SUFFIX):
        errs.append("model_wrapper")
        return errs
    inner = model[len(MODEL_PREFIX):len(model) - len(MODEL_SUFFIX)]
    if len(inner) != WEIGHTS_BYTES or hashlib.sha256(inner).hexdigest() != WEIGHTS_SHA256 or inner != weights:
        errs.append("model_slice")
        return errs
    try:
        doc = M.strict_json(inner.decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return errs + ["model_json"]
    if not isinstance(doc, dict) or "models" not in doc:
        errs.append("model_shape")
    return errs


def model_token_counts(text):
    return {"banned": M.count_banned(text), "network": M.count_tokens(text, V.NETWORK_TOKENS),
            "sinks": M.count_tokens(text, V.SINK_TOKENS, M.BANNED_CASE),
            "timers": M.count_tokens(text, TIMER_TOKENS),
            "timer_sink": V.timer_sink_hits(text), "urls": M.count_external_urls(text),
            "hosts": V.host_hits(text, True)}


def check_html(html, v55_html):
    errs = []
    lviews = M.views(html)
    csp_lines = [ln for ln in v55_html.split("\n") if "Content-Security-Policy" in ln]
    if len(csp_lines) != 1 or html.split("\n").count(csp_lines[0]) != 1 or html.count("Content-Security-Policy") != 1 \
            or any(v.count("content-security-policy") != 1 for v in lviews):
        errs.append("csp_line")
    elif any(html.count(tag) != 1 for tag in (LINK_TAG, SCRIPT_TAG, "</head>")) or \
            not (html.index(csp_lines[0]) < html.index(LINK_TAG) < html.index(SCRIPT_TAG) < html.index("</head>")):
        errs.append("csp_order")
    if any(v.count("http-equiv") != 1 for v in lviews):
        errs.append("http_equiv")
    if csp_lines and ('content="' + V.CSP + '"') not in csp_lines[0]:
        errs.append("csp_value")
    low = html.lower()
    if html.count(LINK_TAG) != 1 or html.count(SCRIPT_TAG) != 1 or low.count("<script") != 1 or \
            low.count("<link") != 1:
        errs.append("first_load_assets")
    elif not (html.index(LINK_TAG) < html.index(SCRIPT_TAG) < html.index("</head>")):
        errs.append("asset_order")
    for n in LAZY_FILES:
        if n in html:
            errs.append("lazy_in_html_" + n)
    if len(M._ATTR_URL_RE.findall(html)) != 2:
        errs.append("url_attrs")
    if M._HANDLER_RE.search(html) or M._STYLE_ATTR_RE.search(html) or "<!--" in html:
        errs.append("inline")
    if html.count("<!") != 1 or not html.startswith("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n") or "<?" in html:
        errs.append("prologue")
    if not html.endswith("</body>\n</html>\n") or "\\" in html:
        errs.append("epilogue")
    if low.count("<noscript>") != 1 or low.count("</noscript>") != 1:
        errs.append("noscript")
    for mm in M._TAG_RE.finditer(html):
        tag = mm.group(2).lower()
        if tag not in M.ALLOWED_TAGS and tag not in ALLOWED_TAGS_EXTRA:
            errs.append("tag_" + tag)
    ids = _ID_RE.findall(html)
    if len(ids) != len(set(ids)):
        errs.append("duplicate_id")
    for i in REQUIRED_IDS:
        if i not in ids:
            errs.append("missing_id_" + i)
    if any(v.count(tok) != 1 for v in lviews for tok in M.DATA_BLOB):
        errs.append("data_blob_outside_csp")
    return errs + head_errors(html, csp_lines[0] if len(csp_lines) == 1 else None)


def head_errors(html, csp_line):
    """Errors for the head structure, case-insensitively: <html, <head>, </head>, <body>, </body>, </html> each
    exactly once (whatever follows the tag name; an </html> inside the head ends it), in the order <html <
    <head> < CSP < style sheet < script < </head> < <body> < </body> < </html>; only meta, title, link and script
    tags inside the head (only head tags before </head>) and no text in the head outside <title> (either would
    end the head early in an HTML5 parser, before the CSP)."""
    low = html.lower()
    marks = [mm.group(0) for mm in _HB_RE.finditer(low)]
    if marks != HB_MARKS or any(low.count(t) != 1 for t in ("<head>", "</head>", "<body>", "</body>", "</html>")):
        return ["head_structure"]
    h0, h1, b0, b1 = (low.index(t) for t in ("<head>", "</head>", "<body>", "</body>"))
    if csp_line is None or html.count(csp_line) != 1 or html.count(LINK_TAG) != 1 or html.count(SCRIPT_TAG) != 1 \
            or not (h0 < html.index(csp_line) < html.index(LINK_TAG) < html.index(SCRIPT_TAG) < h1 < b0 < b1):
        return ["head_order"]
    errs = []
    if low.count("</script") != 1:
        errs.append("head_script")
    if any(mm.group(2).lower() not in HEAD_TAGS for mm in M._TAG_RE.finditer(html[:h1])) or \
            any(mm.group(2).lower() not in HEAD_INNER_TAGS for mm in M._TAG_RE.finditer(html, h0 + len("<head>"), h1)):
        errs.append("head_tags")
    inner = low[h0 + len("<head>"):h1]
    if inner.count("<title") != 1 or inner.count("</title>") != 1 or \
            not inner.index("<title") < inner.index("</title>"):
        errs.append("head_title")
    else:
        t0, t1 = inner.index("<title"), inner.index("</title>")
        title_open = _HTML_TAG_RE.match(inner, t0)
        # The title body is RCDATA: a "<" there would turn a CSP meta, link or script tag into title text.
        if title_open is None or title_open.end() > t1 or "<" in inner[title_open.end():t1]:
            errs.append("head_title")
        else:
            rest = inner[:t0] + inner[t1:]
            if _HTML_TAG_RE.sub("", rest).strip():
                errs.append("head_text")
    return errs


def check_css(css):
    """(errors, offending width declarations). Every structural check runs on the comment-stripped style sheet;
    app.css itself must hold no comment at all."""
    errs = []
    stripped, ncomments, unclosed = strip_css_comments(css)
    if ncomments or unclosed or "*/" in stripped:
        errs.append("css_comment")
    c = compact(stripped)
    for rule in CSS_RULES:
        if rule not in c:
            errs.append("rule_" + rule[:24])
    if stripped.count("@") != 1 or stripped.count(MEDIA_RULE) != 1:
        errs.append("media_rule")
    else:
        body = compact(stripped[stripped.index(MEDIA_RULE) + len(MEDIA_RULE):])
        if not body.startswith(CSS_MEDIA_BODY):
            errs.append("media_body")
    rules, balanced = css_rules(css_normal(stripped))
    if not balanced:
        errs.append("css_braces")
    decl_errs, wide = css_decl_errors(rules)
    errs += [e for e in decl_errs if e not in errs]
    if _OVERFLOW_RE.search(c) and "overflow_hidden" not in errs:
        errs.append("overflow_hidden")
    errs += M.scan_css_js(css, "")
    return errs, wide


def check_lazy(js):
    """Errors for the single constant-allowlist loader (core.js) and its absence elsewhere."""
    errs = []
    lazy = block(js["core.js"], "LAZY")
    if not isinstance(lazy, list) or sorted(lazy) != list(LAZY_FILES) or len(lazy) != len(LAZY_FILES):
        errs.append("allowlist")
    cvs = code_views(js["core.js"])
    allv = M.views(js["core.js"])
    if not cvs or any(v.count('createelement("script")') != 1 or v.count("createelement") != 3 or
                      sorted(_CE_ARG_RE.findall(v)) != CORE_CREATE for v in allv + cvs):
        errs.append("script_creation")
    if any(sorted(_SRC_RE.findall(v)) != ["img.src=url", "s.src=name"] or len(_SRC_ANY_RE.findall(v)) != 2
           for v in allv + cvs):
        errs.append("src_assignments")
    if any(tok in v for v in allv for tok in CORE_FORBIDDEN) or any(
            v.count("setattribute") != sum(v.count(ok) for ok in SET_ATTRIBUTE_OK["core.js"]) for v in allv + cvs):
        errs.append("core_dom_tokens")
    for core in cvs or [""]:
        guard = core.find("if(lazy.indexof(name)<0){done(false);return;}")
        create = core.find('vars=document.createelement("script");')
        if guard < 0 or create < 0 or core.count("s.src=name;document.head.appendchild(s);}") != 1 or \
                not (guard < create < core.find("s.src=name;document.head.appendchild(s);}")):
            errs.append("loader_guard")
            break
    for core in cvs or [""]:
        calls = _LAZY_CALL_RE.findall(core)
        literals = sorted(c.strip('"') for c in calls if c != "name,done")
        if len(_LAZY_ANY_RE.findall(core)) != len(calls) or calls.count("name,done") != 1 or \
                core.count("functionlazy(name,done){") != 1 or literals != list(LAZY_FILES):
            errs.append("loader_calls")
            break
    ccv = case_code_views(js["core.js"])
    for v in ccv or [""]:
        sq = M._squeeze(v)
        if (len(_ID_LAZY_CONST_RE.findall(v)), len(_ID_LAZY_RE.findall(v))) != LAZY_ID_COUNTS or \
                sq.count(LAZY_DECL) != 1 or sq.count(LAZY_GUARD) != 1 or sq.count(LAZY_FN) != 1 or \
                sorted(_LAZY_LIT_RE.findall(sq)) != list(LAZY_FILES):
            errs.append("lazy_identifier")
            break
    for n in ("triage.js", "extras.js"):
        cv = code_views(js[n])
        views = [v.replace("usestrict", "") for v in M.views(js[n]) + cv]
        bad = not cv or any(tok in v for v in views for tok in LAZY_JS_FORBIDDEN)
        for v in views:
            if v.count("setattribute") != sum(v.count(ok) for ok in SET_ATTRIBUTE_OK[n]):
                bad = True
            made = _CE_SAFE_RE.findall(v)
            cells = _CELL_RE.findall(v)
            if v.count("createelement") != len(made) or v.count("cell(") != len(cells) or \
                    any(a not in SAFE_TAGS and a != "tag" for a in made + cells):
                bad = True
            elif n == "triage.js" and ("tag" in made or cells):
                bad = True
            elif n == "extras.js" and (made.count("tag") != 1 or cells.count("tag") != 1 or
                                       v.count("functioncell(tag,text){varel=document.createelement(tag);") != 1):
                bad = True
        if bad:
            errs.append("script_in_" + n)
    for n in JS_SCANNED:
        errs += js_use_errors(n, js[n])
    return errs


def ident_uses(v, ident_re, conts):
    """({continuation: count}, unmatched) for every identifier match in v: the text after the name (white space
    squeezed, at most 96 characters read) must start with one of the continuations."""
    counts, bad = dict.fromkeys(conts, 0), 0
    for mm in ident_re.finditer(v):
        nxt = M._squeeze(v[mm.end():mm.end() + 96])
        for c in conts:
            if nxt.startswith(c):
                counts[c] += 1
                break
        else:
            bad += 1
    return counts, bad


def this_uses(v):
    """({prose word: count}, unmatched) for every keyword this in v: the raw text right after it must be one space
    and device, page or browser (a whole word)."""
    counts, bad = {}, 0
    for mm in _THIS_ID_RE.finditer(v):
        pm = _THIS_PROSE_RE.match(v, mm.end())
        if pm is None:
            bad += 1
        else:
            counts[pm.group(1)] = counts.get(pm.group(1), 0) + 1
    return counts, bad


def _json_strings(d, out):
    """Every string key and value of the parsed JSON d, appended to out (iterative, no recursion limit)."""
    todo = [d]
    while todo:
        x = todo.pop()
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            out.extend(k for k in x if isinstance(k, str))
            todo.extend(x.values())
        elif isinstance(x, list):
            todo.extend(x)
    return out


def this_in_i18n(n, text):
    """core.js: unique I18N markers (begin before end), no keyword this outside that slice, the slice is strict
    JSON and its raw this count equals the count over its parsed strings (so every this sits inside a string
    literal and none is escaped). Other files hold no this at all (checked by this_uses)."""
    if n != "core.js":
        return True
    b, e = I18N_MARKS
    if text.count(b) != 1 or text.count(e) != 1:
        return False
    i, j = text.index(b) + len(b), text.index(e)
    if j <= i:
        return False
    inner = text[i:j]
    total = len(_THIS_ID_RE.findall(text))
    raw_in = len(_THIS_ID_RE.findall(inner))
    try:
        d = M.strict_json(inner)
    except (ValueError, RecursionError):
        return False
    strs = _json_strings(d, [])
    return total == raw_in == sum(len(_THIS_ID_RE.findall(s)) for s in strs)


def cell_uses_ok(v):
    """extras.js: the identifier cell is exactly its declaration plus direct calls with a safe literal tag."""
    calls = _CELL_CALL_RE.findall(v)
    return len(_CELL_ID_RE.findall(v)) == len(calls) and v.count(CELL_DECL) == 1 and calls.count("tag") == 1 and \
        all(a in SAFE_TAGS for a in calls if a != "tag")


def js_use_errors(n, text):
    """Errors for the identifier pins of one JS file on its case-preserving comment-stripped and decoded views
    (document continuations, Object/Array read-only with pinned continuations and this in the core.js I18N
    strings, both also on the raw and decoded text, self reads only V56_ names or adds the pagehide listener, no
    parent/top, extras.js cell) and on its lowercase compacted views (the
    single allowed prototype use; the code-only forbidden words on the comment-stripped views)."""
    errs = []
    ccv = case_code_views(text)
    want = DOC_USES[n]
    if not ccv or any(ident_uses(v, _DOC_ID_RE, tuple(want)) != (want, 0) for v in ccv):
        errs.append("document_" + n)
    rdv = [text, M.decoded_view(text)]
    want_obj, want_arr = OBJECT_USES[n], ARRAY_USES[n]
    if not ccv or any(ident_uses(v, _GLOBAL_ID_RE, (".",))[1] or _GLOBAL_WRITE_RE.search(v) or
                      ident_uses(v, _OBJECT_ID_RE, tuple(want_obj)) != (want_obj, 0) or
                      ident_uses(v, _ARRAY_ID_RE, tuple(want_arr)) != (want_arr, 0) for v in rdv + ccv):
        errs.append("global_shadow_" + n)
    want_self = SELF_USES[n]
    if not ccv or any(ident_uses(v, _SELF_ID_RE, tuple(want_self)) != (want_self, 0) or _PARENT_TOP_RE.search(v)
                      for v in ccv):
        errs.append("global_alias_" + n)
    if not ccv or any(this_uses(v) != (THIS_USES[n], 0) for v in rdv + ccv) or not this_in_i18n(n, text):
        errs.append("this_" + n)
    if n == "extras.js" and (not ccv or not all(cell_uses_ok(v) for v in ccv)):
        errs.append("cell_alias")
    cvs = code_views(text)
    if not cvs or any("prototype" in v.replace(PROTO_OK, "") for v in M.views(text) + cvs) or \
            any(tok in v for v in cvs for tok in CODE_FORBIDDEN):
        errs.append("prototype_or_global_" + n)
    return errs


def check_steps(js, html):
    """(required, total, errors) for the 3-step flag -> poster hand-off."""
    steps = block(js["core.js"], "STEPS")
    if not isinstance(steps, list) or not steps:
        return 0, 0, ["steps_block"]
    ids = set(_ID_RE.findall(html))
    core = code_views(js["core.js"])
    tri = code_views(js["triage.js"])
    errs = []
    for st in steps:
        if not isinstance(st, dict) or set(st) != {"control", "event", "kind", "required"} or \
                st["required"] not in (True, False) or st["event"] not in V.STEP_EVENTS:
            errs.append("step_shape")
            continue
        c, ev = st["control"], st["event"]
        if st["kind"] == "id":
            if c not in ids or not present(core, '$("%s").addeventlistener("%s"' % (c, ev)):
                errs.append("unwired_" + str(c))
        elif st["kind"] == "class":
            if c != "to-poster" or not once(tri, 'b.classname="to-poster";') or \
                    not once(tri, 'b.setattribute("data-sim-id",item.sim_id);') or \
                    not once(tri, 'b.addeventlistener("click",function(ev){') or \
                    not once(tri, "core.prefill(core.state.listings[j]);"):
                errs.append("unwired_" + str(c))
        else:
            errs.append("step_kind")
    req = sum(1 for st in steps if isinstance(st, dict) and st.get("required") is True)
    if [st.get("control") for st in steps if isinstance(st, dict)] != ["to-poster", "photo", "dl-poster"]:
        errs.append("step_order")
    if req > MAX_REQUIRED_STEPS or req != 3:
        errs.append("required_steps")
    for tok in ("state.prefill=p;", "state.selected=p.sim_id;", '$("pet-name").value=p.pet_name;',
                '$("shelter").value=p.shelter;', '$("badge").value=p.badge;', 'showview("poster");',
                'if(s==="typed-1"){returntrue;}', "returnn>=1&&n<=12;", "varapi={", "prefill:prefill"):
        if not present(core, tok):
            errs.append("prefill_" + tok[:16])
    listings = block(js["triage.js"], "LISTINGS")
    if not isinstance(listings, list) or tuple(x.get("sim_id") if isinstance(x, dict) else None
                                               for x in listings) != SIM_IDS:
        errs.append("listings_ids")
    else:
        for x in listings:
            # is_dog is a 0/1 integer flag (JSON true/false and other numbers are refused); photo_count is a
            # non-negative integer (capped at 30).
            if set(x) != {"age_months", "is_dog", "pet_name", "photo_count", "sim_id"} or \
                    not isinstance(x["pet_name"], str) or not 0 < len(x["pet_name"]) <= 16 or \
                    type(x["age_months"]) is not int or not 0 <= x["age_months"] <= 240 or \
                    type(x["is_dog"]) is not int or x["is_dog"] not in (0, 1) or \
                    type(x["photo_count"]) is not int or not 0 <= x["photo_count"] <= 30:
                errs.append("listing_" + str(x.get("sim_id")))
    return req, len(steps), errs


def check_state(js):
    core = code_views(js["core.js"])
    want = ("varstate={locale:\"en\",view:\"poster\",model:\"absent\",listings:[],selected:null,prefill:null,"
            "img:null,pending_blob_url:null};")
    errs = [] if once(core, want) else ["state_fields"]
    for tok in ("functionrevokepending(){if(state.pending_blob_url!==null){"
                "url.revokeobjecturl(state.pending_blob_url);state.pending_blob_url=null;}}",
                'self.addeventlistener("pagehide",revokepending);', "functiondownload(canvas,name){revokepending();",
                "varhref=url.createobjecturl(blob);revokepending();state.pending_blob_url=href;",
                "state.pending_blob_url=href;"):
        if not once(core, tok):
            errs.append("blob_" + tok[:20])
    return errs


def check_i18n(js, html):
    d = block(js["core.js"], "I18N")
    if d is None:
        return ["i18n_parse"]
    errs = list(M.check_i18n(d, html))
    if errs:
        return errs
    for loc in V.LOCALES:
        for k in NEW_KEYS + ("m11", "status_unmeasured", "review_status"):
            if k not in d[loc]:
                errs.append("key_%s_%s" % (loc, k))
        if not d[loc].get("status_unmeasured", "").startswith(V.UNMEASURED):
            errs.append("unmeasured_" + loc)
        for k, v in d[loc].items():
            if _CLAIM_RE.search(v):
                errs.append("claim_%s_%s" % (loc, k))
            if V._MONEY_RE.search(v) and V.SIM not in v and "[simulasi]" not in v:
                errs.append("money_%s_%s" % (loc, k))
    for loc in ("ms", "zh"):
        if not d[loc].get("review_status", "").startswith(V.REVIEW_FLAG):
            errs.append("review_flag_" + loc)
    if V.REVIEW_FLAG in d["en"].get("review_status", V.REVIEW_FLAG):
        errs.append("review_flag_en")
    if d["en"].get("untranslated") != "[untranslated]":
        errs.append("untranslated_en")
    attrs = _I18N_ATTR_RE.findall(html)
    # Every data-i18n* occurrence (any case, quote, key shape, raw or decoded view) must be a matched attribute.
    if html.lower().count("data-i18n") != len(attrs) or any(v.count("data-i18n") != len(attrs)
                                                             for v in M.views(html)):
        errs.append("html_i18n_attr")
    for k in attrs:
        if k not in d["en"]:
            errs.append("html_key_" + k)
    core = code_views(js["core.js"])
    for tok in (LANG_CODES, "document.documentelement.lang=langs[loc];", '+"[untranslated]";',
                "}elseif(c>=0x2e80){", "varlocales=[\"en\",\"ms\",\"zh\"];"):
        if not once(core, tok):
            errs.append("i18n_code_" + tok[:16])
    return errs


def check_extras(js):
    errs = []
    ex = js["extras.js"]
    show = block(ex, "SHOWCASE")
    if not isinstance(show, list) or not show or any(not isinstance(x, dict) or x.get("label") != V.SIM or
                                                      x.get("sim_id") not in SIM_IDS for x in show):
        errs.append("showcase")
    low = code_views(ex)
    if not low or any(v.count("performance.now()") != 2 for v in low) or \
            any("date.now" in v or "performance." in v.replace("performance.now()", "") for v in M.views(ex) + low):
        errs.append("stopwatch_clicks")
    if not once(low, 'kv(box,core.t("m11"),core.t("status_unmeasured"));'):
        errs.append("m11_row")
    return errs


def check_doc(doc):
    return ["doc_" + tok for tok in DOC_REQUIRED if tok not in doc]


# ---------------------------------------------------------------------------------------------- evaluation


def read_new():
    return {rel: V.read_comp(rel) for rel in NEW_FILES}


def read_base():
    """(paths, {path: bytes}, ok) for the 191 BASE files, read without following symlinks."""
    out, ok = {}, True
    paths = base_paths()
    for p in paths:
        try:
            out[p] = M.read_regular(p, base=ROOT, max_bytes=V.MAX_FROZEN_READ)
        except M.Refuse:
            ok = False
    return paths, out, ok


def evaluate(new, base, cased, walked=None, problems=()):
    """(ok, document) for the 10 new files (rel -> bytes), the BASE files (path -> bytes) and the original-case
    train IDs. walked/problems come from the directory walk (None skips the exact-set comparison)."""
    v55()
    gates, checks = {}, {}
    pre = V.COMP_PREFIX
    paths = base_paths()
    frozen = {p[len(pre):]: b for p, b in base.items() if p.startswith(pre)}
    agg = "".join("%s  %s\n" % (M.sha256_bytes(base[p]), p) for p in paths if p in base)
    checks["base_files"] = len(base)
    checks["base_aggregate_ok"] = len(paths) == BASE_COUNT and len(base) == BASE_COUNT and \
        M.sha256_bytes(agg.encode("ascii")) == BASE_AGGREGATE
    expected = sorted({p[len(pre):] for p in paths if p.startswith(pre)} | set(NEW_FILES))
    checks["file_set_exact"] = walked is None or (list(walked) == expected and not problems)
    checks["new_not_in_base"] = not ({pre + r for r in NEW_FILES} & set(paths))
    checks["weights_pin"] = M.sha256_bytes(frozen.get(WEIGHTS_REL, b"")) == WEIGHTS_SHA256
    gates["G1_file_set_and_base"] = all(checks[k] for k in ("base_aggregate_ok", "file_set_exact", "new_not_in_base",
                                                          "weights_pin"))
    web = {n: new[BUNDLE_REL + "/" + n] for n in WEB_FILES}
    first, full, budget_errs = check_budget(web)
    model_errs = check_model(web["model_v51.js"], frozen.get(WEIGHTS_REL, b""))
    checks["budget_errors"] = budget_errs + model_errs
    gates["G2_budgets"] = not checks["budget_errors"]
    man = new[MANIFEST_REL]
    checks["manifest_ok"] = len(man) <= CAPS["MANIFEST.json"] and man == manifest_text(web).encode("ascii")
    gates["G3_manifest"] = checks["manifest_ok"]
    hyg = []
    for rel, b in sorted(new.items()):
        ok, why = V.hygiene(b)
        if not ok:
            hyg.append(rel + ":" + why)
        elif rel in COL_LIMITED and max_col(b.decode("ascii")) > MAX_COL:
            hyg.append(rel + ":max_col")
    checks["hygiene_errors"] = hyg
    gates["G4_hygiene"] = not hyg and not problems
    texts = {rel: b.decode("utf-8", "replace") for rel, b in new.items()}
    wt = {n: texts[BUNDLE_REL + "/" + n] for n in WEB_FILES}
    html, css = wt["index.html"], wt["app.css"]
    js = {n: wt[n] for n in JS_SCANNED}
    v55_html = frozen.get(V55_INDEX_REL, b"").decode("utf-8", "replace")
    checks["html_errors"] = check_html(html, v55_html)
    gates["G5_html_csp"] = not checks["html_errors"]
    css_errs, wide = check_css(css)
    checks["css_errors"] = css_errs
    checks["css_widths_over_336px"] = wide
    gates["G6_css_360px_44px"] = not css_errs
    scanned = ("index.html", "app.css") + JS_SCANNED
    css_masked = css.replace(MEDIA_RULE, MEDIA_RULE[1:])
    counts = {"external_urls": 0, "bare_hosts": 0, "network_storage": 0, "banned_api": 0, "dom_sinks": 0,
              "timers": 0, "timer_sink": 0}
    for n in scanned:
        t = wt[n]
        counts["external_urls"] += M.count_external_urls(t)
        counts["bare_hosts"] += V.host_hits(t, True)
        counts["network_storage"] += M.count_tokens(t, V.NETWORK_TOKENS + (EXTRA_NET_TOKENS if n in JS_SCANNED
                                                                           else ()))
        counts["banned_api"] += M.count_banned(t)
        counts["dom_sinks"] += M.count_tokens(t, V.SINK_TOKENS, M.BANNED_CASE)
        counts["timers"] += M.count_tokens(t, TIMER_TOKENS)
        counts["timer_sink"] += V.timer_sink_hits(t)
    data_blob = sum(1 for n in JS_SCANNED for v in M.views(wt[n]) for tok in M.DATA_BLOB if tok in v)
    counts["data_blob_in_js"] = data_blob
    mtext = wt["model_v51.js"]
    mcounts = model_token_counts(mtext)
    checks["model_token_counts"] = mcounts
    gates["G7_network_sinks_timers_zero"] = all(v == 0 for v in counts.values()) and mcounts == MODEL_TOKEN_PINS
    checks["lazy_errors"] = check_lazy(js)
    gates["G8_lazy_loader"] = not checks["lazy_errors"]
    req, total, step_errs = check_steps(js, html)
    checks["handoff_errors"] = step_errs + check_state(js)
    gates["G9_handoff"] = not checks["handoff_errors"]
    checks["i18n_errors"] = check_i18n(js, html)
    gates["G10_i18n"] = not checks["i18n_errors"]
    try:
        cost_summary = M.strict_json(frozen[V.COST_REL].decode("ascii"))
    except (KeyError, ValueError, UnicodeDecodeError):
        cost_summary = {}
    protocol = frozen.get(V.PROTOCOL_REL, b"").decode("utf-8", "replace")
    sens_ok, sens_rows, sens_errs = V.check_sensitivity(js["extras.js"], cost_summary, protocol)
    repro_errs = V.check_repro(js["extras.js"], frozen) if V.WRITEUP_REL in frozen and WEIGHTS_REL in frozen \
        else ["repro_sources"]
    nviews = {rel: V.nfkc_views(t) for rel, t in texts.items()}
    unlabelled = sum(V.money_unlabelled(v, rel.endswith(".js")) for rel, vs in nviews.items() for v in vs)
    counts["money_without_simulated"] = unlabelled
    checks["honesty_errors"] = sorted(sens_errs + repro_errs + check_extras(js) + check_doc(texts[DOC_REL]))
    gates["G11_honesty"] = sens_ok and not checks["honesty_errors"] and unlabelled == 0
    lower = {i.lower() for i in cased}
    lengths = sorted({len(i) for i in cased})
    ci = sum(M.id_hits(v, lower, lengths) for vs in nviews.values() for v in vs)
    cs = sum(V.cased_id_hits(v, cased, lengths) for vs in nviews.values() for v in vs)
    gates["G12_train_ids_zero"] = bool(cased) and ci == 0 and cs == 0
    web_rels = {BUNDLE_REL + "/" + n for n in WEB_FILES}
    css_rel = BUNDLE_REL + "/app.css"
    priv = sum(M.count_privacy(v, rel in web_rels) for rel, vs in nviews.items() for v in vs)
    phones = sum(V.phone_hits(v) + V.phone_hits(M.decoded_view(v)) for vs in nviews.values() for v in vs)
    handles = sum(V.handle_hits(css_masked if rel == css_rel else v, rel in web_rels) for rel, vs in nviews.items()
                  for v in vs)
    denied = sum(V.deny_hits(v, rel in web_rels) for rel, vs in nviews.items() for v in vs)
    urls_all = sum(M.count_external_urls(v, rel in web_rels) for rel, vs in nviews.items() for v in vs)
    hosts_all = sum(V.host_hits(v, rel in web_rels) for rel, vs in nviews.items() for v in vs)
    counts.update({"privacy": priv, "phones": phones, "at_handles": handles, "denylisted_tokens": denied,
                   "external_urls_all_files": urls_all, "bare_hosts_all_files": hosts_all})
    gates["G13_identity_zero"] = priv == 0 and phones == 0 and handles == 0 and denied == 0 and urls_all == 0 and \
        hosts_all == 0
    cases = bench_cases()
    short = sorted(k for k, (fn, arg) in cases.items() if len(arg) < V.KIB72 - 16)
    missing = sorted(set(V.BENCH_REQUIRED) - set(cases))
    checks["bench_cases"] = len(cases)
    checks["bench_inputs_short"] = short
    checks["bench_cases_missing"] = missing
    gates["G14_bench_cases_ge_72kib"] = not short and not missing and len(cases) >= V.BENCH_MIN_CASES + 6
    ok = all(gates.values())
    out = {"kit": KIT, "version": VERSION, "base": BASE, "status": "V56_GO" if ok else "V56_NO_GO", "gates": gates,
           "checks": checks, "counts": counts, "csp": V.CSP, "first_load_bytes": first, "full_bytes": full,
           "first_load_cap": FIRST_CAP, "full_cap": FULL_CAP, "required_handoff_actions": req,
           "handoff_steps": total, "train_ids_checked": len(lower), "train_id_hits_case_insensitive": ci,
           "train_id_hits_case_sensitive": cs, "donor_sensitivity_simulated": sens_rows,
           "new_files": len(NEW_FILES), "bytes": {rel: len(b) for rel, b in sorted(new.items())},
           "sha256": {rel: M.sha256_bytes(b) for rel, b in sorted(new.items())}}
    return ok, out


def run_check(train_csv):
    v55()
    cased = V.load_train_ids_cased(train_csv)
    walked, problems = V.walk_comp()
    new = read_new()
    _, base, base_ok = read_base()
    ok, out = evaluate(new, base if base_ok else {}, cased, walked, problems)
    return ok, out


# ---------------------------------------------------------------------------------------------------- bench


def bench_cases():
    """The v5.5 registry (name -> (scanner, >= 72 KiB input)) plus the v5.6 scanners."""
    v55()
    cases = dict(V.bench_cases())
    cases["v56_overflow"] = (lambda s: _OVERFLOW_RE.search(s), _fill72("overflow-inline:hidde"))
    cases["v56_css_comments"] = (lambda s: strip_css_comments(s)[1], _fill72("/*a*/*/b/"))
    cases["v56_css_normal"] = (css_normal, _fill72(" \n\t A{"))
    cases["v56_css_rules"] = (lambda s: len(css_rules(s)[0]), _fill72("a{b:c}" + MEDIA_RULE[:6] + "(x){}"))
    cases["v56_css_decls"] = (lambda s: css_decl_errors([(".x", s)]),
                              _fill72("width:+9e9px;min-width:12px;margin:500pxsolid;:;min-height:auto;"))
    cases["v56_css_value"] = (lambda s: css_value_errors("grid-template-columns", s), _fill72("1.9e+9frmin(+.5%,"))
    cases["v56_css_tokens"] = (lambda s: len(_CSS_TOK_RE.findall(s)),
                               _fill72("+" + "9" * 12 + "." + "9" * 12 + "e+" + "9" * 4 + "vmin("))
    cases["v56_css_px_over"] = (css_px_over, _fill72("336.000px.3em1q9" + "9" * 11 + "e"))
    cases["v56_check_css"] = (check_css, _fill72("a{width:1px;min-height:44px}"))
    cases["v56_src_assign"] = (lambda s: len(_SRC_RE.findall(s)), _fill72("a" * 63 + ".src.src="))
    cases["v56_src_any"] = (lambda s: len(_SRC_ANY_RE.findall(s)), _fill72(".src.srcx"))
    cases["v56_create_args"] = (lambda s: len(_CE_ARG_RE.findall(s)) + len(_CE_SAFE_RE.findall(s)),
                                _fill72('document.createelement("' + "a" * 30 + "createelement(tag"))
    cases["v56_cell_args"] = (lambda s: len(_CELL_RE.findall(s)), _fill72('cell("abcdefghi,cell(ta,'))
    cases["v56_lazy_ident"] = (lambda s: len(_ID_LAZY_RE.findall(s)) + len(_ID_LAZY_CONST_RE.findall(s)) +
                               len(_LAZY_LIT_RE.findall(s)), _fill72('lazy("' + "a" * 21 + 'LAZYlazy lazy("x",functio'))
    cases["v56_ids"] = (lambda s: len(_ID_RE.findall(s)), _fill72(' id="a' + "-" * 30))
    cases["v56_claims"] = (lambda s: _CLAIM_RE.search(s), _fill72("reviewed b review compl verified b native-speaker "))
    cases["v56_max_col"] = (max_col, _fill72("x" * 119 + "\n"))
    cases["v56_i18n_attrs"] = (lambda s: len(_I18N_ATTR_RE.findall(s)),
                               _fill72('data-i18n-aria="' + "a9" * 21 + 'data-i18n-ari'))
    cases["v56_lazy_calls"] = (lambda s: len(_LAZY_CALL_RE.findall(s)) + len(_LAZY_ANY_RE.findall(s)),
                               _fill72('functionlazy("' + "a" * 20 + 'lazy(name,done'))
    # Delta-2 scanners: widened unit pattern, long-number guard, value sums, head structure, i18n attribute
    # parity, document/Object/Array/cell identifier pins.
    cases["v56_css_px_over_units"] = (lambda s: css_px_over(s, "margin"),
                                      _fill72("1cqmin.2cqmax3svh4dvh5vb6cqi7lvh8vh9cqb0q"))
    cases["v56_css_long"] = (lambda s: _CSS_LONG_RE.search(s), _fill72("9" * 12 + ".e+" + "9" * 4 + "x"))
    cases["v56_css_value_sums"] = (lambda s: [css_value_errors("grid-template-columns", s[i:i + CSS_MAX_VALUE])
                                              for i in range(0, len(s), CSS_MAX_VALUE)],
                                   _fill72("repeat(auto-fill,minmax(min(100%,300px),1fr)) calc(100% - 9px) "))
    cases["v56_head_marks"] = (lambda s: len(_HB_RE.findall(s)) + len(_HTML_TAG_RE.findall(s)),
                               _fill72("<header</headx<bodyy<x<a" + "b" * 40))
    cases["v56_head_errors"] = (lambda s: head_errors(s, LINK_TAG), _fill72("<head></head><body></body><p>"))
    cases["v56_i18n_parity"] = (lambda s: s.lower().count("data-i18n") + len(_I18N_ATTR_RE.findall(s)),
                                _fill72("DATA-I18N='x' data-i18n=\"\" "))
    cases["v56_ident_document"] = (lambda s: ident_uses(s, _DOC_ID_RE, tuple(DOC_USES["core.js"])),
                                   _fill72("document  .  body.appendChild(b) xdocument "))
    cases["v56_ident_global"] = (lambda s: ident_uses(s, _GLOBAL_ID_RE, (".",)), _fill72("Object Array.x ObjectURL "))
    cases["v56_ident_cell"] = (cell_uses_ok, _fill72('cell("abcdefghi", cell(tag, cellx cell.call('))
    # Delta-3 scanners: dense numeric sums (sliced like v56_css_value_sums), self/parent/top pins, Object/Array
    # member writes, the widened head marks with the inner head tags.
    cases["v56_css_value_dense"] = (lambda s: [css_value_errors("grid-template-columns", s[i:i + CSS_MAX_VALUE])
                                               for i in range(0, len(s), CSS_MAX_VALUE)],
                                    _fill72("1px - 2px - 3% - 4px 5px 6px 7% 8px 9px 10px "))
    cases["v56_css_value_nested"] = (lambda s: [css_value_errors("width", s[i:i + CSS_MAX_VALUE])
                                                for i in range(0, len(s), CSS_MAX_VALUE)],
                                     _fill72("calc(1px - min(-2px,(3%)) - clamp(4px,5px,6px) / max((7px)) "))
    cases["v56_ident_self"] = (lambda s: (ident_uses(s, _SELF_ID_RE, tuple(SELF_USES["core.js"])),
                                          len(_PARENT_TOP_RE.findall(s))),
                               _fill72('self.V56_X self .addEventListener("pagehide", x) parent topx self['))
    cases["v56_global_write"] = (lambda s: len(_GLOBAL_WRITE_RE.findall(s)),
                                 _fill72("Object . " + "a" * 40 + "  Array.isArray( ++ Object Object.b= "))
    cases["v56_head_inner"] = (lambda s: head_errors("<html><head><meta c>" + LINK_TAG + SCRIPT_TAG + s +
                                                     "</head><body></body></html>", "<meta c>"),
                               _fill72("<meta a><title>t</title><link b><x y>z<"))
    # Delta-4 scanners: the keyword this, the exact self continuations, delete Object/Array, the title RCDATA
    # check, nested min/max/clamp subtraction with per-track clamping and parens, the CSS Values 4 units.
    cases["v56_ident_this"] = (lambda s: this_uses(s), _fill72("this device this\npage xthis thisx this browse "))
    cases["v56_ident_self_exact"] = (lambda s: ident_uses(s, _SELF_ID_RE, tuple(SELF_USES["core.js"])),
                                     _fill72("self.V56_TRIAGE.useModel(self.V56_MODEL) self.V56_G() self .V56_EXT"))
    cases["v56_global_delete"] = (lambda s: len(_GLOBAL_WRITE_RE.findall(s)),
                                  _fill72("delete  Object deleteArray delete\n Array.x xdelete Object "))
    cases["v56_head_title"] = (lambda s: head_errors("<html><head><meta c><title>" + s + "</title>" + LINK_TAG +
                                                     SCRIPT_TAG + "</head><body></body></html>", "<meta c>"),
                               _fill72("ab title <metax"))
    cases["v56_css_value_bound"] = (lambda s: [css_value_errors("grid-template-columns", s[i:i + CSS_MAX_VALUE])
                                               for i in range(0, len(s), CSS_MAX_VALUE)],
                                    _fill72("max(336px,calc(0px - 336px)) calc(0% - 9%) 9px ((1px) "))
    cases["v56_css_px_over_units4"] = (lambda s: css_px_over(s, "padding"),
                                       _fill72("1svmin2dvmax3rcap4rch5rex6ric7svi8dvb9lvmin0lvi"))
    # Delta-5 scanners: minmax/repeat/fit-content bound frames, the widened Object/Array write pattern (chained
    # writes, for-of/for-in), the exact Object/Array continuations, the I18N this slice and the </script count.
    cases["v56_css_value_minmax"] = (lambda s: [css_value_errors("grid-template-columns", s[i:i + CSS_MAX_VALUE])
                                                for i in range(0, len(s), CSS_MAX_VALUE)],
                                     _fill72("minmax(336px,calc(0px - 336px)) repeat(auto-fit,calc(-9%) 1fr) "))
    cases["v56_global_write_chain"] = (lambda s: len(_GLOBAL_WRITE_RE.findall(s)),
                                       _fill72("Object.a.b.c.d.e.f.g.h.i Object . x  of Array.y.z in Object."))
    cases["v56_ident_object_array"] = (lambda s: (ident_uses(s, _OBJECT_ID_RE, tuple(OBJECT_USES["core.js"])),
                                                  ident_uses(s, _ARRAY_ID_RE, tuple(ARRAY_USES["triage.js"]))),
                                       _fill72("Object.freeze(LAZY) Array.isArray(m Object/**/.prototype "))
    cases["v56_this_i18n"] = (lambda s: this_in_i18n("core.js", I18N_MARKS[0] + json.dumps([s]) + I18N_MARKS[1]),
                              _fill72("this device this page xthis \\u0074his "))
    cases["v56_head_script_end"] = (lambda s: head_errors("<html><head><meta c>" + LINK_TAG + SCRIPT_TAG + s +
                                                          "</head><body></body></html>", "<meta c>"),
                                    _fill72("</scrip </SCRIPT\t></scriptx "))
    return cases


def _fill72(unit):
    """unit repeated to exactly 72 KiB."""
    return (unit * (V.KIB72 // len(unit) + 1))[:V.KIB72]


def run_bench_report(train_csv=None):
    """(ok, document): v5.5 bench (synthetic and, with train_csv, real-ID cases) plus the v5.6 cases, worst of
    GC-off/GC-on best-of-5 CPU and wall milliseconds."""
    v55()
    _, base_doc = V.run_bench_report(train_csv)
    worst = {k: tuple(v) for k, v in base_doc["worst_ms_cpu_wall"].items()}
    was = gc.isenabled()
    try:
        for name, (fn, arg) in sorted(bench_cases().items()):
            if not name.startswith("v56_"):
                continue
            w = (0.0, 0.0)
            for enable in (False, True):
                (gc.enable if enable else gc.disable)()
                c, wall = V.timed(fn, arg)
                w = (max(w[0], c * 1000), max(w[1], wall * 1000))
            worst[name] = (round(w[0], 3), round(w[1], 3))
    finally:
        (gc.enable if was else gc.disable)()
    slow = sorted(k for k, (c, w) in worst.items() if c > LIMIT_MS or w > LIMIT_MS)
    ms = {k: [c, w] for k, (c, w) in sorted(worst.items())}
    top_cpu = max(ms, key=lambda k: (ms[k][0], k))
    top_wall = max(ms, key=lambda k: (ms[k][1], k))
    out = {"kit": KIT, "version": VERSION, "status": "V56_BENCH_NO_GO" if slow else "V56_BENCH_GO",
           "limit_ms": LIMIT_MS, "cases": len(ms), "over_budget": slow, "worst_ms_cpu_wall": ms,
           "worst_cpu": [top_cpu, ms[top_cpu][0]], "worst_wall": [top_wall, ms[top_wall][1]],
           "gc_modes": ["disabled", "enabled"], "best_of": 5}
    return not slow, out


# ------------------------------------------------------------------------------------------------------ CLI


def refuse(msg):
    sys.stderr.write("REFUSED: %s\n" % " ".join(str(msg).split()))
    return 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        v55()
        refusals = (Refuse, V.Refuse)
    except Refuse as exc:
        return refuse(exc)
    try:
        if argv == ["manifest"]:
            web = {n: V.read_comp(BUNDLE_REL + "/" + n) for n in WEB_FILES}
            sys.stdout.write(manifest_text(web))
            return 0
        if argv == ["bench"]:
            ok, out = run_bench_report()
        elif len(argv) == 3 and argv[0] == "bench" and argv[1] == "--train-csv":
            if not argv[2].strip():
                return refuse("empty --train-csv")
            ok, out = run_bench_report(argv[2])
        elif len(argv) != 3 or argv[0] != "check" or argv[1] != "--train-csv":
            return refuse("usage: v56_verify.py check --train-csv P | bench [--train-csv P] | manifest")
        elif not argv[2].strip():
            return refuse("empty --train-csv")
        else:
            ok, out = run_check(argv[2])
    except refusals as exc:
        return refuse(exc)
    except (OSError, ValueError, UnicodeError) as exc:
        return refuse(type(exc).__name__)
    sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
