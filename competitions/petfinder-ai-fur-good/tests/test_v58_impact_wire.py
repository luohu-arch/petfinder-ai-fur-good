"""Item 850 W-PF58-WIRE: stdlib unittest for the isolated PetFinder v5.8 staging route (offline, synthetic only).

Run:  python3 -I -B -W error tests/test_v58_impact_wire.py

Covers the web/v58_shelter_posters staging route (EN/BM/ZH x WhatsApp 1080x1080, Instagram 1080x1350,
Xiaohongshu 1242x1660; byte-identical to the frozen Item 847 generator output, zero external URLs or assets,
strict XML/HTML escaping), the split-conformal urgency calibrator (deterministic, reproduces the Item 847
coverage/width metrics), the staging Writeup addendum, 0 B diff on every live v5.7 file (pinned sha256 plus the
git base 9e62176d74bf when git is available), both C-DEM-1 hold strings, and the 0/20,588 train-ID leak scan when
the local train.csv exists. Temporary files go through tempfile (TMPDIR) and are removed by the tests.
Item 863 re-pin: after the Item 860 promotion the 3 staging-only guards check the promoted v5.8 state instead:
the judge portal (web/v56_portal index.html + MANIFEST.json) carries its Item 860 pins and links the route
exactly once, and the git diff against the base is an exact path -> status map. Every other live pin is kept.
"""

import csv
import hashlib
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(COMP, "scripts", "v58_impact")
ROUTE = os.path.join(COMP, "web", "v58_shelter_posters")
ADDENDUM = os.path.join(COMP, "writeup", "WRITEUP_V58_ADDENDUM_STAGING.md")
THIS = os.path.abspath(__file__)
REAL_CSV = os.path.join(COMP, "data", "raw", "train.csv")
GEN_PY = os.path.join(PACK, "trilingual_shelter_poster_gen.py")
CAL_PY = os.path.join(PACK, "shelter_triage_uncertainty_calibrator.py")
if PACK not in sys.path:
    sys.path.insert(0, PACK)

import shelter_triage_uncertainty_calibrator as cal  # noqa: E402
import trilingual_shelter_poster_gen as gen  # noqa: E402

BASE_COMMIT = "9e62176d74bf1e2533b4776c8b6750268545b934"
PACK_SUMS_SHA256 = "1ec16ddd8acc"
PACK_FILES = {
    "V58_IMPACT_INTEGRATION_NOTES.md": "b6a9ade176a580fc5a2497357dc8cdb1041cd6f0d13e2844e4445d445a861e43",
    "shelter_triage_uncertainty_calibrator.py": "c9a2c92e6ebec39236e3da66adc24494cab964e6505b50753e711bb78045f90f",
    "test_pf58_impact.py": "5c23b07be149c65b5e1ffdf7643757a5432b3e66f381a07130f40270e7858371",
    "trilingual_shelter_poster_gen.py": "3131384525f61bdfd8556da94d6674fb7307947e75b5ab26f331763cdbfd8688",
}
SIZES = {"whatsapp": (1080, 1080), "instagram": (1080, 1350), "xiaohongshu": (1242, 1660)}
HTML_LANG = {"en": "en", "bm": "ms", "zh": "zh-Hans"}
DEMO_TREE_DIGEST = "3b484ef74152"
CLI_JSON_SHA = "b99a940f03ee"
CLI_MD_SHA = "1a31636c31ef"
# Item 847 report: (alpha, method) -> (coverage, mean width days, worst shelter, worst shelter coverage).
ITEM847 = {
    ("0.10", "abs"): (0.8896, 29.6147, "SYN-SH-06", 0.6833),
    ("0.10", "norm"): (0.8896, 30.2553, "SYN-SH-06", 0.8167),
    ("0.10", "naive"): (0.8708, 27.9832, "SYN-SH-07", 0.7667),
    ("0.20", "abs"): (0.7979, 24.5601, "SYN-SH-06", 0.5333),
    ("0.20", "norm"): (0.7979, 25.2530, "SYN-SH-06", 0.7000),
    ("0.20", "naive"): (0.7542, 22.7587, "SYN-SH-06", 0.5667),
}
ITEM847_QUEUE = {"point_ranking": (0.6250, 0.5417), "conformal_upper_ranking": (0.6667, 0.5069)}
# Live v5.7 files at main 9e62176d74bf (full sha256); every one must stay byte-identical, except the two
# web/v56_portal files, which carry the Item 860 promoted pins (re-pinned by Item 863).
LIVE_PINS = {
    "docs/v56_kokoro_recovery_preflight.md": "2b7129f6ea044bca22a60b8da1a80504b82bcc33c9f3a40d30af341f4141e0bc",
    "scripts/v56_kokoro_recovery_preflight.py": "60a62c5f420fc0e4cda1982967954006015f331d33dd23eeadb1b3ef3d33fe7f",
    "web/index.html": "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0",
    "web/v5/index.html": "8cd718ed7645a98602db64d97c6076c4c28c6eca46d3e95a02ad04d553e180f9",
    "web/v51/index.html": "0b6e26b3aae487d72cda7d834059f4d47b53d98e1dd677f55fb85d78d15c89b7",
    "web/v52/index.html": "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287",
    "web/v52/offline.html": "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e",
    "web/v54/MANIFEST.json": "aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a",
    "web/v54/index.html": "de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1",
    "web/v54_poster/MANIFEST.json": "e21e513bbd4158babef2623a0bd6606631c001678e5f47a26c6f5138ff43175d",
    "web/v54_poster/index.html": "04161cc86ad75a39afed73f9d2778752d79c2afd871e75e99190b529d8c7e219",
    "web/v55/MANIFEST.json": "4d22699591a4bafe6f156d8ce6fac0b00145e44592fd573e62b8a71f006cde9f",
    "web/v55/index.html": "1145d76a283198a391cbdf710cb35bcc7ee49b7f5272f322bd1a6b61619ea073",
    "web/v56/MANIFEST.json": "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513",
    "web/v56/index.html": "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264",
    "web/v56_photo_enhancer/MANIFEST.json": "825fc1d036523c9d0963dd5ec9d62751843a41238687d4515f92ec9973e63bb8",
    "web/v56_photo_enhancer/index.html": "3cd6d3935eeb2cd6065294ca498574218cec69648644c5e387e7f8f5210f5d21",
    "web/v56_portal/MANIFEST.json":
        "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14",  # PR1 (Item 989)
    "web/v56_portal/index.html":
        "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
    "web/v56_share_studio/MANIFEST.json": "b8631d3ac1ef23089e0dbb15148f73ebe7c89d1c8a5089601a4cdc874845f6eb",
    "web/v56_share_studio/index.html": "9dcf9db98fa8aa4311811836b5250575bd9ace52a8773b20de9e4a454b2cacf0",
    "writeup/WRITEUP_V5.md": "9c52256fb581f173298bcf0c046889d7d102dac1261a3daf0cb9cf1ac841632b",
    "writeup/WRITEUP_V51.md": "a4b6ba84152b8dae2406819ba738057a83ad723d6328d28de48fcd3fe9a23aa5",
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "writeup/WRITEUP_V56_UNIFIED.md": "96efcddff806d1881fecee30aef1cc1b23734c68c0b79e22e5a821b4d81b2d71",
}
HOLDS = {
    "MP4_HOLD_PENDING_KOKORO": ("web/v56_portal/index.html", "web/v56_share_studio/index.html",
                                "web/v56_photo_enhancer/index.html"),
    "HOLD_KOKORO_WEIGHTS_MISSING": ("scripts/v56_kokoro_recovery_preflight.py",
                                    "docs/v56_kokoro_recovery_preflight.md"),
}
# Paths Item 850 adds (relative to the competition directory); every path under them must be status A.
NEW_PREFIXES = ("scripts/v58_impact/", "web/v58_shelter_posters/", "writeup/WRITEUP_V58_ADDENDUM_STAGING.md",
                "tests/test_v58_impact_wire.py")
# Item 860/863 (v5.8 promote/re-pin) and Item 886/890 (v5.9 staging + promote/re-pin) changes outside
# NEW_PREFIXES: exact path -> status map; nothing else may differ from the base commit.
PROMOTED_CHANGES = {
    "web/v56_portal/index.html": "M",
    "web/v56_portal/MANIFEST.json": "M",
    "tests/test_v58_promote_readiness.py": "A",
    "scripts/v56_photo_enhancer.py": "M",
    "scripts/v56_pages_preflight.py": "M",
    "scripts/v56_pages_release_reconcile.py": "M",
    "tests/test_v56_photo_enhancer.py": "M",
    "tests/test_v56_pages_preflight.py": "M",
    "tests/test_v56_pages_release_reconcile.py": "M",
    "docs/v56_photo_enhancer.md": "M",
    "docs/v56_pages_preflight.md": "M",
    "docs/v56_pages_release_reconcile.md": "M",
    # Item 886 + Item 890 (v5.9 Mondrian triage route and promotion).
    "docs/V59_MONDRIAN_WRITEUP_ADDENDUM.md": "A",
    "scripts/v59_mondrian/SHA256SUMS": "A",
    "scripts/v59_mondrian/V59_JUDGE_IMPACT_NOTES.md": "A",
    "scripts/v59_mondrian/mondrian_triage_calibrator.py": "A",
    "scripts/v59_mondrian/test_pf59_mondrian.py": "A",
    "tests/test_v59_mondrian_wire.py": "A",
    "tests/test_v59_promote_readiness.py": "A",
    "web/v59_mondrian_triage/MANIFEST.json": "A",
    "web/v59_mondrian_triage/index.html": "A",
    "web/v59_mondrian_triage/mondrian_eval_snapshot.json": "A",
}
# Item 850 commit: since then only the route index.html may change in the posters route (Item 863 wording).
ITEM850_COMMIT = "928f15f501cb41eff32d90d98c02d72fc1cefc8a"
ITEM890_COMMIT = "cef48668f8c1"
V58_HREF = "../v58_shelter_posters/index.html"
TRAIN_ID_TOTAL = 20588
VOID = frozenset(("meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "wbr"))
URL_ATTRS = frozenset(("href", "src", "action", "formaction", "srcset", "poster", "data", "xlink:href", "background"))
EXTERNAL_RE = re.compile(r"(?i)(https?:|ftp:|file:|data:|javascript:|//[a-z0-9]|url\(|\x40import|<script|<img|"
                         r"<link|<iframe|<object|<embed|\son[a-z]+\s*=)")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _tree_digest(path, names):
    """Item 847 report digest: sha256 over the concatenated bytes of the files in sorted name order."""
    h = hashlib.sha256()
    for name in sorted(names):
        h.update(_read(os.path.join(path, name)))
    return h.hexdigest()


def _run(args):
    return subprocess.run([sys.executable, "-I", "-B"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=PACK, check=False)


CARD_CSP_META = '<meta http-equiv="Content-Security-Policy" content="%s">' % gen.esc(
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:")
INDEX_CSP_META = ('<meta http-equiv="Content-Security-Policy" content="default-src '
                  "'none'; style-src 'unsafe-inline'; img-src data:\">")


def _strip_ns(text):
    """Remove the mandatory SVG namespace and the fixed CSP meta so the external-URL scan sees everything else."""
    return text.replace('xmlns="' + gen.SVG_NS + '"', "").replace(CARD_CSP_META, "").replace(INDEX_CSP_META, "")


class _StrictHTML(html.parser.HTMLParser):
    """Collect tags, URL-bearing attributes and nesting errors of an HTML document."""

    def __init__(self):
        html.parser.HTMLParser.__init__(self, convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.urls = []
        self.tags = []
        self.svg_depth = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for k, v in attrs:
            if k in URL_ATTRS or k.startswith("on"):
                self.urls.append((tag, k, v))
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append(tag)
        for k, v in attrs:
            if k in URL_ATTRS or k.startswith("on"):
                self.urls.append((tag, k, v))

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("unbalanced </%s>" % tag)
        else:
            self.stack.pop()


def _parse_html(text):
    p = _StrictHTML()
    p.feed(text)
    p.close()
    if p.stack:
        p.errors.append("unclosed %r" % p.stack)
    return p


def _route_manifest():
    return json.loads(_read(os.path.join(ROUTE, "manifest.json")).decode("ascii"))


class FrozenPackTests(unittest.TestCase):
    def test_pack_bytes_match_item847(self):
        self.assertEqual(sorted(os.listdir(PACK)), sorted(list(PACK_FILES) + ["SHA256SUMS"]))
        sums = _read(os.path.join(PACK, "SHA256SUMS"))
        self.assertEqual(_sha(sums)[:12], PACK_SUMS_SHA256)
        for name, digest in PACK_FILES.items():
            self.assertEqual(_sha(_read(os.path.join(PACK, name))), digest, name)
            self.assertIn(("%s  %s\n" % (digest, name)).encode("ascii"), sums)


class RouteRenderTests(unittest.TestCase):
    def test_route_listing_is_manifest_plus_index(self):
        man = _route_manifest()
        names = [f["name"] for f in man["files"]]
        self.assertEqual(len(names), 54)
        self.assertEqual(sorted(os.listdir(ROUTE)), sorted(names + ["index.html", "manifest.json"]))
        self.assertIs(man["synthetic_only"], True)
        self.assertEqual(man["langs"], ["en", "bm", "zh"])
        self.assertEqual(man["formats"], ["whatsapp", "instagram", "xiaohongshu"])
        for f in man["files"]:
            data = _read(os.path.join(ROUTE, f["name"]))
            self.assertEqual((len(data), _sha(data)), (f["bytes"], f["sha256"]), f["name"])
        self.assertEqual(_tree_digest(ROUTE, names + ["manifest.json"])[:12], DEMO_TREE_DIGEST)

    def test_route_is_byte_identical_to_fresh_render(self):
        with tempfile.TemporaryDirectory(prefix="i850_render_") as tmp:
            out = os.path.join(tmp, "out")
            r = _run([GEN_PY, "--demo", "--out-dir", out])
            self.assertEqual(r.returncode, 0, r.stderr)
            fresh = sorted(os.listdir(out))
            self.assertEqual(fresh, sorted(n for n in os.listdir(ROUTE) if n != "index.html"))
            for name in fresh:
                self.assertEqual(_read(os.path.join(out, name)), _read(os.path.join(ROUTE, name)), name)
        self.assertFalse(os.path.exists(tmp))

    def test_nine_lang_format_cards_render_cleanly(self):
        seen = 0
        for p in gen.validate_batch(gen.DEMO_PROFILES):
            for lang in ("en", "bm", "zh"):
                for fmt, (w, h) in SIZES.items():
                    stem = "%s_%s_%s" % (p["id"], lang, fmt)
                    svg = gen.render_svg(p, lang, fmt)
                    page = gen.render_html(p, lang, fmt)
                    self.assertEqual(svg.encode("utf-8"), _read(os.path.join(ROUTE, stem + ".svg")))
                    self.assertEqual(page.encode("utf-8"), _read(os.path.join(ROUTE, stem + ".html")))
                    root = ET.fromstring(svg.encode("utf-8"))
                    self.assertEqual(root.tag, "{%s}svg" % gen.SVG_NS)
                    self.assertEqual((root.get("width"), root.get("height")), (str(w), str(h)))
                    self.assertEqual(root.get("viewBox"), "0 0 %d %d" % (w, h))
                    self.assertIn(p["name"], "".join(root.itertext()))
                    parsed = _parse_html(page)
                    self.assertEqual(parsed.errors, [], stem)
                    self.assertEqual(parsed.urls, [], stem)
                    self.assertIn('<html lang="%s">' % HTML_LANG[lang], page)
                    self.assertIn('data-size="%dx%d"' % (w, h), page)
                    self.assertEqual(page.count(CARD_CSP_META), 1, stem)
                    self.assertIn("default-src &#39;none&#39;", page)
                    for text in (svg, page):
                        self.assertEqual(text.count("http://"), 1, stem)
                        self.assertEqual(text.count("://"), 1, stem)
                        self.assertIsNone(EXTERNAL_RE.search(_strip_ns(text)), stem)
                    seen += 1
        self.assertEqual(seen, 27)

    def test_bm_and_zh_are_real_translations(self):
        p = gen.DEMO_PROFILES[0]
        en = gen.render_svg(p, "en", "whatsapp")
        bm = gen.render_svg(p, "bm", "whatsapp")
        zh = gen.render_svg(p, "zh", "whatsapp")
        self.assertNotEqual(en, bm)
        self.assertNotEqual(en, zh)
        self.assertTrue(any(ord(c) > 0x2E7F for c in zh))
        self.assertTrue(all(ord(c) < 128 for c in en))

    def test_strict_escaping(self):
        evil_name = "<b>&\"'"
        evil_zone = "\"><svg onload=x>&amp;"
        p = dict(gen.DEMO_PROFILES[0], name=evil_name, zone=evil_zone)
        p = gen.validate_profile(p)
        for lang in ("en", "bm", "zh"):
            for fmt in SIZES:
                svg = gen.render_svg(p, lang, fmt)
                page = gen.render_html(p, lang, fmt)
                root = ET.fromstring(svg.encode("utf-8"))
                self.assertIn(evil_name, "".join(root.itertext()))
                for text in (svg, page):
                    self.assertNotIn("<b>", text)
                    self.assertNotIn("<svg onload", text)
                    self.assertIn("&lt;b&gt;&amp;&quot;&#39;", text)
                    self.assertIn("&amp;amp;", text)
                self.assertEqual(_parse_html(page).urls, [])
        self.assertEqual(gen.esc("<&>\"'"), "&lt;&amp;&gt;&quot;&#39;")
        for bad in ("see http://x.example", "call 0123456789", "a\x07b"):
            with self.assertRaises(gen.Refused):
                gen.validate_profile(dict(gen.DEMO_PROFILES[0], zone=bad))

    def test_index_page_is_offline_and_local(self):
        raw = _read(os.path.join(ROUTE, "index.html"))
        text = raw.decode("ascii")
        parsed = _parse_html(text)
        self.assertEqual(parsed.errors, [])
        self.assertTrue(set(parsed.tags).isdisjoint({"script", "img", "link", "iframe", "object", "embed", "form"}))
        local = set(os.listdir(ROUTE))
        hrefs = [v for _tag, k, v in parsed.urls if k == "href"]
        self.assertEqual(len(parsed.urls), len(hrefs))
        self.assertEqual(len(hrefs), 54)
        for v in hrefs:
            self.assertIn(v, local)
            self.assertNotIn("/", v)
        self.assertEqual(sorted(hrefs), sorted(n for n in local if n.endswith((".svg", ".html")) and
                                               n != "index.html"))
        self.assertEqual(text.count(INDEX_CSP_META), 1)
        self.assertIsNone(EXTERNAL_RE.search(_strip_ns(text)))
        self.assertNotIn("://", text)
        self.assertIn("default-src 'none'", text)
        self.assertIn("UNVERIFIED_OFFLINE", text)
        self.assertIn("NEEDS_NATIVE_REVIEW", text)


class CalibratorTests(unittest.TestCase):
    res = None

    def _setup(cls):
        cls.res = cal.run(847, (0.10, 0.20), 8, 60)

    setUpClass = classmethod(_setup)

    def test_deterministic(self):
        again = cal.run(847, (0.10, 0.20), 8, 60)
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(self.res, sort_keys=True))

    def test_reproduces_item847_metrics(self):
        rows = {(t["alpha"], t["method"]): t for t in self.res["intervals"]}
        self.assertEqual(set(rows), set(ITEM847))
        for key, (covg, width, worst, worst_cov) in ITEM847.items():
            t = rows[key]
            self.assertEqual(t["coverage"], covg, key)
            self.assertEqual(t["mean_width_days"], width, key)
            self.assertEqual(t["worst_shelter"], worst, key)
            self.assertEqual(t["worst_shelter_coverage"], worst_cov, key)
            self.assertEqual(t["worst_shelter_coverage"], min(t["per_shelter_coverage"].values()))
        u = self.res["urgency"]
        for key, (prec, rec) in ITEM847_QUEUE.items():
            self.assertEqual(u[key]["critical_precision_long_stay"], prec, key)
            self.assertEqual(u[key]["recall_long_stay_in_critical_high"], rec, key)
            self.assertEqual(u[key]["tier_counts"], {"CRITICAL": 48, "HIGH": 96, "STANDARD": 336})
        self.assertEqual((u["long_stay_n"], u["pets_changing_tier"]), (144, 54))

    def test_cli_outputs_match_item847_hashes(self):
        for fmt, want in (("json", CLI_JSON_SHA), ("md", CLI_MD_SHA)):
            outs = []
            for _ in range(2):
                r = _run([CAL_PY, "--demo-cohort", "--seed", "847", "--alpha", "0.10,0.20", "--format", fmt])
                self.assertEqual(r.returncode, 0, r.stderr)
                outs.append(r.stdout)
            self.assertEqual(outs[0], outs[1])
            self.assertEqual(_sha(outs[0])[:12], want, fmt)

    def test_groupcv_shelter_disjoint(self):
        for f in self.res["folds"]:
            sets = [set(f[k]) for k in ("shelters_train", "shelters_cal", "shelters_test")]
            self.assertTrue(all(s for s in sets))
            self.assertFalse(sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])

    def test_addendum_quotes_calibrator_verbatim(self):
        text = _read(ADDENDUM).decode("ascii")
        block = text.split("<!-- BEGIN PF58 CALIBRATOR MD -->\n", 1)[1].split("<!-- END PF58 CALIBRATOR MD -->", 1)[0]
        self.assertEqual(block, cal.to_markdown(self.res))
        for needle in ("UNVERIFIED_OFFLINE", "Calibrated triage for shelters", "worst-shelter", "synthetic",
                       "NEEDS_NATIVE_REVIEW", "0.8167", "0.6833"):
            self.assertIn(needle, text)


class LiveIsolationTests(unittest.TestCase):
    def test_live_v57_files_byte_identical(self):
        for rel, digest in LIVE_PINS.items():
            self.assertEqual(_sha(_read(os.path.join(COMP, rel))), digest, rel)

    def test_cdem1_holds_present(self):
        for hold, rels in HOLDS.items():
            for rel in rels:
                self.assertIn(hold.encode("ascii"), _read(os.path.join(COMP, rel)), (hold, rel))

    def test_portal_links_v58_exactly_once(self):
        portal = _read(os.path.join(COMP, "web", "v56_portal", "index.html"))
        self.assertEqual(portal.count(("<a href=\"%s\">" % V58_HREF).encode("ascii")), 1)
        self.assertEqual(portal.count(b"v58"), 3)
        self.assertEqual(portal.count(V58_HREF.encode("ascii")), 1)
        man = json.loads(_read(os.path.join(COMP, "web", "v56_portal", "MANIFEST.json")).decode("ascii"))
        self.assertEqual(man["files"]["index.html"], {"bytes": len(portal), "sha256": _sha(portal)})
        route_index = _read(os.path.join(ROUTE, "index.html"))
        self.assertIn(b"Linked from the v5.8 judge portal (../v56_portal/index.html).", route_index)
        self.assertNotIn(b"not linked", route_index)
        self.assertNotIn(b"v5.7 portal", route_index)

    def test_git_diff_against_base_is_exactly_scoped(self):
        git = shutil.which("git")
        if git is None or not os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(COMP)), ".git")) and \
                not os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(COMP)), ".git")):
            self.skipTest("not a git checkout")
        r = subprocess.run([git, "cat-file", "-e", BASE_COMMIT + "^{commit}"], cwd=COMP, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=False)
        if r.returncode != 0:
            self.skipTest("base commit not available")
        r = subprocess.run([git, "cat-file", "-e", ITEM890_COMMIT + "^{commit}"], cwd=COMP, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=False)
        if r.returncode != 0:
            self.skipTest("Item 890 commit not available")
        r = subprocess.run([git, "diff", "--no-renames", "--name-status", BASE_COMMIT + ".." + ITEM890_COMMIT, "--",
                            "."], cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        promoted = {}
        for line in r.stdout.decode("utf-8").splitlines():
            status, path = line.split("\t", 1)
            rel = path.split("competitions/petfinder-ai-fur-good/", 1)[-1]
            if not rel.startswith("web/v56_portal/"):
                self.assertNotIn(rel, LIVE_PINS, line)
            if rel.startswith(NEW_PREFIXES):
                self.assertEqual(status, "A", line)
            else:
                promoted[rel] = status
        self.assertEqual(promoted, PROMOTED_CHANGES)
        r = subprocess.run([git, "cat-file", "-e", ITEM850_COMMIT + "^{commit}"], cwd=COMP, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, check=False)
        if r.returncode != 0:
            self.skipTest("Item 850 commit not available")
        r = subprocess.run([git, "diff", "--no-renames", "--name-status", ITEM850_COMMIT + ".." + ITEM890_COMMIT,
                            "--", "web"], cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        web = sorted(tuple(line.replace("competitions/petfinder-ai-fur-good/", "", 1).split("\t", 1))
                     for line in r.stdout.decode("utf-8").splitlines())
        self.assertEqual(web, [
            ("A", "web/v59_mondrian_triage/MANIFEST.json"),
            ("A", "web/v59_mondrian_triage/index.html"),
            ("A", "web/v59_mondrian_triage/mondrian_eval_snapshot.json"),
            ("M", "web/v56_portal/MANIFEST.json"),
            ("M", "web/v56_portal/index.html"),
            ("M", "web/v58_shelter_posters/index.html"),
        ])


def _find_train_csv():
    """The gitignored train.csv of this checkout, else of the main checkout that owns this git worktree (read-only)."""
    if os.path.isfile(REAL_CSV):
        return REAL_CSV
    git = shutil.which("git")
    if git is None:
        return None
    r = subprocess.run([git, "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=COMP,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if r.returncode != 0:
        return None
    main_root = os.path.dirname(r.stdout.decode("utf-8").strip())
    cand = os.path.join(main_root, "competitions", os.path.basename(COMP), "data", "raw", "train.csv")
    return cand if os.path.isfile(cand) else None


def _train_ids(path):
    ids = set()
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        rows = csv.reader(fh)
        head = next(rows)
        ri, pi = head.index("RescuerID"), head.index("PetID")
        for row in rows:
            if len(row) > max(ri, pi):
                ids.add(row[ri].strip().casefold())
                ids.add(row[pi].strip().casefold())
    ids.discard("")
    return ids


def _scan_surfaces():
    paths = [os.path.join(PACK, n) for n in sorted(os.listdir(PACK))]
    paths += [os.path.join(ROUTE, n) for n in sorted(os.listdir(ROUTE))]
    paths += [ADDENDUM, THIS]
    return paths


class TrainIdLeakTests(unittest.TestCase):
    def test_zero_train_id_leaks(self):
        path = _find_train_csv()
        if path is None:
            self.skipTest("local train.csv absent")
        ids = _train_ids(path)
        self.assertEqual(len(ids), TRAIN_ID_TOTAL)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]+", i) for i in ids))
        lengths = sorted({len(i) for i in ids})
        run_re = re.compile(r"[0-9a-f]{%d,}" % lengths[0])
        hits = []
        surfaces = _scan_surfaces()
        self.assertGreaterEqual(len(surfaces), 62)
        for path in surfaces:
            text = _read(path).decode("utf-8").casefold()
            for m in run_re.finditer(text):
                s = m.group(0)
                for n in lengths:
                    for i in range(len(s) - n + 1):
                        if s[i:i + n] in ids:
                            hits.append(os.path.basename(path))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
