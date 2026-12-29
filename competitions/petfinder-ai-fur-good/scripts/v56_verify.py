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
- G5 HTML: CSP meta line byte-identical to web/v55/index.html; only app.css and core.js load on first load;
  noscript block; the 14 contract element IDs; allowed tags only; no inline handler, style or comment.
- G6 CSS: 44 px touch targets, min(100%, 300px) grid, <= 400 px single column, max-width/box-sizing and
  overflow-wrap rules; no width or min-width over 336 px; no overflow-x: hidden or overflow: hidden.
- G7 network, sinks and timers: 0 external URLs, hosts, network/storage APIs, banned APIs, DOM/eval sinks
  and ABSOLUTE ZERO timer names (setTimeout, setInterval, requestIdleCallback, setImmediate,
  requestAnimationFrame) on every view of index.html, app.css, core.js, triage.js and extras.js; model_v51.js
  is proven to be one strict-JSON data literal and its frozen vocabulary keys are pinned (MODEL_TOKEN_PINS).
- G8 lazy loader: one constant allowlist {extras.js, model_v51.js, triage.js}, one createElement("script"),
  one guarded src assignment; no script creation or src assignment anywhere else.
- G9 hand-off: STEPS lists <= 4 required actions (3), each wired to a real control; the 12 synthetic
  listings SIM-0001..SIM-0012 (plus TYPED-1) and the in-memory prefill call.
- G10 i18n: EN/BM/ZH parity (v54 check_i18n), the 14 new Item 673 keys, NEEDS_NATIVE_REVIEW on BM/ZH only,
  UNMEASURED_PENDING_PILOT on M11, lang codes en | ms | zh-Hans, [untranslated] fallback, per-character ZH wrap,
  no native-review claim.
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
_WIDTH_RE = re.compile(r"(?<![a-z\-])(width|min-width)[ ]{0,8}:[ ]{0,8}([0-9]{1,9})(?:\.[0-9]{0,9})?px")
_OVERFLOW_RE = re.compile(r"overflow(?:-x)?:hidden")
_SRC_RE = re.compile(r"[a-z0-9_$]{1,64}\.src=[a-z0-9_$\"']{1,64}")
_ID_RE = re.compile(r'\sid="([a-z][a-z0-9\-]{0,30})"')
_CLAIM_RE = re.compile(r"reviewed by|review(?:ed)? (?:complete|done|passed)|verified by|native[- ]speaker approved"
                       r"|checked by a native", re.I)
_I18N_ATTR_RE = re.compile(r'data-i18n="([a-z0-9_]{1,40})"')
_LAZY_AT = r"(?:(?<![a-z0-9_$.])|(?<=function))lazy\("
_LAZY_ANY_RE = re.compile(_LAZY_AT)
_LAZY_CALL_RE = re.compile(_LAZY_AT + r'("[a-z0-9_.]{1,20}"(?=,function\()|name,done(?=\)\{))')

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
    csp_lines = [ln for ln in v55_html.split("\n") if "Content-Security-Policy" in ln]
    if len(csp_lines) != 1 or html.split("\n").count(csp_lines[0]) != 1 or html.count("Content-Security-Policy") != 1:
        errs.append("csp_line")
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
    lviews = M.views(html)
    if any(v.count(tok) != 1 for v in lviews for tok in M.DATA_BLOB):
        errs.append("data_blob_outside_csp")
    return errs


def check_css(css):
    """(errors, widths over the limit)."""
    errs = []
    c = compact(css)
    for rule in CSS_RULES:
        if rule not in c:
            errs.append("rule_" + rule[:24])
    if css.count("@") != 1 or css.count(MEDIA_RULE) != 1:
        errs.append("media_rule")
    else:
        body = compact(css[css.index(MEDIA_RULE) + len(MEDIA_RULE):])
        if not body.startswith(CSS_MEDIA_BODY):
            errs.append("media_body")
    wide = [mm.group(0) for mm in _WIDTH_RE.finditer(css.lower()) if int(mm.group(2)) > WIDTH_LIMIT_PX]
    if wide:
        errs.append("width_over_limit")
    if _OVERFLOW_RE.search(c):
        errs.append("overflow_hidden")
    errs += M.scan_css_js(css, "")
    return errs, wide


def check_lazy(js):
    """Errors for the single constant-allowlist loader (core.js) and its absence elsewhere."""
    errs = []
    lazy = block(js["core.js"], "LAZY")
    if not isinstance(lazy, list) or sorted(lazy) != list(LAZY_FILES) or len(lazy) != len(LAZY_FILES):
        errs.append("allowlist")
    core = compact(js["core.js"])
    if core.count('createelement("script")') != 1 or core.count("createelement(") != 3:
        errs.append("script_creation")
    if sorted(_SRC_RE.findall(core)) != ["img.src=url", "s.src=name"]:
        errs.append("src_assignments")
    guard = core.find("if(lazy.indexof(name)<0){done(false);return;}")
    create = core.find('createelement("script")')
    if guard < 0 or create < 0 or not (guard < create < core.find("s.src=name") < core.find("appendchild(s)")):
        errs.append("loader_guard")
    calls = _LAZY_CALL_RE.findall(core)
    literals = sorted(c.strip('"') for c in calls if c != "name,done")
    if len(_LAZY_ANY_RE.findall(core)) != len(calls) or calls.count("name,done") != 1 or \
            core.count("functionlazy(name,done){") != 1 or sorted(set(literals)) != list(LAZY_FILES):
        errs.append("loader_calls")
    for n in ("triage.js", "extras.js"):
        low = compact(js[n])
        if "createelement(\"script" in low or "createelement('script" in low or _SRC_RE.search(low) or \
                "script" in low.replace("usestrict", ""):
            errs.append("script_in_" + n)
    return errs


def check_steps(js, html):
    """(required, total, errors) for the 3-step flag -> poster hand-off."""
    steps = block(js["core.js"], "STEPS")
    if not isinstance(steps, list) or not steps:
        return 0, 0, ["steps_block"]
    ids = set(_ID_RE.findall(html))
    core = compact(js["core.js"])
    tri = compact(js["triage.js"])
    errs = []
    for st in steps:
        if not isinstance(st, dict) or set(st) != {"control", "event", "kind", "required"} or \
                st["required"] not in (True, False) or st["event"] not in V.STEP_EVENTS:
            errs.append("step_shape")
            continue
        c, ev = st["control"], st["event"]
        if st["kind"] == "id":
            if c not in ids or ('$("%s").addeventlistener("%s"' % (c, ev)) not in core:
                errs.append("unwired_" + str(c))
        elif st["kind"] == "class":
            if c != "to-poster" or 'b.classname="to-poster"' not in tri or \
                    'b.setattribute("data-sim-id",item.sim_id)' not in tri or \
                    'b.addeventlistener("click",function(ev){' not in tri or "core.prefill(" not in tri:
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
        if tok not in core:
            errs.append("prefill_" + tok[:16])
    listings = block(js["triage.js"], "LISTINGS")
    if not isinstance(listings, list) or tuple(x.get("sim_id") if isinstance(x, dict) else None
                                               for x in listings) != SIM_IDS:
        errs.append("listings_ids")
    else:
        for x in listings:
            if set(x) != {"age_months", "is_dog", "pet_name", "photo_count", "sim_id"} or \
                    not isinstance(x["pet_name"], str) or not 0 < len(x["pet_name"]) <= 16 or \
                    type(x["age_months"]) is not int or not 0 <= x["age_months"] <= 240:
                errs.append("listing_" + str(x.get("sim_id")))
    return req, len(steps), errs


def check_state(js):
    core = compact(js["core.js"])
    want = ("varstate={locale:\"en\",view:\"poster\",model:\"absent\",listings:[],selected:null,prefill:null,"
            "img:null,pending_blob_url:null};")
    errs = [] if core.count(want) == 1 else ["state_fields"]
    for tok in ("functionrevokepending(){if(state.pending_blob_url!==null){"
                "url.revokeobjecturl(state.pending_blob_url);",
                'self.addeventlistener("pagehide",revokepending);', "functiondownload(canvas,name){revokepending();",
                "state.pending_blob_url=href;"):
        if core.count(tok) != 1:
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
    for k in _I18N_ATTR_RE.findall(html):
        if k not in d["en"]:
            errs.append("html_key_" + k)
    core = compact(js["core.js"])
    for tok in (LANG_CODES, "document.documentelement.lang=langs[loc];", '+"[untranslated]";',
                "}elseif(c>=0x2e80){", "varlocales=[\"en\",\"ms\",\"zh\"];"):
        if core.count(tok) != 1:
            errs.append("i18n_code_" + tok[:16])
    return errs


def check_extras(js):
    errs = []
    ex = js["extras.js"]
    show = block(ex, "SHOWCASE")
    if not isinstance(show, list) or not show or any(not isinstance(x, dict) or x.get("label") != V.SIM or
                                                      x.get("sim_id") not in SIM_IDS for x in show):
        errs.append("showcase")
    low = compact(ex)
    if low.count("performance.now()") != 2 or "date.now" in low:
        errs.append("stopwatch_clicks")
    if 'kv(box,core.t("m11"),core.t("status_unmeasured"));' not in low:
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
    widths = ("width:" + "9" * 7 + "p " + "min-width :  3" * 3)
    cases["v56_css_widths"] = (lambda s: len(list(_WIDTH_RE.finditer(s))), _fill72(widths))
    cases["v56_overflow"] = (lambda s: _OVERFLOW_RE.search(s), _fill72("overflow-x:hidde"))
    cases["v56_src_assign"] = (lambda s: len(_SRC_RE.findall(s)), _fill72("a" * 63 + ".src.src="))
    cases["v56_ids"] = (lambda s: len(_ID_RE.findall(s)), _fill72(' id="a' + "-" * 30))
    cases["v56_claims"] = (lambda s: _CLAIM_RE.search(s), _fill72("reviewed b review compl verified b native-speaker "))
    cases["v56_max_col"] = (max_col, _fill72("x" * 119 + "\n"))
    cases["v56_i18n_attrs"] = (lambda s: len(_I18N_ATTR_RE.findall(s)), _fill72('data-i18n="' + "a" * 41))
    cases["v56_lazy_calls"] = (lambda s: len(_LAZY_CALL_RE.findall(s)) + len(_LAZY_ANY_RE.findall(s)),
                               _fill72('functionlazy("' + "a" * 20 + 'lazy(name,done'))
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
