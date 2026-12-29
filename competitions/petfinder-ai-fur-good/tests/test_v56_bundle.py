"""Unit tests for scripts/v56_verify.py (PetFinder v5.6 K1-K2). Stdlib unittest only; no assert statements.

The verifier is executed from its file as a private module (the same way it loads the pinned v5.5 gate). Every
gate is exercised on the real tree and on in-memory mutations: timer injection, CSP drift, budget overrun,
model slice tamper, overflow-x: hidden, a 360px width, a missing i18n key, allowlist drift and a train-ID leak.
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
        self.assertEqual(wide, ["width: 360px"])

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
