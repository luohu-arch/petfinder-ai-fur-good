"""Item 890 W-PF59-PROMOTE-REPIN: stdlib unittest for promoting the v5.9 Mondrian triage route into v56_portal.

Run from competitions/petfinder-ai-fur-good/:
  python3 -I -B -W error tests/test_v59_promote_readiness.py

Pure Python 3.9+ standard library, offline CPU only, USD 0, 0 GPU, 0 network, 0 browser, read-only.
Verifies:
  1. web/v56_portal/index.html links ../v59_mondrian_triage/index.html exactly once via one New in v5.9 panel.
  2. web/v56_portal/MANIFEST.json and web/v59_mondrian_triage/MANIFEST.json match exact bytes (staged_only false,
     snapshot 4dd9b9043f62 at 0 B diff).
  3. 0 B diff on ALL locked paths vs 80e9b2368414 and e2a029280092 (root web/index.html, web/v5, web/v51, 7
     non-portal live routes, 54 v5.8 poster files, scripts/v59_mondrian/*, mondrian_eval_snapshot.json).
  4. Both C-DEM-1 holds (MP4_HOLD_PENDING_KOKORO, HOLD_KOKORO_WEIGHTS_MISSING) and exact 75/5 pre-v5.9 baseline
     counts are preserved.
  5. Complete 0/20,588 raw train-ID leak scan (PetID + RescuerID from train.csv) across all touched and v5.9 files.
  6. Offline HTML/CSP/zero-CDN/zero-root-abs invariants and ASCII/LF/col<=120/at=0/lt2=0 hygiene.
"""

import ast
import csv
import hashlib
import html.parser
import json
import os
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(COMP, "web")
PORTAL_DIR = os.path.join(WEB, "v56_portal")
PORTAL = os.path.join(PORTAL_DIR, "index.html")
PORTAL_MANIFEST = os.path.join(PORTAL_DIR, "MANIFEST.json")
V59_ROUTE = os.path.join(WEB, "v59_mondrian_triage")
V59_INDEX = os.path.join(V59_ROUTE, "index.html")
V59_MANIFEST = os.path.join(V59_ROUTE, "MANIFEST.json")
V59_SNAP = os.path.join(V59_ROUTE, "mondrian_eval_snapshot.json")
V59_PACK = os.path.join(COMP, "scripts", "v59_mondrian")
V58_ROUTE = os.path.join(WEB, "v58_shelter_posters")
THIS = os.path.abspath(__file__)
REAL_CSV = os.path.join(COMP, "data", "raw", "train.csv")

MAIN_COMMIT = "e2a0292800927572426adc70fc4b0b8733c03704"
BASE_COMMIT = "80e9b23684147e09a9d339f9c2cd07460f6d3353"
ITEM890_COMMIT = "cef48668f8c1"

V58_HREF = "../v58_shelter_posters/index.html"
V59_HREF = "../v59_mondrian_triage/index.html"
EXPECTED_PORTAL_HREFS = [
    "../v56/index.html",
    "../v56_share_studio/index.html",
    "../v56_photo_enhancer/index.html",
    V58_HREF,
    V59_HREF,
    "../v60_action_bridge/index.html",  # PR1 (Item 989)
    "../v60_photo_coach/index.html",  # PR1 (Item 989)
    "../v60_fundraising_poster/index.html",  # PR1 (Item 989)
    "../",
    "../v5/",
    "../v51/",
    "../v52/",
]

OLD_V58_PORTAL = (3678, "c774d69fcc461571da968af374edee8674d0a1688a5de8896936f8199c1e0891")
NEW_V59_PORTAL = (
    5050, "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
)
PORTAL_CSS = (1069, "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d")
PORTAL_MANIFEST_PIN = (
    425, "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14",  # PR1 (Item 989)
)
PORTAL_TREE_PIN = "2d8837965257aeb2233d900598876a2e9cfa0848"  # PR1 (Item 989)
PORTAL_CSP = (
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'self'; "
    "img-src 'self' data:; form-action 'none'; base-uri 'none'\">"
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
# PR1 (Item 989): P4 + P5 blocks reversed to verify v5.8 baseline round-trip.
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

V59_INDEX_PIN = (13046, "2dad906e94216ecfd7fa51074cccaf636ec77365e2281db5eb07ffe0b592b5ec")
V59_MANIFEST_PIN = (480, "a14eaecbdad02b20ef04c77afce5833afeb55bf9a42751afb57004731999a103")
V59_SNAP_PIN = (13551, "4dd9b9043f62055b1dadc55ddfc8346b72ad2e1dd4e7053edbf3b1f154725cbe")
V59_ROUTE_CSP = "default-src 'none'; style-src 'unsafe-inline'"
PACK873_SUMS_SHA12 = "643cf05f4aff"
PACK873_FILES = {
    "V59_JUDGE_IMPACT_NOTES.md": "34ea90accd465d42eca93426340ca98a24ba4b640e5f8cd58f4ed4125b9624e3",
    "mondrian_triage_calibrator.py": "1bf312fb5d406cb5fd194821035fc6269f06b0b38b38b08ae12cdc36d20d0724",
    "test_pf59_mondrian.py": "d4ad869c6fbbaf357904836c922c5190e674ff3cd8ae7eab3dfea09d67b6d021",
}

LIVE_ROUTES = ("v52", "v54", "v54_poster", "v55", "v56", "v56_photo_enhancer", "v56_share_studio")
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
OTHER_LOCKED_PINS = {
    "web/index.html": "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0",
    "web/v5/index.html": "8cd718ed7645a98602db64d97c6076c4c28c6eca46d3e95a02ad04d553e180f9",
    "web/v51/index.html": "0b6e26b3aae487d72cda7d834059f4d47b53d98e1dd677f55fb85d78d15c89b7",
    "web/v58_shelter_posters/index.html": "4ac753795eb40a89746d8d019c0911d35a97114eed09785b8af1ac55558c4abe",
    "web/v58_shelter_posters/manifest.json": "b9242823705bf9230bda867a077fa3109ed99d30b19ce6c5a4c1d3726d36d259",
    "docs/v56_kokoro_recovery_preflight.md": "2b7129f6ea044bca22a60b8da1a80504b82bcc33c9f3a40d30af341f4141e0bc",
    "scripts/v56_kokoro_recovery_preflight.py": "60a62c5f420fc0e4cda1982967954006015f331d33dd23eeadb1b3ef3d33fe7f",
    "writeup/WRITEUP_V5.md": "9c52256fb581f173298bcf0c046889d7d102dac1261a3daf0cb9cf1ac841632b",
    "writeup/WRITEUP_V51.md": "a4b6ba84152b8dae2406819ba738057a83ad723d6328d28de48fcd3fe9a23aa5",
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "writeup/WRITEUP_V56_UNIFIED.md": "96efcddff806d1881fecee30aef1cc1b23734c68c0b79e22e5a821b4d81b2d71",
    "writeup/WRITEUP_V58_ADDENDUM_STAGING.md": "9ee77273be38332794f7fb6687228ff4bdb8217fe1c7d6bd7c4354d07bf6ea53",
}
V58_CARD_TREE_DIGEST = "3b484ef74152"
V58_CARD_COUNT = 54

LOCKED_GIT_PATHS = (
    "web/index.html",
    "web/v5",
    "web/v51",
    "web/v52",
    "web/v54",
    "web/v54_poster",
    "web/v55",
    "web/v56",
    "web/v56_photo_enhancer",
    "web/v56_share_studio",
    "web/v58_shelter_posters",
    "scripts/v59_mondrian",
    "web/v59_mondrian_triage/mondrian_eval_snapshot.json",
    "scripts/v56_kokoro_recovery_preflight.py",
    "docs/v56_kokoro_recovery_preflight.md",
)

ITEM890_CHANGES_VS_80E9 = {
    "web/v56_portal/index.html": "M",
    "web/v56_portal/MANIFEST.json": "M",
    "web/v59_mondrian_triage/index.html": "M",
    "web/v59_mondrian_triage/MANIFEST.json": "M",
    "scripts/v56_photo_enhancer.py": "M",
    "scripts/v56_pages_preflight.py": "M",
    "scripts/v56_pages_release_reconcile.py": "M",
    "tests/test_v56_photo_enhancer.py": "M",
    "tests/test_v56_pages_preflight.py": "M",
    "tests/test_v56_pages_release_reconcile.py": "M",
    "docs/v56_photo_enhancer.md": "M",
    "docs/v56_pages_preflight.md": "M",
    "docs/v56_pages_release_reconcile.md": "M",
    "tests/test_v58_impact_wire.py": "M",
    "tests/test_v58_promote_readiness.py": "M",
    "tests/test_v59_mondrian_wire.py": "M",
    "tests/test_v59_promote_readiness.py": "A",
}

V59_ALL_FILES = (
    "docs/V59_MONDRIAN_WRITEUP_ADDENDUM.md",
    "scripts/v59_mondrian/SHA256SUMS",
    "scripts/v59_mondrian/V59_JUDGE_IMPACT_NOTES.md",
    "scripts/v59_mondrian/mondrian_triage_calibrator.py",
    "scripts/v59_mondrian/test_pf59_mondrian.py",
    "tests/test_v59_mondrian_wire.py",
    "tests/test_v59_promote_readiness.py",
    "web/v59_mondrian_triage/MANIFEST.json",
    "web/v59_mondrian_triage/index.html",
    "web/v59_mondrian_triage/mondrian_eval_snapshot.json",
)

HOLDS = {
    "MP4_HOLD_PENDING_KOKORO": (
        "web/v56_portal/index.html",
        "web/v56_portal/MANIFEST.json",
        "web/v56_share_studio/index.html",
        "web/v56_photo_enhancer/index.html",
        "web/v59_mondrian_triage/index.html",
        "web/v59_mondrian_triage/MANIFEST.json",
    ),
    "HOLD_KOKORO_WEIGHTS_MISSING": (
        "scripts/v56_kokoro_recovery_preflight.py",
        "docs/v56_kokoro_recovery_preflight.md",
        "web/v59_mondrian_triage/index.html",
        "web/v59_mondrian_triage/MANIFEST.json",
    ),
}
BASELINE_HOLD_COUNTS = {"MP4_HOLD_PENDING_KOKORO": 75, "HOLD_KOKORO_WEIGHTS_MISSING": 5}

TRAIN_ID_TOTAL = 20588
VOID = frozenset(("meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "wbr"))
URL_ATTRS = frozenset(("href", "src", "action", "formaction", "srcset", "poster", "data", "xlink:href", "background"))
EXTERNAL_RE = re.compile(
    r"(?i)(https?:|ftp:|file:|data:text|javascript:|//[a-z0-9]|url\(|\x40import|<script|"
    r"<img|<iframe|<object|<embed|<form|\son[a-z]+\s*=)"
)
SAFE_PATH_RE = re.compile(r"\.\./[a-z0-9_]+/[a-z0-9_]+\.html")
ALLOWED_IMPORTS = frozenset((
    "ast", "csv", "hashlib", "html", "json", "os", "re", "shutil", "subprocess", "unittest", "xml",
))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _git(*args):
    git = shutil.which("git")
    if git is None:
        return None
    r = subprocess.run([git] + list(args), cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if r.returncode != 0:
        return None
    return r.stdout


def _git_tree_id(portal_dir):
    raw = b""
    for name in ("MANIFEST.json", "app.css", "index.html"):
        data = _read(os.path.join(portal_dir, name))
        raw += b"100644 " + name.encode("ascii") + b"\0" + hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
    return hashlib.sha1(b"tree %d\0" % len(raw) + raw).hexdigest()


def _ast_const(rel_path, var_name):
    src = _read(os.path.join(COMP, rel_path)).decode("ascii")
    tree = ast.parse(src, filename=rel_path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == [var_name]:
            return ast.literal_eval(node.value)
    return None


class _Collector(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.anchors = []
        self.url_attrs = []
        self.tags = []
        self.meta_csp = []
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        amap = dict(attrs)
        if tag == "meta" and amap.get("http-equiv", "").lower() == "content-security-policy":
            self.meta_csp.append(amap.get("content", ""))
        for k, v in attrs:
            if k in URL_ATTRS or k.startswith("on"):
                self.url_attrs.append((tag, k, v))
        if tag == "a":
            self._href = amap.get("href")
            self._text = []
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append(tag)
        for k, v in attrs:
            if k in URL_ATTRS or k.startswith("on"):
                self.url_attrs.append((tag, k, v))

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


class PortalPromotionTests(unittest.TestCase):
    def setUp(self):
        self.raw = _read(PORTAL)
        self.doc = _parse(self.raw)

    def test_portal_pinned_bytes(self):
        self.assertEqual((len(self.raw), _sha(self.raw)), NEW_V59_PORTAL)

    def test_portal_is_v58_portal_plus_one_panel(self):
        self.assertEqual(self.raw.count(V59_INSERTED), 1)
        self.assertEqual(self.raw.count(V60_INSERTED), 1)  # PR1 (Item 989)
        self.assertEqual(self.raw.count(V60_P5_INSERTED), 1)  # PR1 (Item 989)
        prev = (
            self.raw
            .replace(b"<title>AI Fur Good judge portal (v6.0)</title>",
                     b"<title>AI Fur Good v5.6 judge portal</title>", 1)
            .replace(b"<h1>AI Fur Good judge portal (v6.0)</h1>",
                     b"<h1>AI Fur Good v5.6 judge portal</h1>", 1)
            .replace(b"It links every offline AI Fur Good page in this same site;",
                     b"It links to the three offline v5.6 pages in this same site;", 1)
            .replace(V60_INSERTED, b"", 1)
            .replace(V60_P5_INSERTED, b"", 1)
            .replace(V59_INSERTED, b"", 1)
        )
        self.assertEqual((len(prev), _sha(prev)), OLD_V58_PORTAL)

    def test_v59_link_relative_and_unique(self):
        hrefs = [h for h, _ in self.doc.anchors]
        self.assertEqual(hrefs.count(V59_HREF), 1)
        self.assertEqual(hrefs.count(V58_HREF), 1)
        self.assertEqual(hrefs, EXPECTED_PORTAL_HREFS)
        self.assertIn((V59_HREF, "Open the v5.9 Mondrian triage report"), self.doc.anchors)

    def test_v59_link_target_exists_inside_web(self):
        target = os.path.realpath(os.path.join(PORTAL_DIR, V59_HREF))
        self.assertEqual(target, os.path.realpath(V59_INDEX))
        self.assertTrue(os.path.isfile(target))
        self.assertFalse(os.path.islink(V59_INDEX))
        self.assertTrue(target.startswith(os.path.realpath(WEB) + os.sep))

    def test_v59_link_http_safe_path(self):
        self.assertRegex(V59_HREF, SAFE_PATH_RE)
        self.assertTrue(SAFE_PATH_RE.fullmatch(V59_HREF))
        for ch in ("?", "#", "%", "\\", " ", ":", "//"):
            self.assertNotIn(ch, V59_HREF)

    def test_portal_html_balanced(self):
        self.assertEqual(self.doc.errors, [])
        self.assertEqual(self.doc.stack, [])
        self.assertEqual(self.doc.tags.count("section"), 7)  # PR1 (Item 989)
        self.assertEqual(self.raw.count(b'aria-labelledby="v59-h"'), 1)
        self.assertEqual(self.raw.count(b'id="v59-h"'), 1)

    def test_portal_csp_and_referrer_intact(self):
        text = self.raw.decode("ascii")
        self.assertEqual(text.count("Content-Security-Policy"), 1)
        self.assertIn(PORTAL_CSP, text)
        self.assertIn('<meta name="referrer" content="no-referrer">', text)

    def test_portal_zero_external_urls_or_scripts(self):
        text = self.raw.decode("ascii")
        self.assertIsNone(EXTERNAL_RE.search(text))
        self.assertNotIn("script", self.doc.tags)
        for tag, attr, value in self.doc.url_attrs:
            self.assertFalse(re.match(r"(?i)[a-z][a-z0-9+.-]*:", value or ""), (tag, attr, value))
            self.assertFalse((value or "").startswith(("/", "\\")), (tag, attr, value))

    def test_portal_panel_metrics_and_honesty(self):
        for needle in (b"14,993", b"5,595", b"7.02 pp", b"0.88 pp", b"0.58 pp",
                       b"mondrian_tier", b"mondrian_tier_type_age", b"no_photo"):
            self.assertIn(needle, V59_INSERTED)
        self.assertNotIn(b"MP4_HOLD_PENDING_KOKORO", V59_INSERTED)
        self.assertNotIn(b"HOLD_KOKORO_WEIGHTS_MISSING", V59_INSERTED)

    def test_portal_tree_matches_layer2_and_layer3_pins(self):
        tree = _git_tree_id(PORTAL_DIR)
        self.assertEqual(tree, PORTAL_TREE_PIN)
        self.assertEqual(_ast_const("scripts/v56_photo_enhancer.py", "FROZEN_TREES")["web/v56_portal"], tree)
        self.assertEqual(_ast_const("scripts/v56_pages_preflight.py", "PORTAL_TREE"), tree)


class ManifestAndRouteTests(unittest.TestCase):
    def test_portal_manifest_matches_exact_bytes(self):
        raw = _read(PORTAL_MANIFEST)
        self.assertEqual((len(raw), _sha(raw)), PORTAL_MANIFEST_PIN)
        man = json.loads(raw.decode("ascii"))
        portal_raw = _read(PORTAL)
        css_raw = _read(os.path.join(PORTAL_DIR, "app.css"))
        self.assertEqual(man["files"]["index.html"], {"bytes": len(portal_raw), "sha256": _sha(portal_raw)})
        self.assertEqual(man["files"]["app.css"], {"bytes": PORTAL_CSS[0], "sha256": PORTAL_CSS[1]})
        self.assertEqual((len(css_raw), _sha(css_raw)), PORTAL_CSS)
        self.assertEqual(sorted(os.listdir(PORTAL_DIR)), ["MANIFEST.json", "app.css", "index.html"])
        self.assertEqual(
            {k: v for k, v in man.items() if k != "files"},
            {
                "identity": "academic",
                "kit": "petfinder-v56-portal",
                "translation_status": "NEEDS_NATIVE_REVIEW",
                "version": "1.0.0",
                "video_status": "MP4_HOLD_PENDING_KOKORO",
            },
        )

    def test_v59_manifest_promoted_and_exact(self):
        raw = _read(V59_MANIFEST)
        self.assertEqual((len(raw), _sha(raw)), V59_MANIFEST_PIN)
        text = raw.decode("ascii")
        man = json.loads(text)
        self.assertEqual(text, json.dumps(man, indent=2, sort_keys=True) + "\n")
        self.assertIs(man["staged_only"], False)
        self.assertEqual(man["eval_sha12"], V59_SNAP_PIN[1][:12])
        self.assertEqual(man["pack873_sums_sha12"], PACK873_SUMS_SHA12)
        self.assertEqual(sorted(man["holds"]), ["HOLD_KOKORO_WEIGHTS_MISSING", "MP4_HOLD_PENDING_KOKORO"])
        self.assertEqual(sorted(os.listdir(V59_ROUTE)), ["MANIFEST.json", "index.html", "mondrian_eval_snapshot.json"])
        for name, pin in (("index.html", V59_INDEX_PIN), ("mondrian_eval_snapshot.json", V59_SNAP_PIN)):
            data = _read(os.path.join(V59_ROUTE, name))
            self.assertEqual((len(data), _sha(data)), pin, name)
            self.assertEqual(man["files"][name], {"bytes": len(data), "sha256": _sha(data)}, name)

    def test_v59_route_index_promoted_wording_and_csp(self):
        raw = _read(V59_INDEX)
        self.assertEqual((len(raw), _sha(raw)), V59_INDEX_PIN)
        text = raw.decode("ascii")
        doc = _parse(raw)
        self.assertEqual(doc.errors, [])
        self.assertEqual(doc.stack, [])
        self.assertEqual(doc.meta_csp, [V59_ROUTE_CSP])
        self.assertNotIn("script", doc.tags)
        self.assertIsNone(EXTERNAL_RE.search(text))
        self.assertNotIn("://", text)
        self.assertIn("Linked from the v5.9 judge portal (../v56_portal/index.html).", text)
        for stale in ("staging route", "not yet linked", "requires a separate"):
            self.assertNotIn(stale, text.lower())
        local_files = set(os.listdir(V59_ROUTE))
        for tag, attr, val in doc.url_attrs:
            self.assertEqual((tag, attr), ("a", "href"))
            self.assertFalse((val or "").startswith("/"), val)
            self.assertIn(val, local_files)

    def test_v59_eval_snapshot_zero_byte_diff(self):
        raw = _read(V59_SNAP)
        self.assertEqual((len(raw), _sha(raw)), V59_SNAP_PIN)
        out = _git("diff", "--no-renames", BASE_COMMIT, "--", "web/v59_mondrian_triage/mondrian_eval_snapshot.json")
        if out is not None:
            self.assertEqual(out, b"")

    def test_v59_scripts_pack_zero_byte_diff(self):
        self.assertEqual(sorted(os.listdir(V59_PACK)), sorted(list(PACK873_FILES) + ["SHA256SUMS"]))
        sums = _read(os.path.join(V59_PACK, "SHA256SUMS"))
        self.assertEqual(_sha(sums)[:12], PACK873_SUMS_SHA12)
        for name, digest in PACK873_FILES.items():
            self.assertEqual(_sha(_read(os.path.join(V59_PACK, name))), digest, name)
        out = _git("diff", "--no-renames", BASE_COMMIT, "--", "scripts/v59_mondrian")
        if out is not None:
            self.assertEqual(out, b"")


class LockedPathsAndHoldsTests(unittest.TestCase):
    def test_root_v5_v51_and_seven_live_routes_byte_identical(self):
        self.assertEqual(sorted({p.split("/")[1] for p in ROUTE_PINS}), sorted(LIVE_ROUTES))
        for r in LIVE_ROUTES:
            on_disk = sorted("web/%s/%s" % (r, n) for n in os.listdir(os.path.join(WEB, r)))
            self.assertEqual(on_disk, sorted(p for p in ROUTE_PINS if p.split("/")[1] == r), r)
        for rel, digest in ROUTE_PINS.items():
            self.assertEqual(_sha(_read(os.path.join(COMP, rel))), digest, rel)
        for rel, digest in OTHER_LOCKED_PINS.items():
            self.assertEqual(_sha(_read(os.path.join(COMP, rel))), digest, rel)

    def test_all_54_v58_shelter_poster_files_byte_identical(self):
        man = json.loads(_read(os.path.join(V58_ROUTE, "manifest.json")).decode("ascii"))
        entries = man["files"]
        cards = sorted(n for n in os.listdir(V58_ROUTE) if n not in ("index.html", "manifest.json"))
        self.assertEqual(len(cards), V58_CARD_COUNT)
        self.assertEqual(sorted(e["name"] for e in entries), cards)
        h = hashlib.sha256()
        for name in sorted(cards + ["manifest.json"]):
            h.update(_read(os.path.join(V58_ROUTE, name)))
        self.assertEqual(h.hexdigest()[:12], V58_CARD_TREE_DIGEST)
        for e in entries:
            data = _read(os.path.join(V58_ROUTE, e["name"]))
            self.assertEqual((len(data), _sha(data)), (e["bytes"], e["sha256"]), e["name"])

    def test_git_locked_paths_zero_byte_diff(self):
        if _git("cat-file", "-e", BASE_COMMIT + "^{commit}") is None:
            self.skipTest("base commit not available")
        for rel in LOCKED_GIT_PATHS:
            out = _git("diff", "--no-renames", BASE_COMMIT, "--", rel)
            self.assertEqual(out, b"", rel)
        if _git("cat-file", "-e", MAIN_COMMIT + "^{commit}") is not None:
            for rel in LOCKED_GIT_PATHS:
                if rel.startswith(("scripts/v59_mondrian", "web/v59_mondrian_triage")):
                    continue
                out = _git("diff", "--no-renames", MAIN_COMMIT, "--", rel)
                self.assertEqual(out, b"", rel)

    def test_git_scope_relative_to_base_80e9b2368414(self):
        if (_git("cat-file", "-e", BASE_COMMIT + "^{commit}") is None
                or _git("cat-file", "-e", ITEM890_COMMIT + "^{commit}") is None):
            self.skipTest("base or Item 890 commit not available")
        out = _git("diff", "--no-renames", "--name-status", BASE_COMMIT + ".." + ITEM890_COMMIT, "--", ".")
        self.assertIsNotNone(out)
        seen = {}
        for line in out.decode("utf-8").splitlines():
            status, path = line.split("\t", 1)
            seen[path.split("competitions/petfinder-ai-fur-good/", 1)[-1]] = status
        self.assertEqual(seen, ITEM890_CHANGES_VS_80E9)

    def test_cdem1_holds_and_75_5_baseline_counts_preserved(self):
        for hold, rels in HOLDS.items():
            for rel in rels:
                self.assertIn(hold.encode("ascii"), _read(os.path.join(COMP, rel)), (hold, rel))
        if _git("cat-file", "-e", MAIN_COMMIT + "^{commit}") is None:
            self.skipTest("main commit not available")
        raw_list = _git("ls-tree", "-r", "--name-only", MAIN_COMMIT, "--", ".")
        self.assertIsNotNone(raw_list)
        pre_v59_files = [ln for ln in raw_list.decode("utf-8").splitlines() if ln]
        counts = {k: 0 for k in BASELINE_HOLD_COUNTS}
        for rel in pre_v59_files:
            data = _read(os.path.join(COMP, rel))
            for hold in counts:
                counts[hold] += data.count(hold.encode("ascii"))
        self.assertEqual(counts, BASELINE_HOLD_COUNTS)


def _find_train_csv():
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


class PrivacyAndHygieneTests(unittest.TestCase):
    def _scan_rels(self):
        return sorted(set(ITEM890_CHANGES_VS_80E9) | set(V59_ALL_FILES) | {"web/v56_portal/app.css"})

    def test_zero_train_id_leaks_across_all_touched_and_v59_files(self):
        path = _find_train_csv()
        if path is None:
            self.skipTest("local train.csv absent")
        ids = _train_ids(path)
        self.assertEqual(len(ids), TRAIN_ID_TOTAL)
        lengths = sorted({len(i) for i in ids})
        self.assertEqual(lengths, [9, 32])
        run_re = re.compile(r"[0-9a-f]{9,}")
        surfaces = self._scan_rels()
        self.assertEqual(len(surfaces), 24)
        hits = []
        for rel in surfaces:
            text = _read(os.path.join(COMP, rel)).decode("ascii").casefold()
            for m in run_re.finditer(text):
                tok = m.group(0)
                tlen = len(tok)
                for n in lengths:
                    if tlen >= n:
                        for i in range(tlen - n + 1):
                            if tok[i:i + n] in ids:
                                hits.append((rel, tok[i:i + n]))
        self.assertEqual(hits, [])

    def test_hygiene_ascii_lf_col120_at0_lt20_all_touched_and_v59_files(self):
        at_b = bytes([64])
        lt2_b = bytes([60, 60])
        for rel in self._scan_rels():
            raw = _read(os.path.join(COMP, rel))
            self.assertNotIn(b"\r", raw, rel)
            self.assertNotIn(b"\x00", raw, rel)
            self.assertTrue(raw.endswith(b"\n"), rel)
            self.assertFalse(raw.endswith(b"\n\n"), rel)
            self.assertNotIn(at_b, raw, rel)
            self.assertNotIn(lt2_b, raw, rel)
            text = raw.decode("ascii")
            for idx, line in enumerate(text.splitlines(), 1):
                if rel == "web/v56_portal/index.html" and line == PORTAL_CSP:
                    continue
                self.assertLessEqual(len(line), 120, "%s:%d len=%d" % (rel, idx, len(line)))

    def test_this_file_ast_python39_and_stdlib_only(self):
        src = _read(THIS).decode("ascii")
        tree = ast.parse(src, filename=THIS, feature_version=(3, 9))
        self.assertIsInstance(tree, ast.Module)
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertTrue(found.issubset(ALLOWED_IMPORTS), sorted(found - ALLOWED_IMPORTS))

    def test_v59_route_inline_svg_valid_xml(self):
        text = _read(V59_INDEX).decode("ascii")
        svg_src = text[text.index("<svg "):text.index("</svg>") + len("</svg>")]
        root = ET.fromstring(svg_src)
        self.assertEqual(root.tag, "svg")
        svg_text = " ".join(root.itertext())
        for needle in ("baseline_abs", "mondrian_tier", "mondrian_tier_type_age", "0.90 target", "7.02 pp", "0.58 pp"):
            self.assertIn(needle, svg_text, needle)

    def test_no_pycache_in_v59_or_portal(self):
        for d in (PORTAL_DIR, V59_ROUTE, V59_PACK):
            for dirpath, dirnames, filenames in os.walk(d):
                self.assertNotIn("__pycache__", dirnames, dirpath)
                for fn in filenames:
                    self.assertFalse(fn.endswith(".pyc"), os.path.join(dirpath, fn))


if __name__ == "__main__":
    unittest.main(verbosity=1)
