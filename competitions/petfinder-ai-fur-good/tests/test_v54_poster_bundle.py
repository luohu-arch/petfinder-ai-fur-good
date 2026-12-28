"""Offline tests for the v5.4 poster/crop addendum and the v5.4 GroupCV ablation helpers (stdlib only).

Run: python3 -I -B -W error tests/test_v54_poster_bundle.py
Sockets are blocked for the whole module. No test writes into the repository.
"""

import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True


class _NoSocket(socket.socket):
    def __init__(self, *args, **kwargs):
        raise OSError("network disabled in tests")


socket.socket = _NoSocket
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network disabled in tests"))

COMP = Path(__file__).resolve().parent.parent
LIMIT_S = 0.025
KIB72 = 72 * 1024


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(COMP / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load("v54_poster_verify_t", "scripts/v54_poster_verify.py")
A = _load("v54_groupcv_ablation_t", "scripts/v54_groupcv_ablation.py")


def _train_csv():
    """Locate the main checkout's gitignored train.csv (read only); None when absent."""
    root = COMP.parents[1]
    dot = root / ".git"
    if dot.is_file():
        line = dot.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            root = Path(line[len("gitdir:"):].strip()).parents[2]
    p = root / "competitions" / COMP.name / "data" / "raw" / "train.csv"
    return p if p.is_file() else None


def _bundle_text(name):
    return (COMP / "web" / "v54_poster" / name).read_bytes().decode("ascii")


def _tmpdir(case):
    """Private resolved temp dir (no symlinked ancestor), removed after the test."""
    d = Path(tempfile.mkdtemp(prefix="v54d1_")).resolve()
    case.addCleanup(shutil.rmtree, str(d), True)
    return d


@contextlib.contextmanager
def _patched(mod, **attrs):
    old = {k: getattr(mod, k) for k in attrs}
    for k, v in attrs.items():
        setattr(mod, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(mod, k, v)


def _quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*args)
    return rc, out.getvalue(), err.getvalue()


SL2 = "/" * 2
EVIL = "evil" + ".example"


def _timed(fn, arg):
    """(best CPU, best wall) seconds over 5 runs after 1 warmup call (D2-N-1): a single run slowed by host
    load or an efficiency-core migration does not fail the budget, a super-linear regression still does."""
    fn(arg)
    best_cpu = best_wall = float("inf")
    for _ in range(5):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        best_cpu = min(best_cpu, time.process_time() - c0)
        best_wall = min(best_wall, time.perf_counter() - w0)
    return best_cpu, best_wall


class BundleTests(unittest.TestCase):
    def test_full_check_go(self):
        ok, out = V.run_check(None)
        self.assertTrue(ok, out["checks"])
        self.assertEqual(out["status"], "V54_POSTER_GO")
        self.assertEqual(out["groupcv_verdict"], "KEEP_BASELINE_V522")
        self.assertEqual(out["html_errors"], [])
        self.assertEqual(out["i18n_errors"], [])

    def test_hygiene_all_added(self):
        for rel in V.ADDED:
            data = V.read_regular(rel)
            self.assertTrue(V.text_hygiene(data), rel)
            self.assertFalse(os.path.islink(str(COMP / rel)), rel)
        self.assertFalse(V.text_hygiene(b"a\r\n"))
        self.assertFalse(V.text_hygiene(b"a\tb\n"))
        self.assertFalse(V.text_hygiene(b"a\n\n"))
        self.assertFalse(V.text_hygiene(b"a"))
        self.assertFalse(V.text_hygiene(bytes([0x61, 0xc3, 0xa9, 0x0a])))

    def test_manifest_parity_and_pin(self):
        files = {n: V.read_regular("web/v54_poster/" + n) for n in V.BUNDLE_FILES}
        man = V.read_regular("web/v54_poster/MANIFEST.json")
        self.assertEqual(man.decode("ascii"), V.manifest_text(files))
        self.assertEqual(V.sha256_bytes(man), V.MANIFEST_SHA256)
        parsed = V.strict_json(man.decode("ascii"))
        self.assertEqual(parsed["identity"], "luohu-arch")
        self.assertEqual(sorted(parsed["files"]), sorted(V.BUNDLE_FILES))

    def test_strict_json(self):
        with self.assertRaises(ValueError):
            V.strict_json('{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            V.strict_json('{"a": NaN}')
        with self.assertRaises(ValueError):
            V.strict_json('{"a": Infinity}')

    def test_csp_and_html(self):
        html = _bundle_text("index.html")
        self.assertEqual(V.check_html(html), [])
        self.assertIn("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:;", html)
        bad = [
            html.replace("<button", "<button onclick=\"x()\"", 1),
            html.replace(V.CSP_TAG, ""),
            html.replace(V.CSP_TAG, V.CSP_TAG.replace("'none'", "*", 1)),
            html.replace("<main>", "<main><style>p{}</style>", 1),
            html.replace("<main>", "<main><!-- c -->", 1),
            html.replace("<main>", "<main><img src=\"x.png\">", 1),
            html.replace("<main>", "<main><div style=\"color:red\">", 1),
            html.replace(V.SCRIPT_TAG, V.SCRIPT_TAG + "\n<script>x()</script>", 1),
            html.replace("<main>", "<main><ifr" + "ame></ifr" + "ame>", 1),
        ]
        for b in bad:
            self.assertNotEqual(V.check_html(b), [], b[:80])

    def test_security_scans_raw_and_decoded(self):
        for name in ("index.html", "app.css", "app.js", "MANIFEST.json"):
            text = _bundle_text(name)
            self.assertEqual(V.count_banned(text), 0, name)
            self.assertEqual(V.count_external_urls(text), 0, name)
            self.assertEqual(V.count_privacy(text), 0, name)
        js = _bundle_text("app.js")
        probes = [
            "fe" + "tch(x)", "\\u0066etch(x)", "\\x66etch(x)", "\\u{66}etch(x)", "f e t c h (x)",
            "el.inner" + "HTML = s", "new " + "Function('x')", "ev" + "al('1')", "window.op" + "en('x')",
            "document.coo" + "kie", "new Web" + "Socket(u)", "new XMLHttp" + "Request()", "&#x66;etch(x)",
            "local" + "Storage.x", "navigator.sendBeacon(u)", "setTimeout(" + "\"x()\", 1)",
        ]
        for p in probes:
            self.assertGreater(V.count_banned(js + "\n" + p), 0, p)
        for p in ("http" + ":" + "/" * 2 + "x", "h\\u0074tps" + ":" + "/" * 2 + "x", "www" + ".x.org", "src='" + "/" * 2 + "x'",
                  "https:\\/" + "\\/x"):
            self.assertGreater(V.count_external_urls(p), 0, p)
        for p in ("a" + "@" + "example.org", "/" + "Users/x", "xu" + "luohu", "gh" + "p_abc", "a&#" + "64;b.org",
                  "/" + "home/x"):
            self.assertGreater(V.count_privacy(p), 0, p)

    def test_trilingual_and_templates(self):
        js = _bundle_text("app.js")
        html = _bundle_text("index.html")
        i18n = V.extract_json_block(js, "I18N")
        self.assertEqual(sorted(i18n), ["en", "ms", "zh"])
        self.assertEqual(set(i18n["en"]), set(i18n["ms"]))
        self.assertEqual(set(i18n["en"]), set(i18n["zh"]))
        self.assertEqual(V.check_i18n(i18n, html), [])
        self.assertTrue(any(0x4e00 <= ord(c) <= 0x9fff for c in i18n["zh"]["head_adopt"]))
        self.assertTrue(all(ord(c) < 128 for c in js))
        broken = copy.deepcopy(i18n)
        del broken["ms"]["footer"]
        self.assertNotEqual(V.check_i18n(broken, html), [])
        broken = copy.deepcopy(i18n)
        broken["zh"]["head_fund"] = broken["zh"]["head_fund"].replace("{shelter}", "")
        self.assertNotEqual(V.check_i18n(broken, html), [])
        broken = copy.deepcopy(i18n)
        broken["zh"] = dict(broken["en"])
        self.assertNotEqual(V.check_i18n(broken, html), [])
        self.assertNotEqual(V.check_i18n(i18n, html + '<p data-i18n="nope_key"></p>'), [])
        presets = V.extract_json_block(js, "PRESETS")
        self.assertEqual(presets, V.PRESETS)
        sizes = sorted((p["platform"], p["w"], p["h"]) for p in presets.values())
        self.assertEqual(sizes, [("instagram", 1080, 1350), ("instagram", 1080, 1920), ("whatsapp", 1080, 1080),
                                 ("whatsapp", 1080, 1350)])
        self.assertTrue(V.check_badges(V.extract_json_block(js, "BADGES"), set(i18n["en"])))
        with self.assertRaises(ValueError):
            V.extract_json_block(js + "/*PRESETS-BEGIN*/{}/*PRESETS-END*/", "PRESETS")

    def test_crop_retouch_invariants(self):
        low = V.compact(_bundle_text("app.js"))
        for tok in V.CANVAS_TOKENS:
            self.assertTrue(tok.replace(" ", "") in low, tok)
        self.assertEqual(low.count(".src="), 1)
        for tok in ("img.src=url", 'vartypes=["image/png","image/jpeg","image/webp"];', "max_bytes=20*1024*1024",
                    "url.revokeobjecturl(url)", "g.rotate(rot*math.pi/180)", "lut[v]=math.round((v-128)*c+128+e.bright)"):
            self.assertTrue(tok in low, tok)

    def test_frozen_pins(self):
        for rel, pin in V.FROZEN.items():
            self.assertEqual(V.sha256_bytes(V.read_regular(rel)), pin, rel)

    def test_train_id_scan(self):
        ids = {"abc123xyz", "0123456789abcdef0123456789abcdef"}
        self.assertEqual(V.id_hits("nothing here", ids, [9, 32]), 0)
        self.assertEqual(V.id_hits("x ABC123XYZ y", ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("zzabc123xyzzz", ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("\\u0061bc123xyz", ids, [9, 32]), 1)
        csv_path = _train_csv()
        if csv_path is not None:
            real = V.load_train_ids(str(csv_path))
            self.assertEqual(len(real), 20588)
            lengths = sorted({len(i) for i in real})
            for rel in V.ADDED:
                self.assertEqual(V.id_hits(V.read_regular(rel).decode("ascii"), real, lengths), 0, rel)

    def test_cli(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        script = str(COMP / "scripts" / "v54_poster_verify.py")
        r = subprocess.run([sys.executable, "-I", "-B", "-W", "error", script, "check"], capture_output=True,
                           env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.decode("ascii"))["status"], "V54_POSTER_GO")
        r2 = subprocess.run([sys.executable, "-I", "-B", script, "bogus"], capture_output=True, env=env, timeout=60)
        self.assertEqual(r2.returncode, 2)
        self.assertEqual(r2.stdout, b"")
        r3 = subprocess.run([sys.executable, "-I", "-B", script, "check", "--train-csv", ""], capture_output=True,
                            env=env, timeout=60)
        self.assertEqual(r3.returncode, 2)


class Delta1VerifierTests(unittest.TestCase):
    """Regression tests for every R0 PoC of I-1..I-4 (Item 594 Delta-1)."""

    def test_i1_css_hex_escapes(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual(V.scan_css_js(css, js), [])
        b = "\\"
        url_poc = ("body { background: " + b + "75rl(" + b + "68ttps" + b + "3a" + b + "2f" + b + "2f " + EVIL +
                   "/p.png); }")
        import_poc = "@" + b + "69mport \"" + b + "68ttps" + b + "3a" + b + "2f" + b + "2f " + EVIL + "/a.css\";"
        data_poc = "body { background: " + b + "75rl(\"" + b + "64 ata" + b + "3atext/html,x\"); }"
        comment_poc = "/* da" + "ta : */"
        self.assertGreater(V.count_external_urls(url_poc), 0)
        self.assertGreater(V.count_external_urls(import_poc), 0)
        self.assertIn("css_url_or_import", V.scan_css_js(css + url_poc, js))
        self.assertIn("css_url_or_import", V.scan_css_js(css + import_poc, js))
        self.assertIn("data_blob_scheme", V.scan_css_js(css + data_poc, js))
        self.assertIn("data_blob_scheme", V.scan_css_js(css + comment_poc, js))
        for poc in (url_poc, import_poc, data_poc):
            self.assertIn("css_backslash", V.scan_css_js(css + poc, js))

    def test_i1_js_comment_split_tagged_continuation_concat(self):
        js = _bundle_text("app.js")
        self.assertEqual(V.count_banned(js), 0)
        cm = "/" + "**" + "/"
        banned = [
            "fet" + "ch" + cm + "(u);", "fet" + "ch`u`;", "ev" + "al" + cm + "(s);",
            "new/" + "*x*" + "/Func" + "tion('return 1')();", "window" + cm + ".op" + "en" + cm + "('x');",
            "imp" + "ort" + cm + "('x');", "setTimeout" + cm + "(\"x()\", 1);", "setInterval" + cm + "(fn, 1);",
            "el['inner' + 'HTML'] = s;", "el[\"inner\" +\n \"HTML\"] = s;",
            "new DOM" + "Parser().parseFrom" + "String(s, 'text/html');",
            "document.createRange().createContextual" + "Fragment(s);", "el.setHTML" + "Unsafe(s);",
            "loca" + "tion = u;", "new RTCPeer" + "Connection();", "new Work" + "er('w.js');",
            "([]).construct" + "or.construct" + "or('return 1')();", "window.op" + "en`x`;",
        ]
        for p in banned:
            self.assertGreater(V.count_banned(js + "\n" + p + "\n"), 0, p)
        urls = [
            "var u = 'http:\\\n" + SL2 + EVIL + "/a';",
            "var u = 'ht' + 'tps:' + '/' + '/" + EVIL + "/a';",
            "var u = \"ht\" +\n\"tps:/\" + \"/" + EVIL + "\";",
        ]
        for p in urls:
            self.assertGreater(V.count_external_urls(js + "\n" + p + "\n"), 0, p)
        css = _bundle_text("app.css")
        for p in ("var u = 'da\\\nta:text/html,1';", "var u = 'da' + 'ta:text/html,1';",
                  "var u = 'bl' + 'ob:x';", "var u = '\\u0064ata:x';"):
            self.assertIn("data_blob_scheme", V.scan_css_js(css, js + "\n" + p + "\n"), p)

    def test_i1_strip_comments_linear_semantics(self):
        o, c = "/" + "*", "*" + "/"
        self.assertEqual(V.strip_comments("a" + o + "x" + c + "b"), "a b")
        self.assertEqual(V.strip_comments("a" + SL2 + "x\nb"), "a \nb")
        self.assertEqual(V.strip_comments("a" + o + "never closed"), "a ")
        self.assertEqual(V.strip_comments("a" + o + "never closed **"), "a ")
        self.assertEqual(V.strip_comments("a" + SL2 + "no newline"), "a ")
        self.assertEqual(V.strip_comments(o + SL2 + c + "z"), " z")
        self.assertEqual(V.strip_comments(SL2 + o + "\nz"), " \nz")
        self.assertEqual(V.strip_comments(o + "**x**" + c + "y" + o + "*" + c + "z"), " y z")
        self.assertEqual(V.strip_comments("p" + o + "/" + o + "/q"), "p q")

    def test_i2_check_html_never_raises_and_rejects(self):
        html = _bundle_text("index.html")
        self.assertEqual(V.check_html(html), [])
        missing = [html.replace(V.LINK_TAG, "", 1), html.replace(V.SCRIPT_TAG, "", 1),
                   html.replace("</head>", "", 1), html.replace(V.LINK_TAG + "\n" + V.SCRIPT_TAG + "\n", "", 1)]
        for b in missing:
            errs = V.check_html(b)
            self.assertIn("csp_order", errs)
        bad = [
            html.replace("<main>", "<main><div\nstyle=\"color:red\">", 1),
            html.replace("<main>", "<main><div style =\"color:red\">", 1),
            html.replace("<main>", "<main><div/style=\"color:red\">", 1),
            html.replace("<main>", "<main><button/onclick=\"x()\">", 1),
            html.replace("<main>", "<main><button/formaction=\"/evil\">", 1),
            html.replace("<title", "<meta http-equiv=\"refresh\" content=\"0;url=/evil\">\n<title", 1),
            html.replace("<main>", "<main><input value=\"data&#58;text/html,1\">", 1),
            html.replace("<main>", "<main><input value=\"blob&colon;x\">", 1),
            html.replace("<main>", "<main><! bogus >", 1),
            html.replace("<main>", "<main><?xml x?>", 1),
            html.replace("<main>", "<main><p>a\\b</p>", 1),
        ]
        for b in bad:
            self.assertNotEqual(V.check_html(b), [], b[-200:])

    def test_i3_missing_bundle_dir_refused(self):
        tmp = _tmpdir(self)
        with _patched(V, COMP=tmp):
            with self.assertRaises(V.Refuse):
                V.run_check(None)
            rc, out, err = _quiet(V.main, ["check"])
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("refused", err)

    def test_i3_bundle_dir_symlink_and_file_refused(self):
        tmp = _tmpdir(self)
        real = tmp / "real_bundle"
        real.mkdir()
        (tmp / "web").mkdir()
        os.symlink(str(real), str(tmp / "web" / "v54_poster"))
        with _patched(V, COMP=tmp):
            with self.assertRaises(V.Refuse):
                V.list_bundle()
        tmp2 = _tmpdir(self)
        (tmp2 / "web").mkdir()
        (tmp2 / "web" / "v54_poster").write_bytes(b"x\n")
        with _patched(V, COMP=tmp2):
            with self.assertRaises(V.Refuse):
                V.list_bundle()

    def test_i3_manifest_symlink_refused_rc2(self):
        tmp = _tmpdir(self)
        bdir = tmp / "web" / "v54_poster"
        bdir.mkdir(parents=True)
        for n in ("index.html", "app.js"):
            (bdir / n).write_bytes(V.read_regular("web/v54_poster/" + n))
        (tmp / "elsewhere.css").write_bytes(V.read_regular("web/v54_poster/app.css"))
        os.symlink(str(tmp / "elsewhere.css"), str(bdir / "app.css"))
        with _patched(V, COMP=tmp):
            rc, out, err = _quiet(V.main, ["manifest"])
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("refused", err)
        rc, out, _ = _quiet(V.main, ["manifest"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.encode("ascii"), V.read_regular("web/v54_poster/MANIFEST.json"))

    def test_i3_train_csv_hardening(self):
        tmp = _tmpdir(self)
        real = tmp / "real"
        real.mkdir()
        good = b"PetID,RescuerID,Name\nabc123xyz,0123456789abcdef0123456789abcdef,x\n"
        (real / "train.csv").write_bytes(good)
        self.assertEqual(V.load_train_ids(str(real / "train.csv")),
                         {"abc123xyz", "0123456789abcdef0123456789abcdef"})
        os.symlink(str(real), str(tmp / "train_parent_sym"))
        os.symlink(str(real / "train.csv"), str(tmp / "leaf_sym.csv"))
        os.mkfifo(str(tmp / "fifo.csv"))
        for p in (tmp / "train_parent_sym" / "train.csv", tmp / "leaf_sym.csv", tmp / "fifo.csv", real,
                  tmp / "missing.csv"):
            with self.assertRaises(V.Refuse, msg=str(p)):
                V.load_train_ids(str(p))
        with _patched(V, MAX_TRAIN_READ=16):
            with self.assertRaises(V.Refuse):
                V.load_train_ids(str(real / "train.csv"))
        script = str(COMP / "scripts" / "v54_poster_verify.py")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        r = subprocess.run([sys.executable, "-I", "-B", "-W", "error", script, "check", "--train-csv",
                            str(tmp / "train_parent_sym" / "train.csv")], capture_output=True, env=env, timeout=60)
        self.assertEqual((r.returncode, r.stdout), (2, b""))

    def test_i4_unique_hex_decoded_probe_semantics(self):
        ids = {"abc123xyz", "0123456789abcdef0123456789abcdef"}
        s = "\\u0061" + "".join("%06x" % i for i in range(13000))[:73722]
        self.assertEqual(len(s), 73728)
        self.assertEqual(V.id_hits(s, ids, [9, 32]), 0)
        self.assertEqual(V.id_hits("\\u0061bc123xyz", ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("q" * 50 + "0123456789ABCDEF0123456789ABCDEF" + "q" * 50, ids, [9, 32]), 1)
        # Decoded-only IDs are still found when the escape sits mid-text (common affix trimming).
        mid = "z" * 4000 + "\\u0061bc123xyz" + "z" * 4000
        self.assertEqual(V.id_hits(mid, ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("x" * 3000 + "&#48;123456789abcdef0123456789abcdef" + "y" * 3000, ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("abc123xyz" * 500, ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("ABC123XYZ 0123456789abcdef0123456789abcdef", ids, [32, 9, 9]), 2)
        self.assertEqual(V._common_affix("abcxyz", "abQxyz"), (2, 3))
        zeros = {"0" * 9, "0" * 32}
        self.assertEqual(V.id_hits("0" * 9000, zeros, [9, 32]), 2)
        self.assertEqual(V.id_hits("0" * 20, zeros, [9, 32]), 1)
        self.assertEqual(V.id_hits("q" + "0" * 31 + "q" + "0" * 32, zeros, [9, 32]), 2)
        self.assertEqual(V._common_affix("same", "same"), (4, 0))

    def test_n1_n2_app_tokens(self):
        js = _bundle_text("app.js")
        low = V.compact(js)
        html = _bundle_text("index.html")
        for tok in ("functionown(obj,key){returnobject.prototype.hasownproperty.call(obj,key);}",
                    "own(presets,k)", "own(badges,k)", "img.naturalwidth>0&&img.naturalheight>0",
                    "!(c>=0x7f&&c<=0x9f)", "c!==0x061c", "c!==0x200e", "c!==0x200f", "g.save();g.beginpath();"
                    "g.rect(x,y,w,h);g.clip();", "g.restore();", "c.height=ph;",
                    "drawphoto(c.getcontext(\"2d\"),0,0,p.w,ph,edits(),", "functionbreaktokens(text){",
                    "functionhardsplit(g,tok,maxw){", "functionlayouttext(g,p,ph,b,v,isfund){"):
            self.assertIn(tok, low, tok)
        self.assertNotIn("presets[$(", low)
        self.assertNotIn("badges[$(", low)
        self.assertIn('id="photo-status" aria-live="polite"', html)
        self.assertIn('data-locale="en" aria-pressed="true"', html)
        self.assertEqual(html.count('aria-pressed="false"'), 2)


class Delta1AblationTests(unittest.TestCase):
    """Regression tests for the R0 I-5 PoCs (v54_groupcv_ablation.py)."""

    def _rep(self):
        return A.load_report(str(COMP / "docs" / "v54_groupcv_ablation_report.json"))

    def test_out_json_refusals(self):
        tmp = _tmpdir(self)
        (tmp / "data" / "raw").mkdir(parents=True)
        with _patched(A, COMP=tmp):
            self.assertIn("data/", A.refuse_out_json(str(tmp / "data" / "new.json")))
            self.assertIn("data/", A.refuse_out_json(str(tmp / "data" / "raw" / "new.json")))
            self.assertIn("data/", A.refuse_out_json(str(tmp / "data" / "raw" / ".." / "new.json")))
            self.assertIsNone(A.refuse_out_json(str(tmp / "new.json")))
            os.symlink(str(tmp / "data"), str(tmp / "alias"))
            self.assertIsNotNone(A.refuse_out_json(str(tmp / "alias" / "new.json")))
            os.symlink(str(tmp / "nowhere.json"), str(tmp / "dangling.json"))
            self.assertIn("exists", A.refuse_out_json(str(tmp / "dangling.json")))
            self.assertIsNotNone(A.refuse_out_json(str(tmp / "missing_dir" / "new.json")))
            self.assertIsNotNone(A.refuse_out_json(""))
            rc, out, err = _quiet(A.main, ["run", "--data", str(tmp / "x.csv"), "--out-json",
                                           str(tmp / "data" / "new.json")])
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("data/", err)
        self.assertFalse(os.path.lexists(str(tmp / "data" / "new.json")))

    def test_check_report_bool_truncation_root(self):
        rep = self._rep()
        self.assertTrue(A.check_report(rep)["ok"])
        for root in ([], "x", 1, None):
            res = A.check_report(root)
            self.assertFalse(res["ok"])
            self.assertEqual(res["errors"], ["root_type"])
        t = copy.deepcopy(rep)
        t["gpu_hours"] = False
        self.assertFalse(A.check_report(t)["ok"])
        for key in ("shared_groups", "inner_shared_groups_max"):
            t = copy.deepcopy(rep)
            for p in t["overlap_proof"]:
                p[key] = False
            self.assertFalse(A.check_report(t)["ok"], key)
        t = copy.deepcopy(rep)
        t["overlap_proof"][0]["n_val"] = True
        self.assertFalse(A.check_report(t)["ok"])
        t = copy.deepcopy(rep)
        t["gate"]["student_candidates"]["x54_student"]["folds_improved"] = False
        self.assertFalse(A.check_report(t)["ok"])
        t = copy.deepcopy(rep)
        for k in t["per_fold"]:
            t["per_fold"][k] = t["per_fold"][k][:4]
        t["gate"] = A.gate(t["per_fold"], t["pooled"])
        res = A.check_report(t)
        self.assertFalse(res["ok"])
        self.assertTrue(any(e.startswith("per_fold_len_") for e in res["errors"]))
        t = copy.deepcopy(rep)
        t["per_fold"]["base_student"][0]["auc"] = float("inf")
        self.assertFalse(A.check_report(t)["ok"])
        t = copy.deepcopy(rep)
        t["pooled"]["base_student"]["auc"] = "0.7038"
        self.assertFalse(A.check_report(t)["ok"])
        t = copy.deepcopy(rep)
        t["overlap_proof"] = {"a": 1}
        self.assertFalse(A.check_report(t)["ok"])

    def test_load_report_hygiene(self):
        tmp = _tmpdir(self)
        good = (COMP / "docs" / "v54_groupcv_ablation_report.json").read_bytes()
        (tmp / "good.json").write_bytes(good)
        self.assertTrue(A.check_report(A.load_report(str(tmp / "good.json")))["ok"])
        for name, data in (("tab.json", b'{"a":\t1}\n'), ("dbl.json", b'{"a": 1}\n\n'),
                           ("both.json", b'{"a":\t1}\n\n'), ("cr.json", b'{"a": 1}\r\n'),
                           ("nolf.json", b'{"a": 1}'), ("hi.json", b'{"a": "\xc3\xa9"}\n')):
            (tmp / name).write_bytes(data)
            with self.assertRaises(ValueError, msg=name):
                A.load_report(str(tmp / name))
        os.symlink(str(tmp / "good.json"), str(tmp / "link.json"))
        os.symlink(str(tmp), str(tmp / "dirlink"))
        os.mkfifo(str(tmp / "fifo.json"))
        for p in (tmp / "link.json", tmp / "dirlink" / "good.json", tmp / "fifo.json", tmp):
            with self.assertRaises((ValueError, OSError), msg=str(p)):
                A.load_report(str(p))
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        script = str(COMP / "scripts" / "v54_groupcv_ablation.py")
        r = subprocess.run([sys.executable, "-I", "-B", "-W", "error", script, "check-report", "--report",
                            str(tmp / "link.json")], capture_output=True, env=env, timeout=60)
        self.assertEqual((r.returncode, r.stdout), (2, b""))
        r = subprocess.run([sys.executable, "-I", "-B", "-W", "error", script, "check-report", "--report",
                            str(COMP / "docs" / "v54_groupcv_ablation_report.json")], capture_output=True,
                           env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.decode("ascii"))["status"], "V54_GROUPCV_REPORT_GO")


class GroupCVTests(unittest.TestCase):
    def test_x54_is_label_free(self):
        seen = set()

        class Spy(dict):
            def get(self, key, default=None):
                seen.add(key)
                return dict.get(self, key, default)

            def __getitem__(self, key):
                seen.add(key)
                return dict.__getitem__(self, key)

        row = Spy(Age="24", Quantity="2", Fee="0", PhotoAmt="5", VideoAmt="1", Vaccinated="1", Dewormed="3",
                  Sterilized="1", Name="", Description="Call 12", Breed1="307", Breed2="0", RescuerID="r",
                  PetID="p", AdoptionSpeed="4")
        vals = A.x54_row(row)
        self.assertEqual(len(vals), len(A.X54_NAMES))
        self.assertFalse(seen & {"RescuerID", "PetID", "AdoptionSpeed"})
        self.assertEqual(vals[0], 1.0)
        self.assertEqual(vals[2], 2.0)
        self.assertEqual(vals[3], 1.0)
        self.assertEqual(vals[6], 1.0)
        self.assertEqual(vals[8], 1.0)
        self.assertEqual(A.x54_row({"Age": "nan", "Fee": "inf"})[7], 0.0)

    def test_repo_splitter_zero_overlap(self):
        groups = ["g%02d" % (i % 37) for i in range(400)]
        labels = [(i * 7 // 3) % 2 for i in range(400)]
        splits = A.repo_splits(labels, groups)
        proof = A.overlap_proof(groups, splits)
        self.assertEqual(len(proof), 5)
        self.assertEqual(sum(p["shared_groups"] for p in proof), 0)
        self.assertEqual(sum(p["n_val"] for p in proof), 400)
        self.assertEqual(splits, A.repo_splits(labels, groups))
        bad = [(list(range(0, 300)), list(range(299, 400)))]
        with self.assertRaises(ValueError):
            A.overlap_proof(groups, bad)
        with self.assertRaises(ValueError):
            A.overlap_proof(["a", "b", "c", "d"], [([0, 1], [2])])

    def test_committed_report(self):
        rep = A.load_report(str(COMP / "docs" / "v54_groupcv_ablation_report.json"))
        res = A.check_report(rep)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["verdict"], "KEEP_BASELINE_V522")
        self.assertEqual(rep["pooled"]["base_teacher"]["auc"], 0.7072)
        self.assertEqual(rep["pooled"]["base_student"]["auc"], 0.7038)
        self.assertEqual(rep["data"]["rows"], 14993)
        self.assertEqual(rep["data"]["groups"], 5595)
        for p in rep["overlap_proof"]:
            self.assertEqual(p["shared_groups"], 0)
            self.assertEqual(p["inner_shared_groups_max"], 0)
        tampered = copy.deepcopy(rep)
        tampered["overlap_proof"][2]["shared_groups"] = 1
        self.assertFalse(A.check_report(tampered)["ok"])
        tampered = copy.deepcopy(rep)
        tampered["gate"]["verdict"] = "ADOPT_CANDIDATE_FOR_REVIEW"
        self.assertFalse(A.check_report(tampered)["ok"])
        tampered = copy.deepcopy(rep)
        tampered["pooled"]["x54_student"]["auc"] = 0.75
        self.assertFalse(A.check_report(tampered)["ok"])

    def test_gate_rule(self):
        rep = A.load_report(str(COMP / "docs" / "v54_groupcv_ablation_report.json"))
        per_fold = copy.deepcopy(rep["per_fold"])
        pooled = copy.deepcopy(rep["pooled"])
        for f in per_fold["x54_student"]:
            f["auc"] = round(f["auc"] + 0.01, 6)
        pooled["x54_student"]["auc"] = pooled["base_student"]["auc"] + 0.002
        g = A.gate(per_fold, pooled)
        self.assertEqual(g["verdict"], "ADOPT_CANDIDATE_FOR_REVIEW")
        self.assertEqual(g["recommended"], ["x54_student"])
        pooled["x54_student"]["auc"] = pooled["base_student"]["auc"] + 0.0005
        self.assertEqual(A.gate(per_fold, pooled)["verdict"], "KEEP_BASELINE_V522")


_O, _C = "/" + "*", "*" + "/"
D2_JS_POCS = (
    "var a = \"x" + SL2 + "\"; el['inner' + " + _O + "c" + _C + " 'HTML'] = s;",
    "var a = \"x" + SL2 + "\"; document" + _O + "c" + _C + ".write('x');",
    "var a = \"x" + SL2 + "\"; var u = 'ht' + " + _O + "c" + _C + " 'tps:' + '/' + " + _O + "c" + _C + " '/" + EVIL +
    "/a';",
    "var a = \"x" + SL2 + "\"; var d = 'da' + " + _O + "c" + _C + " 'ta:text/html,1';",
    "var a = \"x" + SL2 + "\"; var d = 'bl' + " + _O + "c" + _C + " 'ob:x';",
    "var a = \"x" + _O + "\";\nel['inner' + " + _O + "c" + _C + " 'HTML'] = s;\nvar b = \"" + _C + "\";",
)
D2_HTML_POCS = (
    "<button id=\"x\"onclick=\"x()\">", "<button id='x'onclick='x()'>", "<div class=\"a\"style=\"color:red\">",
    "<button type=\"button\"formaction=\"/evil\">", "<div style" + " " * 9 + "=\"color:red\">",
    "<button onclick" + " " * 9 + "=\"x()\">", "<button formaction" + " " * 9 + "=\"/evil\">",
    "<div style" + " " * 40 + "=\"color:red\">", "<p class='a'onmouseover='x()'>",
)


def _flood_ids(ids, n):
    return sorted(i for i in ids if len(i) == 9)[:n]


def _flood_cases(ids, lengths, tag):
    """72 KiB prefix floods (D1-I-1): 2048 / 1500 distinct 9-char ID prefixes at start, end, and both ends
    behind JS escapes (which forces a second, decoded-view scan of the whole run)."""
    p2048, p1500 = "".join(_flood_ids(ids, 2048)), "".join(_flood_ids(ids, 1500))
    fn = (lambda s: V.id_hits(s, ids, lengths))
    return {
        tag + "_2048_start": (fn, p2048 + "z" * (KIB72 - len(p2048))),
        tag + "_2048_end": (fn, "z" * (KIB72 - len(p2048)) + p2048),
        tag + "_1500_end": (fn, "z" * (KIB72 - len(p1500)) + p1500),
        tag + "_2048_both_ends_esc": (fn, "\\u0061" + "z" * (KIB72 - len(p2048) - 12) + p2048 + "\\u0062"),
        tag + "_2048_twice_both_esc": (fn, "\\u0061" + p2048 + "z" * (KIB72 - 2 * len(p2048) - 12) + p2048 +
                                       "\\u0062"),
    }


def _sandbox(case, js_extra="", html_extra=""):
    """Private copy of every file run_check reads, with optional JS / HTML injections and a re-pinned
    manifest, so that only the scanners decide the verdict."""
    tmp = _tmpdir(case)
    for rel in tuple(V.ADDED) + tuple(V.FROZEN):
        dst = tmp / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(V.read_regular(rel))
    bdir = tmp / "web" / "v54_poster"
    if js_extra:
        (bdir / "app.js").write_bytes((_bundle_text("app.js") + js_extra + "\n").encode("ascii"))
    if html_extra:
        html = _bundle_text("index.html")
        (bdir / "index.html").write_bytes(html.replace("<main>", "<main>" + html_extra, 1).encode("ascii"))
    files = {n: (bdir / n).read_bytes() for n in V.BUNDLE_FILES}
    man = V.manifest_text(files).encode("ascii")
    (bdir / "MANIFEST.json").write_bytes(man)
    return tmp, V.sha256_bytes(man)


class Delta2VerifierTests(unittest.TestCase):
    """Regression tests for every Delta-1 PoC of D1-I-1..D1-I-3 (Item 594 Delta-2)."""

    def test_d1_i2_string_aware_strip_comments(self):
        self.assertEqual(V.strip_comments("var a = \"x" + SL2 + "\"; b" + _O + "c" + _C + "d"), "var a = \"x" + SL2 +
                         "\"; b d")
        self.assertEqual(V.strip_comments("'a" + _O + "' + b" + SL2 + "c\nz"), "'a" + _O + "' + b \nz")
        self.assertEqual(V.strip_comments("`t" + SL2 + "\n" + _O + "`x" + _O + "y" + _C), "`t" + SL2 + "\n" + _O +
                         "`x ")
        self.assertEqual(V.strip_comments("\"a\\\"" + SL2 + "\" q" + SL2 + "r"), "\"a\\\"" + SL2 + "\" q ")
        self.assertEqual(V.strip_comments("'a\\\n" + SL2 + "' q"), "'a\\\n" + SL2 + "' q")
        # Unterminated literals stop at the newline (quotes) or run to the end (backtick); comments resume.
        self.assertEqual(V.strip_comments("\"open\n" + _O + "c" + _C + "x"), "\"open\n x")
        self.assertEqual(V.strip_comments("`open " + _O + "c" + _C), "`open " + _O + "c" + _C)
        self.assertEqual(V.strip_comments(_O + "\"" + _C + "z\""), " z\"")
        self.assertEqual(V.strip_comments_naive("\"x" + SL2 + "\"; y"), "\"x ")

    def test_d1_i2_js_pocs_blocked(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual(V.scan_css_js(css, js), [])
        self.assertEqual((V.count_banned(js), V.count_external_urls(js)), (0, 0))
        for p in D2_JS_POCS:
            j = js + "\n" + p + "\n"
            n = V.count_banned(j) + V.count_external_urls(j) + len(V.scan_css_js(css, j))
            self.assertGreater(n, 0, p)
        self.assertGreater(V.count_banned(js + "\n" + D2_JS_POCS[0] + "\n"), 0)
        self.assertGreater(V.count_banned(js + "\n" + D2_JS_POCS[1] + "\n"), 0)
        self.assertGreater(V.count_external_urls(js + "\n" + D2_JS_POCS[2] + "\n"), 0)
        self.assertIn("data_blob_scheme", V.scan_css_js(css, js + "\n" + D2_JS_POCS[3] + "\n"))
        self.assertIn("data_blob_scheme", V.scan_css_js(css, js + "\n" + D2_JS_POCS[4] + "\n"))
        self.assertGreater(V.count_banned(js + "\n" + D2_JS_POCS[5] + "\n"), 0)

    def test_d1_i3_html_pocs_refused(self):
        html = _bundle_text("index.html")
        self.assertEqual(V.check_html(html), [])
        for p in D2_HTML_POCS:
            self.assertNotEqual(V.check_html(html.replace("<main>", "<main>" + p, 1)), [], p)

    def test_d1_i1_prefix_flood_semantics(self):
        ids = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
        p = _flood_ids(ids, 2048)
        self.assertEqual(V._START_BUDGET, 64)

        def brute(s):
            """Per distinct alphanumeric run (raw and decoded views), distinct IDs inside it, summed."""
            runs = set(V._RUN_RE.findall(s.lower())) | set(V._RUN_RE.findall(V.decoded_view(s).lower()))
            total = 0
            for r in runs:
                total += len({w for n in (9, 32) for w in (r[k:k + n] for k in range(len(r) - n + 1)) if w in ids})
            return total

        long_id = "%032x" % (5 * 104729)
        probes = ["z" * 100 + "".join(p), "\\u0061" + "".join(p) + "\\u0062", "".join(p[:100]) + long_id,
                  "".join(p[:10]) + long_id, "q" + long_id[:31], long_id + "".join(p[:64]) + long_id,
                  "".join(p[:65]) + "-" + long_id, "0" * 200, "\\u0061" + "0" * 200 + long_id + "\\u0062"]
        for s in probes:
            self.assertEqual(V.id_hits(s, ids, [9, 32]), brute(s), s[:40])
        self.assertGreaterEqual(V.id_hits(probes[0], ids, [9, 32]), 2048)

    def test_end_to_end_sandbox(self):
        tmp, pin = _sandbox(self)
        with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
            ok, out = V.run_check(None)
        self.assertTrue(ok, out["checks"])
        bad_js = "\n".join(D2_JS_POCS[1:4])
        tmp, pin = _sandbox(self, js_extra=bad_js, html_extra="".join(D2_HTML_POCS[:4]))
        with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
            ok, out = V.run_check(None)
        self.assertFalse(ok)
        self.assertEqual(out["status"], "V54_POSTER_NO_GO")
        for k in ("html_csp_structure", "bundle_banned_api_zero", "external_urls_zero", "css_js_no_data_blob_scheme"):
            self.assertFalse(out["checks"][k], k)
        self.assertTrue(out["checks"]["manifest_parity"])
        for i, p in enumerate(D2_JS_POCS + D2_HTML_POCS):
            kw = {"js_extra": p} if i < len(D2_JS_POCS) else {"html_extra": p}
            tmp, pin = _sandbox(self, **kw)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)


def _cw(s):
    """PoC builder: "<c>" -> a /*c*/ block comment, "<L>" -> a line-comment opener (kept out of the source)."""
    return s.replace("<c>", _O + "c" + _C).replace("<L>", SL2)


D3_JS_POCS = tuple(_cw(p) for p in (
    # Group A: one template literal, "x//" in its text and the payload inside ${...} (D2-I-1 #1-#5).
    "var s = `x<L>${ document<c>.write('x') }`;",
    "var s = `x<L>${ el['inner' + <c> 'HTML'] }`;",
    "var s = `x<L>${ 'ht' + <c> 'tps:' + '/' + <c> '/" + EVIL + "/a' }`;",
    "var s = `x<L>${ 'da' + <c> 'ta:text/html,1' }`;",
    "var s = `x<L>${ 'bl' + <c> 'ob:x' }`;",
    # Group B: same-line "x//" string plus a regex literal holding a quote (D2-I-1 #6-#11).
    "var a = \"x<L>\"; var r = /\"/; el['inner' + <c> 'HTML'] = s;",
    "var a = \"x<L>\"; var r = /'/; document<c>.write('x');",
    "var a = \"x<L>\"; var r = /`/; var u = 'ht' + <c> 'tps:' + '/' + <c> '/" + EVIL + "/a';",
    "var a = \"x<L>\"; var r = /\"/; var d = 'da' + <c> 'ta:text/html,1';",
    "var a = \"x<L>\"; var r = /\"/; var d = 'bl' + <c> 'ob:x';",
    "var x = 1; var r = /\"/; var y = \"a<L>\"; document<c>.write('x');",
    # Group C: multi-line "x/*" string plus a backtick regex literal (D2-I-1 #12).
    "var a = \"x" + _O + "\";\nvar r = /`/;\nel['inner' + <c> 'HTML'] = s;\nvar b = \"`" + _C + "\";",
    # Group D: line comments only, "x//" string plus a backtick regex literal (D2-I-1 #13).
    "var a = \"x<L>\"; var r = /`/; el['inner' + <L>c\n'HTML'] = s; var b = \"`\";",
))
D3_JS_EXTRA = tuple(_cw(p) for p in (
    "if (x) /\"/; var a = \"x<L>\"; document<c>.write('x');",
    "var s = `${`${ <c> document<c>.write('x') }`}`;",
    "while (a) /\"/; var q = \"x<L>\"; document<c>.write(1);",
    "for (;;) /'/; var q = 'x<L>'; document<c>.write(1);",
    "if <c> (x) /\"/; var a = \"x<L>\"; document<c>.write('x');",
    "if (x) /\"/; (a) / \"/\" + \"<L>\" + document<c>.write(1);",
    "x = a / b; if (f(a)) /'/; var q = 'x<L>'; document<c>.write(1);",
    "if (g((a)) / 2) /'/; var q = 'x<L>'; document<c>.write(1);",
    "if (a) if (b) /\"/; var q = \"x<L>\"; document<c>.write(1);",
    "return /\"/; var q = \"x<L>\"; document<c>.write(1);",
    "x = /[\"/]\"/; var q = \"x<L>\"; document<c>.write(1);",
    "x = {} / \"/\" + \"<L>\" + document<c>.write(1);",
    "x = a++ / \"/\" + \"<L>\" + document<c>.write(1);",
    "var await = 1; x = await / \"/\" + \"<L>\" + document<c>.write(1);",
    "x = [] / \"/\" + \"<L>\" + document<c>.write(1);",
    "x = a <!-- " + _O + "\ndocument<c>.write(1); <L>" + _C,
    "x = 1;\n<c> --> " + _O + "\ndocument<c>.write(1); <L>" + _C,
    "x = 1; " + _O + "\n" + _C + "--> " + _O + "\ndocument<c>.write(1); <L>" + _C,
    "var s = `a${ `b${ /`/.source }c<L>` }d`; document<c>.write(1);",
))


class Delta3VerifierTests(unittest.TestCase):
    """Regression tests for D2-I-1 (Item 594 Delta-3): the JS-aware comment scanner."""

    def test_d2_i1_pocs_blocked(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual(V.scan_css_js(css, js), [])
        self.assertEqual((V.count_banned(js), V.count_external_urls(js)), (0, 0))
        kinds = "BBUDDBBUDDBBB"
        self.assertEqual(len(D3_JS_POCS), len(kinds))
        for p, kind in zip(D3_JS_POCS, kinds):
            j = js + "\n" + p + "\n"
            if kind == "B":
                self.assertGreater(V.count_banned(j), 0, p)
            elif kind == "U":
                self.assertGreater(V.count_external_urls(j), 0, p)
            else:
                self.assertIn("data_blob_scheme", V.scan_css_js(css, j), p)
        for p in D3_JS_EXTRA:
            j = js + "\n" + p + "\n"
            n = V.count_banned(j) + V.count_external_urls(j) + len(V.scan_css_js(css, j))
            self.assertGreater(n, 0, p)

    def test_d2_i1_scanner_semantics(self):
        f = V.strip_comments
        cases = [
            ("var s = `x<L>${ a<c>b }<L>`;", "var s = `x<L>${ a b }<L>`;"),
            ("if (x) /\"/; y<c>", "if (x) /\"/; y "),
            ("a = b / c; <L>z\nq", "a = b / c;  \nq"),
            ("x = /a\\/" + _O + "b/g; y<c>", "x = /a\\/" + _O + "b/g; y "),
            ("x = /[/" + _O + "]/; y<c>", "x = /[/" + _O + "]/; y "),
            ("x = a / b / <c>3", "x = a / b /  3"),
            ("f(a) / 2 / <c>3", "f(a) / 2 /  3"),
            ("x.if(a) / 2 / <c>3", "x.if(a) / 2 /  3"),
            ("if (a(b)) /x\\/*/.test(s)<c>", "if (a(b)) /x\\/*/.test(s) "),
            ("for await (x of y) /'/; z = 'q<L>'<c>", "for await (x of y) /'/; z = 'q<L>' "),
            ("return /'/; z = 'q<L>'<c>", "return /'/; z = 'q<L>' "),
            ("x.return / 2; '<L>'<c>", "x.return / 2; '<L>' "),
            ("`a${ {b: 1} }<L>` + c<c>", "`a${ {b: 1} }<L>` + c "),
            ("`a${ `b${ c<c> }<L>` }d`", "`a${ `b${ c  }<L>` }d`"),
            ("`a${ \"}\" + '}' }<L>` + c<c>", "`a${ \"}\" + '}' }<L>` + c "),
            ("#!node " + _O + "\nx<c>", " \nx "),
            ("a <!-- b\nc", "a  \nc"),
            ("a\n --> b\nc", "a\n  \nc"),
            ("a --> b<c>", "a --> b "),
            ("a <L>x\n<L>y\n" + _O + "z" + _C + "\nb", "a  \nb"),
            ("\"open\n<c>x", "\"open\n x"),
            ("`open <c>", "`open <c>"),
            ("x = '\\'' + \"\\\"\" + `\\``<c>", "x = '\\'' + \"\\\"\" + `\\`` "),
        ]
        for src, want in cases:
            self.assertEqual(f(_cw(src)), _cw(want), src)
        self.assertEqual(V._js_strip(_cw("x = {} / 2 + '/<c>'"))[0], _cw("x = {} / 2 + '/ '"))
        self.assertEqual(V._js_strip(_cw("x = {} / 2 + '/<c>'"), True)[0], _cw("x = {} / 2 + '/<c>'"))
        self.assertEqual(len(V.js_comment_views(_cw("a / b <c>"))), 2)
        for amb in ("} / 2 <c>", "a++ / 2 <c>", "await / 2 <c>", "} <c> / 2"):
            self.assertEqual(len(V.js_comment_views(_cw(amb))), 3, amb)

    def test_d2_i1_case_views_cover_flip(self):
        p = _cw("x = {} / \"/\" + \"<L>\" + document<c>.write(1);")
        self.assertIn("document.write(1);", "".join(V.case_views(p)))
        self.assertEqual(V.strip_comments(_cw("<L>a\nb")), " \nb")

    def test_d2_i1_end_to_end_sandbox(self):
        for p in D3_JS_POCS + D3_JS_EXTRA:
            tmp, pin = _sandbox(self, js_extra=p)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)
            self.assertTrue(out["checks"]["manifest_parity"], p)


EVIL_URL = "var u = 'ht' + <c> 'tps:' + '/' + <c> '/" + EVIL + "/a';"
DOC_W = "document<c>.write('x');"
# Delta-3 review PoCs (all node --check rc=0). D3-I-1: a backslash-newline inside a line / Annex-B comment.
D4_I1_POCS = tuple(_cw(p) for p in (
    "<L> \\\n" + DOC_W,
    "<L> \\\nel['inner' + <c> 'HTML'] = s;",
    "<L> \\\n" + EVIL_URL,
    "<L> \\\nvar d = 'da' + <c> 'ta:text/html,1';",
    "var a = \"x<L>\"; <!-- \\\n" + DOC_W,
    "var a = \"x" + _O + "\";\n--> \\\n" + DOC_W + "\nvar b = \"" + _C + "\";",
))
# D3-I-2: (a) "(" inside a string, (b) debugger/break/continue, (c) for <c> await, (d) dual ambiguities.
D4_I2_POCS = tuple(_cw(p) for p in (
    "var x = 1; <c> (\"(\") / \"/\"; var a = \"x<L>\"; " + DOC_W,
    "debugger\n/\"/; var a = \"x<L>\"; " + DOC_W,
    "debugger\n/`/; var a = \"x<L>\"; " + EVIL_URL + " var z = \"`\";",
    "while (0) { break\n/\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "while (0) { continue\n/\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "async function f(y) { for <c> await (var x of y) /\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "var x = {} / `a/`;\nfunction f() {} /\"/; var a = \"x<L>\"; " + DOC_W + "\nvar z = \"`\";",
    "var x = {} / `a/`;\nfunction f() {} /\"/; var a = \"x<L>\"; " + EVIL_URL + "\nvar z = \"`\";",
    "var x = {} / `a/`;\nfunction f() {} /\"/; var a = \"x<L>\"; var d = 'da' + <c> 'ta:text/html,1';\nvar z = \"`\";",
    "var p = 1; var x = p++ / `a/`;\nvar y = {} / `b/`; var a = \"x<L>\"; " + DOC_W + "\nvar z = \"`\";",
    "var of = 1; var x = of / `a/`;\nfunction f() {} /\"/; var a = \"x<L>\"; " + DOC_W + "\nvar z = \"`\";",
))
# Further node --check rc=0 variants found while fixing D3-I-2 (labelled jumps, extends, prefix ++ on a
# regex member, more comment placements, dual "of", strings with "(" in a paren chain, a ":" before a regex).
D4_EXTRA = tuple(_cw(p) for p in (
    "foo: while (0) { break foo\n/\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "foo: while (0) { continue foo\n/\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "foo: while (0) { break <c> foo <c>\n/\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "class A extends /\"/ {}; var a = \"x<L>\"; " + DOC_W,
    "var x = ++/\"/.lastIndex; var a = \"x<L>\"; " + DOC_W,
    "async function f(y) { for <c> await <c> (var x of y) /\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "async function f(y) { for\n<c>\nawait (var x of y) /\"/; var a = \"x<L>\"; " + DOC_W + " }",
    "debugger <c>\n/\"/; var a = \"x<L>\"; " + DOC_W,
    "var of = 1; var x = of / `a/`;\nfor (var y of /\"/) ; var a = \"x<L>\"; " + DOC_W + "\nvar z = \"`\";",
    "var x = 1; <c> ('(', \"(\") / \"/\"; var a = \"x<L>\"; " + DOC_W,
    "switch (1) { default: /\"/; } var a = \"x<L>\"; " + DOC_W,
))


def _hits(css, js, p):
    j = js + "\n" + p + "\n"
    return V.count_banned(j) + V.count_external_urls(j) + len(V.scan_css_js(css, j))


class Delta4VerifierTests(unittest.TestCase):
    """Regression tests for D3-I-1..D3-I-3 (Item 594 Delta-4)."""

    def test_d3_i1_comment_before_continuation(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        for p in D4_I1_POCS:
            self.assertGreater(_hits(css, js, p), 0, p)
        self.assertIn("document.write('x');", "".join(V.case_views(D4_I1_POCS[0])))
        self.assertIn("data_blob_scheme", V.scan_css_js(css, js + "\n" + D4_I1_POCS[3] + "\n"))
        self.assertGreater(V.count_external_urls(js + "\n" + D4_I1_POCS[2] + "\n"), 0)
        # Continuations are still joined inside string literals (after comment stripping).
        self.assertIn("document.write", "".join(V.case_views(_cw("var s = 'docu\\\nment<c>.write';"))))
        self.assertIn("document.write", "".join(V.case_views(_cw("<c>var s = 'docu\\\nment.write';"))))

    def test_d3_i2_scanner_pocs(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual(V.js_scan(js)[1], False)
        self.assertEqual((V.count_banned(js), V.count_external_urls(js)), (0, 0))
        for p in D4_I2_POCS + D4_EXTRA:
            self.assertGreater(_hits(css, js, p), 0, p)
        # (d): two ambiguous slashes are refused even when both readings look clean.
        for p in D4_I2_POCS[6:]:
            self.assertTrue(V.js_scan(p)[1], p)
            self.assertGreater(V.count_banned(p), 0, p)

    def test_d3_i2_scanner_semantics(self):
        f = V.strip_comments
        cases = [
            ("x = 1; (\"(\") / 2 / <c>3", "x = 1; (\"(\") / 2 /  3"),
            ("x = 1; ('(', \")\") / 2 / <c>3", "x = 1; ('(', \")\") / 2 /  3"),
            ("(a); if (b) /'/; z = 'q<L>'<c>", "(a); if (b) /'/; z = 'q<L>' "),
            ("debugger\n/'/; z = 'q<L>'<c>", "debugger\n/'/; z = 'q<L>' "),
            ("break\n/'/; z = 'q<L>'<c>", "break\n/'/; z = 'q<L>' "),
            ("continue\n/'/; z = 'q<L>'<c>", "continue\n/'/; z = 'q<L>' "),
            ("class A extends /'/ {} z = 'q<L>'<c>", "class A extends /'/ {} z = 'q<L>' "),
            ("x.debugger / 2 / <c>3", "x.debugger / 2 /  3"),
            ("for <c> await (x of y) /'/; z = 'q<L>'<c>", "for   await (x of y) /'/; z = 'q<L>' "),
            ("for <c> await <c> (x of y) /'/; z = 'q<L>'<c>", "for   await   (x of y) /'/; z = 'q<L>' "),
            ("x.for <c> await (y) / 2 / <c>3", "x.for   await (y) / 2 /  3"),
            ("x = a <L> c\u2028b<c>", "x = a  \u2028b "),
        ]
        for src, want in cases:
            self.assertEqual(f(_cw(src)), _cw(want), src)
        self.assertEqual(V._js_strip(_cw("a = {} / 2 <c>"))[1], 1)
        # One ambiguity: both readings are kept (3 views), never refused; ambiguous slashes never resolve in a
        # chunk, so every one of them is counted.
        for amb in ("} / 2 <c>", "a++ / 2 <c>", "await / 2 <c>", "} <c> / 2", "of / 2 <c>", "x = ++/a/.b <c>",
                    "x = {} / `a/` <c>"):
            views, refused = V.js_scan(_cw(amb))
            self.assertEqual((len(views), refused), (3, False), amb)
        for two in ("} / 2; } / 2 <c>", "a++ / b-- / 2 <c>", "of / of / 2 <c>", "x = {} / 2; y = {} / 3 <c>",
                    "} / 2 + 'x' + {} / 3 <c>"):
            self.assertEqual(V.js_scan(_cw(two)), ([], True), two)
        self.assertTrue(V.js_scan(_cw("l: { break l <c> / 2 / 3 }"))[1])
        self.assertFalse(V.js_scan(_cw("l: { break l; } x / 2 <c>"))[1])
        # Fail closed: the labelled-jump check also fires inside literals.
        self.assertTrue(V.js_scan(_cw("var s = 'break it / 2' <c>"))[1])
        # Step budget: text needing more than JS_STEP_LIMIT Python steps is refused; real bundles need few.
        self.assertTrue(V.js_scan(SL2 + "\n" + "a.return/x/" * 4096)[1])
        self.assertFalse(V.js_scan(SL2 + "\n" + "a.return/x/" * 64)[1])
        for rel in ("web/v54_poster/app.js", "web/v54/app.js", "web/v52/app_v52.js"):
            t = (COMP / rel).read_bytes().decode("utf-8")
            with _patched(V, JS_STEP_LIMIT=V.JS_STEP_LIMIT // 8):
                self.assertLess(V._js_strip(t)[1], V.JS_AMB_LIMIT, rel)
            self.assertFalse(V.js_scan(t)[1], rel)

    def test_d3_i3_views_and_refusals(self):
        # Comment stripping runs once, on the raw text; escapes are decoded on the stripped views.
        calls = []
        real = V.js_scan
        with _patched(V, js_scan=lambda t: calls.append(t) or real(t)):
            cv = V.case_views(_cw("\\u0064ocument<c>.write(1);"))
        self.assertEqual(len(calls), 1)
        self.assertIn("document.write(1);", cv)
        self.assertIn("document.write", "".join(V.case_views(_cw("'a\\u002f\\u002fb'; docu<c>ment.write"))))
        # Non-ASCII deep text is refused (the bundle must be ASCII); shallow views are not.
        for t in ("var a = 1;\u2028", SL2 + " x\u2028" + _cw(DOC_W), "\u00e9"):
            self.assertTrue(V.case_views(t).refused, t)
            self.assertGreater(V.count_banned(t), 0, t)
        self.assertFalse(V.case_views("\u00e9", deep=False).refused)
        self.assertEqual(V.count_privacy("caf\u00e9", deep=False), 0)
        self.assertEqual(V.count_external_urls("caf\u00e9"), 0)
        # The translate-based squeeze equals the regex on every code point.
        ws = [c for c in range(0x110000) if V._WS_RE.match(chr(c))]
        self.assertEqual(sorted(V._WS_TBL), ws)
        sample = "".join(map(chr, ws)) + "a b\tc\x00d\x7fe\u3000f\u2028g"
        self.assertEqual(V._squeeze(sample), V._WS_RE.sub("", sample))
        self.assertEqual(V._squeeze(sample.encode("ascii", "ignore").decode()), "abcdefg")

    def test_d3_i3_trie_counts_match_str_count(self):
        """count_tokens is 0 exactly when no token occurs (per-token str.count), on every token list."""
        lists = (V.BANNED_BUNDLE, V.URL_TOKENS, V.HOME_TOKENS + V.DENY_IDENTITY + V.SECRETS)
        samples = [_bundle_text(n) for n in ("index.html", "app.css", "app.js")]
        samples += [p for p in D2_JS_POCS + D3_JS_POCS + D3_JS_EXTRA + D4_I1_POCS + D4_I2_POCS + D4_EXTRA]
        for toks in lists:
            rxw, rxo = V._token_res(tuple(toks))
            for t in toks:
                rx = rxw if V._WS_RE.search(t) else rxo
                self.assertEqual(rx.findall("zz" + t + "zz"), [t], t)
                samples.append("q" + t[:-1] + t + t[1:] + "q")
            for s in samples:
                plain, low, _ = V.all_views(s)
                want = sum(v.count(t) for t in toks for v in (plain if V._WS_RE.search(t) else low))
                self.assertEqual(V.count_tokens(s, toks) == 0, want == 0, (toks[0], s[:60]))

    def test_d3_end_to_end_sandbox(self):
        for p in D4_I1_POCS + D4_I2_POCS + D4_EXTRA:
            tmp, pin = _sandbox(self, js_extra=p)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)
            self.assertTrue(out["checks"]["manifest_parity"], p)
            self.assertFalse(out["checks"]["bundle_banned_api_zero"] and out["checks"]["external_urls_zero"] and
                             out["checks"]["css_js_no_data_blob_scheme"], p)


# D4-B-1: a "/" (or a quote) inside a regex character class followed by a division (node --check rc=0).
D5_B1_POCS = tuple(_cw(p) for p in (
    "var a = \"x<L>\"; var r = /[/\"/]/ / 1; document<c>.write(\"x\"); var z = '\"';",
    "var a = \"x<L>\"; var x = /[/]/ / \"/\"; document<c>.write(\"x\"); var z = '\"';",
    "var a = \"x<L>\"; var x = /[/]/ / \"/\"; el[\"inner\" + <c> \"HTML\"] = s; var z = '\"';",
    "var a = \"x<L>\"; var x = /[/]/ / \"/\"; var u = \"ht\" + <c> \"tps:\" + \"/\" + <c> \"/" + EVIL +
    "/a\"; var z = '\"';",
    "var a = \"x<L>\"; var x = /[/]/ / `/`; document<c>.write(\"x\"); var z = \"`\";",
    "var a = \"x<L>\"; var r = /[/\"/]/ / 1; var d = \"da\" + <c> \"ta:text/html,1\"; var z = '\"';",
))
D5_DW = "document<c>.write(\"x\"); var z = '\"';"
D5_EVIL = "var u = \"ht\" + <c> \"tps:\" + \"/\" + <c> \"/" + EVIL + "/a\"; var z = '\"';"
# D4-I-1: white space, a newline or a comment after a member "." / "?." before a keyword-named property.
D5_I1_POCS = tuple(_cw(p) for p in (
    "var a = \"x<L>\"; var x = { return: 1 }; x . return / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { return: 1 }; x . return / \"/\"; el[\"inner\" + <c> \"HTML\"] = s; var z = '\"';",
    "var a = \"x<L>\"; var x = { return: 1 }; x . return / \"/\"; " + D5_EVIL,
    "var a = \"x<L>\"; var x = { return: 1 }; x . return / \"/\"; var d = \"da\" + <c> \"ta:text/html,1\"; "
    "var z = '\"';",
    "var a = \"x<L>\"; var x = { return: 1 }; x ?. return / \"/\"; " + D5_DW,
    "var a = \"x" + _O + "\";\nvar x = { return: 1 }; x.\nreturn / \"/\"; document<c>.write(\"x\"); var z = '\"" +
    _C + "';",
    "var a = \"x<L>\"; var x = { return: 1 }; x.<c>return / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { return: 1 }; x.<c>return / `/`; var u = 'ht' + <c> 'tps:' + '/' + <c> '/" + EVIL +
    "/a'; var z = \"`\";",
    "var a = \"x<L>\"; var x = { return: 1 }; x?.<c>return / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { if: function(){ return 1; } }; x.<c>if (1) / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { if: function(){ return 1; } }; x?.<c>if (1) / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { while: function(){ return 1; } }; x.<c>while (1) / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { if: function(){ return 1; } }; if (x . if (1) / \"/\") {} " + D5_DW,
    "var a = \"x<L>\"; var x = { if: function(){ return 1; } }; if (x . if (1) / \"/\") {} " + D5_EVIL,
))
# Further node --check rc=0 variants: other keywords, U+2028-free newlines, comment runs, "?." with spaces,
# a comment before the dot, a member keyword call nested in a condition chain, and a class-escaped "]".
D5_EXTRA = tuple(_cw(p) for p in (
    "var a = \"x<L>\"; var x = { typeof: 1 }; x\n.\ntypeof / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { in: 1 }; x . in / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { delete: 1 }; x <c> . <c> delete / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { return: 1 }; x. <c>\n<c> return / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { void: 1 }; x ?.\n void / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { for: function(){ return 1; } }; x.<c>for (1) / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = { with: function(){ return 1; } }; while (x ?.\nwith (1) / \"/\") {} " + D5_DW,
    "var a = \"x<L>\"; var x = /[\\]/]/ / \"/\"; " + D5_DW,
    "var a = \"x<L>\"; var x = 1; if (x) /[/\"]/ / 1; " + D5_DW,
))


class Delta5VerifierTests(unittest.TestCase):
    """Regression tests for D4-B-1 and D4-I-1 (Item 594 Delta-5)."""

    def test_d4_pocs_blocked(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        for p in D5_B1_POCS + D5_I1_POCS + D5_EXTRA:
            self.assertGreater(_hits(css, js, p), 0, p)
            self.assertEqual(V._js_strip(p)[1], 0, p)

    def test_d4_b1_regex_class_semantics(self):
        f = V.strip_comments
        lit = V._JS_RX_LIT
        cases = [
            ("x = /[/]/ / '/' <c>", "x = /[/]/ / '/'  "),
            ("x = /[/\"/]/ / 1 <c>", "x = /[/\"/]/ / 1  "),
            ("x = /[\\]/]/ / 2 <c>", "x = /[\\]/]/ / 2  "),
            ("x = /a\\/[/]b/g / 2 <c>", "x = /a\\/[/]b/g / 2  "),
            ("x = /[[[/]/ / 2 <c>", "x = /[[[/]/ / 2  "),
            ("if (a) /[/)]/.test(b) <c>", "if (a) /[/)]/.test(b)  "),
        ]
        for src, want in cases:
            self.assertEqual(f(_cw(src)), _cw(want), src)
        self.assertEqual(lit("/[/]/g;").group(), "/[/]/g")
        self.assertEqual(lit("/[a/b\n/").group(), "/[a/b")
        self.assertEqual(lit("/a[b\\]c/\n").group(), "/a[b\\]c/")
        self.assertEqual(lit("/ab\n").group(), "/ab")
        self.assertEqual(lit("/[" + "[" * 40 + SL2).group(), "/[" + "[" * 40 + SL2)

    def test_d4_i1_member_keyword_semantics(self):
        f = V.strip_comments
        cases = [
            ("x . return / 2 / <c>3", "x . return / 2 /  3"),
            ("x ?. return / 2 / <c>3", "x ?. return / 2 /  3"),
            ("x.\nreturn / 2 / <c>3", "x.\nreturn / 2 /  3"),
            ("x.<c>return / 2 / <c>3", "x. return / 2 /  3"),
            ("x?.<c> <c>return / 2 / <c>3", "x?. return / 2 /  3"),
            ("x.<c>if (1) / 2 / <c>3", "x. if (1) / 2 /  3"),
            ("if (x . if (1) / 2) /'/; z = 'q<L>'<c>", "if (x . if (1) / 2) /'/; z = 'q<L>' "),
            ("return /'/; z = 'q<L>'<c>", "return /'/; z = 'q<L>' "),
            ("x = 1.<c>return /'/; z = 'q<L>'<c>", "x = 1. return /'/; z = 'q<L>' "),
            ("x = [...<c>y]; return /'/; z = 'q<L>'<c>", "x = [... y]; return /'/; z = 'q<L>' "),
            ("x.y <c> return /'/; z = 'q<L>'<c>", "x.y   return /'/; z = 'q<L>' "),
            ("if (a) <c> if (b) /'/; z = 'q<L>'<c>", "if (a)   if (b) /'/; z = 'q<L>' "),
            ("for <c> await (x of y) /'/; z = 'q<L>'<c>", "for   await (x of y) /'/; z = 'q<L>' "),
            ("x.<c>for <c> await (y) / 2 / <c>3", "x. for   await (y) / 2 /  3"),
        ]
        for src, want in cases:
            self.assertEqual(f(_cw(src)), _cw(want), src)
        for rel in ("web/v54_poster/app.js", "web/v54/app.js", "web/v52/app_v52.js"):
            t = (COMP / rel).read_bytes().decode("utf-8")
            with _patched(V, JS_STEP_LIMIT=V.JS_STEP_LIMIT // 8):
                self.assertLess(V._js_strip(t)[1], V.JS_AMB_LIMIT, rel)
            self.assertFalse(V.js_scan(t)[1], rel)

    def test_d4_end_to_end_sandbox(self):
        for p in D5_B1_POCS + D5_I1_POCS + D5_EXTRA:
            tmp, pin = _sandbox(self, js_extra=p)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)
            self.assertTrue(out["checks"]["manifest_parity"], p)
            self.assertFalse(out["checks"]["bundle_banned_api_zero"] and out["checks"]["external_urls_zero"] and
                             out["checks"]["css_js_no_data_blob_scheme"], p)

    def test_d4_b1_class_bombs_small(self):
        """The 25-40 B exponential class bombs of D4-B-1 (160 ms .. 3 s before the fix) now take < 1 ms."""
        bombs = ["var x = /" + "[" * n + "]/ " + _O + "c" + _C + ";" for n in (14, 16, 18, 20, 22)]
        bombs += ["x=/" + "[" * n + SL2 for n in (14, 16, 18, 20, 22, 24)]
        for s in bombs:
            self.assertLessEqual(len(s), 40, s)
            for fn in (V.strip_comments, V.js_comment_views, V.count_banned):
                cpu, wall = _timed(fn, s)
                self.assertLessEqual(cpu, 0.001, "%s cpu %.5f" % (s, cpu))
                self.assertLessEqual(wall, 0.001, "%s wall %.5f" % (s, wall))


_D6_X = "var a = \"x<L>\"; "
_D6_B = "var a = \"x" + _O + "\";\n"
_D6_BW = "document<c>.write(\"x\"); var z = '\"" + _C + "';"
# D5-I-1: a member "." right after a digit (identifier, float, exponent, hex or "1..") before a comment run.
D6_I1_POCS = tuple(_cw(p) for p in (
    _D6_X + "var x1 = { return: 1 }; x1.<c>return / \"/\"; " + D5_DW,
    _D6_X + "var x1 = { return: 1 }; x1.<c>return / \"/\"; el[\"inner\" + <c> \"HTML\"] = s; var z = '\"';",
    _D6_X + "var x1 = { return: 1 }; x1.<c>return / \"/\"; " + D5_EVIL,
    _D6_X + "var x1 = { return: 1 }; x1.<c>return / \"/\"; var d = \"da\" + <c> \"ta:text/html,1\"; var z = '\"';",
    _D6_X + "var x1 = { if: function(){ return 1; } }; x1.<c>if (1) / \"/\"; " + D5_DW,
    _D6_X + "var x0 = { while: function(){ return 1; } }; x0.<c>while (1) / \"/\"; " + D5_DW,
    _D6_X + "var v54 = { for: function(){ return 1; } }; v54.<c>for (1) / \"/\"; " + D5_DW,
    _D6_X + "var a9 = { with: function(){ return 1; } }; a9.<c>with (1) / \"/\"; " + D5_DW,
    _D6_X + "var _0 = { return: 1 }; _0.<c>return / \"/\"; " + D5_DW,
    _D6_X + "var x1 = { if: function(){ return 1; } }; if (x1.<c>if (1) / \"/\") {} " + D5_DW,
    _D6_B + "var x1 = { return: 1 }; x1.<L>\nreturn / \"/\"; " + _D6_BW,
    _D6_X + "1..<c>return / \"/\"; " + D5_DW,
    _D6_X + "1..<c>if (1) / \"/\"; " + D5_DW,
    _D6_X + "1.0.<c>return / \"/\"; " + D5_DW,
    _D6_X + "1e2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "1e+2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "1e-2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "0x1.<c>return / \"/\"; " + D5_DW,
))
# D5-I-2: a spread "..." or an ASI-ended trailing-dot decimal ("1.") is not a member dot.
D6_I2_POCS = tuple(_cw(p) for p in (
    _D6_X + "var s = [...typeof /\"/]; " + D5_DW,
    _D6_X + "var s = [...typeof /\"/]; el[\"inner\" + <c> \"HTML\"] = s; var z = '\"';",
    _D6_X + "var s = [...typeof /\"/]; " + D5_EVIL,
    _D6_X + "var s = [...typeof /\"/]; var d = \"da\" + <c> \"ta:text/html,1\"; var z = '\"';",
    _D6_X + "var s = ({ ...void /\"/ }); " + D5_DW,
    _D6_X + "var s = ({ ...delete /\"/ }); " + D5_DW,
    "function* g() { " + _D6_X + "var s = [...yield /\"/]; " + D5_DW + " }",
    "async function g() { " + _D6_X + "var s = [...await /\"/]; " + D5_DW + " }",
    "function f() { " + _D6_B + "var x = 1.\nreturn /\"/; " + _D6_BW + " }",
    "function f() { " + _D6_B + "var x = 1_000.\nreturn /\"/; " + _D6_BW + " }",
    _D6_B + "var x = 1.\nif (1) /\"/; " + _D6_BW,
    _D6_B + "var x = 1.\nwhile (0) /\"/; " + _D6_BW,
    "function f() { " + _D6_B + "var x = 1.\nthrow /\"/; " + _D6_BW + " }",
    "async function g(y) { " + _D6_B + "var x = 1.\nfor await (var i of y) /\"/; " + _D6_BW + " }",
))
# Further node --check rc=0 variants: "a1e+2." (a member-free "a1e + 2."), "1.5e+2." / "1.e+2." numbers with a
# member dot, "$1." / "0b1." / "0o1." / "1_000e+2." member dots, and a spread across a comment run.
D6_EXTRA = tuple(_cw(p) for p in (
    "function f() { " + _D6_B + "var a1e = 1; var x = a1e+2.\nreturn /\"/; " + _D6_BW + " }",
    _D6_X + "1.5e+2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "1.e+2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "1_000e+2.<c>return / \"/\"; " + D5_DW,
    _D6_X + "var $1 = { return: 1 }; $1.<c>return / \"/\"; " + D5_DW,
    _D6_X + "0b1.<c>return / \"/\"; " + D5_DW,
    _D6_X + "0o1.<c>return / \"/\"; " + D5_DW,
    _D6_X + "var s = [...<c>typeof /\"/]; " + D5_DW,
    "function f() { " + _D6_B + "var e = 1; var x = 1.5.e+2.\nreturn /\"/; " + _D6_BW + " }",
))


class Delta6VerifierTests(unittest.TestCase):
    """Regression tests for D5-I-1 and D5-I-2 (Item 594 Delta-6)."""

    def test_d5_pocs_blocked(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual((len(D6_I1_POCS), len(D6_I2_POCS)), (18, 14))
        for p in D6_I1_POCS + D6_I2_POCS + D6_EXTRA:
            self.assertGreater(_hits(css, js, p), 0, p)
            # "...yield /re/" and "...await /re/" are the counted ambiguous (regex-by-default) keyword cases.
            self.assertEqual(V._js_strip(p)[1], int("yield /" in p or "await /" in p), p)

    def test_d5_member_dot_semantics(self):
        f = V._js_is_member_dot
        member = ("x.", "?.", "x?.", "1..", ").", "].", ".", "x1.", "_0.", "$1.", "1.0.", "0x1.", "0b1.", "0o1.",
                  "1e2.", "1E2.", "1e+2.", "1e-2.", "1_000e+2.", "1.5e+2.", "1.e+2.", " 1.e-2.", "x\n.1e+2.",
                  "(1e+2.", "a + 1e+2.")
        decimal = ("1.", "0.", "42.", "1_000.", " 1.", "a1e+2.", "x = 1.", "x.e+2.", "1.1.e+2.", "0x1.e+2.",
                   "...", "x...", "[...", "", "x", "1", "e+2.", "+2.", "x = -2.", "_1e+2.", "_1.e+2.",
                   "x._1e-2.")
        for s in member:
            self.assertTrue(f(s), s)
            self.assertTrue(V._js_is_member_prefix(s), s)
        for s in decimal:
            self.assertFalse(f(s), s)
        self.assertTrue(V._js_is_member_prefix("this.#"))
        self.assertFalse(V._js_is_member_prefix("x = 1."))
        self.assertEqual(len("0" * 73720 + "."), KIB72 - 7)
        # Annex-B legacy octal "000...0": its dot is a member dot (Delta-7, D6-I-1).
        self.assertTrue(f("0" * 73720 + "."))
        g = V.strip_comments
        cases = [
            ("x1.<c>return / 2 / <c>3", "x1. return / 2 /  3"),
            ("1e+2.<c>return / 2 / <c>3", "1e+2. return / 2 /  3"),
            ("1..<c>if (1) / 2 / <c>3", "1.. if (1) / 2 /  3"),
            ("x = 1.<c>return /'/; z = 'q<L>'<c>", "x = 1. return /'/; z = 'q<L>' "),
            ("x = a1e+2.<c>return /'/; z = 'q<L>'<c>", "x = a1e+2. return /'/; z = 'q<L>' "),
            ("x = [...<c>typeof /'/]; z = 'q<L>'<c>", "x = [... typeof /'/]; z = 'q<L>' "),
            ("x = [...typeof /'/]; z = 'q<L>'<c>", "x = [...typeof /'/]; z = 'q<L>' "),
            ("x = 1.\nreturn /'/; z = 'q<L>'<c>", "x = 1.\nreturn /'/; z = 'q<L>' "),
            ("x = 1.\nfor await (y of z) /'/; z = 'q<L>'<c>", "x = 1.\nfor await (y of z) /'/; z = 'q<L>' "),
            ("x1.for await (y) / 2 / <c>3", "x1.for await (y) / 2 /  3"),
        ]
        for src, want in cases:
            self.assertEqual(g(_cw(src)), _cw(want), src)

    def test_d5_end_to_end_sandbox(self):
        for p in D6_I1_POCS + D6_I2_POCS + D6_EXTRA:
            tmp, pin = _sandbox(self, js_extra=p)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)
            self.assertTrue(out["checks"]["manifest_parity"], p)
            self.assertFalse(out["checks"]["bundle_banned_api_zero"] and out["checks"]["external_urls_zero"] and
                             out["checks"]["css_js_no_data_blob_scheme"], p)


_D7_HTML = "el[\"inner\" + <c> \"HTML\"] = s; var z = '\"';"
_D7_DATA = "var d = \"da\" + <c> \"ta:text/html,1\"; var z = '\"';"
_D7_EVILQ = "var u = 'ht' + <c> 'tps:' + '/' + <c> '/" + EVIL + "/a'; var z = '\"';"
_D7_BHTML = "el[\"inner\" + <c> \"HTML\"] = s; var z = '\"" + _C + "';"
_D7_BDATA = "var d = \"da\" + <c> \"ta:text/html,1\"; var z = '\"" + _C + "';"


def _d7_fn(body):
    return "function f() { " + _D6_B + body + _D6_BW + " }"


# D6-I-1 (a): chained exponent-member decimals ("1e+2.e+2." is "1e+2 .e + 2.") and "07.e+2." (legacy octal).
D7_I1_CHAIN = tuple(_cw(p) for p in (
    "function f() { " + _D6_B + "var x = 1e+2.e+2.\nreturn /\"/; " + _D6_BW + " }",
    "function f() { " + _D6_B + "var x = 1e+2.e+2.\nreturn /\"/; " + _D7_BHTML + " }",
    "function f() { " + _D6_B + "var x = 1e+2.e+2.\nreturn /\"/; " + _D7_BDATA + " }",
    _d7_fn("var x = 1e-2.e+2.\nreturn /\"/; "),
    _d7_fn("var x = 1e+2.e-2.\nreturn /\"/; "),
    _d7_fn("var x = 1e-2.e-2.\nreturn /\"/; "),
    _d7_fn("var x = 1E+2.E+2.\nreturn /\"/; "),
    _d7_fn("var x = 1.5e+2.e+2.\nreturn /\"/; "),
    _d7_fn("var x = 1.e+2.e+2.\nreturn /\"/; "),
    _d7_fn("var x = .5e+2.e+2.\nreturn /\"/; "),
    _d7_fn("var x = 1_0e+2.e+2.\nreturn /\"/; "),
    _D6_B + "var x = 1e+2.e+2.\nif (1) /\"/; " + _D6_BW,
    _D6_B + "var x = 1e+2.e+2.\nwhile (0) /\"/; " + _D6_BW,
    _d7_fn("var x = 1e+2.e+2.\nthrow /\"/; "),
    "async function g(y) { " + _D6_B + "var x = 1e+2.e+2.\nfor await (var i of y) /\"/; " + _D6_BW + " }",
    _d7_fn("var x = 07.e+2.\nreturn /\"/; "),
))
# D6-I-1 (b): Annex-B legacy octal integers take no fraction, so "07." / "00." / "010." are member dots.
D7_I1_OCTAL = tuple(_cw(p) for p in (
    _D6_X + "07.return / \"/\"; " + D5_DW,
    _D6_X + "07.return / \"/\"; " + _D7_HTML,
    _D6_X + "07.return / \"/\"; " + _D7_EVILQ,
    _D6_X + "07.return / \"/\"; " + _D7_DATA,
    _D6_X + "07.<c>return / \"/\"; " + D5_DW,
    _D6_X + "07.if (1) / \"/\"; " + D5_DW,
    _D6_X + "07.<c>if (1) / \"/\"; " + D5_DW,
    _D6_X + "00.return / \"/\"; " + D5_DW,
    _D6_X + "010.<c>return / \"/\"; " + D5_DW,
))
D7_I1_POCS = D7_I1_CHAIN + D7_I1_OCTAL
U61 = "\\u{61}"
# D6-I-2: ES6 \u{...} code-point escapes inside identifiers / private names.
D7_I2_POCS = tuple(_cw(p) for p in (
    _D6_X + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.return / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.return / \"/\"; " + _D7_HTML,
    _D6_X + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.return / \"/\"; " + D5_EVIL,
    _D6_X + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.return / \"/\"; " + _D7_DATA,
    _D6_X + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.<c>return / \"/\"; " + D5_DW,
    _D6_B + "var " + U61 + "1 = { return: 1 }; " + U61 + "1.\nreturn / \"/\"; " + _D6_BW,
    _D6_X + "var " + U61 + "1 = { if: function(){ return 1; } }; " + U61 + "1.if (1) / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "1 = { if: function(){ return 1; } }; " + U61 + "1.<c>if (1) / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "1 = { while: function(){ return 1; } }; " + U61 + "1.while (1) / \"/\"; " + D5_DW,
    _D6_X + "class C { #" + U61 + "1 = { return: 1 }; m() { this.#" + U61 + "1.return / \"/\"; " + D5_DW + " } }",
    "function f() { " + _D6_B + "var " + U61 + "1e = 1; var x = " + U61 + "1e+2.\nreturn /\"/; " + _D6_BW + " }",
    _D6_B + "var " + U61 + "1e = 1; var x = " + U61 + "1e+2.\nif (1) /\"/; " + _D6_BW,
    "async function g(y) { " + _D6_B + "var " + U61 + "1e = 1; var x = " + U61 +
    "1e+2.\nfor await (var i of y) /\"/; " + _D6_BW + " }",
    "class C { #" + U61 + "1e = 1; m() { " + _D6_B + "var x = this.#" + U61 + "1e+2.\nreturn /\"/; " + _D6_BW + " } }",
    _D6_X + "var " + U61 + "return = 1; " + U61 + "return / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "return = 1; " + U61 + "return / \"/\"; " + _D7_HTML,
    _D6_X + "var " + U61 + "return = 1; " + U61 + "return / \"/\"; " + D5_EVIL,
    _D6_X + "var " + U61 + "return = 1; " + U61 + "return / \"/\"; " + _D7_DATA,
    _D6_X + "var " + U61 + "if = function(){ return 1; }; " + U61 + "if (1) / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "while = function(){ return 1; }; " + U61 + "while (1) / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "for = function(){ return 1; }; " + U61 + "for (1) / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "typeof = 1; " + U61 + "typeof / \"/\"; " + D5_DW,
    _D6_X + "var " + U61 + "if = function(){ return 1; }; if (" + U61 + "if (1) / \"/\") {} " + D5_DW,
))


def _d7_bombs():
    """72 KiB inputs for D6-I-1 (chained exponent-member decimals, legacy octal member dots, long identifier
    and sign chains in front of a member dot) and D6-I-2 (\\u{...} escapes)."""
    k, cm = KIB72, _O + "c" + _C
    tail = cm + "return/2"
    return {
        "d7_chain_exp": "1.e+2" + ".e+2" * ((k - 20) // 4) + "." + tail,
        "d7_chain_exp_odd": "1e+2" + ".e+2" * ((k - 20) // 4) + "." + tail,
        "d7_chain_exp_flood": (("1.e+2.e+2." + tail + ";") * k)[:k],
        "d7_octal_chain": "07" + ".e-2" * ((k - 20) // 4) + "." + tail,
        "d7_octal_dot": "x=0" + "7" * (k - 20) + "." + tail,
        "d7_octal_flood": (("07." + tail + ";") * k)[:k],
        "d7_id_dot_chain": "x." * ((k - 20) // 2) + tail,
        "d7_e_sign_chain": "e+" * ((k - 20) // 2) + "2." + tail,
        "d7_exp_member_chain": "x" + ".e" * ((k - 20) // 2) + "." + tail,
        "d7_u_brace_flood": (("\\u{61}1." + tail + ";") * k)[:k],
        "d7_u_brace_late": "x." * ((k - 20) // 2) + "\\u{61}" + tail,
    }


class Delta7VerifierTests(unittest.TestCase):
    """Regression tests for D6-I-1 and D6-I-2 (Item 594 Delta-7)."""

    def test_d6_pocs_blocked(self):
        css, js = _bundle_text("app.css"), _bundle_text("app.js")
        self.assertEqual((len(D7_I1_CHAIN), len(D7_I1_OCTAL), len(D7_I2_POCS)), (16, 9, 23))
        for p in D7_I1_POCS:
            self.assertGreater(_hits(css, js, p), 0, p)
            self.assertEqual(V._js_strip(p)[1], 0, p)
            self.assertFalse(V.js_scan(p)[1], p)
        for p in D7_I2_POCS:
            self.assertGreater(_hits(css, js, p), 0, p)
            self.assertEqual(V.js_scan(p), ([], True), p)
        for p in D7_I1_POCS + D7_I2_POCS:
            self.assertTrue(p.isascii() and "\r" not in p and "\t" not in p, p)

    def test_d6_member_dot_parity(self):
        f = V._js_is_member_dot
        member = ("1.e+2.", "1.e+2.e+2.e+2.", "1.e+2.e+2.e+2.e+2.e+2.", "08.e+2.", "07.", "00.", "010.", "077.",
                  "x = 07.", "(00.", "0x1n.", "1n.", ".5.", "1.e2.", "1e2.", "08.5.", "x?.e.", "a.b.",
                  "x.e.", "07.e.", "...1.5.", "x .", "$.", "_.")
        decimal = ("1.e+2.e+2.", "1e+2.e+2.", "1e-2.e+2.", "1e+2.e-2.", "1e-2.e-2.", "1E+2.E+2.", "1.5e+2.e+2.",
                   ".5e+2.e+2.", "1_0e+2.e+2.", "07.e+2.", "00.e-2.", "08.", "09.", "0.", "0_7.", "x = 08.",
                   "0x1e+2.", "1..e+2.", "1e2.e+2.", "x?.e+2.", "a.b.e+2.", "...1.", "1.e+2.e+2.e+2.e+2.",
                   "x._1e-2.", "e+e+2.")
        for s in member:
            self.assertTrue(f(s), s)
        for s in decimal:
            self.assertFalse(f(s), s)
        for reps, want in ((17999, False), (18000, True), (18001, False)):
            s = "1.e+2" + ".e+2" * reps + "."
            self.assertEqual(f(s), want, reps)
            self.assertEqual(f("1e+2" + ".e+2" * reps + "."), want, reps)
        self.assertGreaterEqual(len("1.e+2" + ".e+2" * 18000 + "."), KIB72 - 1728)
        self.assertTrue(f("07" + ".e+2" * 18000 + "."))
        self.assertTrue(f("08" + ".e+2" * 18001 + "."))
        g = V.strip_comments
        cases = [
            ("x = 1.e+2.e+2.<c>return /'/; z = 'q<L>'<c>", "x = 1.e+2.e+2. return /'/; z = 'q<L>' "),
            ("x = 1.e+2.e+2.e+2.<c>return / 2 / <c>3", "x = 1.e+2.e+2.e+2. return / 2 /  3"),
            ("07.<c>return / 2 / <c>3", "07. return / 2 /  3"),
            ("x = 08.<c>return /'/; z = 'q<L>'<c>", "x = 08. return /'/; z = 'q<L>' "),
        ]
        for src, want in cases:
            self.assertEqual(g(_cw(src)), _cw(want), src)

    def test_d6_i2_u_brace_refused(self):
        for s in ("\\u{61}", "x = 1; // \\u{61}\n", "var \\u{61}1 = 2;", "'\\u{66}'"):
            self.assertEqual(V.js_scan(s), ([], True), s)
            self.assertGreater(V.count_banned(s), 0, s)
        for rel in ("web/v54_poster/app.js", "web/v54/app.js", "web/v52/app_v52.js"):
            t = (COMP / rel).read_bytes().decode("utf-8")
            self.assertNotIn("\\u{", t, rel)
            self.assertFalse(V.js_scan(t)[1], rel)

    def test_d6_end_to_end_sandbox(self):
        for p in D7_I1_POCS + D7_I2_POCS:
            tmp, pin = _sandbox(self, js_extra=p)
            with _patched(V, COMP=tmp, MANIFEST_SHA256=pin):
                ok, out = V.run_check(None)
            self.assertEqual((ok, out["status"]), (False, "V54_POSTER_NO_GO"), p)
            self.assertTrue(out["checks"]["manifest_parity"], p)
            self.assertFalse(out["checks"]["bundle_banned_api_zero"] and out["checks"]["external_urls_zero"] and
                             out["checks"]["css_js_no_data_blob_scheme"], p)

    def test_72kib_d6_chains_octal_and_u_brace(self):
        css = _bundle_text("app.css")
        f = V._js_is_member_dot
        for name, s in sorted(_d7_bombs().items()):
            self.assertGreaterEqual(len(s), KIB72 - 16, name)
            t = SL2 + "\n" + s
            h = s[:s.rfind(_O)]
            for tag, fn, arg in (("strip", V.strip_comments, s), ("flip", lambda x: V._js_strip(x, True), s),
                                 ("views", V.js_comment_views, s), ("banned", V.count_banned, t),
                                 ("urls", V.count_external_urls, t), ("css_js", lambda x: V.scan_css_js(css, x), t),
                                 ("member_dot", f, h)):
                cpu, wall = _timed(fn, arg)
                self.assertLessEqual(cpu, LIMIT_S, "%s %s cpu %.4f" % (name, tag, cpu))
                self.assertLessEqual(wall, LIMIT_S, "%s %s wall %.4f" % (name, tag, wall))


def _d3_bombs():
    """72 KiB inputs aimed at the JS-aware scanner (D2-I-1 fix)."""
    k, q, b = KIB72, "\"", "`"
    return {
        "rx_open_class": "/" + "[" * (k - 1),
        "tpl_expr_open": (b + "${") * (k // 3),
        "rx_quote": ("/" + q + "/") * (k // 3),
        "rx_quote_assign": ("x=/" + q + "/;") * (k // 6),
        "unclosed_dquote_slash": q + "a/" * (k // 2),
        "unclosed_squote_slash": "'" + "a/" * (k // 2),
        "unclosed_backtick_slash": b + "a/" * (k // 2),
        "unclosed_rx": ("=/a" * k)[:k],
        "nested_tpl": ((b + "${") * 14746 + ("}" + b) * 14746)[:k],
        "tpl_braces": (b + "${" + "{}" * k)[:k],
        "tpl_close_slash": (b + "${" + "{" * 30000 + "}/" * 30000)[:k],
        "cond_parens": ("if(" + "(" * 36000 + ")/" * 36000)[:k],
        "cond_brace_slash": ("if(" + "}/" * k)[:k],
        "cond_open": ("if(" * k)[:k],
        "brace_slash": ("}/" * k)[:k],
        "postfix_slash": ("a++/" * k)[:k],
        "div_space": ("a  /" * k)[:k],
        "kw_rx": ("return/x/" * k)[:k],
        "member_kw": ("a.return/x/" * k)[:k],
        "amb_kw": ("of/" * k)[:k],
        "html_close_lines": ("\n-->" * k)[:k],
        "html_close_inline": ("-->" * k)[:k],
        "html_open": ("<!--" * k)[:k],
        "dquote_slash": (q + "/") * (k // 2),
        "mixed": ((q + "'" + b + _O + SL2 + "\\\n") * k)[:k],
    }


ESC = "\\u0061" + SL2 + "\n"


def _d4_bombs():
    """72 KiB inputs for D3-I-3: one ASCII escape plus a line comment in front of slash-dense code (this used
    to force a second, decoded-text JS scan), U+2028/U+2029 line terminators, and token-trie floods."""
    k, ls, ps = KIB72, "\u2028", "\u2029"
    out = {
        "esc_cond_brace_slash": (ESC + "if(" + "}/" * k)[:k],
        "esc_tpl_close_slash": (ESC + "`${" + "{" * 30000 + "}/" * 30000)[:k],
        "esc_brace_slash": (ESC + "}/" * k)[:k],
        "esc_amb_kw": (ESC + "of/" * k)[:k],
        "esc_postfix_slash": (ESC + "a++/" * k)[:k],
        "f07_ls_ps": (ESC + ("a = b" + ls + "/x/" + ps) * k)[:k],
        "f07_ls_div": (ESC + ("a" + ls + "/" + ps) * k)[:k],
        "f07_ls_slash_only": (ESC + (ls + "/" + ps + "/") * k)[:k],
        "f07_ls_line_comment": ((SL2 + "x" + ls + "a/") * k)[:k],
        "f17_nested_cond_parens_div": (ESC + "if(((a))/2)/" * k)[:k],
        "f21_postfix_inc_dec_slash": (ESC + "a++/b--/" * k)[:k],
        "space_slash_only": (ESC + " /" * (2 * k))[:k],
        "newline_slash_only": (ESC + "\n/\n/" * k)[:k],
        "label_jump": (ESC + "break l/" * k)[:k],
        "for_cmt_await": (ESC + "for" + _O + _C + "await(" * k)[:k],
        "paren_string_chain": (ESC + "(\"(\");if(\"(\")" * k)[:k],
        "trie_prefix_flood": (ESC + "documen" * k)[:k],
        "trie_full_flood": (ESC + ("fet" + "ch(") * k)[:k],
    }
    for name, s in _d3_bombs().items():
        out["esc_" + name] = (ESC + s)[:k]
    return out


def _d5_bombs():
    """72 KiB inputs for D4-B-1 (regex character classes) and D4-I-1 (member keywords across white space,
    newlines and comments)."""
    k, cm = KIB72, _O + "c" + _C
    return {
        "cc_raw": "x=/" + "[" * (k - 5) + SL2,
        "cc_valid": "var x = /" + "[" * (k - 18) + "]/ " + cm + ";",
        "cc_cond": ("if(x=/" + "[" * k)[:k],
        "cc_tpl": ("`${x=/" + "[" * k)[:k],
        "cc_open_slash": ("=/[/" * k)[:k],
        "cc_closed_div": ("x=/[/]/ / " * k)[:k],
        "cc_escapes": ("x=/[" + "\\]" * k)[:k],
        "cc_quote_div": ("x=/[/\"/]/ / 1;" * k)[:k],
        "member_ws_kw": ("x . return / 2;" * k)[:k],
        "member_nl_kw": ("x?.\nreturn / 2;" * k)[:k],
        "member_cmt_kw": (("x." + cm + "return / 2;") * k)[:k],
        "member_cmt_flood": (("x." + cm) * k)[:k],
        "member_ckw_chain": ("if(x . if(" * k)[:k],
        "member_dot_ws": ("if((" + "." + " " * k)[:k],
        "member_dots": ("if((" + ". " * k)[:k],
        "esc_cc_raw": (ESC + "x=/" + "[" * k)[:k],
        "esc_member_cmt_kw": (ESC + ("x." + cm + "if(1)/2;") * k)[:k],
        "d6_digit_dot": "0" * 73720 + ".",
        "d6_digit_dot_cmt": "x=" + "0" * (k - 24) + "." + cm + "return/2",
        "d6_exp_dot_cmt": ("x=1" + "0" * (k - 40) + "e+" + "0" * 8 + "." + cm + "return/2")[:k],
        "d6_digit_dot_flood": (("1e+2." + cm + "return/2;") * k)[:k],
        "d6_spread_flood": ("[...typeof/2/," * k)[:k],
        "d6_decimal_nl_flood": ("x=1.\nreturn/2/;" * k)[:k],
    }


class ReDoSTests(unittest.TestCase):
    def test_72kib_d4_b1_classes_and_i1_members(self):
        css = _bundle_text("app.css")
        for name, s in sorted(_d5_bombs().items()):
            self.assertGreaterEqual(len(s), KIB72 - 16, name)
            t = SL2 + "\n" + s
            for tag, fn, arg in (("strip", V.strip_comments, s), ("flip", lambda x: V._js_strip(x, True), s),
                                 ("views", V.js_comment_views, s), ("banned", V.count_banned, t),
                                 ("urls", V.count_external_urls, t), ("css_js", lambda x: V.scan_css_js(css, x), t),
                                 ("rx_lit", lambda x: V._JS_RX_LIT(x, x.find("/")), s)):
                cpu, wall = _timed(fn, arg)
                self.assertLessEqual(cpu, LIMIT_S, "%s %s cpu %.4f" % (name, tag, cpu))
                self.assertLessEqual(wall, LIMIT_S, "%s %s wall %.4f" % (name, tag, wall))
    def test_72kib_d3_i3_escaped_and_ls_ps(self):
        css = _bundle_text("app.css")
        for name, s in sorted(_d4_bombs().items()):
            self.assertGreaterEqual(len(s), KIB72 - 16, name)
            for tag, fn in (("banned", V.count_banned), ("urls", V.count_external_urls),
                            ("privacy", V.count_privacy), ("css_js", lambda x: V.scan_css_js(css, x)),
                            ("views", V.js_comment_views), ("strip", V.strip_comments)):
                cpu, wall = _timed(fn, s)
                self.assertLessEqual(cpu, LIMIT_S, "%s %s cpu %.4f" % (name, tag, cpu))
                self.assertLessEqual(wall, LIMIT_S, "%s %s wall %.4f" % (name, tag, wall))

    def test_72kib_d2_i1_scanner(self):
        css = _bundle_text("app.css")
        for name, s in sorted(_d3_bombs().items()):
            self.assertGreaterEqual(len(s), KIB72 - 16, name)
            t = SL2 + "\n" + s
            for tag, fn, arg in (("strip", V.strip_comments, s), ("flip", lambda x: V._js_strip(x, True), s),
                                 ("views", V.js_comment_views, s), ("banned", V.count_banned, t),
                                 ("urls", V.count_external_urls, t), ("css_js", lambda x: V.scan_css_js(css, x), t)):
                cpu, wall = _timed(fn, arg)
                self.assertLessEqual(cpu, LIMIT_S, "%s %s cpu %.4f" % (name, tag, cpu))
                self.assertLessEqual(wall, LIMIT_S, "%s %s wall %.4f" % (name, tag, wall))

    def test_72kib_cpu_and_wall(self):
        ids = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
        lengths = [9, 32]
        alnum = ("a1" * KIB72)[:KIB72]
        cases = {
            "urls_js_escapes": (V.count_external_urls, ("\\u" * KIB72)[:KIB72]),
            "urls_entities": (V.count_external_urls, ("&#x" * KIB72)[:KIB72]),
            "banned_braces": (V.count_banned, ("\\u{" * KIB72)[:KIB72]),
            "banned_ws": (V.count_banned, (" \t\n" * KIB72)[:KIB72]),
            "privacy_at": (V.count_privacy, (("a" + "@" + "b" * 62 + ".") * 2000)[:KIB72]),
            "privacy_ent": (V.count_privacy, ("&#1" * KIB72)[:KIB72]),
            "html_tags": (V.check_html, ("<a" * KIB72)[:KIB72]),
            "html_handlers": (V.check_html, (" on" * KIB72)[:KIB72]),
            "html_attrs": (V.check_html, (" src " * KIB72)[:KIB72]),
            "decode_named": (V.decoded_view, ("&am" * KIB72)[:KIB72]),
            "placeholders": (V._PH_RE.findall, ("{" + "a" * 15) * (KIB72 // 16)),
            "ids_long_run": (lambda s: V.id_hits(s, ids, lengths), alnum),
            "ids_short_runs": (lambda s: V.id_hits(s, ids, lengths), ("abcdefghi " * KIB72)[:KIB72]),
            "ids_unique_hex_decoded": (lambda s: V.id_hits(s, ids, lengths),
                                       "\\u0061" + "".join("%06x" % i for i in range(13000))[:73722]),
            "ids_unique_hex_decoded_both_ends": (lambda s: V.id_hits(s, ids, lengths),
                                                 "\\u0061" + "".join("%06x" % i for i in range(13000))[:73716] +
                                                 "\\u0062"),
            "ids_repetitive_zeros": (lambda s: V.id_hits(s, ids, lengths), "0" * KIB72),
            "banned_unclosed_comments": (V.count_banned, (("/" + "*") * KIB72)[:KIB72]),
            "banned_line_comments": (V.count_banned, ("/" * KIB72)[:KIB72]),
            "banned_mixed_comments": (V.count_banned, (("/" + "**" + "/") * KIB72)[:KIB72 - 2] + SL2),
            "banned_comment_newlines": (V.count_banned, ((SL2 + "\n") * KIB72)[:KIB72]),
            "banned_fold": (V.count_banned, ("'+'" * KIB72)[:KIB72]),
            "banned_continuations": (V.count_banned, ("\\\n" * KIB72)[:KIB72]),
            "urls_css_escapes": (V.count_external_urls, ("\\a" * KIB72)[:KIB72]),
            "urls_css_hex6": (V.count_external_urls, ("\\abcdef " * KIB72)[:KIB72]),
            "privacy_fold": (V.count_privacy, ("\"+\"" * KIB72)[:KIB72]),
            "html_bogus": (V.check_html, ("<!" * KIB72)[:KIB72]),
            "html_solidus": (V.check_html, ("/on/style/src" * KIB72)[:KIB72]),
            "css_js_scan": (lambda s: V.scan_css_js(s, s), ("\\7" + "/" + "*" + "'+'") * (KIB72 // 7)),
            "strip_comments": (V.strip_comments, (("/" + "*" + "/" + "/\n") * KIB72)[:KIB72]),
            "d2_unclosed_dquote": (V.count_banned, ("\"" + "a" * KIB72)[:KIB72]),
            "d2_unclosed_squote": (V.count_banned, ("'" + "a" * KIB72)[:KIB72]),
            "d2_unclosed_backtick": (V.count_banned, ("`" + "a\n" * KIB72)[:KIB72]),
            "d2_quote_flood": (V.strip_comments, "\"" * KIB72),
            "d2_backtick_flood": (lambda s: V.scan_css_js(s, s), "`" * KIB72),
            "d2_escape_flood": (V.count_external_urls, ("\"" + "\\" * KIB72)[:KIB72]),
            "d2_backtick_escape_flood": (V.count_privacy, ("`" + "\\x" * KIB72)[:KIB72]),
            "d2_mixed_literals_comments": (lambda s: V.scan_css_js(s, s), (("\"'`" + _O + SL2 + "\\\n") *
                                                                            KIB72)[:KIB72]),
            "d2_comment_then_quotes": (V.count_banned, (_O + "\"" * KIB72)[:KIB72]),
            "d2_squote_newlines": (V.count_banned, ("'a\n" * KIB72)[:KIB72]),
            "d2_html_quote_on": (V.check_html, ("\"on" * KIB72)[:KIB72]),
            "d2_html_style_ws": (V.check_html, ("'style" + " " * KIB72)[:KIB72]),
            "d2_html_src_ws": (V.check_html, (("\"src" + " " * 20) * KIB72)[:KIB72]),
            "d2_html_onx_ws": (V.check_html, (("'onx" + " " * 30) * KIB72)[:KIB72]),
        }
        cases.update(_flood_cases(ids, lengths, "ids_syn"))
        csv_path = _train_csv()
        if csv_path is not None:
            real = V.load_train_ids(str(csv_path))
            real_lengths = sorted({len(i) for i in real})
            cases["ids_unique_hex_decoded_real"] = (lambda s: V.id_hits(s, real, real_lengths),
                                                    cases["ids_unique_hex_decoded"][1])
            cases["ids_unique_hex_decoded_both_ends_real"] = (lambda s: V.id_hits(s, real, real_lengths),
                                                              cases["ids_unique_hex_decoded_both_ends"][1])
            cases.update(_flood_cases(real, real_lengths, "ids_real"))
        for name, (fn, arg) in sorted(cases.items()):
            self.assertGreaterEqual(len(arg), KIB72 - 16, name)
            cpu, wall = _timed(fn, arg)
            self.assertLessEqual(cpu, LIMIT_S, "%s cpu %.4f" % (name, cpu))
            self.assertLessEqual(wall, LIMIT_S, "%s wall %.4f" % (name, wall))


if __name__ == "__main__":
    unittest.main(verbosity=0)
