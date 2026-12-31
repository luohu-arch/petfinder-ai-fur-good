"""Item 860 W-PF58-PROMOTE: stdlib unittest for promoting the v5.8 shelter posters route into the judge portal.

Run:  python3 -I -B -W error tests/test_v58_promote_readiness.py

The judge portal is web/v56_portal/ (route cards, MANIFEST.json, the MP4 C-DEM-1 hold). This item adds exactly
one panel to web/v56_portal/index.html that links ../v58_shelter_posters/index.html, and reseals
web/v56_portal/MANIFEST.json. The site-root web/index.html, web/v5, web/v51, the 7 non-portal live v5.7 routes
(v52, v54, v54_poster, v55, v56, v56_photo_enhancer, v56_share_studio), the 54 generated poster files and both
C-DEM-1 holds stay byte-identical. Item 863 re-pinned the v5.7 portal pins that froze the old portal bytes
(scripts/v56_photo_enhancer.py, scripts/v56_pages_preflight.py, scripts/v56_pages_release_reconcile.py, their
tests and docs, tests/test_v58_impact_wire.py) and replaced the stale route wording in
web/v58_shelter_posters/index.html, so ROUTE_INDEX_SHA and ALLOWED_CHANGES below carry the Item 863 values.
Read-only: no file is written; git is only queried when available.
"""

import csv
import hashlib
import html.parser
import json
import os
import re
import shutil
import subprocess
import unittest

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(COMP, "web")
PORTAL_DIR = os.path.join(WEB, "v56_portal")
PORTAL = os.path.join(PORTAL_DIR, "index.html")
PORTAL_MANIFEST = os.path.join(PORTAL_DIR, "MANIFEST.json")
ROUTE = os.path.join(WEB, "v58_shelter_posters")
THIS = os.path.abspath(__file__)
REAL_CSV = os.path.join(COMP, "data", "raw", "train.csv")

MAIN_COMMIT = "9e62176d74bf1e2533b4776c8b6750268545b934"
BASE_COMMIT = "928f15f501cb"
ITEM890_COMMIT = "cef48668f8c1"
V58_HREF = "../v58_shelter_posters/index.html"
V59_HREF = "../v59_mondrian_triage/index.html"
# PR1 (Item 989): three v6.0 routes linked from the New in v6.0 portal panel.
V60_HREFS = [
    "../v60_action_bridge/index.html",
    "../v60_photo_coach/index.html",
    "../v60_fundraising_poster/index.html",
]
# Portal before promotion (v5.7 pin, unchanged since 9e62176d74bf) and after PR1 (Item 989, v6.0 portal).
OLD_PORTAL = (3191, "bf75bcf186cee48812f91460aab356a8fb8ae3834f61c8c10da5582af9f3eb87")
NEW_PORTAL = (
    5050, "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
)
PORTAL_CSS = (1069, "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d")
PORTAL_CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'self'; "
              "img-src 'self' data:; form-action 'none'; base-uri 'none'\">")
# The v5.8 and v5.9 panels added to the portal; removing both must give back the v5.7 portal exactly.
INSERTED = (
    b'<section class="panel" aria-labelledby="v58-h">\n'
    b'<h2 id="v58-h">New in v5.8</h2>\n'
    b'<ol class="steps">\n'
    b'<li><a href="../v58_shelter_posters/index.html">Open the v5.8 shelter posters</a>: 27 offline poster cards, '
    b'each as\n'
    b'HTML and SVG (English, Bahasa Melayu and Chinese; WhatsApp, Instagram and Xiaohongshu sizes), built from\n'
    b'synthetic profiles only.\n'
    b'<code>UNVERIFIED_OFFLINE</code>; the BM and ZH copy is <code>NEEDS_NATIVE_REVIEW</code> and the QR box '
    b'encodes\n'
    b'nothing.</li>\n'
    b'</ol>\n'
    b'</section>\n'
)
V59_INSERTED = (
    b'<section class="panel" aria-labelledby="v59-h">\n'
    b'<h2 id="v59-h">New in v5.9</h2>\n'
    b'<ol class="steps">\n'
    b'<li><a href="../v59_mondrian_triage/index.html">Open the v5.9 Mondrian triage report</a>: offline 5-fold '
    b'GroupKFold\n'
    b'conformal calibration across 4 shelter tiers (14,993 pets, 5,595 rescuers), collapsing tier spread from '
    b'7.02 pp to\n'
    b'0.88 pp (<code>mondrian_tier</code>) and 0.58 pp (<code>mondrian_tier_type_age</code>), with honest\n'
    b'<code>no_photo</code> subgroup disclosure.</li>\n'
    b'</ol>\n'
    b'</section>\n'
)
# PR1 (Item 989): P1..P5 portal edits reversed to verify v5.7 baseline round-trip.
V60_INSERTED = (
    b'<section class="panel" aria-labelledby="v60-h">\n'
    b'<h2 id="v60-h">New in v6.0</h2>\n'
    b'<ol class="steps">\n'
    b'<li><a href="../v60_action_bridge/index.html">Open the v6.0 action bridge</a>: a static page that ties '
    b'the\n'
    b'<code>no_photo</code> coverage gap to the next human action, in listing-count tier wording.</li>\n'
    b'<li><a href="../v60_photo_coach/index.html">Open the v6.0 photo coach</a>: light, focus and framing '
    b'hints in\n'
    b'this browser tab. Zero upload; the exported PNG drops camera data such as location.</li>\n'
    b'<li><a href="../v60_fundraising_poster/index.html">Open the v6.0 fundraising poster</a>: trilingual '
    b'posters\n'
    b'with no triage tier text or colour and no wait-time interval. The BM and ZH copy is\n'
    b'<code>NEEDS_NATIVE_REVIEW</code>.</li>\n'
    b'</ol>\n'
    b'</section>\n'
)
V60_P5_INSERTED = (
    b'<dt>v5.9 Kaggle Writeup</dt>\n'
    b'<dd>The v5.9 Writeup links no video; the v5.2.2 note above is history, not a current link.</dd>\n'
)
OLD_PORTAL_HREFS = ["../v56/index.html", "../v56_share_studio/index.html", "../v56_photo_enhancer/index.html",
                    "../", "../v5/", "../v51/", "../v52/"]

# Every file of the 7 non-portal live v5.7 routes at main 9e62176d74bf (full sha256).
ROUTE_PINS = {
    "web/v52/app_v52.js": "47e56fafa8acc1c663c35dc78a6dbf2b4aa8af0476545e5099eb3654a3e3762f",
    "web/v52/evidence_v52.js": "3e56c81a5a3c73cfdd2b020046b0c9a7ac942f77f1057b77cd64edd8360157ad",
    "web/v52/i18n_v52_app.js": "3fc580cf80e4ffb05e36b649fd4fa0e886f51495b8965d3ab557d64c223e6acc",
    "web/v52/index.html": "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287",
    "web/v52/offline.html": "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e",
    "web/v52/offline_v52.js": "b6161d035ec6323d2bc838a43e5c691e278a8fffa3680ab608c9058e206a686d",
    "web/v52/precache_v52.json": "e0a3d666f439db3349e7b06c1f5701cbf3564ec86f1a47294a3edea26a0f06e7",
    "web/v52/styles_v52.css": "e4d2702f6d077abd4375fdfaaf74f5121d13589b18f2a9b069b27c84c3583dd6",
    "web/v52/sw_v52.js": "d58f4d32001343b4912a2e026bca42f4b3417ac722cd68490f930698422499df",
    "web/v54/MANIFEST.json": "aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a",
    "web/v54/app.css": "b14f8833b464b42489e9b863348081e3afb091733d90e131f32629037f51ca51",
    "web/v54/app.js": "15c355e9e8b5d3593bf74d1d131d31ffcef7a7d9f67502c79f2de4cef9741a1f",
    "web/v54/index.html": "de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1",
    "web/v54_poster/MANIFEST.json": "e21e513bbd4158babef2623a0bd6606631c001678e5f47a26c6f5138ff43175d",
    "web/v54_poster/app.css": "12967029266009d4eb62763b3cf817d7a0c9796c54f0e9b91dbb62dc73f3fa06",
    "web/v54_poster/app.js": "628340f2e11bb846d79d204a6b46032a870c7268fe355c958c4334e4d3145229",
    "web/v54_poster/index.html": "04161cc86ad75a39afed73f9d2778752d79c2afd871e75e99190b529d8c7e219",
    "web/v55/MANIFEST.json": "4d22699591a4bafe6f156d8ce6fac0b00145e44592fd573e62b8a71f006cde9f",
    "web/v55/app.css": "eb98d093306f04936a61c8d7f08657f98f71144fb479b8dccc40b0ac411a4120",
    "web/v55/app.js": "e909a1aa320cfeee171d86e437659aed89c78069c66e5a26ff25d1d0d485921c",
    "web/v55/index.html": "1145d76a283198a391cbdf710cb35bcc7ee49b7f5272f322bd1a6b61619ea073",
    "web/v56/MANIFEST.json": "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513",
    "web/v56/app.css": "c7dda71f5b6bcaabcc1a69214189e1fd65bcea058ad46a3c2fd8c8e0584e3f9e",
    "web/v56/core.js": "9c63d09140d491fa09a668a30003d5264d5ca54961c22e717877bbba013afbad",
    "web/v56/extras.js": "e6a47b4503b60841d5f327b603c0c4eb9c4677e19fbac32c304cb7419af1d275",
    "web/v56/index.html": "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264",
    "web/v56/model_v51.js": "99b4f367d64c806dbdc21c49e96dff90233eb31e942dc7f8033047aaf7c80888",
    "web/v56/triage.js": "00760dd3a8af42a29bad2ff60c285efa47ebc930994e8d6df56394a11dc2293a",
    "web/v56_photo_enhancer/MANIFEST.json": "825fc1d036523c9d0963dd5ec9d62751843a41238687d4515f92ec9973e63bb8",
    "web/v56_photo_enhancer/app.css": "0b730b57d3c4128c31214862ee8c1ae0ac656403489d18692ce81db86b8a1859",
    "web/v56_photo_enhancer/enhancer.js": "491f2a90c87dee271c70c6f9ec9b19df37d3e8632aa0a8233e322270082273f2",
    "web/v56_photo_enhancer/index.html": "3cd6d3935eeb2cd6065294ca498574218cec69648644c5e387e7f8f5210f5d21",
    "web/v56_share_studio/MANIFEST.json": "b8631d3ac1ef23089e0dbb15148f73ebe7c89d1c8a5089601a4cdc874845f6eb",
    "web/v56_share_studio/app.css": "fdfda8fa5ab0ba11f74ac9a4ffa7e5a5a50f154ea056076be34329bc4c08a3b2",
    "web/v56_share_studio/index.html": "9dcf9db98fa8aa4311811836b5250575bd9ace52a8773b20de9e4a454b2cacf0",
    "web/v56_share_studio/share_studio.js": "6fcf6a898ac15d077f6329bb77956072ab2dc22581c06d750dae4d66960b70f5",
}
LIVE_ROUTES = ("v52", "v54", "v54_poster", "v55", "v56", "v56_photo_enhancer", "v56_share_studio")
# Other live surfaces that stay byte-identical (site root, older routes, holds and Writeups).
OTHER_PINS = {
    "web/index.html": "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0",
    "web/v5/index.html": "8cd718ed7645a98602db64d97c6076c4c28c6eca46d3e95a02ad04d553e180f9",
    "web/v51/index.html": "0b6e26b3aae487d72cda7d834059f4d47b53d98e1dd677f55fb85d78d15c89b7",
    "docs/v56_kokoro_recovery_preflight.md": "2b7129f6ea044bca22a60b8da1a80504b82bcc33c9f3a40d30af341f4141e0bc",
    "scripts/v56_kokoro_recovery_preflight.py": "60a62c5f420fc0e4cda1982967954006015f331d33dd23eeadb1b3ef3d33fe7f",
    "writeup/WRITEUP_V5.md": "9c52256fb581f173298bcf0c046889d7d102dac1261a3daf0cb9cf1ac841632b",
    "writeup/WRITEUP_V51.md": "a4b6ba84152b8dae2406819ba738057a83ad723d6328d28de48fcd3fe9a23aa5",
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "writeup/WRITEUP_V56_UNIFIED.md": "96efcddff806d1881fecee30aef1cc1b23734c68c0b79e22e5a821b4d81b2d71",
}
# Item 850 staging route (928f15f501cb): manifest and the Item 847 digest of the 54 cards plus manifest. The
# route index.html is the Item 863 wording (was 70ac9306b124, which still said it was not linked from v5.7).
ROUTE_INDEX_SHA = "4ac753795eb40a89746d8d019c0911d35a97114eed09785b8af1ac55558c4abe"
ROUTE_INDEX_LINE = b"Status: UNVERIFIED_OFFLINE. Linked from the v5.8 judge portal (../v56_portal/index.html).\n"
ROUTE_MANIFEST_SHA = "b9242823705bf9230bda867a077fa3109ed99d30b19ce6c5a4c1d3726d36d259"
CARD_TREE_DIGEST = "3b484ef74152"
CARD_COUNT = 54
HOLDS = {
    "MP4_HOLD_PENDING_KOKORO": ("web/v56_portal/index.html", "web/v56_portal/MANIFEST.json",
                                "web/v56_share_studio/index.html", "web/v56_photo_enhancer/index.html"),
    "HOLD_KOKORO_WEIGHTS_MISSING": ("scripts/v56_kokoro_recovery_preflight.py",
                                    "docs/v56_kokoro_recovery_preflight.md"),
}
# The only paths Items 860, 863, 886, and 890 may change relative to the 928f15f501cb base (competition-relative).
ALLOWED_CHANGES = {
    "web/v56_portal/index.html": "M",
    "web/v56_portal/MANIFEST.json": "M",
    "tests/test_v58_promote_readiness.py": "A",
    # Item 863 re-pin.
    "web/v58_shelter_posters/index.html": "M",
    "tests/test_v58_impact_wire.py": "M",
    "scripts/v56_photo_enhancer.py": "M",
    "scripts/v56_pages_preflight.py": "M",
    "scripts/v56_pages_release_reconcile.py": "M",
    "tests/test_v56_photo_enhancer.py": "M",
    "tests/test_v56_pages_preflight.py": "M",
    "tests/test_v56_pages_release_reconcile.py": "M",
    "docs/v56_photo_enhancer.md": "M",
    "docs/v56_pages_preflight.md": "M",
    "docs/v56_pages_release_reconcile.md": "M",
    # Item 886 + Item 890 (v5.9 Mondrian triage staging and promotion).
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
TRAIN_ID_TOTAL = 20588
VOID = frozenset(("meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "wbr"))
URL_ATTRS = frozenset(("href", "src", "action", "formaction", "srcset", "poster", "data", "xlink:href", "background"))
EXTERNAL_RE = re.compile(r"(?i)(https?:|ftp:|file:|data:text|javascript:|//[a-z0-9]|url\(|\x40import|<script|"
                         r"<img|<iframe|<object|<embed|<form|\son[a-z]+\s*=)")
SAFE_PATH_RE = re.compile(r"\.\./[a-z0-9_]+/[a-z0-9_]+\.html")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _git(*args):
    """Run git in COMP; None when git or the needed objects are unavailable."""
    git = shutil.which("git")
    if git is None:
        return None
    r = subprocess.run([git] + list(args), cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if r.returncode != 0:
        return None
    return r.stdout


class _Collector(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.anchors = []
        self.url_attrs = []
        self.tags = []
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for k, v in attrs:
            if k in URL_ATTRS:
                self.url_attrs.append((tag, k, v))
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.errors.append("self-closing " + tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            self.errors.append("void end " + tag)
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("unbalanced " + tag)
            return
        self.stack.pop()
        if tag == "a":
            self.anchors.append((self._href, "".join(self._text).strip()))
            self._href = None

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)


def _parse(raw):
    p = _Collector()
    p.feed(raw.decode("ascii"))
    p.close()
    return p


class PortalLinkTests(unittest.TestCase):
    def setUp(self):
        self.raw = _read(PORTAL)
        self.doc = _parse(self.raw)

    def test_portal_pinned_bytes(self):
        self.assertEqual((len(self.raw), _sha(self.raw)), NEW_PORTAL)

    def test_portal_is_v57_portal_plus_one_panel(self):
        self.assertEqual(self.raw.count(INSERTED), 1)
        self.assertEqual(self.raw.count(V59_INSERTED), 1)
        self.assertEqual(self.raw.count(V60_INSERTED), 1)  # PR1 (Item 989)
        self.assertEqual(self.raw.count(V60_P5_INSERTED), 1)  # PR1 (Item 989)
        old = (
            self.raw
            .replace(b"<title>AI Fur Good judge portal (v6.0)</title>",
                     b"<title>AI Fur Good v5.6 judge portal</title>", 1)
            .replace(b"<h1>AI Fur Good judge portal (v6.0)</h1>",
                     b"<h1>AI Fur Good v5.6 judge portal</h1>", 1)
            .replace(b"It links every offline AI Fur Good page in this same site;",
                     b"It links to the three offline v5.6 pages in this same site;", 1)
            .replace(V60_INSERTED, b"", 1)
            .replace(V60_P5_INSERTED, b"", 1)
            .replace(INSERTED, b"", 1)
            .replace(V59_INSERTED, b"", 1)
        )
        self.assertEqual((len(old), _sha(old)), OLD_PORTAL)

    def test_v58_link_relative_and_unique(self):
        hrefs = [h for h, _ in self.doc.anchors]
        self.assertEqual(hrefs.count(V58_HREF), 1)
        self.assertEqual(hrefs.count(V59_HREF), 1)
        self.assertEqual(
            hrefs,
            OLD_PORTAL_HREFS[:3] + [V58_HREF, V59_HREF] + V60_HREFS + OLD_PORTAL_HREFS[3:],  # PR1
        )
        self.assertIn(("../v58_shelter_posters/index.html", "Open the v5.8 shelter posters"), self.doc.anchors)

    def test_v58_link_target_exists_inside_web(self):
        target = os.path.realpath(os.path.join(PORTAL_DIR, V58_HREF))
        self.assertEqual(target, os.path.realpath(os.path.join(ROUTE, "index.html")))
        self.assertTrue(os.path.isfile(target))
        self.assertFalse(os.path.islink(os.path.join(ROUTE, "index.html")))
        self.assertTrue(target.startswith(os.path.realpath(WEB) + os.sep))

    def test_v58_link_http_safe_path(self):
        self.assertRegex(V58_HREF, SAFE_PATH_RE)
        self.assertTrue(SAFE_PATH_RE.fullmatch(V58_HREF))
        for ch in ("?", "#", "%", "\\", " ", ":", "//"):
            self.assertNotIn(ch, V58_HREF)

    def test_html_balanced(self):
        self.assertEqual(self.doc.errors, [])
        self.assertEqual(self.doc.stack, [])
        self.assertEqual(self.doc.tags.count("section"), 7)  # PR1 (Item 989)
        self.assertEqual(self.raw.count(b'aria-labelledby="v58-h"'), 1)
        self.assertEqual(self.raw.count(b'id="v58-h"'), 1)

    def test_csp_meta_intact(self):
        text = self.raw.decode("ascii")
        self.assertEqual(text.count("Content-Security-Policy"), 1)
        self.assertIn(PORTAL_CSP, text)
        self.assertIn('<meta name="referrer" content="no-referrer">', text)

    def test_zero_external_urls_or_scripts(self):
        text = self.raw.decode("ascii")
        self.assertIsNone(EXTERNAL_RE.search(text))
        self.assertNotIn("script", self.doc.tags)
        for tag, attr, value in self.doc.url_attrs:
            self.assertFalse(re.match(r"(?i)[a-z][a-z0-9+.-]*:", value or ""), (tag, attr, value))
            self.assertFalse((value or "").startswith(("/", "\\")), (tag, attr, value))

    def test_portal_ascii_lf_style(self):
        self.assertTrue(all(b == 10 or 32 <= b < 127 for b in self.raw))
        self.assertNotIn(b"\r", self.raw)
        self.assertTrue(self.raw.endswith(b"</html>\n") and not self.raw.endswith(b"\n\n"))
        for line in INSERTED.split(b"\n"):
            self.assertLessEqual(len(line), 120)
        self.assertIn(b'<ol class="steps">\n<li><a href="../v58_shelter_posters/index.html">', self.raw)

    def test_route_honesty_labels_in_panel(self):
        for needle in (b"UNVERIFIED_OFFLINE", b"NEEDS_NATIVE_REVIEW", b"synthetic", b"encodes\nnothing"):
            self.assertIn(needle, INSERTED)


class ManifestTests(unittest.TestCase):
    def test_manifest_matches_portal(self):
        man = json.loads(_read(PORTAL_MANIFEST).decode("ascii"))
        raw = _read(PORTAL)
        self.assertEqual(man["files"]["index.html"], {"bytes": len(raw), "sha256": _sha(raw)})
        self.assertEqual(man["files"]["index.html"], {"bytes": NEW_PORTAL[0], "sha256": NEW_PORTAL[1]})

    def test_manifest_css_and_metadata_unchanged(self):
        man = json.loads(_read(PORTAL_MANIFEST).decode("ascii"))
        css = _read(os.path.join(PORTAL_DIR, "app.css"))
        self.assertEqual((len(css), _sha(css)), PORTAL_CSS)
        self.assertEqual(man["files"]["app.css"], {"bytes": PORTAL_CSS[0], "sha256": PORTAL_CSS[1]})
        self.assertEqual(sorted(man["files"]), ["app.css", "index.html"])
        self.assertEqual({k: v for k, v in man.items() if k != "files"},
                         {"identity": "academic", "kit": "petfinder-v56-portal",
                          "translation_status": "NEEDS_NATIVE_REVIEW", "version": "1.0.0",
                          "video_status": "MP4_HOLD_PENDING_KOKORO"})
        self.assertEqual(sorted(os.listdir(PORTAL_DIR)), ["MANIFEST.json", "app.css", "index.html"])

    def test_manifest_only_digest_lines_changed(self):
        old = _git("show", BASE_COMMIT + ":competitions/petfinder-ai-fur-good/web/v56_portal/MANIFEST.json")
        if old is None:
            self.skipTest("base commit not available")
        new = _read(PORTAL_MANIFEST)
        a, b = old.split(b"\n"), new.split(b"\n")
        self.assertEqual(len(a), len(b))
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        self.assertEqual(diff, [(b'   "bytes": %d,' % OLD_PORTAL[0], b'   "bytes": %d,' % NEW_PORTAL[0]),
                                (b'   "sha256": "%s"' % OLD_PORTAL[1].encode("ascii"),
                                 b'   "sha256": "%s"' % NEW_PORTAL[1].encode("ascii"))])


class LiveRouteTests(unittest.TestCase):
    def test_seven_live_routes_pinned_complete(self):
        self.assertEqual(sorted({p.split("/")[1] for p in ROUTE_PINS}), sorted(LIVE_ROUTES))
        for r in LIVE_ROUTES:
            on_disk = sorted("web/%s/%s" % (r, n) for n in os.listdir(os.path.join(WEB, r)))
            self.assertEqual(on_disk, sorted(p for p in ROUTE_PINS if p.split("/")[1] == r), r)

    def test_seven_live_routes_byte_identical(self):
        for rel, digest in ROUTE_PINS.items():
            self.assertEqual(_sha(_read(os.path.join(COMP, rel))), digest, rel)

    def test_seven_live_routes_match_main_tree(self):
        for r in LIVE_ROUTES:
            want = _git("rev-parse", MAIN_COMMIT + ":competitions/petfinder-ai-fur-good/web/" + r)
            if want is None:
                self.skipTest("main commit not available")
            got = _git("hash-object", "--", *sorted(os.path.join("web", r, n) for n in
                                                     os.listdir(os.path.join(WEB, r))))
            self.assertIsNotNone(got)
            listing = _git("ls-tree", "--full-tree", MAIN_COMMIT + ":competitions/petfinder-ai-fur-good/web/" + r)
            main_blobs = [ln.split()[2] for ln in listing.decode("ascii").splitlines()]
            self.assertEqual(got.decode("ascii").split(), main_blobs, r)

    def test_other_live_surfaces_byte_identical(self):
        for rel, digest in OTHER_PINS.items():
            self.assertEqual(_sha(_read(os.path.join(COMP, rel))), digest, rel)

    def test_poster_cards_byte_identical(self):
        route_index = _read(os.path.join(ROUTE, "index.html"))
        self.assertEqual(_sha(route_index), ROUTE_INDEX_SHA)
        self.assertEqual(route_index.count(ROUTE_INDEX_LINE), 1)
        self.assertNotIn(b"not linked", route_index)
        man_raw = _read(os.path.join(ROUTE, "manifest.json"))
        self.assertEqual(_sha(man_raw), ROUTE_MANIFEST_SHA)
        entries = json.loads(man_raw.decode("ascii"))["files"]
        cards = sorted(n for n in os.listdir(ROUTE) if n not in ("index.html", "manifest.json"))
        self.assertEqual(len(cards), CARD_COUNT)
        self.assertEqual(sorted(e["name"] for e in entries), cards)
        h = hashlib.sha256()
        for name in sorted(cards + ["manifest.json"]):
            h.update(_read(os.path.join(ROUTE, name)))
        self.assertEqual(h.hexdigest()[:12], CARD_TREE_DIGEST)
        for e in entries:
            data = _read(os.path.join(ROUTE, e["name"]))
            self.assertEqual((len(data), _sha(data)), (e["bytes"], e["sha256"]), e["name"])

    def test_cdem1_holds_present(self):
        for hold, rels in HOLDS.items():
            for rel in rels:
                self.assertIn(hold.encode("ascii"), _read(os.path.join(COMP, rel)), (hold, rel))
        self.assertEqual(_read(PORTAL).count(b"<code>MP4_HOLD_PENDING_KOKORO</code>"), 1)
        self.assertNotIn(b"MP4_HOLD_PENDING_KOKORO", INSERTED)


class GitScopeTests(unittest.TestCase):
    def test_diff_touches_only_portal_manifest_test(self):
        if (_git("cat-file", "-e", BASE_COMMIT + "^{commit}") is None
                or _git("cat-file", "-e", ITEM890_COMMIT + "^{commit}") is None):
            self.skipTest("base or Item 890 commit not available")
        self.assertIsNotNone(_git("merge-base", "--is-ancestor", BASE_COMMIT, ITEM890_COMMIT))
        self.assertIsNotNone(_git("merge-base", "--is-ancestor", ITEM890_COMMIT, "HEAD"))
        rev_range = BASE_COMMIT + ".." + ITEM890_COMMIT
        out = _git("diff", "--no-renames", "--name-status", rev_range, "--", ".")
        self.assertIsNotNone(out)
        seen = {}
        for line in out.decode("utf-8").splitlines():
            status, path = line.split("\t", 1)
            seen[path.split("competitions/petfinder-ai-fur-good/", 1)[-1]] = status
        self.assertEqual(seen, ALLOWED_CHANGES, rev_range)

    def test_whole_repo_diff_scoped(self):
        if (_git("cat-file", "-e", BASE_COMMIT + "^{commit}") is None
                or _git("cat-file", "-e", ITEM890_COMMIT + "^{commit}") is None):
            self.skipTest("base or Item 890 commit not available")
        top = _git("rev-parse", "--show-toplevel").decode("utf-8").strip()
        rev_range = BASE_COMMIT + ".." + ITEM890_COMMIT
        out = _git("-C", top, "diff", "--no-renames", "--name-only", rev_range)
        want = sorted("competitions/petfinder-ai-fur-good/" + p for p in ALLOWED_CHANGES)
        self.assertEqual(sorted(out.decode("utf-8").splitlines()), want)


def _find_train_csv():
    """The gitignored train.csv of this checkout, else of the main checkout that owns this git worktree (read-only)."""
    if os.path.isfile(REAL_CSV):
        return REAL_CSV
    out = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if out is None:
        return None
    main_root = os.path.dirname(out.decode("utf-8").strip())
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


class TrainIdLeakTests(unittest.TestCase):
    def test_zero_train_id_leaks(self):
        path = _find_train_csv()
        if path is None:
            self.skipTest("local train.csv absent")
        ids = _train_ids(path)
        self.assertEqual(len(ids), TRAIN_ID_TOTAL)
        lengths = sorted({len(i) for i in ids})
        run_re = re.compile(r"[0-9a-f]{%d,}" % lengths[0])
        surfaces = [PORTAL, PORTAL_MANIFEST, os.path.join(PORTAL_DIR, "app.css"), THIS]
        surfaces += [os.path.join(ROUTE, n) for n in sorted(os.listdir(ROUTE))]
        self.assertEqual(len(surfaces), 4 + CARD_COUNT + 2)
        hits = []
        for p in surfaces:
            text = _read(p).decode("utf-8").casefold()
            for m in run_re.finditer(text):
                s = m.group(0)
                for n in lengths:
                    for i in range(len(s) - n + 1):
                        if s[i:i + n] in ids:
                            hits.append(os.path.basename(p))
        self.assertEqual(hits, [])


class AuthoredFileHygieneTests(unittest.TestCase):
    def test_this_file_hygiene(self):
        raw = _read(THIS)
        self.assertTrue(all(b == 10 or 32 <= b < 127 for b in raw))
        self.assertTrue(raw.endswith(b"\n") and not raw.endswith(b"\n\n"))
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(bytes([64]), raw)
        self.assertNotIn(bytes([60, 60]), raw)
        self.assertLessEqual(max(len(ln) for ln in raw.split(b"\n")), 120)


if __name__ == "__main__":
    unittest.main()
