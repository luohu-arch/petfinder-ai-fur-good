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
    worst_cpu = worst_wall = 0.0
    for _ in range(5):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        worst_cpu = max(worst_cpu, time.process_time() - c0)
        worst_wall = max(worst_wall, time.perf_counter() - w0)
    return worst_cpu, worst_wall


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


class ReDoSTests(unittest.TestCase):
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
        }
        csv_path = _train_csv()
        if csv_path is not None:
            real = V.load_train_ids(str(csv_path))
            real_lengths = sorted({len(i) for i in real})
            cases["ids_unique_hex_decoded_real"] = (lambda s: V.id_hits(s, real, real_lengths),
                                                    cases["ids_unique_hex_decoded"][1])
        for name, (fn, arg) in sorted(cases.items()):
            self.assertGreaterEqual(len(arg), KIB72 - 16, name)
            cpu, wall = _timed(fn, arg)
            self.assertLessEqual(cpu, LIMIT_S, "%s cpu %.4f" % (name, cpu))
            self.assertLessEqual(wall, LIMIT_S, "%s wall %.4f" % (name, wall))


if __name__ == "__main__":
    unittest.main(verbosity=0)
