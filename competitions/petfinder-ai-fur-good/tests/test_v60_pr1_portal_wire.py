"""Item 989 / 998 W-PF60-PR1-PORTAL-WIRE: stdlib unittest for local unpushed PR1 portal v6.0 patch.

Run from competitions/petfinder-ai-fur-good/:
  python3 -I -B -W error -m unittest discover -s tests -t . -p test_v60_pr1_portal_wire.py

Pure Python 3.9+ standard library, offline CPU only, zero network, zero writes inside the repo.
Verifies:
  1. Post-PR1 web/v56_portal bytes and pins: index.html 5050 B 3b9d7869b1b0, MANIFEST.json 425 B
     1580877503fd, app.css 1069 B git blob 6c2df65f62e9, git trees 2d8837965257 (100644) and
     9ebd0fbef676 (100755), and exact P1..P5 reversibility against parent 30dffe11da8c.
  2. Link invariants: 10 preserved links (1 stylesheet + 9 existing anchors) + 3 relative v6.0
     links (../v60_action_bridge/index.html, ../v60_photo_coach/index.html,
     ../v60_fundraising_poster/index.html) with 0 external, root-absolute, query, or fragment links.
  3. C-DEM-1 75/5 intact baseline (MP4_HOLD_PENDING_KOKORO 1->1, HOLD_KOKORO_WEIGHTS_MISSING 0->0
     in portal index.html and MANIFEST.json; 75/5 across pre-v5.9 baseline with explicit path check).
  4. 40/40 immutable v6.0 staged files byte-identical to a9c59be52cbd, docs/V60_ROUTES_WIRE_STAGING.md
     byte-identical to 30dffe11da8c, and v58/v59/v52/site-root byte-locked.
  5. Bottom-up DAG re-pin consistency across Layers 2, 3, 4, bounded PR1 commit scope
     (30dffe11da8c..bfcd0d131a29, including exact 2-line tests/test_v60_routes_wire.py diff), and
     post-PR1 immutability guards across bfcd0d131a29..HEAD.
  6. 0/20,588 streaming train.csv leak scan (raw + casefold + NFKC, no IDs printed), AST(3,9) and
     stdlib-only check, strict hygiene, Section 0 merge == publish doc notes, and Delta1Tests.
"""

import ast
import csv
import hashlib
import html.parser
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(COMP, "web")
PORTAL_DIR = os.path.join(WEB, "v56_portal")
PORTAL_HTML = os.path.join(PORTAL_DIR, "index.html")
PORTAL_MANIFEST = os.path.join(PORTAL_DIR, "MANIFEST.json")
PORTAL_CSS = os.path.join(PORTAL_DIR, "app.css")
THIS_PATH = os.path.abspath(__file__)
LOCAL_TRAIN_CSV = os.path.join(COMP, "data", "raw", "train.csv")

BASE_MAIN = "21b4e6ca3415007892d724f8b22401731b91f9c5"
WIRE_COMMIT = "a9c59be52cbdbeec66ace0df3652ee7d6083df74"
PARENT_COMMIT = "30dffe11da8c1599befb56423e5ebe0c2bb7ede8"
PR1_COMMIT = "bfcd0d131a29357c7add8317fbf2ca5dc084e2f4"

PRE_PORTAL_HTML = (4173, "86354055de401937547a8dcf055f110c53128f2495fe3b1a2e77cb822046cdfc")
PRE_PORTAL_MANIFEST = (425, "f454b90d1174f414edc8d594434eb0387f706a0fa329f7aefef60af94f8f74f8")

POST_PORTAL_HTML = (5050, "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881")
POST_PORTAL_MANIFEST = (425, "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14")
PORTAL_CSS_PIN = (1069, "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d")
PORTAL_CSS_BLOB = "6c2df65f62e9ee67eabc9f026d188f70922a7d87"
PORTAL_TREE_644 = "2d8837965257aeb2233d900598876a2e9cfa0848"
PORTAL_TREE_755 = "9ebd0fbef6765e80bd24f321726499c77a8b6d57"
LAYER2_SHA256 = "565023dc66fc64a98fceed62b2d034e51b5b8a2cb8cea00641f9db33fbe65cf8"

PORTAL_CSP = (
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'self'; "
    "img-src 'self' data:; form-action 'none'; base-uri 'none'\">"
)

PRESERVED_ANCHORS = (
    "../v56/index.html",
    "../v56_share_studio/index.html",
    "../v56_photo_enhancer/index.html",
    "../v58_shelter_posters/index.html",
    "../v59_mondrian_triage/index.html",
    "../",
    "../v5/",
    "../v51/",
    "../v52/",
)
V60_ANCHORS = (
    "../v60_action_bridge/index.html",
    "../v60_photo_coach/index.html",
    "../v60_fundraising_poster/index.html",
)
EXPECTED_ANCHORS = PRESERVED_ANCHORS[:5] + V60_ANCHORS + PRESERVED_ANCHORS[5:]

P4_PANEL = (
    '<section class="panel" aria-labelledby="v60-h">\n'
    '<h2 id="v60-h">New in v6.0</h2>\n'
    '<ol class="steps">\n'
    '<li><a href="../v60_action_bridge/index.html">Open the v6.0 action bridge</a>: a static page that ties the\n'
    '<code>no_photo</code> coverage gap to the next human action, in listing-count tier wording.</li>\n'
    '<li><a href="../v60_photo_coach/index.html">Open the v6.0 photo coach</a>: light, focus and framing hints in\n'
    'this browser tab. Zero upload; the exported PNG drops camera data such as location.</li>\n'
    '<li><a href="../v60_fundraising_poster/index.html">Open the v6.0 fundraising poster</a>: trilingual posters\n'
    'with no triage tier text or colour and no wait-time interval. The BM and ZH copy is\n'
    '<code>NEEDS_NATIVE_REVIEW</code>.</li>\n'
    '</ol>\n'
    '</section>\n'
)
P5_NOTE = (
    "<dt>v5.9 Kaggle Writeup</dt>\n"
    "<dd>The v5.9 Writeup links no video; the v5.2.2 note above is history, not a current link.</dd>\n"
)

IMMUTABLE_V60_PATHS = (
    "scripts/v60_routes/SHA256SUMS",
    "scripts/v60_routes/V60_ROUTES_RUNBOOK.md",
    "scripts/v60_routes/test_v60_routes_pack.py",
    "scripts/v60_routes/v60_fundraising_poster_gen.py",
    "scripts/v60_routes/v60_photo_coach_and_bridge_gen.py",
    "web/v60_action_bridge/MANIFEST.json",
    "web/v60_action_bridge/bridge.css",
    "web/v60_action_bridge/index.html",
    "web/v60_fundraising_poster/MANIFEST.json",
    "web/v60_fundraising_poster/index.html",
    "web/v60_fundraising_poster/poster.css",
    "web/v60_fundraising_poster/poster.js",
    "web/v60_fundraising_poster/print.css",
    "web/v60_fundraising_poster/samples/index.html",
    "web/v60_fundraising_poster/samples/v60-poster-a4_print-bm.svg",
    "web/v60_fundraising_poster/samples/v60-poster-a4_print-en.svg",
    "web/v60_fundraising_poster/samples/v60-poster-a4_print-zh.svg",
    "web/v60_fundraising_poster/samples/v60-poster-instagram-bm.svg",
    "web/v60_fundraising_poster/samples/v60-poster-instagram-en.svg",
    "web/v60_fundraising_poster/samples/v60-poster-instagram-zh.svg",
    "web/v60_fundraising_poster/samples/v60-poster-whatsapp-bm.svg",
    "web/v60_fundraising_poster/samples/v60-poster-whatsapp-en.svg",
    "web/v60_fundraising_poster/samples/v60-poster-whatsapp-zh.svg",
    "web/v60_fundraising_poster/samples/v60-poster-xiaohongshu-bm.svg",
    "web/v60_fundraising_poster/samples/v60-poster-xiaohongshu-en.svg",
    "web/v60_fundraising_poster/samples/v60-poster-xiaohongshu-zh.svg",
    "web/v60_fundraising_poster/strings/bm.json",
    "web/v60_fundraising_poster/strings/en.json",
    "web/v60_fundraising_poster/strings/zh.json",
    "web/v60_fundraising_poster/tokens.json",
    "web/v60_photo_coach/MANIFEST.json",
    "web/v60_photo_coach/card.css",
    "web/v60_photo_coach/card.html",
    "web/v60_photo_coach/coach.css",
    "web/v60_photo_coach/coach.js",
    "web/v60_photo_coach/index.html",
    "web/v60_photo_coach/print.css",
    "web/v60_photo_coach/strings/bm.json",
    "web/v60_photo_coach/strings/en.json",
    "web/v60_photo_coach/strings/zh.json",
)

LOCKED_LEGACY_PATHS = (
    "web/index.html",
    "web/v52",
    "web/v58_shelter_posters",
    "web/v59_mondrian_triage",
    "docs/V60_ROUTES_WIRE_STAGING.md",
)

PR1_SCOPE = {
    "web/v56_portal/index.html": "M",
    "web/v56_portal/MANIFEST.json": "M",
    "scripts/v56_photo_enhancer.py": "M",
    "scripts/v56_pages_preflight.py": "M",
    "scripts/v56_pages_release_reconcile.py": "M",
    "docs/v56_photo_enhancer.md": "M",
    "docs/v56_pages_preflight.md": "M",
    "docs/v56_pages_release_reconcile.md": "M",
    "tests/test_v56_photo_enhancer.py": "M",
    "tests/test_v56_pages_preflight.py": "M",
    "tests/test_v56_pages_release_reconcile.py": "M",
    "tests/test_v58_impact_wire.py": "M",
    "tests/test_v58_promote_readiness.py": "M",
    "tests/test_v59_mondrian_wire.py": "M",
    "tests/test_v59_promote_readiness.py": "M",
    "tests/test_v59_writeup_wire.py": "M",
    "tests/test_v60_routes_wire.py": "M",
    "tests/test_v60_pr1_portal_wire.py": "A",
}

PR1_DOCS = (
    "docs/v56_photo_enhancer.md",
    "docs/v56_pages_preflight.md",
    "docs/v56_pages_release_reconcile.md",
)

PR1_MUTABLE_META = frozenset(("tests/test_v60_pr1_portal_wire.py",) + PR1_DOCS)

POST_PR1_LOCKED_FILES = frozenset(
    (
        "web/v56_portal/index.html",
        "web/v56_portal/MANIFEST.json",
        "web/v56_portal/app.css",
        "scripts/v56_photo_enhancer.py",
        "scripts/v56_pages_preflight.py",
        "scripts/v56_pages_release_reconcile.py",
        "docs/V60_ROUTES_WIRE_STAGING.md",
        "web/index.html",
    )
    + IMMUTABLE_V60_PATHS
)

POST_PR1_LOCKED_PREFIXES = (
    "web/v56_portal/",
    "web/v52/",
    "web/v58_",
    "web/v59_",
)

CORE_TEST_CLASSES = (
    "PostPr1PortalBytesTests",
    "LinkAndHtmlInvariantTests",
    "Cdem1AndImmutabilityTests",
    "PrivacyHygieneAndDocTests",
)

ROUTES_WIRE_CORE_CLASSES = (
    "VendoredPack949Tests",
    "DeterministicRebuildTests",
    "Cdem1AndStagingDocTests",
    "IsolationLeakAndHygieneTests",
)

POST_BASELINE_ADDED = frozenset((
    "docs/JUDGE_60S_WALKTHROUGH_V59.md",
    "docs/KAGGLE_WRITEUP_V59_FINAL.md",
    "docs/V59_MONDRIAN_WRITEUP_ADDENDUM.md",
    "scripts/v59_mondrian/SHA256SUMS",
    "scripts/v59_mondrian/V59_JUDGE_IMPACT_NOTES.md",
    "scripts/v59_mondrian/mondrian_triage_calibrator.py",
    "scripts/v59_mondrian/test_pf59_mondrian.py",
    "scripts/v59_writeup/JUDGE_60S_WALKTHROUGH_V59.md",
    "scripts/v59_writeup/KAGGLE_WRITEUP_V59_FINAL.md",
    "scripts/v59_writeup/SHA256SUMS",
    "scripts/v59_writeup/test_v59_writeup_pack.py",
    "scripts/v59_writeup/verify_v59_writeup_pack.py",
    "tests/test_v59_mondrian_wire.py",
    "tests/test_v59_promote_readiness.py",
    "tests/test_v59_writeup_wire.py",
    "web/v59_mondrian_triage/MANIFEST.json",
    "web/v59_mondrian_triage/index.html",
    "web/v59_mondrian_triage/mondrian_eval_snapshot.json",
))

TRAIN_CSV_SHA256 = "589f0edc5cac690b64e123528025f7a5a571ffa096f620260187917b1c7c6e2b"
TRAIN_ID_TOTAL = 20588
VOID_TAGS = frozenset(("meta", "link", "br", "hr", "img", "input"))
ALLOWED_IMPORTS = frozenset((
    "ast", "csv", "hashlib", "html", "io", "json", "os", "re", "shutil", "subprocess", "sys",
    "tempfile", "unicodedata", "unittest",
))


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _git_blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _portal_tree(exec_index=False):
    raw = b""
    for name in ("MANIFEST.json", "app.css", "index.html"):
        data = _read_bytes(os.path.join(PORTAL_DIR, name))
        mode = b"100755 " if (exec_index and name == "index.html") else b"100644 "
        raw += mode + name.encode("ascii") + b"\0" + hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
    return hashlib.sha1(b"tree %d\0" % len(raw) + raw).hexdigest()


def _git(*args):
    git = shutil.which("git")
    if git is None:
        return None
    return subprocess.run(
        [git, "--no-optional-locks"] + list(args),
        cwd=COMP,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _resolve_pr1_commit():
    anc = _git("merge-base", "--is-ancestor", PR1_COMMIT, "HEAD")
    if anc is not None and anc.returncode == 0:
        return PR1_COMMIT
    rev = _git("rev-list", "--ancestry-path", "--reverse", PARENT_COMMIT + "..HEAD")
    if rev is not None and rev.returncode == 0:
        lines = [ln.strip() for ln in rev.stdout.decode("utf-8").splitlines() if ln.strip()]
        if lines:
            return lines[0]
    return "HEAD"


def _find_train_csv():
    if os.path.isfile(LOCAL_TRAIN_CSV):
        return LOCAL_TRAIN_CSV
    res = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if res is None or res.returncode != 0:
        return None
    main_root = os.path.dirname(res.stdout.decode("utf-8").strip())
    cand = os.path.join(
        main_root, "competitions", os.path.basename(COMP), "data", "raw", "train.csv"
    )
    return cand if os.path.isfile(cand) else None


def _ast_const(rel_path, var_name):
    src = _read_bytes(os.path.join(COMP, *rel_path.split("/"))).decode("ascii")
    tree = ast.parse(src, filename=rel_path, feature_version=(3, 9))
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == [var_name]:
            return ast.literal_eval(node.value)
    return None


class _PortalParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.tags = []
        self.anchors = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        amap = dict(attrs)
        if tag == "a":
            self.anchors.append(amap.get("href", ""))
        elif tag == "link":
            self.links.append((amap.get("rel", ""), amap.get("href", "")))
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("unbalanced " + tag)
        else:
            self.stack.pop()


def _parse_portal(text):
    p = _PortalParser()
    p.feed(text)
    p.close()
    if p.stack:
        p.errors.append("unclosed %r" % p.stack)
    return p


class PostPr1PortalBytesTests(unittest.TestCase):
    def test_post_pr1_portal_bytes_digests_and_trees(self):
        idx = _read_bytes(PORTAL_HTML)
        man = _read_bytes(PORTAL_MANIFEST)
        css = _read_bytes(PORTAL_CSS)
        self.assertEqual((len(idx), _sha256(idx)), POST_PORTAL_HTML)
        self.assertEqual((len(man), _sha256(man)), POST_PORTAL_MANIFEST)
        self.assertEqual((len(css), _sha256(css)), PORTAL_CSS_PIN)
        self.assertEqual(_git_blob(css), PORTAL_CSS_BLOB)
        self.assertEqual(_portal_tree(False), PORTAL_TREE_644)
        self.assertEqual(_portal_tree(True), PORTAL_TREE_755)
        self.assertEqual(sorted(os.listdir(PORTAL_DIR)), ["MANIFEST.json", "app.css", "index.html"])

    def test_manifest_canonical_and_metadata_preserved(self):
        raw = _read_bytes(PORTAL_MANIFEST).decode("ascii")
        obj = json.loads(raw)
        self.assertEqual(raw, json.dumps(obj, indent=1, sort_keys=True) + "\n")
        self.assertEqual(
            obj["files"]["index.html"],
            {"bytes": POST_PORTAL_HTML[0], "sha256": POST_PORTAL_HTML[1]},
        )
        self.assertEqual(
            obj["files"]["app.css"],
            {"bytes": PORTAL_CSS_PIN[0], "sha256": PORTAL_CSS_PIN[1]},
        )
        self.assertEqual(
            {k: v for k, v in obj.items() if k != "files"},
            {
                "identity": "academic",
                "kit": "petfinder-v56-portal",
                "translation_status": "NEEDS_NATIVE_REVIEW",
                "version": "1.0.0",
                "video_status": "MP4_HOLD_PENDING_KOKORO",
            },
        )

    def test_p1_to_p5_reproducible_and_reversible_against_parent(self):
        res = _git("show", PARENT_COMMIT + ":competitions/petfinder-ai-fur-good/web/v56_portal/index.html")
        if res is None or res.returncode != 0:
            self.skipTest("parent commit unavailable")
        pre = res.stdout
        self.assertEqual((len(pre), _sha256(pre)), PRE_PORTAL_HTML)
        text = pre.decode("ascii")
        text = text.replace(
            "<title>AI Fur Good v5.6 judge portal</title>",
            "<title>AI Fur Good judge portal (v6.0)</title>",
            1,
        )
        text = text.replace(
            "<h1>AI Fur Good v5.6 judge portal</h1>",
            "<h1>AI Fur Good judge portal (v6.0)</h1>",
            1,
        )
        text = text.replace(
            "It links to the three offline v5.6 pages in this same site;",
            "It links every offline AI Fur Good page in this same site;",
            1,
        )
        text = text.replace(
            '<section class="panel" aria-labelledby="earlier-h">',
            P4_PANEL + '<section class="panel" aria-labelledby="earlier-h">',
            1,
        )
        anchor_p5 = (
            "reconcile script and pasted into the Kaggle Writeup only, "
            "so this page links to no video.</dd>\n"
        )
        self.assertEqual(text.count(anchor_p5), 1)
        text = text.replace(anchor_p5, anchor_p5 + P5_NOTE, 1)
        rebuilt = text.encode("ascii")
        self.assertEqual(rebuilt, _read_bytes(PORTAL_HTML))
        self.assertEqual((len(rebuilt), _sha256(rebuilt)), POST_PORTAL_HTML)


class LinkAndHtmlInvariantTests(unittest.TestCase):
    def test_10_preserved_links_and_3_relative_v60_links(self):
        text = _read_bytes(PORTAL_HTML).decode("ascii")
        doc = _parse_portal(text)
        self.assertEqual(doc.errors, [])
        self.assertEqual(doc.tags.count("section"), 7)
        for bad_tag in ("script", "form", "img", "iframe", "video", "audio", "object", "embed"):
            self.assertNotIn(bad_tag, doc.tags, bad_tag)
        self.assertEqual(doc.links, [("stylesheet", "app.css")])
        self.assertEqual(tuple(doc.anchors), EXPECTED_ANCHORS)
        # 10 preserved links (1 stylesheet + 9 preserved anchors) + 3 relative v6.0 anchors = 13 total.
        self.assertEqual(len(doc.links) + len(PRESERVED_ANCHORS), 10)
        self.assertEqual(len(V60_ANCHORS), 3)
        self.assertEqual(len(doc.links) + len(doc.anchors), 13)

        web_real = os.path.realpath(WEB) + os.sep
        for href in V60_ANCHORS:
            self.assertEqual(doc.anchors.count(href), 1, href)
            self.assertTrue(href.startswith("../v60_"), href)
            self.assertTrue(href.endswith("/index.html"), href)
            for forbidden in ("://", "http", "?", "#", "//", "\\", " "):
                self.assertNotIn(forbidden, href, (href, forbidden))
            self.assertFalse(href.startswith("/"), href)
            target = os.path.join(PORTAL_DIR, *href.split("/"))
            self.assertTrue(os.path.isfile(target), href)
            self.assertFalse(os.path.islink(target), href)
            self.assertTrue(os.path.realpath(target).startswith(web_real), href)

        self.assertEqual(text.count(PORTAL_CSP), 1)
        self.assertIn(P4_PANEL, text)
        self.assertIn(P5_NOTE, text)


class Cdem1AndImmutabilityTests(unittest.TestCase):
    def test_cdem1_portal_counts_and_75_5_baseline(self):
        idx = _read_bytes(PORTAL_HTML)
        man = _read_bytes(PORTAL_MANIFEST)
        self.assertEqual(idx.count(b"MP4_HOLD_PENDING_KOKORO"), 1)
        self.assertEqual(man.count(b"MP4_HOLD_PENDING_KOKORO"), 1)
        self.assertEqual(idx.count(b"HOLD_KOKORO_WEIGHTS_MISSING"), 0)
        self.assertEqual(man.count(b"HOLD_KOKORO_WEIGHTS_MISSING"), 0)

        res = _git(
            "ls-tree", "-r", "--full-tree", "--name-only", BASE_MAIN, "--",
            "competitions/petfinder-ai-fur-good",
        )
        if res is None or res.returncode != 0:
            self.skipTest("base main commit unavailable")
        prefix = "competitions/petfinder-ai-fur-good/"
        mp4_n, wt_n = 0, 0
        for line in res.stdout.decode("utf-8").splitlines():
            if not line.startswith(prefix):
                continue
            rel = line[len(prefix):]
            if rel in POST_BASELINE_ADDED:
                continue
            path = os.path.join(COMP, *rel.split("/"))
            self.assertTrue(
                os.path.isfile(path),
                "missing base-main file for C-DEM-1 75/5 baseline: " + rel,
            )
            data = _read_bytes(path)
            mp4_n += data.count(b"MP4_HOLD_PENDING_KOKORO")
            wt_n += data.count(b"HOLD_KOKORO_WEIGHTS_MISSING")
        self.assertEqual((mp4_n, wt_n), (75, 5))

    def test_40_immutable_v60_files_match_wire_commit_a9c59be52cbd(self):
        self.assertEqual(len(IMMUTABLE_V60_PATHS), 40)
        chk = _git("cat-file", "-e", WIRE_COMMIT + "^{commit}")
        if chk is None or chk.returncode != 0:
            self.skipTest("wire commit a9c59be52cbd unavailable")
        for rel in IMMUTABLE_V60_PATHS:
            res = _git("show", WIRE_COMMIT + ":competitions/petfinder-ai-fur-good/" + rel)
            self.assertEqual(res.returncode, 0, rel)
            disk = _read_bytes(os.path.join(COMP, *rel.split("/")))
            self.assertEqual(disk, res.stdout, rel)

    def test_locked_legacy_routes_and_staging_doc_zero_diff(self):
        chk = _git("cat-file", "-e", PARENT_COMMIT + "^{commit}")
        if chk is None or chk.returncode != 0:
            self.skipTest("parent commit unavailable")
        for rel in LOCKED_LEGACY_PATHS:
            res = _git("diff", "--no-renames", PARENT_COMMIT, "--", rel)
            self.assertEqual(res.returncode, 0, rel)
            self.assertEqual(res.stdout, b"", rel)

    def test_dag_layer_pins_consistent(self):
        trees = _ast_const("scripts/v56_photo_enhancer.py", "FROZEN_TREES")
        self.assertEqual(trees["web/v56_portal"], PORTAL_TREE_644)
        l2_sha = _sha256(_read_bytes(os.path.join(COMP, "scripts", "v56_photo_enhancer.py")))
        self.assertEqual(l2_sha, LAYER2_SHA256)
        self.assertEqual(_ast_const("scripts/v56_pages_preflight.py", "PORTAL_TREE"), PORTAL_TREE_644)
        l3_frozen = _ast_const("scripts/v56_pages_preflight.py", "FROZEN")
        self.assertEqual(l3_frozen["scripts/v56_photo_enhancer.py"], LAYER2_SHA256)
        l3_v60 = _ast_const("scripts/v56_pages_preflight.py", "V60_LINKS")
        self.assertEqual(tuple(h for h, _ in l3_v60), V60_ANCHORS)
        deploy = _ast_const("scripts/v56_pages_release_reconcile.py", "DEPLOY_ROUTES")
        portal_entries = {name: (sz, dg) for name, sz, dg in deploy[2][2]}
        self.assertEqual(portal_entries["index.html"], POST_PORTAL_HTML)
        self.assertEqual(portal_entries["MANIFEST.json"], POST_PORTAL_MANIFEST)
        self.assertEqual(portal_entries["app.css"], PORTAL_CSS_PIN)

    def test_pr1_commit_scope_and_routes_wire_2line_diff(self):
        chk = _git("cat-file", "-e", PARENT_COMMIT + "^{commit}")
        if chk is None or chk.returncode != 0:
            self.skipTest("parent commit unavailable")
        prefix = "competitions/petfinder-ai-fur-good/"
        head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()
        if head_sha == PARENT_COMMIT:
            porc = _git("status", "--porcelain", "--untracked-files=all")
            self.assertEqual(porc.returncode, 0, porc.stderr)
            seen = {}
            for line in porc.stdout.decode("utf-8").splitlines():
                code, path = line[:2], line[3:]
                self.assertTrue(path.startswith(prefix), line)
                rel = path[len(prefix):]
                seen[rel] = "A" if code in ("??", "A ", "AM") else "M"
            self.assertEqual(seen, PR1_SCOPE)
            rw_diff = _git(
                "diff", "--no-renames", "-U0", PARENT_COMMIT, "--",
                "tests/test_v60_routes_wire.py",
            )
        else:
            pr1_sha = _resolve_pr1_commit()
            diff = _git("diff", "--no-renames", "--name-status", PARENT_COMMIT + ".." + pr1_sha)
            self.assertEqual(diff.returncode, 0, diff.stderr)
            seen = {}
            for line in diff.stdout.decode("utf-8").splitlines():
                status, path = line.split("\t", 1)
                self.assertTrue(path.startswith(prefix), line)
                seen[path[len(prefix):]] = status
            self.assertEqual(seen, PR1_SCOPE)

            # Inspect PR1_COMMIT..HEAD: forbid post-PR1 changes to portal, v56 scripts, locked
            # legacy routes, staging doc, or any of the 40 immutable v6.0 files.
            post = _git("diff", "--no-renames", "--name-status", pr1_sha + "..HEAD")
            self.assertEqual(post.returncode, 0, post.stderr)
            for line in post.stdout.decode("utf-8").splitlines():
                status, path = line.split("\t", 1)
                if not path.startswith(prefix):
                    continue
                rel = path[len(prefix):]
                self.assertNotIn(
                    rel, POST_PR1_LOCKED_FILES,
                    "locked file modified or deleted after PR1_COMMIT: " + line,
                )
                for locked_pfx in POST_PR1_LOCKED_PREFIXES:
                    self.assertFalse(
                        rel.startswith(locked_pfx),
                        "locked tree touched after PR1_COMMIT: " + line,
                    )
                if rel in PR1_MUTABLE_META:
                    self.assertEqual(status, "M", line)

            rw_diff = _git(
                "diff", "--no-renames", "-U0", PARENT_COMMIT + ".." + pr1_sha, "--",
                "tests/test_v60_routes_wire.py",
            )

        # Confirm tests/test_v60_routes_wire.py modified ONLY the 2 portal pin lines in PR1.
        self.assertEqual(rw_diff.returncode, 0, rw_diff.stderr)
        removed = []
        added = []
        hunk_pfx = chr(64) * 2
        for line in rw_diff.stdout.decode("ascii").splitlines():
            if line.startswith("---") or line.startswith("+++") or line.startswith(hunk_pfx):
                continue
            if line.startswith("-"):
                removed.append(line[1:].strip())
            elif line.startswith("+"):
                added.append(line[1:].strip())
        self.assertEqual(len(removed), 2, removed)
        self.assertEqual(len(added), 2, added)
        self.assertIn(PRE_PORTAL_HTML[1], removed[0])
        self.assertIn(PRE_PORTAL_MANIFEST[1], removed[1])
        self.assertIn(POST_PORTAL_HTML[1], added[0])
        self.assertIn(POST_PORTAL_MANIFEST[1], added[1])
        for line in added:
            self.assertIn("PR1", line)


class PrivacyHygieneAndDocTests(unittest.TestCase):
    def test_zero_train_id_leaks_streaming_raw_casefold_nfkc(self):
        train_csv = _find_train_csv()
        if train_csv is None:
            self.skipTest("train.csv absent")
        h = hashlib.sha256()
        with open(train_csv, "rb") as fh:
            while True:
                chunk = fh.read(1048576)
                if not chunk:
                    break
                h.update(chunk)
        self.assertEqual(h.hexdigest(), TRAIN_CSV_SHA256)
        pets, resc = set(), set()
        with open(train_csv, "rb") as raw:
            with io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="") as text:
                csv.field_size_limit(1048576)
                for row in csv.DictReader(text):
                    pid = (row.get("PetID") or "").strip()
                    rid = (row.get("RescuerID") or "").strip()
                    if pid:
                        pets.add(pid)
                    if rid:
                        resc.add(rid)
        ids_raw = pets | resc
        self.assertEqual((len(pets), len(resc), len(ids_raw)), (14993, 5595, TRAIN_ID_TOTAL))
        ids_cf = {v.casefold() for v in ids_raw}
        lengths = sorted({len(v) for v in ids_cf})
        self.assertEqual(lengths, [9, 32])
        del pets, resc

        run_raw = re.compile(r"[0-9A-Fa-f]{9,}")
        run_cf = re.compile(r"[0-9a-f]{9,}")
        leak_files = []
        for rel in sorted(PR1_SCOPE):
            txt = _read_bytes(os.path.join(COMP, *rel.split("/"))).decode("ascii")
            hit = False
            for m in run_raw.finditer(txt):
                tok = m.group(0)
                for n in lengths:
                    for i in range(len(tok) - n + 1):
                        if tok[i:i + n] in ids_raw:
                            hit = True
            for view in (txt.casefold(), unicodedata.normalize("NFKC", txt).casefold()):
                for m in run_cf.finditer(view):
                    tok = m.group(0)
                    for n in lengths:
                        for i in range(len(tok) - n + 1):
                            if tok[i:i + n] in ids_cf:
                                hit = True
            if hit:
                leak_files.append(rel)
        # Never print raw IDs on failure; report only relative filenames.
        self.assertEqual(leak_files, [])

    def test_hygiene_and_ast39_all_pr1_files(self):
        at_ch = chr(64)
        dlt = "<" + "<"
        em_dash = "\u2014"
        for rel in sorted(PR1_SCOPE):
            raw = _read_bytes(os.path.join(COMP, *rel.split("/")))
            self.assertNotIn(b"\r", raw, rel)
            self.assertNotIn(b"\x00", raw, rel)
            self.assertNotIn(b"\t", raw, rel)
            self.assertTrue(raw.endswith(b"\n"), rel)
            self.assertFalse(raw.endswith(b"\n\n"), rel)
            text = raw.decode("ascii")
            self.assertNotIn(at_ch, text, rel)
            self.assertNotIn(dlt, text, rel)
            self.assertNotIn(em_dash, text, rel)
            limit = 119 if rel == "tests/test_v60_pr1_portal_wire.py" else 120
            for idx, line in enumerate(text.splitlines(), 1):
                if rel == "web/v56_portal/index.html" and line == PORTAL_CSP:
                    continue
                self.assertLessEqual(len(line), limit, "%s:%d len=%d" % (rel, idx, len(line)))
            if rel.endswith(".py"):
                tree = ast.parse(text, filename=rel, feature_version=(3, 9))
                self.assertIsInstance(tree, ast.Module)

        # Every added/modified line introduced by PR1 (PARENT_COMMIT..PR1_COMMIT) must be <= 119
        # chars; post-PR1 diff-hygiene is scoped strictly to PR1_MUTABLE_META.
        chk = _git("cat-file", "-e", PARENT_COMMIT + "^{commit}")
        if chk is not None and chk.returncode == 0:
            head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()
            if head_sha == PARENT_COMMIT:
                diff_res = _git("diff", "--no-renames", "-U0", PARENT_COMMIT, "--", ".")
            else:
                pr1_sha = _resolve_pr1_commit()
                diff_res = _git(
                    "diff", "--no-renames", "-U0", PARENT_COMMIT + ".." + pr1_sha, "--", "."
                )
            self.assertEqual(diff_res.returncode, 0, diff_res.stderr)
            cur = ""
            for line in diff_res.stdout.decode("ascii").splitlines():
                if line.startswith("+++ b/"):
                    cur = line[6:]
                elif line.startswith("+") and not line.startswith("+++"):
                    body = line[1:]
                    self.assertLessEqual(len(body), 119, "%s diff line len=%d" % (cur, len(body)))
            if head_sha != PARENT_COMMIT:
                meta_diff = _git(
                    "diff", "--no-renames", "-U0", pr1_sha + "..HEAD", "--",
                    *sorted(PR1_MUTABLE_META),
                )
                self.assertEqual(meta_diff.returncode, 0, meta_diff.stderr)
                cur = ""
                for line in meta_diff.stdout.decode("ascii").splitlines():
                    if line.startswith("+++ b/"):
                        cur = line[6:]
                    elif line.startswith("+") and not line.startswith("+++"):
                        body = line[1:]
                        self.assertLessEqual(
                            len(body), 119, "%s diff line len=%d" % (cur, len(body))
                        )

        own_tree = ast.parse(
            _read_bytes(THIS_PATH).decode("ascii"), filename=THIS_PATH, feature_version=(3, 9)
        )
        found = set()
        for node in ast.walk(own_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertTrue(found.issubset(ALLOWED_IMPORTS), sorted(found - ALLOWED_IMPORTS))

    def test_section0_merge_hold_doc_notes_present(self):
        for rel in PR1_DOCS:
            text = _read_bytes(os.path.join(COMP, *rel.split("/"))).decode("ascii")
            for needle in (
                "Item 989",
                "PR1",
                "3b9d7869b1b0",
                "1580877503fd",
                "Merge hold",
                "Section 0",
                "merge == publish",
                ".github/workflows/pages.yml",
                "publishes all of",
                "web/",
                "Item 968",
            ):
                self.assertIn(needle, text, (rel, needle))


def _sandbox_git_env():
    env = dict(os.environ)
    email = "72773552+luohu-arch" + chr(64) + "users.noreply.github.com"
    env["GIT_AUTHOR_NAME"] = "luohu-arch"
    env["GIT_AUTHOR_EMAIL"] = email
    env["GIT_COMMITTER_NAME"] = "luohu-arch"
    env["GIT_COMMITTER_EMAIL"] = email
    return env


def _sb_git(cwd, *args):
    git = shutil.which("git")
    res = subprocess.run(
        [git, "-C", cwd, "--no-optional-locks"] + list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_sandbox_git_env(),
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(
            "sandbox git failed %s: %s" % (args, res.stderr.decode("utf-8", "replace"))
        )
    return res.stdout.decode("utf-8", "replace").strip()


class Delta1Tests(unittest.TestCase):
    def _cleanup_sandbox(cls):
        if cls._tmp is not None:
            tmp_path = cls._tmp.name
            cls._tmp.cleanup()
            cls._tmp = None
            if os.path.exists(tmp_path):
                raise AssertionError("sandbox tempdir remained: " + tmp_path)

    def _setup_sandbox(cls):
        cls._tmp = None
        cls._skip_reason = None
        top_res = _git("rev-parse", "--show-toplevel")
        if top_res is None or top_res.returncode != 0:
            cls._skip_reason = "not a git checkout"
            return
        anc = _git("merge-base", "--is-ancestor", PR1_COMMIT, "HEAD")
        if anc is None or anc.returncode != 0:
            cls._skip_reason = "PR1_COMMIT not ancestor of HEAD"
            return
        top_dir = top_res.stdout.decode("utf-8").strip()
        head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()

        cls._tmp = tempfile.TemporaryDirectory(prefix="i998_d1_sb_")
        cls.addClassCleanup(cls._cleanup_sandbox)
        cls._sb_main = os.path.join(cls._tmp.name, "main")
        cls._sb_wt = os.path.join(cls._tmp.name, "wt")
        git = shutil.which("git")
        clone_res = subprocess.run(
            [git, "--no-optional-locks", "clone", "--no-hardlinks", "--no-checkout",
             top_dir, cls._sb_main],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if clone_res.returncode != 0:
            raise AssertionError(clone_res.stderr.decode("utf-8", "replace"))
        _sb_git(cls._sb_main, "remote", "remove", "origin")
        _sb_git(cls._sb_main, "checkout", "-q", "-B", "main", BASE_MAIN)
        _sb_git(cls._sb_main, "branch", "-f", "feat_d1", head_sha)

        cls._has_train_csv = False
        train_src = _find_train_csv()
        if train_src is not None:
            train_dst = os.path.join(
                cls._sb_main, "competitions", "petfinder-ai-fur-good",
                "data", "raw", "train.csv",
            )
            os.makedirs(os.path.dirname(train_dst), exist_ok=True)
            shutil.copyfile(train_src, train_dst)
            cls._has_train_csv = True

        _sb_git(cls._sb_main, "worktree", "add", cls._sb_wt, "feat_d1")
        cls._wt_comp = os.path.join(cls._sb_wt, "competitions", "petfinder-ai-fur-good")
        cls._main_comp = os.path.join(cls._sb_main, "competitions", "petfinder-ai-fur-good")

        # Sync working-tree D1 test/doc edits into sandbox if run prior to committing.
        changed = False
        for rel in sorted(PR1_MUTABLE_META):
            src_path = os.path.join(COMP, *rel.split("/"))
            dst_path = os.path.join(cls._wt_comp, *rel.split("/"))
            src_bytes = _read_bytes(src_path)
            if _read_bytes(dst_path) != src_bytes:
                with open(dst_path, "wb") as fh:
                    fh.write(src_bytes)
                _sb_git(cls._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + rel)
                changed = True
        if changed:
            _sb_git(cls._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "d1 sandbox sync")
        cls._feat_sha = _sb_git(cls._sb_wt, "rev-parse", "HEAD")

    _cleanup_sandbox = classmethod(_cleanup_sandbox)
    setUpClass = classmethod(_setup_sandbox)

    def _reset_sandbox(self):
        if self._tmp is None:
            return
        _sb_git(self._sb_main, "reset", "--hard", BASE_MAIN)
        _sb_git(self._sb_main, "clean", "-fd")
        _sb_git(self._sb_wt, "reset", "--hard", self._feat_sha)
        _sb_git(self._sb_wt, "clean", "-fd")

    def _run_suite(self, comp_dir, script_rel, targets):
        script = os.path.join(comp_dir, *script_rel.split("/"))
        args = [sys.executable, "-I", "-B", "-W", "error", script] + list(targets)
        res = subprocess.run(
            args,
            cwd=comp_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        return res.returncode, res.stderr.decode("utf-8", "replace")

    def test_delta1_pr4_additive_commit_passes_pr1_and_routes_wire(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        self.addCleanup(self._reset_sandbox)
        pr4_doc = os.path.join(self._wt_comp, "docs", "KAGGLE_WRITEUP_V60_FINAL.md")
        pr4_tst = os.path.join(self._wt_comp, "tests", "test_v60_wire.py")
        long_note = "# Dummy additive PR4 writeup " + ("x" * 105) + "\n"
        with open(pr4_doc, "wb") as fh:
            fh.write(long_note.encode("ascii"))
        with open(pr4_tst, "wb") as fh:
            fh.write(
                b'"""Dummy additive PR4 wire test."""\nimport unittest\n\n\n'
                b"class DummyPr4Test(unittest.TestCase):\n"
                b"    def test_ok(self):\n"
                b"        self.assertTrue(True)\n"
            )
        _sb_git(
            self._sb_wt, "add",
            "competitions/petfinder-ai-fur-good/docs/KAGGLE_WRITEUP_V60_FINAL.md",
            "competitions/petfinder-ai-fur-good/tests/test_v60_wire.py",
        )
        _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "sim pr4 additive")

        rc1, err1 = self._run_suite(
            self._wt_comp, "tests/test_v60_pr1_portal_wire.py", CORE_TEST_CLASSES
        )
        self.assertEqual(rc1, 0, err1)
        self.assertNotIn("ResourceWarning", err1)
        self.assertIn("Ran 12 tests", err1)
        if self._has_train_csv:
            self.assertIn("\nOK\n", err1)
            self.assertNotIn("skipped", err1)

        rc2, err2 = self._run_suite(
            self._wt_comp, "tests/test_v60_routes_wire.py", ROUTES_WIRE_CORE_CLASSES
        )
        self.assertEqual(rc2, 0, err2)
        self.assertNotIn("ResourceWarning", err2)
        self.assertIn("Ran 13 tests", err2)
        if self._has_train_csv:
            self.assertIn("\nOK\n", err2)
            self.assertNotIn("skipped", err2)

        # Also prove a later comment edit to tests/test_v60_routes_wire.py keeps PR1 green.
        rw_path = os.path.join(self._wt_comp, "tests", "test_v60_routes_wire.py")
        with open(rw_path, "ab") as fh:
            fh.write(b"# post-pr1 routes wire comment\n")
        _sb_git(
            self._sb_wt, "add",
            "competitions/petfinder-ai-fur-good/tests/test_v60_routes_wire.py",
        )
        _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "sim rw comment")
        rc3, err3 = self._run_suite(
            self._wt_comp,
            "tests/test_v60_pr1_portal_wire.py",
            ["Cdem1AndImmutabilityTests.test_pr1_commit_scope_and_routes_wire_2line_diff"],
        )
        self.assertEqual(rc3, 0, err3)

    def test_delta1_ff_merge_head_equals_main_passes(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        self.addCleanup(self._reset_sandbox)
        _sb_git(self._sb_main, "merge", "--ff-only", "feat_d1")
        self.assertEqual(_sb_git(self._sb_main, "rev-parse", "main"), self._feat_sha)
        self.assertEqual(_sb_git(self._sb_main, "rev-parse", "--abbrev-ref", "HEAD"), "main")

        rc1, err1 = self._run_suite(
            self._main_comp, "tests/test_v60_pr1_portal_wire.py", CORE_TEST_CLASSES
        )
        self.assertEqual(rc1, 0, err1)
        self.assertNotIn("ResourceWarning", err1)
        self.assertIn("Ran 12 tests", err1)
        if self._has_train_csv:
            self.assertIn("\nOK\n", err1)
            self.assertNotIn("skipped", err1)

        rc2, err2 = self._run_suite(
            self._main_comp, "tests/test_v60_routes_wire.py", ROUTES_WIRE_CORE_CLASSES
        )
        self.assertEqual(rc2, 0, err2)
        self.assertNotIn("ResourceWarning", err2)
        self.assertIn("Ran 13 tests", err2)

    def test_delta1_post_pr1_tamper_portal_or_immutable_fails_red(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        self.addCleanup(self._reset_sandbox)
        target = ["Cdem1AndImmutabilityTests.test_pr1_commit_scope_and_routes_wire_2line_diff"]

        # 1. Post-PR1 commit modifying portal index.html must fail red.
        idx_rel = "web/v56_portal/index.html"
        with open(os.path.join(self._wt_comp, *idx_rel.split("/")), "ab") as fh:
            fh.write(b"<!-- tamper -->\n")
        _sb_git(self._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + idx_rel)
        _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "tamper portal")
        rc1, err1 = self._run_suite(self._wt_comp, "tests/test_v60_pr1_portal_wire.py", target)
        self.assertNotEqual(rc1, 0, err1)
        self.assertIn("FAILED (failures=1)", err1)
        self._reset_sandbox()

        # 2. Post-PR1 commit modifying an immutable v6.0 file must fail red.
        imm_rel = "web/v60_photo_coach/coach.css"
        with open(os.path.join(self._wt_comp, *imm_rel.split("/")), "ab") as fh:
            fh.write(b"/* tamper */\n")
        _sb_git(self._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + imm_rel)
        _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "tamper immutable")
        rc2, err2 = self._run_suite(self._wt_comp, "tests/test_v60_pr1_portal_wire.py", target)
        self.assertNotEqual(rc2, 0, err2)
        self.assertIn("FAILED (failures=1)", err2)
        self._reset_sandbox()

        # 3. Post-PR1 commit deleting a locked v56 script must fail red.
        scr_rel = "scripts/v56_photo_enhancer.py"
        _sb_git(self._sb_wt, "rm", "competitions/petfinder-ai-fur-good/" + scr_rel)
        _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "tamper script rm")
        rc3, err3 = self._run_suite(self._wt_comp, "tests/test_v60_pr1_portal_wire.py", target)
        self.assertNotEqual(rc3, 0, err3)
        self.assertIn("FAILED (failures=1)", err3)

    def test_delta1_n3_missing_base_main_path_asserts_cleanly(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        self.addCleanup(self._reset_sandbox)
        victim_rel = "docs/v56_share_studio.md"
        os.remove(os.path.join(self._wt_comp, *victim_rel.split("/")))
        rc, err = self._run_suite(
            self._wt_comp,
            "tests/test_v60_pr1_portal_wire.py",
            ["Cdem1AndImmutabilityTests.test_cdem1_portal_counts_and_75_5_baseline"],
        )
        self.assertNotEqual(rc, 0, err)
        self.assertIn("FAILED (failures=1)", err)
        self.assertNotIn("FileNotFoundError", err)
        self.assertNotIn("errors=", err)
        self.assertIn("missing base-main file for C-DEM-1 75/5 baseline: " + victim_rel, err)

    def test_delta1_n2_merge_equals_publish_clause_in_docs(self):
        for rel in PR1_DOCS:
            raw = _read_bytes(os.path.join(COMP, *rel.split("/")))
            text = raw.decode("ascii")
            self.assertIn("merge == publish", text, rel)
            self.assertIn(".github/workflows/pages.yml", text, rel)
            self.assertIn("publishes all of `web/`", text, rel)
            self.assertEqual(raw.count(b"MP4_HOLD_PENDING_KOKORO"), 1, rel)
            self.assertEqual(raw.count(b"HOLD_KOKORO_WEIGHTS_MISSING"), 0, rel)


if __name__ == "__main__":
    unittest.main(verbosity=1)
