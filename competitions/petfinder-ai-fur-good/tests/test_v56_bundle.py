"""Unit tests for scripts/v56_verify.py (PetFinder v5.6 K1-K2). Stdlib unittest only; no assert statements.

The verifier is executed from its file as a private module (the same way it loads the pinned v5.5 gate). Every
gate is exercised on the real tree and on in-memory mutations: timer injection, CSP drift, budget overrun,
model slice tamper, overflow-x: hidden, a 360px width, a missing i18n key, allowlist drift and a train-ID leak.
Delta1Tests replays every proof of concept of the Round-0 blind review (I-1..I-4, N-2, N-3); Delta2Tests replays
every proof of concept of the Delta-1 blind review (D1-I-1..D1-I-4, D1-N-1, D1-N-2); Delta3Tests replays every
proof of concept of the Delta-2 blind review (D2-I-1..D2-I-4, D2-N-1, D2-N-2); Delta4Tests and Delta5Tests replay
those of the Delta-3 and Delta-4 blind reviews (D3-I-1..D3-I-3, D3-N-1/2; D4-I-1..D4-I-3, D4-N-2).
Train IDs are synthetic ('qz' prefix, never hex), so no real ID appears here. Temporary files go under the real
path of the system temporary directory and are removed by the tests.
"""

import ast
import contextlib
import gc
import io
import os
import tempfile
import time
import types
import unittest
from pathlib import Path

COMP = Path(__file__).resolve().parent.parent
VERIFY = COMP / "scripts" / "v56_verify.py"
LIMIT_S = 0.025


def _load():
    mod = types.ModuleType("v56_verify_under_test")
    mod.__file__ = str(VERIFY)
    exec(compile(VERIFY.read_bytes(), str(VERIFY), "exec"), mod.__dict__)
    mod.v55()
    return mod


W = _load()
V = W.V
M = W.M
SYN = {"qz%07d" % i for i in range(1, 400)} | {"qzR%029d" % i for i in range(1, 400)}
NEW = W.read_new()
_PATHS, BASE, BASE_OK = W.read_base()
WEB = {n: NEW[W.BUNDLE_REL + "/" + n] for n in W.WEB_FILES}
TXT = {n: b.decode("utf-8") for n, b in WEB.items()}
JS = {n: TXT[n] for n in W.JS_SCANNED}
V55_HTML = BASE[V.COMP_PREFIX + W.V55_INDEX_REL].decode("utf-8")
EXPECTED = sorted({p[len(V.COMP_PREFIX):] for p in _PATHS if p.startswith(V.COMP_PREFIX)} | set(W.NEW_FILES))


def tmpdir():
    return tempfile.TemporaryDirectory(prefix="i679.", dir=os.path.realpath(tempfile.gettempdir()))


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = W.main(argv)
    return rc, out.getvalue(), err.getvalue()


def write_csv(d, ids):
    p = os.path.join(d, "train.csv")
    with open(p, "w", encoding="ascii", newline="") as fh:
        fh.write("PetID,RescuerID,Name\n")
        for i, x in enumerate(sorted(ids)):
            fh.write("%s,%s,n\n" % (x, "qzR%029d" % (i % 399 + 1)))
    return p


def mutated(rel, old, new):
    out = dict(NEW)
    text = out[rel].decode("utf-8")
    if old not in text:
        raise ValueError("fixture anchor missing: " + old)
    out[rel] = text.replace(old, new, 1).encode("utf-8")
    return out


def js_with(name, old, new):
    d = dict(JS)
    if old not in d[name]:
        raise ValueError("fixture anchor missing: " + old)
    d[name] = d[name].replace(old, new, 1)
    return d


def evaluate(new=None, base=None, ids=None, walked=EXPECTED):
    return W.evaluate(NEW if new is None else new, BASE if base is None else base, SYN if ids is None else ids,
                      walked, ())


class RealTreeTests(unittest.TestCase):
    def test_base_read_complete(self):
        self.assertTrue(BASE_OK)
        self.assertEqual(len(BASE), W.BASE_COUNT)

    def test_evaluate_go(self):
        ok, out = evaluate()
        self.assertTrue(ok, out["gates"])
        self.assertEqual(out["status"], "V56_GO")

    def test_main_check_go_with_csv(self):
        with tmpdir() as d:
            rc, out, err = run_main(["check", "--train-csv", write_csv(d, SYN)])
        self.assertEqual((rc, err), (0, ""))
        self.assertIn('"status": "V56_GO"', out)
        self.assertIn('"train_id_hits_case_sensitive": 0', out)

    def test_manifest_command_matches_file(self):
        rc, out, err = run_main(["manifest"])
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.encode("ascii"), NEW[W.MANIFEST_REL])

    def test_manifest_sorted_and_small(self):
        doc = M.strict_json(NEW[W.MANIFEST_REL].decode("ascii"))
        self.assertEqual(sorted(doc["files"]), sorted(W.WEB_FILES))
        self.assertLessEqual(len(NEW[W.MANIFEST_REL]), 1024)

    def test_file_set_extra_file_fails(self):
        ok, out = evaluate(walked=sorted(EXPECTED + ["web/v56/extra.js"]))
        self.assertFalse(out["gates"]["G1_file_set_and_base"])

    def test_base_tamper_fails(self):
        base = dict(BASE)
        key = V.COMP_PREFIX + W.V55_REL
        base[key] = base[key] + b"\n"
        ok, out = evaluate(base=base)
        self.assertFalse(out["gates"]["G1_file_set_and_base"])

    def test_manifest_drift_fails(self):
        ok, out = evaluate(new=mutated(W.BUNDLE_REL + "/app.css", "#f6f4ef", "#f6f4ee"))
        self.assertFalse(out["gates"]["G3_manifest"])


class BudgetTests(unittest.TestCase):
    def test_real_budgets(self):
        first, full, errs = W.check_budget(WEB)
        self.assertEqual(errs, [])
        self.assertLessEqual(first, 65536)
        self.assertLessEqual(full, 327680)

    def test_first_load_overrun(self):
        web = dict(WEB, **{"core.js": b"x" * 60000})
        errs = W.check_budget(web)[2]
        self.assertIn("first_load", errs)
        self.assertIn("cap_core.js", errs)

    def test_full_overrun(self):
        web = dict(WEB, **{"triage.js": b"x" * 40000})
        errs = W.check_budget(web)[2]
        self.assertIn("full_load", errs)

    def test_index_cap_boundary(self):
        self.assertNotIn("cap_index.html", W.check_budget(dict(WEB, **{"index.html": b"x" * 8192}))[2])
        self.assertIn("cap_index.html", W.check_budget(dict(WEB, **{"index.html": b"x" * 8193}))[2])

    def test_model_exact(self):
        weights = BASE[V.COMP_PREFIX + W.WEIGHTS_REL]
        self.assertEqual(len(WEB["model_v51.js"]), 249117)
        self.assertEqual(W.check_model(WEB["model_v51.js"], weights), [])

    def test_model_slice_tamper(self):
        weights = BASE[V.COMP_PREFIX + W.WEIGHTS_REL]
        m = bytearray(WEB["model_v51.js"])
        i = m.index(b"0", 5000)
        m[i] = ord("1")
        self.assertIn("model_slice", W.check_model(bytes(m), weights))

    def test_model_wrapper_tamper(self):
        weights = BASE[V.COMP_PREFIX + W.WEIGHTS_REL]
        bad = WEB["model_v51.js"].replace(b"V56_MODEL=", b"V56_MODEX=", 1)
        self.assertIn("model_wrapper", W.check_model(bad, weights))
        self.assertIn("model_bytes", W.check_model(WEB["model_v51.js"] + b"\n", weights))

    def test_model_token_pins(self):
        self.assertEqual(W.model_token_counts(TXT["model_v51.js"]), W.MODEL_TOKEN_PINS)


class HtmlCssTests(unittest.TestCase):
    def test_html_real(self):
        self.assertEqual(W.check_html(TXT["index.html"], V55_HTML), [])

    def test_csp_drift(self):
        html = TXT["index.html"].replace("connect-src 'none'", "connect-src 'self'", 1)
        self.assertIn("csp_line", W.check_html(html, V55_HTML))

    def test_extra_script_on_first_load(self):
        html = TXT["index.html"].replace("</head>", '<script src="triage.js" defer></script>\n</head>', 1)
        errs = W.check_html(html, V55_HTML)
        self.assertIn("first_load_assets", errs)
        self.assertIn("lazy_in_html_triage.js", errs)

    def test_noscript_and_ids_required(self):
        html = TXT["index.html"].replace("<noscript>", "<div>", 1).replace(' id="typed-go"', "", 1)
        errs = W.check_html(html, V55_HTML)
        self.assertIn("noscript", errs)
        self.assertIn("missing_id_typed-go", errs)

    def test_inline_and_tags(self):
        html = TXT["index.html"].replace("<main>", '<main onclick="x()"><iframe></iframe>', 1)
        errs = W.check_html(html, V55_HTML)
        self.assertIn("inline", errs)
        self.assertIn("tag_iframe", errs)

    def test_css_real(self):
        self.assertEqual(W.check_css(TXT["app.css"]), ([], []))

    def test_css_44px_missing(self):
        css = TXT["app.css"].replace("min-height: 44px;", "min-height: 40px;", 1)
        self.assertTrue(any(e.startswith("rule_button") for e in W.check_css(css)[0]))

    def test_css_width_360px(self):
        errs, wide = W.check_css(TXT["app.css"].replace(".panel {", ".panel {\n  width: 360px;", 1))
        self.assertIn("width_over_limit", errs)
        self.assertEqual(wide, ["width:360px"])

    def test_css_min_width_and_max_width(self):
        self.assertIn("width_over_limit", W.check_css(TXT["app.css"] + ".x {\n  min-width: 337px;\n}\n")[0])
        self.assertEqual(W.check_css(TXT["app.css"].replace("body {", "body {\n  max-width: 1200px;", 1))[1], [])

    def test_css_overflow_x_hidden(self):
        css = TXT["app.css"].replace("body {", "body {\n  overflow-x: hidden;", 1)
        self.assertIn("overflow_hidden", W.check_css(css)[0])

    def test_css_media_rule_required(self):
        css = TXT["app.css"].replace("max-width: 400px", "max-width: 600px", 1)
        self.assertIn("media_rule", W.check_css(css)[0])
        self.assertIn("media_rule", W.check_css(TXT["app.css"] + "@" + "font-face {\n}\n")[0])


class SinkTests(unittest.TestCase):
    def hits(self, text):
        return (M.count_tokens(text, W.TIMER_TOKENS) + V.timer_sink_hits(text) +
                M.count_tokens(text, V.SINK_TOKENS, M.BANNED_CASE) + M.count_banned(text))

    def test_real_files_zero(self):
        for n in ("index.html", "app.css") + W.JS_SCANNED:
            with self.subTest(n=n):
                self.assertEqual(self.hits(TXT[n]), 0)
                self.assertEqual(M.count_tokens(TXT[n], V.NETWORK_TOKENS), 0)

    def test_timer_injection_forms(self):
        st, si = "set" + "Timeout", "set" + "Interval"
        forms = (st + "(function () {}, 0);", "self[" + '"set" + "Timeout"' + "](f, 1);", si + "(f, 9);",
                 "request" + "IdleCallback(f);", "var q = " + st + "; q(f);", "Reflect.apply(" + st + ", self, [f]);",
                 "(function (s) { s(f); })(" + st + ");", st + ".call(self, f);", "set" + "Immediate(f);",
                 "request" + "AnimationFrame(f);")
        for f in forms:
            with self.subTest(form=f):
                core = TXT["core.js"].replace("function own(", f + "\n  function own(", 1)
                self.assertGreater(self.hits(core), 0)

    def test_network_storage_injection(self):
        forms = ("fe" + "tch(u);", "new XMLHttp" + "Request();", "new Web" + "Socket(u);", "new Event" + "Source(u);",
                 "navigator.send" + "Beacon(u);", "new RTCPeer" + "Connection();", "new Wor" + "ker(u);",
                 "local" + "Storage.x = 1;", "session" + "Storage.x = 1;", "indexed" + "DB.open(u);",
                 "cach" + "es.keys();", "document.coo" + "kie = u;", "history.push" + "State(u);")
        toks = V.NETWORK_TOKENS + W.EXTRA_NET_TOKENS
        for f in forms:
            with self.subTest(form=f):
                core = TXT["core.js"].replace("function own(", f + "\n  function own(", 1)
                self.assertGreater(M.count_tokens(core, toks) + M.count_banned(core), 0)

    def test_html_and_eval_sinks(self):
        forms = ("el.inner" + "HTML = u;", "el.outer" + "HTML = u;", "el.insertAdjacent" + "HTML(u);",
                 "document.wri" + "te(u);", "ev" + "al(u);", "new Func" + "tion(u);")
        for f in forms:
            with self.subTest(form=f):
                core = TXT["core.js"].replace("function own(", f + "\n  function own(", 1)
                self.assertGreater(self.hits(core), 0)

    def test_external_url_injection(self):
        core = TXT["core.js"].replace("function own(", 'var u = "ht' + 'tps:' + '/' + '/x.example";\n function own(', 1)
        self.assertGreater(M.count_external_urls(core) + V.host_hits(core, True), 0)


class LazyAndHandoffTests(unittest.TestCase):
    def test_lazy_real(self):
        self.assertEqual(W.check_lazy(JS), [])

    def test_allowlist_drift(self):
        d = js_with("core.js", '"triage.js"]/*LAZY-END*/', '"triage.js", "x.js"]/*LAZY-END*/')
        self.assertIn("allowlist", W.check_lazy(d))

    def test_second_script_creation(self):
        d = js_with("triage.js", "var model = null;", 'var model = document.createElement("script");')
        self.assertIn("script_in_triage.js", W.check_lazy(d))

    def test_extra_src_assignment(self):
        d = js_with("core.js", "s.src = name;", "s.src = name;\n    img2.src = name;")
        self.assertIn("src_assignments", W.check_lazy(d))

    def test_loader_guard_removed(self):
        d = js_with("core.js", "if (LAZY.indexOf(name) < 0) {", "if (false) {")
        self.assertIn("loader_guard", W.check_lazy(d))

    def test_handoff_real(self):
        req, total, errs = W.check_steps(JS, TXT["index.html"])
        self.assertEqual((req, total, errs), (3, 3, []))
        self.assertEqual(W.check_state(JS), [])

    def test_handoff_too_many_steps(self):
        extra = ('{"control": "pet-name", "event": "input", "kind": "id", "required": true}, '
                 '{"control": "shelter", "event": "input", "kind": "id", "required": true}, ')
        d = js_with("core.js", '/*STEPS-BEGIN*/[', '/*STEPS-BEGIN*/[' + extra)
        errs = W.check_steps(d, TXT["index.html"])[2]
        self.assertIn("required_steps", errs)

    def test_handoff_unwired(self):
        d = js_with("core.js", '$("dl-poster").addEventListener("click"', '$("dl-poster").addEventListener("dblclick"')
        self.assertIn("unwired_dl-poster", W.check_steps(d, TXT["index.html"])[2])

    def test_listing_id_drift(self):
        d = js_with("triage.js", '"sim_id": "SIM-0003"', '"sim_id": "SIM-0099"')
        self.assertIn("listings_ids", W.check_steps(d, TXT["index.html"])[2])

    def test_pagehide_revoke_required(self):
        d = js_with("core.js", 'self.addEventListener("pagehide", revokePending);', "")
        self.assertTrue(any(e.startswith("blob_") for e in W.check_state(d)))


class I18nTests(unittest.TestCase):
    def test_i18n_real(self):
        self.assertEqual(W.check_i18n(JS, TXT["index.html"]), [])

    def test_missing_key_one_locale(self):
        d = js_with("core.js", '"typed_go": "Guna senarai yang ditaip",\n', "")
        self.assertIn("keys_ms", W.check_i18n(d, TXT["index.html"]))

    def test_new_key_missing_everywhere(self):
        d = dict(JS)
        for frag in ('"to_poster": "Make poster",\n', '"to_poster": "Buat poster",\n',
                     '"to_poster": "\\u5236\\u4f5c\\u6d77\\u62a5",\n'):
            d["core.js"] = d["core.js"].replace("    " + frag, "", 1)
        errs = W.check_i18n(d, TXT["index.html"])
        self.assertIn("key_en_to_poster", errs)

    def test_review_flag_required(self):
        d = js_with("core.js", '"review_status": "NEEDS_NATIVE_REVIEW: teks', '"review_status": "Disemak: teks')
        self.assertIn("review_flag_ms", W.check_i18n(d, TXT["index.html"]))

    def test_no_native_review_claim(self):
        d = js_with("core.js", '"nav_poster": "Poster",', '"nav_poster": "Poster, reviewed by a volunteer",')
        self.assertTrue(any(e.startswith("claim_en") for e in W.check_i18n(d, TXT["index.html"])))

    def test_lang_codes(self):
        d = js_with("core.js", 'zh: "zh-Hans"', 'zh: "zh"')
        self.assertTrue(any(e.startswith("i18n_code") for e in W.check_i18n(d, TXT["index.html"])))

    def test_untranslated_fallback(self):
        d = js_with("core.js", '+ " [untranslated]";', ";")
        self.assertTrue(any(e.startswith("i18n_code") for e in W.check_i18n(d, TXT["index.html"])))


class HonestyLeakTests(unittest.TestCase):
    def test_extras_real(self):
        self.assertEqual(W.check_extras(JS), [])

    def test_stopwatch_clock_only_on_clicks(self):
        d = js_with("extras.js", "watch.t0 = performance.now();", "watch.t0 = Date.now();")
        self.assertIn("stopwatch_clicks", W.check_extras(d))

    def test_showcase_label(self):
        d = js_with("extras.js", '{"label": "[simulated]", "posters": 3', '{"label": "real", "posters": 3')
        self.assertIn("showcase", W.check_extras(d))

    def test_doc_labels(self):
        doc = NEW[W.DOC_REL].decode("ascii")
        self.assertEqual(W.check_doc(doc), [])
        self.assertIn("doc_NOT_YET_RUN", W.check_doc(doc.replace("NOT_YET_RUN", "pending")))

    def test_money_without_label(self):
        doc = NEW[W.DOC_REL].decode("ascii") + "Each poster earns " + "US" + "D 50.\n"
        self.assertGreater(V.money_unlabelled(doc), 0)

    def test_train_id_leak_cs_and_ci(self):
        leak = sorted(SYN)[7]
        for word in (leak, leak.upper()):
            with self.subTest(word=word):
                new = mutated(W.DOC_REL, "Pure academic track.", "Pure academic track. " + word)
                ok, out = evaluate(new=new)
                self.assertFalse(out["gates"]["G12_train_ids_zero"])

    def test_hygiene_and_columns(self):
        self.assertFalse(V.hygiene(b"a\r\n")[0])
        self.assertFalse(V.hygiene(b"a\tb\n")[0])
        self.assertFalse(V.hygiene("\u00e9\n".encode("utf-8"))[0])
        new = mutated(W.DOC_REL, "Pure academic track.", "Pure academic track. " + "y" * 130)
        ok, out = evaluate(new=new)
        self.assertIn(W.DOC_REL + ":max_col", out["checks"]["hygiene_errors"])


class RefusalTests(unittest.TestCase):
    def check_refused(self, argv):
        rc, out, err = run_main(argv)
        self.assertEqual(rc, 2, argv)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("REFUSED: ") and err.count("\n") == 1, err)

    def test_cli_shapes(self):
        for argv in ([], ["check"], ["check", "--train-csv"], ["check", "--train-csv", ""], ["bench", "--train-csv"],
                     ["bench", "--train-csv", " "], ["manifest", "x"], ["check", "--csv", "p"], ["verify"]):
            with self.subTest(argv=argv):
                self.check_refused(argv)

    def test_csv_refusals(self):
        with tmpdir() as d:
            empty = os.path.join(d, "empty.csv")
            head = os.path.join(d, "head.csv")
            nocol = os.path.join(d, "nocol.csv")
            with open(empty, "wb"):
                pass
            with open(head, "w", encoding="ascii") as fh:
                fh.write("PetID,RescuerID\n")
            with open(nocol, "w", encoding="ascii") as fh:
                fh.write("A,B\n1,2\n")
            link = os.path.join(d, "link.csv")
            os.symlink(head, link)
            for p in (empty, head, nocol, link, os.path.join(d, "missing.csv"), d):
                with self.subTest(p=os.path.basename(p)):
                    self.check_refused(["check", "--train-csv", p])


def web_mutated(name, old, new):
    """NEW with one web asset edited and MANIFEST.json regenerated, so only the targeted gate can fail."""
    out = mutated(W.BUNDLE_REL + "/" + name, old, new)
    web = {n: out[W.BUNDLE_REL + "/" + n] for n in W.WEB_FILES}
    out[W.MANIFEST_REL] = W.manifest_text(web).encode("ascii")
    return out


CSP_LINE = [ln for ln in TXT["index.html"].split("\n") if "Content-Security-Policy" in ln][0] + "\n"
RULE_44 = "button, select, input, [role=tab], .lang {\n  min-height: 44px;\n  min-width: 44px;\n}\n"
GUARD = "if (LAZY.indexOf(name) < 0) {\n      done(false);\n      return;\n    }"
CLICK = 'b.addEventListener("click", function (ev) {'


class Delta1Tests(unittest.TestCase):
    """Regressions for every R0 proof of concept (I-1..I-4) and the nits N-2/N-3."""

    def html_errs(self, html):
        return W.check_html(html, V55_HTML)

    # I-1: http-equiv, CSP position and case-insensitive CSP count.
    def test_i1_meta_refresh_reload_and_redirect(self):
        for meta in ('<meta http-equiv="refresh" content="1">', '<meta http-equiv="refresh" content="0;url=evil">',
                     '<meta HTTP-EQUIV="refresh" content="1">', '<meta http&#45;equiv="refresh" content="1">'):
            with self.subTest(meta=meta):
                html = TXT["index.html"].replace("<title", meta + "\n<title", 1)
                self.assertIn("http_equiv", self.html_errs(html))

    def test_i1_csp_in_body_or_after_script(self):
        base = TXT["index.html"].replace(CSP_LINE, "", 1)
        for html in (base.replace("<body>\n", "<body>\n" + CSP_LINE, 1),
                     base.replace("</script>\n", "</script>\n" + CSP_LINE, 1)):
            with self.subTest(at=html.index(CSP_LINE)):
                self.assertIn("csp_order", self.html_errs(html))

    def test_i1_duplicate_lowercase_csp(self):
        dup = '<meta http-equiv="content-security-policy" content="default-src \'none\'">\n'
        errs = self.html_errs(TXT["index.html"].replace("<title", dup + "<title", 1))
        self.assertIn("csp_line", errs)
        self.assertIn("http_equiv", errs)

    def test_i1_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("index.html", "<title", '<meta http-equiv="refresh" content="1">\n<title'))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G5_html_csp"])
        self.assertTrue(out["gates"]["G3_manifest"])

    # I-2: CSS comments, width forms and late touch-target overrides.
    def css_errs(self, css):
        return W.check_css(css)[0]

    def test_i2_commented_overflow(self):
        for decl in ("overflow-x: /*c*/ hidden;", "overflow: /*c*/ hidden;", "overflow-x: clip;",
                     "overflow: hidden auto;"):
            with self.subTest(decl=decl):
                errs = self.css_errs(TXT["app.css"].replace("body {", "body {\n  " + decl, 1))
                self.assertIn("overflow_hidden", errs)

    def test_i2_commented_out_44px_rule(self):
        errs = self.css_errs(TXT["app.css"].replace(RULE_44, "/* " + RULE_44 + "*/\n", 1))
        self.assertIn("css_comment", errs)
        self.assertTrue(any(e.startswith("rule_button") for e in errs), errs)

    def test_i2_any_comment_refused(self):
        self.assertIn("css_comment", self.css_errs("/* note */\n" + TXT["app.css"]))
        self.assertIn("css_comment", self.css_errs(TXT["app.css"] + "/* open\n"))
        self.assertEqual(W.strip_css_comments("a/*x*/b/*y"), ("a b ", 2, True))

    def test_i2_eof_touch_override(self):
        for rule in ("button { min-height: 12px; min-width: 12px; }", "button { min-width: 0; }",
                     ".lang { min-height: auto; }", "input { min-height: 2rem; }", "button { zoom: 0.2; }",
                     "button { transform: scale(0.2); }", "button { all: unset; }"):
            with self.subTest(rule=rule):
                errs = self.css_errs(TXT["app.css"] + rule + "\n")
                self.assertTrue({"touch_target_override", "css_forbidden_property"} & set(errs), errs)

    def test_i2_width_forms(self):
        decls = ("width:\n  500px;", "width:         500px;", "width: /*c*/ 500px;", "width: +500px;",
                 "min-width: 30rem;", "width: calc(400px + 0px);", "min-inline-size: 500px;", "inline-size: 3.37e2px;",
                 "width: calc(100px * 4);", "width: 200%;", "flex-basis: 400px;", "width: max-content;",
                 "margin: 0 500px;", "padding-left: 30rem;", "grid-template-columns: repeat(2, 400px);",
                 "width: 120vw;")
        for d in decls:
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)

    def test_i2_allowed_forms(self):
        for d in ("width: calc(100% - 10px);", "width: 336px;", "min-height: 48px;", "max-width: 1200px;",
                  "flex-basis: 50%;", "font-size: 1.2rem;", "border: 1px solid #400000;", "width: auto !important;"):
            with self.subTest(decl=d):
                self.assertEqual(W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n"), ([], []))

    def test_i2_braces_and_custom_properties(self):
        self.assertIn("css_braces", self.css_errs(TXT["app.css"] + ".a { .b { width: 1px; } }\n"))
        self.assertIn("css_braces", self.css_errs(TXT["app.css"] + ".a {\n"))
        self.assertIn("css_custom_property", self.css_errs(TXT["app.css"] + ".a { --w: 1px; width: var(--w); }\n"))

    def test_i2_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("app.css", "body {", "body {\n  overflow-x: /*c*/ hidden;"))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G6_css_360px_44px"])

    # I-3: lazy loader on stripped, folded and decoded views; LAZY frozen; lazy identifier pinned.
    def test_i3_commented_guard(self):
        errs = W.check_lazy(js_with("core.js", GUARD, "/* " + GUARD + " */"))
        self.assertIn("loader_guard", errs)
        self.assertIn("lazy_identifier", errs)

    def test_i3_lazy_push_and_alias(self):
        d = js_with("core.js", "Object.freeze(LAZY);", 'Object.freeze(LAZY);\n  LAZY.push("evil.js");')
        self.assertIn("lazy_identifier", W.check_lazy(d))
        d = js_with("core.js", "var LOCALES", 'var lfn = lazy;\n  lfn("evil.js", function () {});\n  var LOCALES')
        self.assertIn("lazy_identifier", W.check_lazy(d))
        d = js_with("core.js", "var LOCALES", "var lfn = \\u006cazy;\n  var LOCALES")
        self.assertIn("lazy_identifier", W.check_lazy(d))

    def test_i3_freeze_required(self):
        self.assertIn("lazy_identifier", W.check_lazy(js_with("core.js", "  Object.freeze(LAZY);\n", "")))

    def test_i3_src_bypass_forms(self):
        for new in ('s.setAttribute("src", name);', 's["src"] = name;', "(s).src = name;", "s[`src`] = name;",
                    's["s" + "rc"] = name;', 's["\\x73rc"] = name;'):
            with self.subTest(new=new):
                errs = W.check_lazy(js_with("core.js", "s.src = name;", new))
                self.assertTrue({"src_assignments", "core_dom_tokens", "loader_guard"} & set(errs), errs)

    def test_i3_other_attribute_routes(self):
        for name, extra in (("core.js", "Object.assign(s, {src: name});"),
                            ("core.js", 's.setAttribute(["s", "r", "c"].join(""), name);'),
                            ("core.js", "Element.prototype.setAttribute.call(s, k, name);"),
                            ("core.js", 'var d = document.implementation.createHTMLDocument("");'),
                            ("triage.js", 'b.setAttribute(["s", "r", "c"].join(""), u);'),
                            ("extras.js", "el.setAttribute(k, u);")):
            with self.subTest(name=name, extra=extra):
                anchor = {"core.js": "var LOCALES", "triage.js": "var model = null;", "extras.js": "var watch ="}[name]
                errs = W.check_lazy(js_with(name, anchor, extra + "\n  " + anchor))
                self.assertTrue({"core_dom_tokens", "script_in_" + name} & set(errs), errs)

    def test_i3_triage_concat_create_and_setattribute(self):
        d = js_with("triage.js", "var model = null;", 'var model = null;\n  var e = document["create" + "Element"]'
                    '("scr" + "ipt");\n  e.setAttribute("s" + "rc", "evil.js");')
        self.assertIn("script_in_triage.js", W.check_lazy(d))

    def test_i3_extras_hex_script_and_bracket_src(self):
        d = js_with("extras.js", "var watch =", 'var e = document["createElement"]("\\x73cript");\n'
                    '  e["s" + "rc"] = "evil.js";\n  var watch =')
        self.assertIn("script_in_extras.js", W.check_lazy(d))

    def test_i3_dynamic_tags_refused(self):
        for name, old, new in (("triage.js", 'document.createElement("li")', "document.createElement(tagName)"),
                               ("triage.js", "var model = null;", "var model = null; var ce = document.createElement;"),
                               ("extras.js", 'cell("h3", core.t(headKey))', "cell(headKey, core.t(headKey))"),
                               ("extras.js", 'document.createElement("div")', 'document.createElement("svg")')):
            with self.subTest(name=name, new=new):
                self.assertIn("script_in_" + name, W.check_lazy(js_with(name, old, new)))

    def test_i3_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("core.js", GUARD, "/* " + GUARD + " */"))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G8_lazy_loader"])

    # I-4: wiring checks on comment-stripped code; data-i18n-aria keys with digits.
    def test_i4_commented_pagehide(self):
        tok = 'self.addEventListener("pagehide", revokePending);'
        self.assertTrue(any(e.startswith("blob_") for e in W.check_state(js_with("core.js", tok, "/* " + tok + " */"))))

    def test_i4_commented_to_poster_click(self):
        d = js_with("triage.js", CLICK, "/* " + CLICK + " core.prefill(x); }); */ var noop = (function (ev) {")
        self.assertIn("unwired_to-poster", W.check_steps(d, TXT["index.html"])[2])

    def test_i4_aria_key_with_digits(self):
        html = TXT["index.html"].replace('data-i18n-aria="lang_label"', 'data-i18n-aria="missing_99"', 1)
        self.assertIn("html_key_missing_99", W.check_i18n(JS, html))

    def test_i4_full_gate_no_go(self):
        tok = 'self.addEventListener("pagehide", revokePending);'
        ok, out = evaluate(new=web_mutated("core.js", tok, "/* " + tok + " */"))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G9_handoff"])

    # N-2 and N-3.
    def test_n2_revoke_inside_toblob(self):
        d = js_with("core.js", "URL.createObjectURL(blob);\n      revokePending();", "URL.createObjectURL(blob);")
        self.assertTrue(any(e.startswith("blob_") for e in W.check_state(d)))

    def test_n3_listing_types(self):
        for old, new in (('"is_dog": 1, "pet_name": "Mochi"', '"is_dog": true, "pet_name": "Mochi"'),
                         ('"is_dog": 1, "pet_name": "Mochi"', '"is_dog": 2, "pet_name": "Mochi"'),
                         ('"photo_count": 3, "sim_id": "SIM-0001"', '"photo_count": -1, "sim_id": "SIM-0001"'),
                         ('"photo_count": 3, "sim_id": "SIM-0001"', '"photo_count": 1.5, "sim_id": "SIM-0001"')):
            with self.subTest(new=new):
                self.assertIn("listing_SIM-0001", W.check_steps(js_with("triage.js", old, new), TXT["index.html"])[2])


ANCHOR = {"core.js": "var LOCALES", "triage.js": "var model = null;", "extras.js": "var watch ="}


def js_insert(name, extra):
    return js_with(name, ANCHOR[name], extra + "\n  " + ANCHOR[name])


class Delta2Tests(unittest.TestCase):
    """Regressions for every Delta-1 blind review proof of concept (D1-I-1..I-4) and the nits D1-N-1/D1-N-2."""

    # D1-I-1: the head may not be closed (explicitly or implicitly) before the CSP.
    def test_d2_i1_head_closed_before_csp(self):
        for extra in ("</HEAD>", "<body>", "<p></p>", "</head>", "<BODY>", "stray text", "<noscript></noscript>",
                      "<div>"):
            with self.subTest(extra=extra):
                html = TXT["index.html"].replace(CSP_LINE, extra + "\n" + CSP_LINE, 1)
                errs = W.check_html(html, V55_HTML)
                self.assertTrue({"head_structure", "head_order", "head_tags", "head_text"} & set(errs), errs)

    def test_d2_i1_real_head_clean(self):
        self.assertEqual(W.head_errors(TXT["index.html"], CSP_LINE[:-1]), [])
        self.assertEqual(W.check_html(TXT["index.html"], V55_HTML), [])

    def test_d2_i1_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("index.html", CSP_LINE, "</HEAD>\n" + CSP_LINE))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G5_html_csp"])
        self.assertTrue(out["gates"]["G3_manifest"])

    # D1-I-2: sums, multi-track, overlong numbers and viewport-height / container units.
    def test_d2_i2_width_pocs(self):
        decls = ("width: calc(336px + 336px);", "width: calc(100% + 300px);", "inline-size: calc(336px + 336px);",
                 "flex-basis: calc(336px + 336px);", "margin-left: calc(300px + 300px);",
                 "grid-template-columns: 336px 336px;", "margin-left: 5000000000000px;",
                 "margin-left: 400.0000000000000px;", "margin-left: 1e00005px;", "padding-left: 100vh;",
                 "margin-left: 100dvh;", "width: calc(100% - -300px);", "width: calc(100% - (0px - 300px));",
                 "width: min(336px + 336px, 900px);", "grid-template-columns: 100% 100%;",
                 "grid-template-columns: 100% 10px;", "padding: 0 200px;", "margin-left: 40cqh;",
                 "padding-left: 34svh;", "width: 336px +336px;")
        for d in decls:
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)

    def test_d2_i2_allowed_forms_still_pass(self):
        for d in ("width: calc(100% - 10px);", "grid-template-columns: 2fr 1fr;", "width: min(100%, 300px);",
                  "padding: 16px 20px;", "margin: 0 0 6px 0;", "grid-template-columns: 50% 50%;",
                  "border: 1px solid #400000;", "display: grid;", "display: inline-block;"):
            with self.subTest(decl=d):
                self.assertEqual(W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n"), ([], []))

    def test_d2_n1_display_inline(self):
        for rule in ("button { display: inline; }", "button { display: contents; }",
                     ".lang { display: inline !important; }"):
            with self.subTest(rule=rule):
                self.assertIn("display_inline", W.check_css(TXT["app.css"] + rule + "\n")[0])

    def test_d2_i2_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("app.css", "body {", "body {\n  padding-left: 100vh;"))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G6_css_360px_44px"])

    # D1-I-3: cell alias/.call, document[...] and document.head smuggling, join/defineProperty.
    def test_d2_i3_extras_cell_alias_and_call(self):
        for extra in ('var _mk = cell; var _st = _mk("style", "button{min-height:1px}"); '
                      "document.head.appendChild(_st);",
                      'var _t = "sc"; _t += "ript"; var _k = "sr"; _k += "c"; var _s = cell.call(null, _t, ""); '
                      '_s[_k] = "evil.js"; document.head.appendChild(_s);',
                      'var _q = cell; _q("div", "x");', 'var _r = cell.apply(null, ["div", "x"]);'):
            with self.subTest(extra=extra[:40]):
                errs = W.check_lazy(js_insert("extras.js", extra))
                self.assertIn("cell_alias", errs)

    def test_d2_i3_document_bracket_join_and_concat(self):
        joined = ('var _c = ["c","r","e","a","t","e","E","l","e","m","e","n","t"].join(""); '
                  'var _t = ["s","c","r","i","p","t"].join(""); var _k = ["s","r","c"].join(""); '
                  'var _s = document[_c](_t); _s[_k] = "evil.js"; document.head.appendChild(_s);')
        concat = ('var _c = "create"; _c += "Element"; var _t = "scr"; _t += "ipt"; var _k = "sr"; _k += "c"; '
                  'var _s = document[_c](_t); _s[_k] = "evil.js"; document.head.appendChild(_s);')
        for name in W.JS_SCANNED:
            for extra in (joined, concat):
                with self.subTest(name=name, extra=extra[:20]):
                    errs = W.check_lazy(js_insert(name, extra))
                    self.assertIn("document_" + name, errs)

    def test_d2_i3_define_property_and_aliases(self):
        for name, extra, want in (
                ("core.js", 'var _k = "sr"; _k += "c"; Object.defineProperty(document.head, _k, { value: "e" });',
                 "core_dom_tokens"),
                ("core.js", "var d = document;", "document_core.js"),
                ("triage.js", "var h = document.head;", "document_triage.js"),
                ("extras.js", "var w = window;", "prototype_or_global_extras.js"),
                ("triage.js", "var h = $(\"x\").ownerDocument;", "script_in_triage.js"),
                ("core.js", "Object.setPrototypeOf(api, null);", "core_dom_tokens")):
            with self.subTest(name=name, extra=extra):
                self.assertIn(want, W.check_lazy(js_insert(name, extra)))

    def test_d2_n2_object_shadow_and_prototype(self):
        for name, extra, want in (("core.js", "var Object = { freeze: function (x) { return x; } };",
                                   "global_shadow_core.js"),
                                  ("triage.js", "function f(Array) { return Array; }", "global_shadow_triage.js"),
                                  ("core.js", "Array.prototype.indexOf = function () { return 0; };",
                                   "prototype_or_global_core.js"),
                                  ("extras.js", "self.Object = null;", "global_shadow_extras.js")):
            with self.subTest(name=name, extra=extra):
                self.assertIn(want, W.check_lazy(js_insert(name, extra)))

    def test_d2_i3_real_pins_clean(self):
        for n in W.JS_SCANNED:
            with self.subTest(name=n):
                self.assertEqual(W.js_use_errors(n, JS[n]), [])

    def test_d2_i3_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("extras.js", "var watch =", "var _mk = cell;\n  var watch ="))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G8_lazy_loader"])

    # D1-I-4: every data-i18n occurrence must be a matched attribute.
    def test_d2_i4_unmatched_i18n_attributes(self):
        for new in ('data-i18n-aria="MISSING_KEY"', 'data-i18n="missing-key"', "data-i18n='missing_sq'",
                    'data-i18n=""', 'DATA-I18N="title"'):
            with self.subTest(new=new):
                html = TXT["index.html"].replace('data-i18n-aria="lang_label"', new, 1)
                self.assertIn("html_i18n_attr", W.check_i18n(JS, html))

    def test_d2_i4_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("index.html", 'data-i18n-aria="lang_label"', 'data-i18n=""'))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G10_i18n"])


ALIAS_TAIL = ('; var _d = "doc"; _d += "ument"; var _c = "create"; _c += "Element"; var _t = "scr"; _t += "ipt"; '
              'var _k = "sr"; _k += "c"; var _s = _g[_d][_c](_t); _s[_k] = "evil.js"; _g[_d].head.appendChild(_s);')


class Delta3Tests(unittest.TestCase):
    """Regressions for every Delta-2 blind review proof of concept (D2-I-1..I-4) and the nits D2-N-1/D2-N-2."""

    # D2-I-1: </html> (any case) or a second <html> inside the head ends it before the CSP.
    def test_d3_i1_html_end_tag_in_head(self):
        for extra in ("</html>", "</HTML>", "<html>", '<HTML lang="en">', "<x-meta>", "<style>"):
            with self.subTest(extra=extra):
                html = TXT["index.html"].replace(CSP_LINE, extra + "\n" + CSP_LINE, 1)
                errs = W.check_html(html, V55_HTML)
                self.assertTrue({"head_structure", "head_order", "head_tags", "head_text"} & set(errs), errs)

    def test_d3_i1_real_head_clean(self):
        self.assertEqual(W.head_errors(TXT["index.html"], CSP_LINE[:-1]), [])

    def test_d3_i1_full_gate_no_go(self):
        for extra in ("</html>", "</HTML>"):
            with self.subTest(extra=extra):
                ok, out = evaluate(new=web_mutated("index.html", CSP_LINE, extra + "\n" + CSP_LINE))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G5_html_csp"])
                self.assertTrue(out["gates"]["G3_manifest"])

    # D2-I-2: nested-function negation, several min()/clamp() tracks and % outside width-like properties.
    def test_d3_i2_width_pocs(self):
        decls = ("width: calc(336px - calc(0px - 336px));", "width: calc(100% - calc(0px - 300px));",
                 "width: calc(336px - min(-336px, -336px));", "width: calc(100% - min(-300px, -300px));",
                 "width: calc(336px - max(-336px, -336px));", "width: calc(336px - clamp(0px, 1px, 2px));",
                 "width: min(-336px, 10px);", "width: max(1px, - 336px);", "width: min((0px - 300px), 1px);",
                 "grid-template-columns: min(336px, 336px) min(336px, 336px);",
                 "grid-template-columns: clamp(336px, 336px, 336px) clamp(336px, 336px, 336px);",
                 "grid-template-columns: min(100%, 300px) min(100%, 300px);",
                 "grid-template-columns: min(100%, 300px) 50%;", "width: min(100%, 300px) 100px;",
                 "padding-left: 200%;", "margin-left: 500%;", "padding: 0 100%;", "margin: 0 100%;",
                 "width: calc(336px / 0);")
        for d in decls:
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)

    def test_d3_i2_allowed_forms_still_pass(self):
        for d in ("width: calc(100% - 10px);", "width: min(100%, 300px);", "grid-template-columns: 2fr 1fr;",
                  "grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));",
                  "grid-template-columns: 50% 50%;", "padding: 16px 20px;", "max-width: 100%;",
                  "border-radius: 8px;", "margin-left: 50%;", "width: max(10px, 20px);"):
            with self.subTest(decl=d):
                self.assertEqual(W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n"), ([], []))

    def test_d3_i2_full_gate_no_go(self):
        ok, out = evaluate(new=web_mutated("app.css", "body {", "body {\n  padding-left: 200%;"))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G6_css_360px_44px"])

    def test_d3_n1_ruby_containers(self):
        for rule in ("button { display: ruby-base-container; }", "button { display: ruby-text-container; }",
                     ".lang { display: ruby-x !important; }"):
            with self.subTest(rule=rule):
                self.assertIn("display_inline", W.check_css(TXT["app.css"] + rule + "\n")[0])

    # D2-I-3: self/parent/top aliases of the global object in every scanned JS file.
    def test_d3_i3_self_parent_top_alias(self):
        for name in W.JS_SCANNED:
            for g in ("self", "parent", "top"):
                with self.subTest(name=name, g=g):
                    errs = W.check_lazy(js_insert(name, "var _g = " + g + ALIAS_TAIL))
                    self.assertIn("global_alias_" + name, errs)

    def test_d3_i3_other_self_uses(self):
        for extra in ("self.name = 1;", "var x = self;", "self.addEventListener(\"click\", f);", "x(self);",
                      "var y = parent.frames;", "var z = window.top;", "var s = s\\u0065lf;"):
            with self.subTest(extra=extra):
                self.assertTrue({"global_alias_core.js", "core_dom_tokens", "prototype_or_global_core.js"} &
                                set(W.check_lazy(js_insert("core.js", extra))))

    def test_d3_i3_full_gate_no_go(self):
        for name in W.JS_SCANNED:
            with self.subTest(name=name):
                ok, out = evaluate(new=web_mutated(name, ANCHOR[name], "var _g = self;\n  " + ANCHOR[name]))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G8_lazy_loader"])

    def test_d3_n2_object_member_writes(self):
        for extra in ("Object.freeze = function (x) { return x; };", "Object.freeze\n  = null;",
                      "Array.isArray += 1;", "Object.keys++;", "--Object.x;", "[Object.freeze] = [null];",
                      "({ a: Object.freeze } = { a: null });"):
            with self.subTest(extra=extra):
                self.assertIn("global_shadow_core.js", W.check_lazy(js_insert("core.js", extra)))

    def test_d3_real_pins_clean(self):
        self.assertEqual(sum(len(W._SELF_ID_RE.findall(JS[n])) for n in W.JS_SCANNED), 16)
        for n in W.JS_SCANNED:
            with self.subTest(name=n):
                self.assertEqual(W.js_use_errors(n, JS[n]), [])
                self.assertEqual(W._PARENT_TOP_RE.findall(JS[n]), [])
                self.assertIsNone(W._GLOBAL_WRITE_RE.search(JS[n]))
        self.assertEqual(sum(W.DOC_USES["core.js"].values()), 13)

    # D2-I-4: dense numeric sums stay fast and every Delta-3 scanner is in the bench registry.
    def test_d3_i4_bench_registry(self):
        cases = W.bench_cases()
        for name in ("v56_css_value_dense", "v56_css_value_nested", "v56_ident_self", "v56_global_write",
                     "v56_head_inner"):
            with self.subTest(case=name):
                self.assertIn(name, cases)
                self.assertGreaterEqual(len(cases[name][1]), V.KIB72)

    def test_d3_i4_tokens_skip_spaces(self):
        self.assertEqual(len(W._CSS_TOK_RE.findall("1px - 2px  3%")), 4)
        self.assertEqual(W.css_value_errors("width", "calc(100% - 10px)"), [])


TITLE_LINE = '<title data-i18n="title">AI Fur Good v5.6 offline shelter workflow</title>\n'
METHOD_THIS = "self.V56_G = function () { return this; }; var _g = self.V56_G()"
GRID_POCS = ("grid-template-columns: max(336px, calc(0px - 336px)) 336px;",
             "grid-template-columns: max(100%, calc(0% - 100%)) 100%;",
             "grid-template-columns: max(100%, calc(0px - 336px)) 336px;",
             "grid-template-columns: calc(0px - 336px) 336px 336px;",
             "grid-template-columns: min(100%, 300px) max(300px, calc(0px - 300px));",
             "grid-template-columns: min(100%, 300px) max(100%, calc(0% - 100%));",
             "grid-template-columns: minmax(max(336px, calc(0px - 336px)), 1fr) 336px;")
UNIT_POCS = ("padding-left: 200dvi;", "margin-left: 200svi;", "padding-left: 200lvi;", "padding-left: 100dvb;",
             "padding-left: 200svmin;", "padding-left: 200dvmax;", "padding-left: 100rcap;", "padding-left: 100rch;",
             "padding-left: 100ric;", "padding-left: 100rex;")


def title_wrapped(open_tag, body, close_tag):
    """index.html with the CSP meta line moved inside the title element (RCDATA)."""
    html = TXT["index.html"].replace(CSP_LINE, "", 1)
    return html.replace(TITLE_LINE, open_tag + body + "\n" + CSP_LINE + close_tag + "\n", 1)


TITLE_POCS = (('<title data-i18n="title">', "AI Fur Good v5.6 offline shelter workflow", "</title>"),
              ('<TITLE data-i18n="title">', "AI Fur Good v5.6 offline shelter workflow", "</TITLE>"),
              ('<title data-i18n="title">', "", "</title>"))


class Delta4Tests(unittest.TestCase):
    """Regressions for every Delta-3 blind review proof of concept (D3-I-1..I-3) and the nits D3-N-1/D3-N-2."""

    # D3-I-1: the title body is RCDATA, so a CSP meta inside it is title text and never enforced.
    def test_d4_i1_title_swallows_csp(self):
        for open_tag, body, close_tag in TITLE_POCS:
            with self.subTest(open_tag=open_tag, body=body):
                html = title_wrapped(open_tag, body, close_tag)
                self.assertIn("head_title", W.head_errors(html, CSP_LINE[:-1]))
                self.assertIn("head_title", W.check_html(html, V55_HTML))

    def test_d4_i1_full_gate_no_go(self):
        for open_tag, body, close_tag in TITLE_POCS:
            with self.subTest(open_tag=open_tag, body=body):
                ok, out = evaluate(new=web_mutated("index.html", TXT["index.html"],
                                                   title_wrapped(open_tag, body, close_tag)))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G5_html_csp"])
                self.assertTrue(out["gates"]["G3_manifest"])

    # D3-N-1a: a stray </script> before the CSP.
    def test_d4_n1_stray_script_end(self):
        html = TXT["index.html"].replace(CSP_LINE, "</script>\n" + CSP_LINE, 1)
        self.assertIn("head_script", W.head_errors(html, CSP_LINE[:-1]))
        ok, out = evaluate(new=web_mutated("index.html", CSP_LINE, "</script>\n" + CSP_LINE))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G5_html_csp"])

    # D3-I-2: calc() cancellation inside max()/minmax(), a negative track and the CSS Values 4 units.
    def test_d4_i2_grid_cancellation(self):
        for d in GRID_POCS + ("width: calc(336px - 0px;", "width: 336px);", "width: (336px;"):
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)

    def test_d4_i2_value_reasons(self):
        self.assertIn("negative_bound_arg", W.css_value_errors("width", "max(336px, calc(0px - 336px))"))
        self.assertIn("px_sum", W.css_value_errors("grid-template-columns", "calc(0px - 336px) 336px 336px"))
        self.assertIn("bounded_track", W.css_value_errors("grid-template-columns", "min(100%, 300px) 0px"))
        self.assertIn("paren", W.css_value_errors("width", "calc(336px - 0px"))
        self.assertIn("paren", W.css_value_errors("width", "336px)"))
        for d in ("calc(100% - 10px)", "repeat(auto-fit, minmax(min(100%, 300px), 1fr))", "max(10px, 20px)",
                  "min(100%, 300px)", "calc(100% - 336px) 0"):
            with self.subTest(value=d):
                self.assertEqual(W.css_value_errors("grid-template-columns", d), [])

    def test_d4_i2_values4_units(self):
        for d in UNIT_POCS:
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)
        for u in ("svi", "lvi", "dvi", "svb", "lvb", "dvb", "svmin", "lvmin", "dvmin", "svmax", "lvmax", "dvmax",
                  "rcap", "ric", "rch", "rex"):
            with self.subTest(unit=u):
                self.assertIn(u, W.CSS_UNIT_PX)
                self.assertEqual(W._CSS_NUM_RE.match("1" + u).group(2), u)

    def test_d4_i2_full_gate_no_go(self):
        for d in (GRID_POCS[0], "padding-left: 200dvi;"):
            with self.subTest(decl=d):
                ok, out = evaluate(new=web_mutated("app.css", "body {", "body {\n  " + d))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G6_css_360px_44px"])

    # D3-I-3: a method on self (this === self when called) and the keyword this in code.
    def test_d4_i3_self_method_this(self):
        for name in W.JS_SCANNED:
            with self.subTest(name=name):
                errs = W.check_lazy(js_insert(name, METHOD_THIS + ALIAS_TAIL))
                self.assertIn("global_alias_" + name, errs)
                self.assertIn("this_" + name, errs)
                self.assertIn("global_alias_" + name, W.check_lazy(js_insert(name, "self.V56_G();")))

    def test_d4_i3_top_level_this(self):
        for name in W.JS_SCANNED:
            with self.subTest(name=name):
                errs = W.check_lazy(js_with(name, JS[name], "var _g = this" + ALIAS_TAIL + "\n" + JS[name]))
                self.assertIn("this_" + name, errs)
        for extra in ("var _g = this\n  device = 1;", "var _g = this;", 'var s = "this devices";', "x(this);"):
            with self.subTest(extra=extra):
                self.assertIn("this_core.js", W.check_lazy(js_insert("core.js", extra)))

    def test_d4_i3_full_gate_no_go(self):
        for name in W.JS_SCANNED:
            for extra in (METHOD_THIS + ";", "var _g = this;"):
                with self.subTest(name=name, extra=extra):
                    ok, out = evaluate(new=web_mutated(name, ANCHOR[name], extra + "\n  " + ANCHOR[name]))
                    self.assertFalse(ok)
                    self.assertFalse(out["gates"]["G8_lazy_loader"])

    # D3-N-2: delete Object.x / Array.x (also across an ASI line break).
    def test_d4_n2_delete_global_member(self):
        for extra in ("delete Object.freeze", "delete Object.freeze;", "delete\n  Array.isArray;", "delete Object;"):
            with self.subTest(extra=extra):
                self.assertIn("global_shadow_core.js", W.check_lazy(js_insert("core.js", extra)))

    def test_d4_real_pins_clean(self):
        for n in W.JS_SCANNED:
            for v in W.case_code_views(JS[n]):
                with self.subTest(name=n):
                    self.assertEqual(W.this_uses(v), (W.THIS_USES[n], 0))
                    self.assertEqual(W.ident_uses(v, W._SELF_ID_RE, tuple(W.SELF_USES[n])), (W.SELF_USES[n], 0))
        self.assertEqual(sum(W.THIS_USES["core.js"].values()), 8)
        self.assertEqual([sum(W.SELF_USES[n].values()) for n in W.JS_SCANNED], [14, 1, 1])
        self.assertEqual(W.head_errors(TXT["index.html"], CSP_LINE[:-1]), [])

    def test_d4_bench_registry(self):
        cases = W.bench_cases()
        for name in ("v56_ident_this", "v56_ident_self_exact", "v56_global_delete", "v56_head_title",
                     "v56_css_value_bound", "v56_css_px_over_units4"):
            with self.subTest(case=name):
                self.assertIn(name, cases)
                self.assertGreaterEqual(len(cases[name][1]), V.KIB72)


MINMAX_POCS = ("grid-template-columns: minmax(336px, calc(0px - 336px)) 336px;",
               "grid-template-columns: minmax(100%, calc(0% - 100%)) 100%;",
               "grid-template-columns: minmax(calc(0px - 336px), 336px) 336px;",
               "grid-template-columns: minmax(336px, calc(0px - 336px)) minmax(336px, calc(0px - 336px)) 336px;",
               "grid-template-columns: minmax(336px, calc(-336px)) 336px;",
               "grid-template-columns: minmax(100%, calc(-100%)) 100%;",
               "grid-template-columns: repeat(auto-fit, minmax(336px, calc(0px - 336px))) 336px;",
               "grid-template-columns: repeat(auto-fit, calc(0px - 336px) 336px 336px);")
# D4-I-2: one i18n "this <word>" string loses its this, and a this/*\n*/<word> (ASI: "this;" then "<word>;")
# keeps the stripped-view counts.
THIS_ASI_POCS = (("Photo loaded on this device.", "Photo loaded on the device.", "device"),
                 ("through this page.", "through the page.", "page"),
                 ("in this browser.", "in the browser.", "browser"))
GLOBAL_WRITE_POCS = ("for (Object.freeze of [function () {}]) {}", "for (Object.freeze in { a: 1 }) {}",
                     "for (Array.isArray of [function () {}]) {}", "Object.freeze.x = 1;")


def this_asi(old, new, word):
    """core.js with one prose this removed from the I18N block and a this/*newline*/word statement added."""
    d = js_with("core.js", old, new)
    extra = "var " + word + " = 1;\n  var _g = this/*\n*/" + word + ";\n  " + ALIAS_TAIL[2:]
    d["core.js"] = d["core.js"].replace(ANCHOR["core.js"], extra + "\n  " + ANCHOR["core.js"], 1)
    return d


class Delta5Tests(unittest.TestCase):
    """Regressions for every Delta-4 blind review proof of concept (D4-I-1..I-3) and the nit D4-N-2."""

    # D4-I-1: a subtraction inside minmax()/repeat() cancelled a later track.
    def test_d5_i1_minmax_repeat_cancellation(self):
        for d in MINMAX_POCS:
            with self.subTest(decl=d):
                errs, wide = W.check_css(TXT["app.css"] + ".x {\n  " + d + "\n}\n")
                self.assertIn("width_over_limit", errs)
                self.assertTrue(wide)
                self.assertIn("negative_bound_arg", W.css_value_errors("grid-template-columns", d.split(": ")[1]))

    def test_d5_i1_bound_funcs_and_clean_values(self):
        for f in ("minmax", "repeat", "fit-content"):
            with self.subTest(func=f):
                self.assertIn(f, W.CSS_BOUND_FUNCS)
        self.assertIn("negative_bound_arg", W.css_value_errors("width", "fit-content(calc(0px - 9px))"))
        for prop, d in (("width", "calc(100% - 10px)"),
                        ("grid-template-columns", "repeat(auto-fit, minmax(min(100%, 300px), 1fr))"),
                        ("grid-template-columns", "minmax(0, 1fr)"),
                        ("grid-template-columns", "repeat(auto-fill, 1fr)")):
            with self.subTest(value=d):
                self.assertEqual(W.css_value_errors(prop, d), [])
        self.assertEqual(W.check_css(TXT["app.css"] + ".x {\n  width: calc(100% - 10px);\n}\n")[0], [])

    def test_d5_i1_full_gate_no_go(self):
        for d in MINMAX_POCS:
            with self.subTest(decl=d):
                ok, out = evaluate(new=web_mutated("app.css", "body {", "body {\n  " + d))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G6_css_360px_44px"])
                self.assertTrue(out["gates"]["G3_manifest"])

    # D4-I-2: this/*\n*/word (an ASI statement break that a stripped comment hides) and this outside I18N.
    def test_d5_i2_this_comment_asi(self):
        for old, new, word in THIS_ASI_POCS:
            with self.subTest(word=word):
                d = this_asi(old, new, word)
                for v in W.case_code_views(d["core.js"]):
                    self.assertEqual(W.this_uses(v), (W.THIS_USES["core.js"], 0))
                self.assertNotEqual(W.this_uses(d["core.js"]), (W.THIS_USES["core.js"], 0))
                self.assertIn("this_core.js", W.check_lazy(d))

    def test_d5_i2_this_outside_i18n_comment_escape(self):
        old = "Photo loaded on this device."
        for extra in ('var s = "on this device";', "/" + "/ on this device", "/* on this device */"):
            with self.subTest(extra=extra):
                d = js_with("core.js", old, "Photo loaded on the device.")
                d["core.js"] = d["core.js"].replace(ANCHOR["core.js"], extra + "\n  " + ANCHOR["core.js"], 1)
                self.assertFalse(W.this_in_i18n("core.js", d["core.js"]))
                self.assertIn("this_core.js", W.check_lazy(d))
        d = js_with("core.js", old, "Photo loaded on \\u0074his device.")
        self.assertFalse(W.this_in_i18n("core.js", d["core.js"]))
        self.assertIn("this_core.js", W.check_lazy(d))
        for bad in (JS["core.js"].replace("/*I18N-END*/", "", 1),
                    JS["core.js"].replace("/*I18N-BEGIN*/", "/*I18N-BEGIN*//*I18N-BEGIN*/", 1),
                    "/*I18N-END*/" + JS["core.js"].replace("/*I18N-BEGIN*/", "", 1).replace("/*I18N-END*/", "", 1)
                    + "/*I18N-BEGIN*/"):
            with self.subTest(marker=bad[:40]):
                self.assertFalse(W.this_in_i18n("core.js", bad))

    def test_d5_i2_full_gate_no_go(self):
        for old, new, word in THIS_ASI_POCS:
            with self.subTest(word=word):
                d = this_asi(old, new, word)
                ok, out = evaluate(new=web_mutated("core.js", JS["core.js"], d["core.js"]))
                self.assertFalse(ok)
                self.assertFalse(out["gates"]["G8_lazy_loader"])
                self.assertTrue(out["gates"]["G3_manifest"])

    # D4-I-3: for-of / for-in targets and chained writes on Object.x / Array.x, comment-split members.
    def test_d5_i3_global_member_writes(self):
        for name in W.JS_SCANNED:
            for extra in GLOBAL_WRITE_POCS:
                with self.subTest(name=name, extra=extra):
                    self.assertIn("global_shadow_" + name, W.check_lazy(js_insert(name, extra)))
        for extra in ("Object.a.b += 1;", "Array.from.x++;", "Object.keys &&= 1;", "for (Object.x.y of z) {}"):
            with self.subTest(extra=extra):
                self.assertIsNotNone(W._GLOBAL_WRITE_RE.search(extra))
                self.assertIn("global_shadow_core.js", W.check_lazy(js_insert("core.js", extra)))
        for ok_text in ("Object.freeze(LAZY);", "Object.prototype.hasOwnProperty.call(obj, key)",
                        "!Array.isArray(m.trees) || x", "Object.offset(1)", "Array.index(1)"):
            with self.subTest(ok_text=ok_text):
                self.assertIsNone(W._GLOBAL_WRITE_RE.search(ok_text))

    def test_d5_i3_comment_split_and_extra_use(self):
        d = js_with("core.js", "Object.freeze(LAZY);", "Object/* x */.freeze(LAZY);")
        self.assertIn("global_shadow_core.js", W.check_lazy(d))
        d = js_with("triage.js", "Array.isArray(m.features)", "Array\\u002eisArray(m.features)")
        self.assertIn("global_shadow_triage.js", W.check_lazy(d))
        for name, extra in (("core.js", "Array.isArray(m.x);"), ("extras.js", "Object.keys(x);"),
                            ("triage.js", "Object.freeze(LAZY);"), ("core.js", "Object.freeze(LAZY);")):
            with self.subTest(name=name, extra=extra):
                self.assertIn("global_shadow_" + name, W.check_lazy(js_insert(name, extra)))

    def test_d5_i3_full_gate_no_go(self):
        for name in W.JS_SCANNED:
            for extra in GLOBAL_WRITE_POCS:
                with self.subTest(name=name, extra=extra):
                    ok, out = evaluate(new=web_mutated(name, ANCHOR[name], extra + "\n  " + ANCHOR[name]))
                    self.assertFalse(ok)
                    self.assertFalse(out["gates"]["G8_lazy_loader"])
                    self.assertTrue(out["gates"]["G3_manifest"])

    # D4-N-2: a white-space padded stray </script > before the CSP.
    def test_d5_n2_padded_script_end(self):
        for tag in ("</script >", "</script\n>", "</script\t>", "</SCRIPT  >"):
            with self.subTest(tag=tag):
                html = TXT["index.html"].replace(CSP_LINE, tag + "\n" + CSP_LINE, 1)
                self.assertIn("head_script", W.head_errors(html, CSP_LINE[:-1]))
        ok, out = evaluate(new=web_mutated("index.html", CSP_LINE, "</script >\n" + CSP_LINE))
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G5_html_csp"])

    def test_d5_real_pins_clean(self):
        for n in W.JS_SCANNED:
            views = [JS[n], M.decoded_view(JS[n])] + W.case_code_views(JS[n])
            with self.subTest(name=n):
                self.assertTrue(W.this_in_i18n(n, JS[n]))
                for v in views:
                    self.assertEqual(W.this_uses(v), (W.THIS_USES[n], 0))
                    self.assertEqual(W.ident_uses(v, W._OBJECT_ID_RE, tuple(W.OBJECT_USES[n])),
                                     (W.OBJECT_USES[n], 0))
                    self.assertEqual(W.ident_uses(v, W._ARRAY_ID_RE, tuple(W.ARRAY_USES[n])), (W.ARRAY_USES[n], 0))
                    self.assertIsNone(W._GLOBAL_WRITE_RE.search(v))
        self.assertEqual([sum(W.OBJECT_USES[n].values()) + sum(W.ARRAY_USES[n].values()) for n in W.JS_SCANNED],
                         [2, 4, 0])
        self.assertEqual(W.check_lazy(JS), [])
        self.assertEqual(W.head_errors(TXT["index.html"], CSP_LINE[:-1]), [])

    def test_d5_bench_registry(self):
        cases = W.bench_cases()
        for name in ("v56_css_value_minmax", "v56_global_write_chain", "v56_ident_object_array", "v56_this_i18n",
                     "v56_head_script_end"):
            with self.subTest(case=name):
                self.assertIn(name, cases)
                self.assertGreaterEqual(len(cases[name][1]), V.KIB72)


class PerfAndSourceTests(unittest.TestCase):
    def test_72kib_probes_under_25ms(self):
        cases = W.bench_cases()
        names = sorted(k for k in cases if k.startswith("v56_")) + ["ADV_257_pair", "ids_ci_zeros"]
        was = gc.isenabled()
        try:
            for name in names:
                fn, arg = cases[name]
                with self.subTest(case=name):
                    self.assertGreaterEqual(len(arg), V.KIB72 - 16)
                    fn(arg)
                    best = float("inf")
                    for _ in range(5):
                        t0 = time.process_time()
                        fn(arg)
                        best = min(best, time.process_time() - t0)
                    self.assertLessEqual(best, LIMIT_S)
        finally:
            (gc.enable if was else gc.disable)()

    def test_no_assert_statements(self):
        for p in (Path(__file__), VERIFY):
            tree = ast.parse(p.read_text(encoding="ascii"))
            self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0)

    def test_v55_pinned_and_unchanged(self):
        self.assertEqual(M.sha256_bytes((COMP / W.V55_REL).read_bytes()), W.V55_SHA256)


if __name__ == "__main__":
    unittest.main()
