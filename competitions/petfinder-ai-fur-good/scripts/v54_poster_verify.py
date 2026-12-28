"""Fail-closed offline verifier for the v5.4 poster/crop addendum and the v5.4 GroupCV ablation report.

Never writes into the repository and never opens a socket. Checks, in place:

- web/v54_poster/ holds exactly index.html, app.css, app.js, MANIFEST.json (regular files, no symlink on
  any path component, opened with O_NOFOLLOW|O_NONBLOCK);
- every added file is pure ASCII (< 128), LF only (0 CR), 0 TAB, single trailing LF;
- MANIFEST.json is strict JSON (no duplicate keys, no NaN/Infinity) with exact keys, and its per-file
  byte sizes and SHA-256 match; MANIFEST.json itself is pinned;
- index.html carries exactly one CSP meta tag with the exact policy before any link/script (missing tags
  are reported, never raised), no other http-equiv, only allow-listed tags, no inline handler or style
  attribute (whitespace or solidus separated), style tag, inline script, comment, bogus <! or <? markup or
  backslash, data:/blob: only inside the CSP (raw and decoded), and exactly two local asset references;
- zero external URLs (scheme separators, www hosts, protocol-relative strings) and zero network, storage,
  dynamic-code, DOM-parsing or raw-HTML APIs/sinks in the bundle, checked on whitespace-compacted views of
  the raw text and of a decoded view (JS \\uXXXX / \\xXX / \\u{...} escapes, CSS hex escapes and HTML
  numeric/named entities); for the web bundle also with comments stripped (linear time, on the raw text),
  then JS line continuations removed, adjacent string literals folded and escapes decoded; bundle text the
  JS-aware comment scan cannot settle (two or more ambiguous slashes, a labelled break/continue before a
  slash, more than JS_STEP_LIMIT scan steps, a \\u{...} escape, or any non-ASCII character) counts as a
  banned hit (fail closed); app.css holds no backslash, no url()/@import and CSS/JS hold no data:/blob: on
  any view;
- trilingual dictionary (en, ms, zh) parsed from app.js as strict JSON: identical key sets, identical
  {placeholders} per key, every data-i18n key present, Chinese strings actually CJK;
- the four WhatsApp/Instagram canvas presets and the three badge templates are exact;
- on-device crop/rotate/brightness/contrast uses the 2D canvas API only (token invariants);
- zero emails, home paths, commercial identity tokens and secret-looking tokens in ALL added files and,
  with --train-csv, zero training PetID/RescuerID values (case-insensitive, raw and decoded views; the CSV
  is read with an lstat walk refusing symlinked ancestors, O_NOFOLLOW|O_NONBLOCK, S_ISREG and a byte cap);
- frozen v5.4 UX bundle, its verifier/test/doc and the live /v52/ files are byte-identical to their pins;
- the committed GroupCV ablation report passes scripts/v54_groupcv_ablation.py check-report.

All regular expressions are linear time with bounded quantifiers.

Usage (stdlib only, Python 3.9+):
    python3 -I -B scripts/v54_poster_verify.py check [--train-csv P]
    python3 -I -B scripts/v54_poster_verify.py manifest

Prints one sorted ASCII JSON document. Exit 0 = V54_POSTER_GO, 1 = V54_POSTER_NO_GO, 2 = refused.
"""

import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import stat
import sys
from bisect import bisect_right
from itertools import compress
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
BUNDLE_REL = "web/v54_poster"
BUNDLE_FILES = ("index.html", "app.css", "app.js")
KIT = "petfinder-v54-poster-crop-addendum"
VERSION = "1.1.0"
IDENTITY = "luohu-arch"
MANIFEST_SHA256 = "e21e513bbd4158babef2623a0bd6606631c001678e5f47a26c6f5138ff43175d"
REPORT_REL = "docs/v54_groupcv_ablation_report.json"
ADDED = (
    "web/v54_poster/index.html",
    "web/v54_poster/app.css",
    "web/v54_poster/app.js",
    "web/v54_poster/MANIFEST.json",
    "scripts/v54_poster_verify.py",
    "scripts/v54_groupcv_ablation.py",
    "tests/test_v54_poster_bundle.py",
    "docs/v54_groupcv_poster_addendum.md",
    REPORT_REL,
)
FROZEN = {
    "web/v54/index.html": "de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1",
    "web/v54/app.css": "b14f8833b464b42489e9b863348081e3afb091733d90e131f32629037f51ca51",
    "web/v54/app.js": "15c355e9e8b5d3593bf74d1d131d31ffcef7a7d9f67502c79f2de4cef9741a1f",
    "web/v54/MANIFEST.json": "aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a",
    "scripts/v54_ux_verify.py": "8b5c3b583dffaeae8adce7024a45b4b93a48918227df77334f390011c80e4dc7",
    "tests/test_v54_ux_bundle.py": "0c0a51eab06a3aca430fdeeaac3b3d502ef6d097e33130299123e03346e3c956",
    "docs/v54_judge_killer_ux.md": "c2c047799fd4f2331fa0498edba37e2e227aafe4dfafd7564aa35912cf732ab6",
    "web/v52/app_v52.js": "47e56fafa8acc1c663c35dc78a6dbf2b4aa8af0476545e5099eb3654a3e3762f",
    "web/v52/evidence_v52.js": "3e56c81a5a3c73cfdd2b020046b0c9a7ac942f77f1057b77cd64edd8360157ad",
    "web/v52/i18n_v52_app.js": "3fc580cf80e4ffb05e36b649fd4fa0e886f51495b8965d3ab557d64c223e6acc",
    "web/v52/index.html": "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287",
    "web/v52/offline.html": "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e",
    "web/v52/offline_v52.js": "b6161d035ec6323d2bc838a43e5c691e278a8fffa3680ab608c9058e206a686d",
    "web/v52/precache_v52.json": "e0a3d666f439db3349e7b06c1f5701cbf3564ec86f1a47294a3edea26a0f06e7",
    "web/v52/styles_v52.css": "e4d2702f6d077abd4375fdfaaf74f5121d13589b18f2a9b069b27c84c3583dd6",
    "web/v52/sw_v52.js": "d58f4d32001343b4912a2e026bca42f4b3417ac722cd68490f930698422499df",
}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'none'; "
       "font-src 'none'; object-src 'none'; media-src 'none'; frame-src 'none'; worker-src 'none'; "
       "manifest-src 'none'; base-uri 'none'; form-action 'none'")
CSP_TAG = '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">'
LINK_TAG = '<link rel="stylesheet" href="app.css">'
SCRIPT_TAG = '<script src="app.js" defer></script>'
LOCALES = ("en", "ms", "zh")
PRESETS = {
    "wa_portrait": {"w": 1080, "h": 1350, "platform": "whatsapp", "photo": 0.6},
    "wa_square": {"w": 1080, "h": 1080, "platform": "whatsapp", "photo": 0.56},
    "ig_portrait": {"w": 1080, "h": 1350, "platform": "instagram", "photo": 0.6},
    "ig_story": {"w": 1080, "h": 1920, "platform": "instagram", "photo": 0.62},
}
BADGE_KEYS = ("adopt", "fund", "urgent")
ALLOWED_TAGS = frozenset(("!doctype", "html", "head", "meta", "title", "link", "script", "body", "header", "h1",
                          "h2", "p", "div", "button", "main", "section", "label", "input", "select", "option",
                          "canvas"))
CANVAS_TOKENS = ('getcontext("2d")', "getimagedata(", "putimagedata(", "drawimage(", ".rotate(", "toblob(",
                 "url.createobjecturl(", "url.revokeobjecturl(", "textcontent", "uint8clampedarray(")
# Built by concatenation so this file and the tests stay clean under their own scans.
BANNED_BUNDLE = (
    "fet" + "ch(", "xmlhttp" + "request", "web" + "socket", "event" + "source", "ev" + "al(", "new" + "function",
    "inner" + "html", "outer" + "html", "insertadjacent" + "html", "document." + "write", "window." + "open",
    ".op" + "en(", "document." + "cookie", "local" + "storage", "session" + "storage", "indexed" + "db",
    "send" + "beacon", "import" + "scripts", "imp" + "ort(", "@imp" + "ort", "service" + "worker",
    "post" + "message", "java" + "script:", "vb" + "script:", "src" + "doc", "xml" + "ns", "settimeout(" + '"',
    "settimeout(" + "'", "setinterval(", "<if" + "rame", "<obj" + "ect", "<emb" + "ed", "<fo" + "rm",
    "navigator.", "location.", "document.domain", "@font-face", "srcset", "<base", "<style", "<svg",
    # Bare / tagged-template / comment-resilient sinks (checked on comment-stripped, folded views too).
    "fet" + "ch", "ev" + "al", "dom" + "parser", "parsefrom" + "string", "createcontextual" + "fragment",
    "sethtml" + "unsafe", "rtcpeer" + "connection", "work" + "er(", "work" + "er`", "sharedwork" + "er",
    "locat" + "ion=", "locat" + "ion[", "construct" + "or", "settimeout" + "`", "setinterval" + "`",
    "op" + "en`", "imp" + "ort`",
)
DATA_BLOB = ("data" + ":", "blob" + ":")
# Case-sensitive sinks (the bundle itself only uses the lowercase keyword).
BANNED_CASE = ("Func" + "tion",)
SECRETS = ("begin " + "private key", "gh" + "p_", "sk" + "-ant", "sk" + "-proj", "ak" + "ia", "xo" + "xb-",
           "api" + "_key=", "pass" + "word=", "bear" + "er ")
DENY_IDENTITY = ("xu" + "luohu",)
HOME_TOKENS = ("/us" + "ers/", "/ho" + "me/", "c:\\" + "users", "~" + "/")
SL2 = "/" * 2
URL_TOKENS = (":" + SL2, "www" + ".", ":\\/\\/", '"' + SL2, "'" + SL2, "(" + SL2, "=" + SL2)
_C_OPEN = "/" + "*"
MAX_READ = 4 * 1024 * 1024
MAX_TRAIN_READ = 64 * 1024 * 1024

_TAG_RE = re.compile(r"<(/?)(!DOCTYPE|[A-Za-z][A-Za-z0-9\-]{0,30})")
_HANDLER_RE = re.compile(r"[\s/\"']on[a-z]{1,30}\s*=", re.I)
_STYLE_ATTR_RE = re.compile(r"[\s/\"']style\s*=", re.I)
_JS_ESC_RE = re.compile(r"\\(?:u([0-9A-Fa-f]{4})|x([0-9A-Fa-f]{2})|u\{([0-9A-Fa-f]{1,6})\})")
_CSS_ESC_RE = re.compile(r"\\([0-9A-Fa-f]{1,6})[ \t\f]?")
_FOLD_RE = re.compile(r"['\"`]\+['\"`]")
# JS-aware comment scanner (see _js_strip). One step = an optional code chunk (group 1), then one token:
# comment (2: line, block or Annex-B "<!--"), unterminated quoted string (3), backtick (4), slash (5), an
# opening parenthesis (6: either a chain of one-line parenthesised groups free of nested parens, slashes,
# braces and literals other than one-line quoted strings, joined by ";" and if/for/while/with keywords, plus
# an optional slash, or a bare "(" plus any directly following "(" or keyword-introduced "(" openers), a run
# of ")" (7, inside a condition; ")"-runs joined by divisions) or "}" (8, inside a template expression; with
# the flipped reading also "}"-runs joined by divisions) plus an optional slash, "-->" (9) or
# any other character (10). A chunk holds code, terminated quoted strings and ${}-free template literals;
# inside it "(" is admitted only when it cannot open an if/for/while/with/for-await condition, "/" only as an
# unambiguous division (after an identifier, number, literal, ")" or "]" that does not end a keyword,
# optionally across whitespace) and a regex literal only after an operator (not ++/--) or a regex-preceding
# keyword. Every ambiguous slash ("}", ++/--, of/yield/await before it) therefore ends the chunk and is
# decided, and counted, by the Python loop. Every element starts with its own character class (checked
# first by a lookahead) and every loop is unrolled over disjoint classes, so each step is linear and never
# backtracks into the chunk; the step regex is chosen by (inside a condition, inside a template expression).
# Line comments end at any JS line terminator (LF, CR, U+2028, U+2029).
_JS_CMT = r"/" + r"/[^\n\r\u2028\u2029]*|/\*[^*]*(?:\*+[^*/][^*]*)*(?:\*+/|\**\Z)|<!--[^\n\r\u2028\u2029]*"
_JS_STR = r"\"[^\"\\\n]*(?:\\[\s\S][^\"\\\n]*)*\"|'[^'\\\n]*(?:\\[\s\S][^'\\\n]*)*'"
_JS_TPL0 = r"`[^`\\$]*(?:(?:\\[\s\S]|\$(?!\{))[^`\\$]*)*`"
_JS_STR1 = r"\"[^\"\\\n]*(?:\\[^\n][^\"\\\n]*)*\"|'[^'\\\n]*(?:\\[^\n][^'\\\n]*)*'"
_JS_SIMPLE = r"\([^()\"'`/\\{}<\n]*(?:(?:<(?!!--)|" + _JS_STR1 + r")[^()\"'`/\\{}<\n]*)*\)"
_JS_CKW = r"(?:if|for|while|with)\s*"
_JS_SEP = r"(?:[^()\"'`/\\{}<\-\n]*[^()\"'`/\\{}<\-\n\w$.#])?"
_JS_TOKEN = (r"(?:(" + _JS_CMT + r")"
             r"|(\"[^\"\\\n]*(?:\\[\s\S][^\"\\\n]*)*\"?|'[^'\\\n]*(?:\\[\s\S][^'\\\n]*)*'?)"
             r"|(`)|(/)"
             r"|(" + _JS_SIMPLE + r"(?:[\s;]*" + _JS_CKW + _JS_SIMPLE + r")*(?:\s*/(?![/*]))?"
             r"|\((?:\s*\(|" + _JS_SEP + _JS_CKW + r"\()*)"
             r"|(\)+(?:\s*/(?![/*])\s*\)+)*(?:\s*/(?![/*]))?)|(<RB>(?:\s*/(?![/*]))?)|(-->)|\Z|([\s\S]))")
_JS_COND_GUARD = r"(?<!\b(?:if))(?<!\b(?:for))(?<!\b(?:with))(?<!\bwhile)(?<!\bawait)"
_JS_GUARDED_PAREN = r"(?=\()(?<!\s)(?<!/)" + _JS_COND_GUARD + r"\("
# Inside a chunk only: whitespace then "(" (the character before the whitespace is chunk code, never a comment).
_JS_GUARDED_WS_PAREN = r"(?=\s+\()" + _JS_COND_GUARD + r"\s+\("
_JS_RX_KW = ("return", "typeof", "instanceof", "in", "new", "delete", "void", "throw", "case", "do", "else",
             "debugger", "break", "continue", "extends", "default")
_JS_AMB_KW = ("of", "yield", "await")


def _js_rx_body(excl=""):
    """Regex literal up to (not including) its closing slash; excl lists characters the body may not hold.

    A deterministic character scanner (ECMA-262 RegularExpressionBody): outside a class every character is
    either a plain body character, a backslash escape or a "[" that opens a class; inside a class every
    character is a plain class character (including "/", "[" and quotes), a backslash escape or the "]" that
    closes it. The classes of each state are disjoint and a class must be closed by its "]", so every
    character has exactly one reading and the match (and any backtracking into it) is linear in its length;
    a "/" inside a class never ends the literal. An unclosed class is handled once, by _JS_RX_LIT."""
    return (r"/(?![/*])[^/\\\[\n%s]*(?:(?:\\[^\n%s]|\[[^\]\\\n%s]*(?:\\[^\n%s][^\]\\\n%s]*)*\])[^/\\\[\n%s]*)*" %
            ((excl,) * 6))


def _js_kw_guard(words):
    """Negative lookbehinds (one per word length) rejecting a position right after any of the keywords."""
    by_len = {}
    for w in words:
        by_len.setdefault(len(w), []).append(w)
    return "".join(r"(?<!\b(?:%s))" % "|".join(sorted(ws)) for _, ws in sorted(by_len.items()))


def _js_step(in_cond, in_tpl):
    p = r"[^\"'`/(<\-\s" + (r")" if in_cond else "") + (r"{}" if in_tpl else "") + r"]"
    first = [p + "+", _JS_STR, _JS_TPL0, _JS_GUARDED_PAREN, r"<(?!!--)", r"-(?!->)"]
    if in_tpl:
        # A one-line brace group free of nested braces and literals (its "{" and "}" cancel in the count),
        # else a lone "{" (counted).
        first += [r"\{[^{}\"'`/\\<\-\n]*\}", r"\{"]
    nxt = r"(?:%s|%s|%s|<(?!!--)|-(?!->)%s)" % (p, _JS_STR, _JS_TPL0, r"|\{" if in_tpl else "")
    # Ambiguous slashes never resolve inside a chunk: no division after "}", ++/-- or of/yield/await, and no
    # regex literal after "}", ++/-- or of/yield/await either.
    div = (r"(?=\s*/(?![/*]))(?<=[A-Za-z0-9_$\])\]\"'`])%s\s*/" % _js_kw_guard(_JS_RX_KW + _JS_AMB_KW))
    els = first + [_JS_GUARDED_WS_PAREN, div, r"\s+(?=%s)" % nxt]
    # Inside a condition / template expression the chunk is counted for "(" / "{}" after removing its quoted
    # and template literals, so an in-chunk regex literal may not hold those characters or any quote.
    excl = ("\"'`" if (in_cond or in_tpl) else "") + ("(" if in_cond else "") + ("{}" if in_tpl else "")
    # Only after an operator: a slash after a keyword ends the chunk and is decided by the Python loop
    # (_js_run_state), which sees member names across white space, newlines and comments ("x . return / 2").
    els.append(r"(?=\s*/)(?<=[=(,:;!&|?{\[~^%%*<>+\-])(?<!\+\+)(?<!--)\s*%s/[A-Za-z]*(?=\s*%s)" %
               (_js_rx_body(excl), nxt))
    chunk = r"(\s*(?:%s)(?:%s)*)?\s*" % ("|".join(first), "|".join(els))
    return re.compile(chunk + _JS_TOKEN.replace("<RB>", r"\}+")).match


_JS_STEPS = ((_js_step(False, False), _js_step(False, True)), (_js_step(True, False), _js_step(True, True)))
_JS_TPL_STEP = re.compile(r"[^`\\$]*(?:(?:\\[\s\S]|\$(?!\{))[^`\\$]*)*(?:(`)|(\$\{)|\\?\Z)").match
# A regex literal from its "/": closed (with flags), or unterminated at a line end, where a class left open
# by the body runs to the line end (handled once, after the body loop).
_JS_RX_LIT = re.compile(_js_rx_body() + r"(?:/[A-Za-z]*|\[[^\]\\\n]*(?:\\[^\n][^\]\\\n]*)*\\?)?").match
_JS_CMT_RUN = re.compile(r"(?:\s*(?:" + _JS_CMT + r")|[ \t]*\n\s*-->[^\n]*)*").match
_JS_CKW_PAREN_RE = re.compile(r"(?<![\w$.#])(?:if|for|while|with)\s*\(")
# A member call of a keyword-named property ("x . if (", "x?.\nwhile (") inside a "(" opener chain is a
# plain "(" opener, never a condition (D4-I-1).
_JS_MEMBER_CKW_RE = re.compile(r"\.\s*(?:if|for|while|with)\s*\(")
_JS_NOT_OPEN_RE = re.compile(r"[^({]+")
_JS_LIT_RE = re.compile(_JS_STR + "|" + _JS_TPL0)
# Labelled break/continue before a "/" (the label is not a value: the slash opens a regex literal); refused.
_JS_LABEL_JUMP_RE = re.compile(r"(?<![\w$.#\\])(?:break|continue)\s+[\w$\\{}]+\s*/(?![/*])")
# A JS text whose JS-aware scan meets this many ambiguous slashes is refused (two readings cover only one).
JS_AMB_LIMIT = 2
# Step budget of the Python loop of one JS-aware scan; a text that needs more steps is refused the same way
# (fail closed). Ordinary code is consumed by the C-level chunk regex in a few steps per line.
JS_STEP_LIMIT = 4096
_JS_IDCH = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_$"
_JS_COND = frozenset(("if", "for", "while", "with"))
_JS_RX_KW_SET = frozenset(_JS_RX_KW)
_JS_AMB_KW_SET = frozenset(_JS_AMB_KW)
# Literal-unaware variant, kept as an extra view (defence in depth against literal-tracking desync).
_NAIVE_COMMENT_RE = re.compile(r"/" + r"/[^\n\r\u2028\u2029]*|/\*[^*]*(?:\*+[^*/][^*]*)*(?:\*+/|\**\Z)")
_ENT_RE = re.compile(r"&#(?:[xX]([0-9A-Fa-f]{1,6})|([0-9]{1,7}));?")
_NAMED_ENT = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&apos;": "'", "&colon;": ":",
              "&sol;": "/", "&lpar;": "(", "&period;": ".", "&nbsp;": " "}
_NAMED_RE = re.compile(r"&(?:amp|lt|gt|quot|apos|colon|sol|lpar|period|nbsp);")
_WS_RE = re.compile(r"[\s\x00-\x20\x7f]+")
# Deletion table equal to _WS_RE on every code point (all Unicode white space is <= U+3000): a C-level
# str.translate is used for ASCII text, the regex otherwise.
_WS_TBL = {c: None for c in range(0x3001) if c <= 0x20 or c == 0x7F or chr(c).isspace()}
_EMAIL_RE = re.compile(r"(?<=[A-Za-z0-9._%+\-])@[A-Za-z0-9\-]{1,63}\.[A-Za-z]{2,24}")
_RUN_RE = re.compile(r"[0-9a-z]+")
_PH_RE = re.compile(r"\{([a-z]{1,16})\}")
_ATTR_URL_RE = re.compile(r"[\s/\"'](?:src|href|action|formaction|poster|data|srcset|xlink:href)\s*=", re.I)
_I18N_ATTR_RE = re.compile(r'data-i18n(?:-aria)?="([a-z_]{1,40})"')
_COLOR_RE = re.compile(r"#[0-9a-f]{6}")


class Refuse(Exception):
    pass


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def no_symlink_walk(path):
    """lstat every component of an absolute path from its anchor; refuse missing parts and symlinks."""
    p = Path(os.path.abspath(str(path)))
    cur = Path(p.anchor)
    st = None
    for part in p.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(str(cur))
        except OSError:
            raise Refuse("missing")
        if stat.S_ISLNK(st.st_mode):
            raise Refuse("symlink")
    return p, st


def read_regular(rel, base=None, max_bytes=MAX_READ):
    """Read COMP/rel refusing symlinks on every component, non-regular files and oversize files."""
    root = Path(base) if base is not None else COMP
    target, _ = no_symlink_walk(root / rel)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(target), flags)
    except OSError:
        raise Refuse("open")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            raise Refuse("not regular")
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
            total += len(b)
            if total > max_bytes:
                raise Refuse("oversize")
        return b"".join(chunks)
    except OSError:
        raise Refuse("read")
    finally:
        os.close(fd)


def list_bundle():
    """Sorted entries of COMP/BUNDLE_REL; refuses symlinked components, non-directories and OS errors."""
    p, st = no_symlink_walk(COMP / BUNDLE_REL)
    if st is None or not stat.S_ISDIR(st.st_mode):
        raise Refuse("bundle not a directory")
    try:
        return sorted(os.listdir(str(p)))
    except OSError:
        raise Refuse("bundle unreadable")


def text_hygiene(data):
    """ASCII < 128, no CR, no TAB, single trailing LF."""
    return (all(b < 128 for b in data) and b"\r" not in data and b"\t" not in data and data.endswith(b"\n")
            and not data.endswith(b"\n\n") and len(data) > 1)


def _reject_constant(name):
    raise ValueError("non-finite constant")


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def strict_json(text):
    return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_dupes)


def _cp(m):
    h = m.group(1) or m.group(2) or m.group(3)
    try:
        v = int(h, 16)
        return chr(v) if v <= 0x10FFFF else "?"
    except ValueError:
        return "?"


def _ent(m):
    try:
        v = int(m.group(1), 16) if m.group(1) is not None else int(m.group(2))
        return chr(v) if v <= 0x10FFFF else "?"
    except ValueError:
        return "?"


def _css(m):
    v = int(m.group(1), 16)
    return chr(v) if 0 < v <= 0x10FFFF and not 0xD800 <= v <= 0xDFFF else "?"


def decoded_view(text):
    """JS \\uXXXX / \\xXX / \\u{...} escapes, then CSS hex escapes, then HTML numeric and named entities."""
    t = _JS_ESC_RE.sub(_cp, text)
    t = _CSS_ESC_RE.sub(_css, t)
    t = _ENT_RE.sub(_ent, t)
    return _NAMED_RE.sub(lambda m: _NAMED_ENT[m.group(0)], t)


_OP, _VAL, _RUN, _AMB_OP, _AMB_VAL = 0, 1, 2, 3, 4
# The trailing run of identifier characters, dots and exponent signs ("+"/"-" right after "e"/"E"), matched
# on the reversed text. Nothing follows the outer repetition, so a match never backtracks (linear).
_JS_TOK_RUN_REV = re.compile(r"(?:[0-9A-Za-z_$.]+|[+-](?=[eE]))*")
# A sure token boundary inside that run, on the reversed text: a letter (not "e"/"E"), "_" or "$" right after
# a "." always starts an identifier (a number's "1." can only go on with an exponent "e"/"E").
_JS_ID_AFTER_DOT_REV = re.compile(r"[A-DF-Za-df-z_$](?=\.)")
# Maximal-munch JS tokens of that run, left to right; group 1 keeps the last token. The alternatives start
# with distinct characters or are tried longest first, each one settles within its own token (the
# legacy-octal lookahead only shortens its own [0-7] run) and nothing follows the outer repetition, so the
# engine never backtracks across tokens (linear).
_JS_TOK_SEQ = re.compile(
    r"(?:([A-Za-z_$][0-9A-Za-z_$]*|[+-]|\.(?![0-9.])|\.\.\.|0[xXoObB][0-9A-Za-z_$]*|0[0-7]+(?![0-9_])"
    r"|(?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9][0-9_]*)?[0-9A-Za-z_$]*|\.))*")


def _js_is_member_dot(s):
    """Whether the final "." of s is a member-access dot (or the dot of "?."), not a spread/rest "..." and not
    the dot of a trailing-dot decimal literal ("1.", "42.", "1_000.", "08.").

    Only the trailing run of identifier characters, dots and exponent signs decides it. The run starts at a
    token boundary (cut further at the last "." followed by a letter other than "e"/"E", "_" or "$") and is
    lexed left to right in one maximal-munch pass (linear time, O(1) state, no recursion); the final dot is a
    member dot exactly when it is a token of its own, not the end of a number. Chained forms keep the
    ECMAScript parity: "1.e+2." is the number "1.e+2" plus a member dot, "1.e+2.e+2." is "(1.e+2).e + 2." (a
    trailing-dot decimal) and "1.e+2.e+2.e+2." is "(1.e+2).e + (2.e+2)." (a member dot again); "1e+2.e+2."
    and "a1e+2." end in the decimal "2.". Annex-B legacy octal integers (a "0" then [0-7] digits only: "00",
    "07", "010") never take a fraction, so their dot is a member dot ("07.", "010."); "0.", "08.", "09." and
    "0_7." are trailing-dot decimals. Prefixed integers ("0x1", "0b1", "0o1") and BigInts ("1n") take a member
    dot; a leading "_" or "$" starts an identifier ("_0.", "$1.")."""
    if not s.endswith(".") or s.endswith("..."):
        return False
    rev = s[::-1]
    k = _JS_TOK_RUN_REV.match(rev).end()
    m = _JS_ID_AFTER_DOT_REV.search(rev, 0, k)
    p = len(s) - (m.end() if m else k)
    a, b = _JS_TOK_SEQ.match(s, p).span(1)
    return b - a == 1


def _js_is_member_prefix(h):
    """Whether the code h (right-stripped) ends in a member "." / "?." or a private-name "#"."""
    return h.endswith("#") or _js_is_member_dot(h)


def _js_tail_word(text, s, e, cdot=False):
    """(trailing identifier word of text[s:e], whether it is a member/private name: preceded by '.' or '#',
    across white space; cdot: the chunk directly follows a comment run that came right after a member '.')."""
    r = text[s:e]
    head = r.rstrip(_JS_IDCH)
    h = head.rstrip()
    return r[len(head):], _js_is_member_prefix(h) or (cdot and not h)


def _js_run_state(text, s, e, cdot=False):
    """Whether a "/" right after the code chunk text[s:e] starts a regex literal (_OP), is a division (_VAL)
    or is ambiguous (_AMB_OP: after "}" or of/yield/await, regex by default; _AMB_VAL: after ++/--, division
    by default)."""
    c = text[e - 1]
    if c in _JS_IDCH:
        word, member = _js_tail_word(text, s, e, cdot)
        if member:
            return _VAL
        if word in _JS_RX_KW_SET:
            return _OP
        return _AMB_OP if word in _JS_AMB_KW_SET else _VAL
    if c in "])\"'`" or c > "\x7f":
        return _VAL
    if (c == "+" or c == "-") and e - 2 >= s and text[e - 2] == c:
        return _AMB_VAL
    if c == "}":
        return _AMB_OP
    if c == "." and e - 2 >= s and "0" <= text[e - 2] <= "9":
        return _VAL
    return _OP


def _js_is_cond(text, ps, pe, cfor=False, cdot=False):
    """Whether a "(" right after the code chunk text[ps:pe] opens an if/for/while/with/for-await condition.
    cfor: the chunk directly follows a comment run that came right after a (non-member) "for" word; cdot:
    the same after a member "." ("x./*c*/if (" is a member call)."""
    if not text.endswith(("if", "for", "while", "with", "await"), ps, pe):
        return False
    word, member = _js_tail_word(text, ps, pe, cdot)
    if member:
        return False
    if word in _JS_COND:
        return True
    if word != "await":
        return False
    head = text[ps:pe - 5].rstrip()
    if not head:
        return cfor
    return head.endswith("for") and head[:-3].rstrip(_JS_IDCH) == head[:-3] and not _js_is_member_prefix(
        head[:-3].rstrip())


def _js_strip(text, flip=False, stop=JS_AMB_LIMIT):
    """(text with every JS comment run replaced by one space, number of ambiguous slash decisions).

    Single left-to-right pass: strings ('...' / "..." with escapes, ending at an unescaped newline), template
    literals (text kept verbatim; ${...} expressions scanned as code on a brace-depth stack, so templates nest),
    regex literals (with [...] classes) and comments (line, block (an unclosed one runs to the end), Annex-B
    "<!--" and line-start "-->", a leading "#!" line). A "/" that is not a comment is a regex literal or a
    division according to the last significant token, with if/for/while/with/for-await condition parentheses
    tracked so that "if (x) /re/" is a regex (also "for /*c*/ await (" via a one-bit after-"for" state). The
    ambiguous cases ("}", ++/--, of/yield/await) are always decided here, never inside a chunk, and counted:
    they follow the default reading, or the opposite one with flip=True. The scan stops (the rest is kept
    verbatim) once stop ambiguous decisions were made; js_scan refuses such text."""
    if "/" not in text and "<!--" not in text and "-->" not in text:
        return text, 0
    out = []
    keep = pos = amb = depth = bd = lce = 0
    if text.startswith("#!"):
        nl = text.find("\n")
        pos = keep = lce = len(text) if nl < 0 else nl
        out.append(" ")
    prev, ps, pe = _OP, 0, 0
    cond, tstack = [], []
    fw = cfor = dw = cdot = False
    budget = JS_STEP_LIMIT
    while amb < stop:
        budget -= 1
        if budget < 0:
            amb = stop
            break
        m = _JS_STEPS[1 if cond else 0][1 if tstack else 0](text, pos)
        k = m.lastindex
        pos = m.end()
        if k is None:
            break
        cf, fw = fw, False
        cd, dw = dw, False
        if m.start(1) >= 0:
            ps, pe = m.span(1)
            prev, lce, cfor, cdot = _RUN, pe, cf, cd
            if cond or tstack:
                seg = text[ps:pe]
                if "\"" in seg or "'" in seg or "`" in seg:
                    seg = _JS_LIT_RE.sub("", seg)
                depth += seg.count("(")
                bd += seg.count("{") - seg.count("}")
            if k == 1:
                break
        if k == 2 or k == 9:
            cs = m.start(k)
            if k == 9:
                if lce and text.find("\n", lce, cs) < 0:
                    prev, lce = _OP, pos
                    continue
                nl = text.find("\n", pos)
                pos = len(text) if nl < 0 else nl
            fw = (prev == _RUN and text.endswith("for", ps, pe) and
                  _js_tail_word(text, ps, pe, cdot) == ("for", False))
            # One bit for a member "." / "?." right before the comment run (not a number's "1." or a spread).
            dw = prev == _RUN and text[pe - 1] == "." and _js_is_member_dot(text[ps:pe])
            pos = _JS_CMT_RUN(text, pos).end()
            out.append(text[keep:cs])
            out.append(" ")
            keep = pos
            continue
        if k == 3:
            prev = _VAL
        elif k == 5:
            st = _js_run_state(text, ps, pe, cdot) if prev == _RUN else prev
            if st >= _AMB_OP:
                amb += 1
                rx = (st == _AMB_OP) != flip
            else:
                rx = st == _OP
            if rx:
                pos = _JS_RX_LIT(text, pos - 1).end()
                prev = _VAL
            else:
                prev = _OP
        elif k == 6:
            s6, e6 = m.span(6)
            is_cond = prev == _RUN and _js_is_cond(text, ps, pe, cfor, cdot)
            last = text[e6 - 1]
            if last == "(":
                if not cond:
                    depth = 0
                depth += 1
                if is_cond:
                    cond.append(depth)
                if e6 - s6 > 1:
                    # Later openers in order: "{" marks a keyword-introduced (condition) one, "(" a plain one.
                    seq = text[s6 + 1:e6]
                    if "." in seq:
                        seq = _JS_MEMBER_CKW_RE.sub("(", seq)
                    seq = _JS_NOT_OPEN_RE.sub("", _JS_CKW_PAREN_RE.sub("{", seq))
                    cond.extend(compress(range(depth + 1, depth + 1 + len(seq)), map("{".__eq__, seq)))
                    depth += len(seq)
                prev = _OP
            else:
                # A keyword-joined chain ("(a); if (b)") ends in a condition; "(" inside a string never counts.
                seg = text[s6:e6]
                if "\"" in seg or "'" in seg:
                    seg = _JS_LIT_RE.sub("", seg)
                closed = is_cond or seg.count("(") > 1
                if last != "/":
                    prev = _OP if closed else _VAL
                elif closed:
                    pos = _JS_RX_LIT(text, e6 - 1).end()
                    prev = _VAL
                else:
                    prev = _OP
        elif k == 7:
            s7, e7 = m.span(7)
            n = text.count(")", s7, e7)
            if depth - n >= cond[-1]:
                # No condition closes inside this run: its slashes are all divisions.
                depth -= n
                prev = _OP if text[e7 - 1] == "/" else _VAL
            else:
                # The need-th ")" closes the innermost condition; resume right after it.
                need = depth - cond[-1] + 1
                pos = s7 + need
                if text.find("/", s7, e7) >= 0:
                    pos = s7
                    for _ in range(need):
                        pos = text.find(")", pos, e7) + 1
                depth = cond.pop() - 1
                prev = _OP
        elif k == 8:
            s8, e8 = m.span(8)
            n = text.count("}", s8, e8)
            if n > bd:
                pos = s8 + bd + 1
                if text.find("/", s8, e8) >= 0:
                    pos = s8
                    for _ in range(bd + 1):
                        pos = text.find("}", pos, e8) + 1
                amb += text.count("/", s8, pos)
                bd = tstack.pop()
                k = 4
            else:
                bd -= n
                if text[e8 - 1] != "/":
                    prev = _AMB_OP
                elif flip:
                    amb += 1
                    prev = _OP
                else:
                    amb += 1
                    pos = _JS_RX_LIT(text, e8 - 1).end()
                    prev = _VAL
        elif k == 10:
            prev = _OP
        if k == 4:
            done = False
            while budget >= 0:
                budget -= 1
                t = _JS_TPL_STEP(text, pos)
                pos = t.end()
                if t.lastindex == 2:
                    tstack.append(bd)
                    bd = 0
                    prev = _OP
                    if not text.startswith("`", pos):
                        break
                    pos += 1  # "${`": a nested template literal opens right away
                elif t.lastindex == 1:
                    prev = _VAL
                    if not (tstack and bd == 0 and text.startswith("}", pos)):
                        break
                    pos += 1  # "`}": the enclosing ${...} expression closes right away
                    bd = tstack.pop()
                else:
                    done = True
                    break
            if done:
                break
        lce = pos
    if not out:
        return text, amb
    out.append(text[keep:])
    return "".join(out), amb


def strip_comments(text):
    """Replace every JS comment with one space (see _js_strip; linear time, default ambiguity reading)."""
    return _js_strip(text)[0]


def js_scan(text):
    """(comment-stripped views of JS text, refused).

    Views: the JS-aware scan, plus its flipped-ambiguity scan when the scan made an ambiguous "/" decision
    (after "}", ++/--, of/yield/await), plus the literal-unaware strip. Both scans agree up to the first
    ambiguous slash and one of them reads it right, so with at most one ambiguous slash one view follows the
    real parse. Refused (fail closed, no views are returned): either scan meets JS_AMB_LIMIT ambiguous slashes
    (the reading that is right at the first one also meets the second one) or needs more than JS_STEP_LIMIT
    loop steps, or a JS-aware view holds a labelled break/continue before a "/", or the text holds a "\\u{"
    escape anywhere (an ES6 code-point escape can sit inside an identifier: "\\u{61}1.", "\\u{61}return")."""
    if "\\u{" in text:
        return [], True
    s0, amb = _js_strip(text)
    if amb >= JS_AMB_LIMIT:
        return [], True
    out = [s0]
    if amb:
        s1, amb1 = _js_strip(text, True)
        if amb1 >= JS_AMB_LIMIT:
            return [], True
        out.append(s1)
    if any(_JS_LABEL_JUMP_RE.search(s) for s in out):
        return [], True
    out.append(strip_comments_naive(text))
    return out, False


def js_comment_views(text):
    """Comment-stripped views of JS text (see js_scan)."""
    return js_scan(text)[0]


def strip_comments_naive(text):
    """Literal-unaware comment strip (every // and /* opens a comment), used as an additional view."""
    return _NAIVE_COMMENT_RE.sub(" ", text)


def _squeeze(text):
    """text without white space / control characters (_WS_RE)."""
    return text.translate(_WS_TBL) if text.isascii() else _WS_RE.sub("", text)


def compact(text):
    return _squeeze(text).lower()


def _fold(text):
    return _FOLD_RE.sub("", text) if "+" in text else text


def _add(out, v):
    if v not in out:
        out.append(v)


class _Views(list):
    """A list of views; refused is True when the JS scan refused the text (see js_scan)."""
    refused = False


def _joined(s):
    return s.replace("\\\n", "") if "\\\n" in s else s


def case_views(text, dec=None, deep=True):
    """Case-preserving whitespace-compacted views of the raw and decoded text. With deep=True (the web
    bundle) the raw text is also comment-stripped ONCE (js_scan; JS escapes cannot open comments), and the raw
    text, every comment-stripped view and a literal-unaware comment strip of the decoded text each get a view
    with JS line continuations removed (after comment stripping: a backslash-newline never continues a
    comment), whitespace compacted and adjacent string literals folded ('a' + 'b' -> 'ab'), plus the decoded
    view of that view (compacted and folded again). The web bundle must be pure ASCII and free of \\u{...}
    escapes, so deep views of other text are refused (fail closed, see count_banned) and, like any refused
    text, only get the literal-unaware comment strip. deep=False is used for the Python/Markdown/JSON files,
    whose token tables are deliberately built by concatenation. Identical views are computed once."""
    d = decoded_view(text) if dec is None else dec
    out = _Views()
    c0 = _squeeze(text)
    _add(out, c0)
    if d != text:
        _add(out, _squeeze(d))
    if not deep:
        return out
    srcs = [text]
    if not text.isascii() or "\\u{" in text:
        out.refused = True
    elif _C_OPEN in text or SL2 in text or "<!--" in text or "-->" in text:
        stripped, out.refused = js_scan(text)
        srcs += stripped
    if out.refused:
        srcs.append(strip_comments_naive(text))
    elif d != text and (_C_OPEN in d or SL2 in d):
        srcs.append(strip_comments_naive(_joined(d)))
    for s in srcs:
        j = _joined(s)
        c = _fold(c0 if j is text else _squeeze(j))
        _add(out, c)
        # Decoded view of the compacted text (JS escapes hold no whitespace), compacted and folded again.
        if d != text and ("\\" in c or "&" in c):
            dc = decoded_view(c)
            if dc != c:
                _add(out, _fold(_squeeze(dc)))
    return out


def all_views(text, deep=True):
    """(plain lowercase views of raw and decoded text, lowercase compacted views, case-preserving compacted
    views). A token without whitespace found in a plain view is always found in the matching compact view."""
    dec = decoded_view(text)
    plain = []
    for v in (text.lower(), dec.lower()):
        _add(plain, v)
    cv = case_views(text, dec, deep)
    low = []
    for v in cv:
        _add(low, v.lower())
    return plain, low, cv


def views(text, deep=True):
    """Lowercase whitespace-compacted views (raw, decoded and, if deep, folded/comment-stripped)."""
    return all_views(text, deep)[1]


def _trie_re(words):
    """One regex matching exactly the given literal words, as a character trie (no nested quantifiers: each
    attempt reads at most the longest word, and positions whose character starts no word are skipped)."""
    trie = {}
    for w in words:
        node = trie
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}

    def build(node):
        alts = [re.escape(ch) + build(node[ch]) for ch in sorted(node) if ch]
        if not alts:
            return ""
        body = "(?:" + "|".join(alts) + ")"
        return body + "?" if "" in node else body

    return re.compile(build(trie))


_TOKEN_RES = {}


def _token_res(tokens):
    """(regex for the tokens holding white space or None, regex for the others or None), cached."""
    hit = _TOKEN_RES.get(tokens)
    if hit is None:
        ws = tuple(t for t in tokens if _WS_RE.search(t))
        other = tuple(t for t in tokens if not _WS_RE.search(t))
        hit = _TOKEN_RES[tokens] = (_trie_re(ws) if ws else None, _trie_re(other) if other else None)
    return hit


def count_tokens(text, tokens, case_tokens=(), deep=True, refusal=False):
    """Token hits on every view (tokens holding white space on the plain views, the others on the compacted
    views; non-overlapping leftmost hits of all tokens at once, so the result is 0 exactly when no token occurs
    in any view); with refusal=True plus one when the deep views were refused (case_views)."""
    plain, low, cv = all_views(text, deep)
    rx_ws, rx_other = _token_res(tuple(tokens))
    n = 0
    for rx, vs in ((rx_ws, plain), (rx_other, low)):
        if rx is not None:
            n += sum(len(rx.findall(v)) for v in vs)
    return n + sum(v.count(tok) for v in cv for tok in case_tokens) + (1 if refusal and cv.refused else 0)


def count_external_urls(text, deep=True):
    return count_tokens(text, URL_TOKENS, deep=deep)


def count_banned(text):
    """Banned API/sink tokens on every view, plus one when the JS scan refused the text (js_scan)."""
    return count_tokens(text, BANNED_BUNDLE, BANNED_CASE, refusal=True)


def count_privacy(text, deep=True):
    """Emails, home paths, commercial identity and secret-looking tokens."""
    n = count_tokens(text, HOME_TOKENS + DENY_IDENTITY + SECRETS, deep=deep)
    n += len(_EMAIL_RE.findall(text)) + len(_EMAIL_RE.findall(decoded_view(text)))
    return n


_ID_INDEX = {}
_START_BUDGET = 64


def _id_index(ids, lengths):
    """(min length, frozenset of every ID's min-length prefix), cached per (ids object, size, lengths)."""
    key = id(ids)
    hit = _ID_INDEX.get(key)
    if hit is not None and hit[0] is ids and hit[1] == len(ids) and hit[2] == tuple(lengths):
        return hit[3], hit[4]
    m = min(lengths)
    pref = frozenset(i[:m] for i in ids if len(i) >= m)
    _ID_INDEX.clear()
    _ID_INDEX[key] = (ids, len(ids), tuple(lengths), m, pref)
    return m, pref


def _common_affix(a, b):
    """(common prefix length, common suffix length) of a and b by binary search on C-level slice compares."""
    n = min(len(a), len(b))
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid - 1
    p = lo
    lo, hi = 0, n - p
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[len(a) - mid:] == b[len(b) - mid:]:
            lo = mid
        else:
            hi = mid - 1
    return p, lo


def _run_hits(run, ids, lengths, m, pref):
    """Distinct training IDs that occur in one alphanumeric run. One C-level pass slices the min-length
    windows and marks those in the prefix index, which yields both the candidate windows and their start
    positions (no repeated run.find() scans). Longer IDs are then checked only at those starts: a short Python
    loop for at most _START_BUDGET starts, one more C-level pass over just those starts otherwise, or a single
    pass over every longer window when most positions are candidates (highly repetitive input). Prefix floods
    and repetitive input therefore stay linear in the run length."""
    size = len(run)
    if size < m:
        return 0
    if size == m:
        return 1 if run in ids else 0
    get = run.__getitem__
    ws = list(map(get, map(slice, range(size - m + 1), range(m, size + 1))))
    mask = list(map(pref.__contains__, ws))
    cand = set(compress(ws, mask))
    if not cand:
        return 0
    found = cand & ids
    pos = None
    for n in lengths:
        if not m < n <= size:
            continue
        if pos is None:
            pos = list(compress(range(size - m + 1), mask))
        pn = pos[:bisect_right(pos, size - n)]
        if len(pn) <= _START_BUDGET:
            found.update(w for w in (run[st:st + n] for st in pn) if w in ids)
        elif 4 * len(pn) > size:
            found |= ids.intersection(map(get, map(slice, range(size - n + 1), range(n, size + 1))))
        else:
            found |= ids.intersection(map(get, map(slice, pn, map(n.__add__, pn))))
    return len(found)


def id_hits(text, ids, lengths):
    """Number of training IDs found as substrings (case-insensitive) of raw or decoded alphanumeric runs.

    The decoded view is only scanned where it differs from the raw view (plus a window margin): a window
    inside the common prefix or suffix is a substring of a raw alphanumeric run and was already checked.
    """
    lengths = sorted(set(lengths))
    if not ids or not lengths:
        return 0
    m, pref = _id_index(ids, lengths)
    raw = text.lower()
    dec = decoded_view(text).lower()
    parts = [raw]
    if dec != raw:
        p, s = _common_affix(raw, dec)
        margin = max(lengths) - 1
        lo = max(0, p - margin)
        hi = min(len(dec), max(p, len(dec) - s) + margin)
        parts.append(dec[lo:hi])
    hits = 0
    seen = set()
    for v in parts:
        for run in _RUN_RE.findall(v):
            if run not in seen:
                seen.add(run)
                hits += _run_hits(run, ids, lengths, m, pref)
    return hits


def load_train_ids(path):
    if not path:
        raise Refuse("train csv empty path")
    p = Path(os.path.abspath(str(path)))
    raw = read_regular(p.name, base=p.parent, max_bytes=MAX_TRAIN_READ)
    if not raw or b"\x00" in raw:
        raise Refuse("train csv empty or NUL")
    try:
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    except (UnicodeDecodeError, csv.Error):
        raise Refuse("train csv invalid")
    if len(rows) < 2:
        raise Refuse("train csv header only")
    head = rows[0]
    if len(set(head)) != len(head) or "PetID" not in head or "RescuerID" not in head:
        raise Refuse("train csv columns")
    ip, ir = head.index("PetID"), head.index("RescuerID")
    ids = set()
    for r in rows[1:]:
        for i in (ip, ir):
            if i < len(r) and r[i].strip():
                ids.add(r[i].strip().lower())
    return ids


def extract_json_block(js, name):
    b, e = "/*" + name + "-BEGIN*/", "/*" + name + "-END*/"
    if js.count(b) != 1 or js.count(e) != 1:
        raise ValueError("marker")
    i, j = js.index(b) + len(b), js.index(e)
    if j <= i:
        raise ValueError("marker order")
    return strict_json(js[i:j])


def check_i18n(d, html):
    errs = []
    if not isinstance(d, dict) or tuple(sorted(d)) != tuple(sorted(LOCALES)):
        return ["locales"]
    keys = set(d["en"])
    for loc in LOCALES:
        if not isinstance(d[loc], dict) or set(d[loc]) != keys:
            errs.append("keys_" + loc)
            continue
        for k, v in d[loc].items():
            if not isinstance(v, str) or not v.strip() or "<" in v or ">" in v:
                errs.append("value_%s_%s" % (loc, k))
            elif sorted(_PH_RE.findall(v)) != sorted(_PH_RE.findall(d["en"][k])):
                errs.append("placeholder_%s_%s" % (loc, k))
    if errs:
        return errs
    cjk = sum(1 for v in d["zh"].values() if any("\u3000" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef"
                                                 for ch in v))
    if cjk < len(keys) - 2:
        errs.append("zh_not_cjk")
    if sum(1 for k in keys if d["ms"][k] != d["en"][k]) < len(keys) - 4:
        errs.append("ms_not_translated")
    for k in _I18N_ATTR_RE.findall(html):
        if k not in keys:
            errs.append("missing_key_" + k)
    return errs


def check_badges(badges, i18n_keys):
    if not isinstance(badges, dict) or tuple(sorted(badges)) != BADGE_KEYS:
        return False
    for b in badges.values():
        if not isinstance(b, dict) or set(b) != {"accent", "bg", "head", "label", "sub"}:
            return False
        if not all(isinstance(b[k], str) and _COLOR_RE.fullmatch(b[k]) for k in ("accent", "bg")):
            return False
        if not all(b[k] in i18n_keys for k in ("head", "label", "sub")):
            return False
    return True


def check_html(html):
    errs = []
    low = html.lower()
    lviews = views(html)
    if html.count(CSP_TAG) != 1 or any(v.count("content-security-policy") != 1 for v in lviews):
        errs.append("csp")
    elif any(html.count(tag) != 1 for tag in (LINK_TAG, SCRIPT_TAG, "</head>")):
        errs.append("csp_order")
    elif not (html.index(CSP_TAG) < html.index(LINK_TAG) < html.index(SCRIPT_TAG) < html.index("</head>")):
        errs.append("csp_order")
    if any(v.count("http-equiv") != 1 for v in lviews):
        errs.append("http_equiv")
    if html.count(LINK_TAG) != 1 or html.count(SCRIPT_TAG) != 1:
        errs.append("assets")
    if low.count("<script") != 1 or low.count("<link") != 1:
        errs.append("asset_count")
    if len(_ATTR_URL_RE.findall(html)) != 2:
        errs.append("url_attrs")
    if _HANDLER_RE.search(html) or _STYLE_ATTR_RE.search(html) or "<!--" in html:
        errs.append("inline")
    if html.count("<!") != 1 or not html.startswith("<!DOCTYPE html>") or "<?" in html:
        errs.append("bogus_markup")
    if "\\" in html:
        errs.append("backslash")
    if any(v.count(tok) != 1 for v in lviews for tok in DATA_BLOB):
        errs.append("data_blob_outside_csp")
    for m in _TAG_RE.finditer(html):
        if m.group(2).lower() not in ALLOWED_TAGS:
            errs.append("tag_" + m.group(2).lower())
    if not html.startswith("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"):
        errs.append("prologue")
    if not html.endswith("</body>\n</html>\n"):
        errs.append("epilogue")
    return errs


def scan_css_js(css, js):
    """Errors for the style sheet and the script: CSS escapes, url()/@import and data:/blob: on every view."""
    errs = []
    if "\\" in css:
        errs.append("css_backslash")
    cviews = views(css)
    if any(tok in v for v in cviews for tok in ("ur" + "l(", "@" + "import")):
        errs.append("css_url_or_import")
    if any(tok in v for v in cviews + views(js) for tok in DATA_BLOB):
        errs.append("data_blob_scheme")
    return errs


def manifest_text(files):
    m = {"files": {n: {"bytes": len(files[n]), "sha256": sha256_bytes(files[n])} for n in BUNDLE_FILES},
         "identity": IDENTITY, "kit": KIT, "version": VERSION}
    return json.dumps(m, indent=2, sort_keys=True) + "\n"


def _load_ablation():
    spec = importlib.util.spec_from_file_location("v54_groupcv_ablation_chk", str(COMP / "scripts" /
                                                                                "v54_groupcv_ablation.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_check(train_csv=None):
    checks = {}
    entries = list_bundle()
    checks["bundle_file_set"] = entries == sorted(BUNDLE_FILES + ("MANIFEST.json",))
    added = {rel: read_regular(rel) for rel in ADDED}
    checks["ascii_lf_no_tab_single_trailing_lf"] = all(text_hygiene(b) for b in added.values())
    texts = {rel: b.decode("ascii", "replace") for rel, b in added.items()}
    files = {n: added[BUNDLE_REL + "/" + n] for n in BUNDLE_FILES}
    man_raw = added[BUNDLE_REL + "/MANIFEST.json"]
    checks["manifest_pinned"] = sha256_bytes(man_raw) == MANIFEST_SHA256
    try:
        man = strict_json(man_raw.decode("ascii"))
        checks["manifest_parity"] = (man_raw.decode("ascii") == manifest_text(files) and man.get("identity") ==
                                     IDENTITY and set(man) == {"files", "identity", "kit", "version"})
    except ValueError:
        checks["manifest_parity"] = False
    html, css, js = (texts[BUNDLE_REL + "/" + n] for n in BUNDLE_FILES)
    html_errs = check_html(html)
    checks["html_csp_structure"] = not html_errs
    is_web = {rel: rel.startswith(BUNDLE_REL + "/") for rel in texts}
    checks["external_urls_zero"] = sum(count_external_urls(t, is_web[r]) for r, t in texts.items()) == 0
    checks["bundle_banned_api_zero"] = sum(count_banned(texts[BUNDLE_REL + "/" + n]) for n in
                                           BUNDLE_FILES + ("MANIFEST.json",)) == 0
    css_js_errs = scan_css_js(css, js)
    checks["css_js_no_data_blob_scheme"] = "data_blob_scheme" not in css_js_errs
    checks["css_no_url_or_import"] = not ({"css_url_or_import", "css_backslash"} & set(css_js_errs))
    checks["privacy_leaks_zero"] = sum(count_privacy(t, is_web[r]) for r, t in texts.items()) == 0
    i18n_errs = ["i18n_parse"]
    try:
        i18n = extract_json_block(js, "I18N")
        i18n_errs = check_i18n(i18n, html)
        checks["presets_exact"] = extract_json_block(js, "PRESETS") == PRESETS
        checks["badges_exact"] = check_badges(extract_json_block(js, "BADGES"), set(i18n.get("en", {})))
    except (ValueError, AttributeError):
        checks["presets_exact"] = False
        checks["badges_exact"] = False
    checks["trilingual_i18n"] = not i18n_errs
    low = compact(js)
    checks["canvas_crop_retouch_tokens"] = all(tok.replace(" ", "") in low for tok in CANVAS_TOKENS)
    checks["single_blob_image_src"] = low.count(".src=") == 1 and "img.src=url" in low
    frozen_ok = True
    for rel, pin in sorted(FROZEN.items()):
        try:
            frozen_ok = frozen_ok and sha256_bytes(read_regular(rel)) == pin
        except Refuse:
            frozen_ok = False
    checks["frozen_files_unchanged"] = frozen_ok
    try:
        abl = _load_ablation()
        rep = abl.check_report(abl.load_report(str(COMP / REPORT_REL)))
        checks["groupcv_report"] = bool(rep["ok"])
        verdict = rep["verdict"]
    except (OSError, ValueError, KeyError, AttributeError):
        checks["groupcv_report"] = False
        verdict = None
    out = {"added_files": len(ADDED), "checks": checks, "html_errors": html_errs, "i18n_errors": i18n_errs,
           "groupcv_verdict": verdict, "kit": KIT, "version": VERSION,
           "bytes": {rel: len(b) for rel, b in added.items()},
           "sha256": {rel: sha256_bytes(b) for rel, b in added.items()}}
    if train_csv is not None:
        ids = load_train_ids(train_csv)
        lengths = sorted({len(i) for i in ids})
        hits = sum(id_hits(t, ids, lengths) for t in texts.values())
        out["train_ids_checked"] = len(ids)
        out["train_id_hits"] = hits
        checks["train_id_leaks_zero"] = hits == 0
    ok = all(checks.values())
    out["status"] = "V54_POSTER_GO" if ok else "V54_POSTER_NO_GO"
    return ok, out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["manifest"]:
        try:
            files = {n: read_regular(BUNDLE_REL + "/" + n) for n in BUNDLE_FILES}
        except Refuse as exc:
            sys.stderr.write("refused: %s\n" % exc)
            return 2
        sys.stdout.write(manifest_text(files))
        return 0
    if not argv or argv[0] != "check" or len(argv) not in (1, 3) or (len(argv) == 3 and argv[1] != "--train-csv"):
        sys.stderr.write("usage: v54_poster_verify.py check [--train-csv P] | manifest\n")
        return 2
    train = argv[2] if len(argv) == 3 else None
    if train is not None and not train:
        sys.stderr.write("refused: empty --train-csv\n")
        return 2
    try:
        ok, out = run_check(train)
    except Refuse as exc:
        sys.stderr.write("refused: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
