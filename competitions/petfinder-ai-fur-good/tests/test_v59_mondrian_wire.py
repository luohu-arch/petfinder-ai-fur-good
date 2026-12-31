"""Item 886 W-PF59-MONDRIAN-WIRE: stdlib unittest for PetFinder v5.9 Mondrian staging wire.

Run from competitions/petfinder-ai-fur-good/:
  python3 -I -B -W error tests/test_v59_mondrian_wire.py

Pure Python 3.9+ standard library, offline CPU only, zero network, zero writes to live v5.8 files.
Verifies vendored PACK873 checksums, deterministic --selftest/--eval reproduction, MANIFEST.json,
offline index.html invariants and inline SVG chart, writeup addendum disclosures, 0/20,588 raw
train-ID leak scan across all newly added files, untouched live v5.8 pins, strictly additive git
diff off e2a029280092, and file hygiene (ASCII, LF-only, single trailing LF, col<=120, no at/dlt).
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
import sys
import unittest
import xml.etree.ElementTree as ET

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK_DIR = os.path.join(COMP, "scripts", "v59_mondrian")
ROUTE_DIR = os.path.join(COMP, "web", "v59_mondrian_triage")
DOC_PATH = os.path.join(COMP, "docs", "V59_MONDRIAN_WRITEUP_ADDENDUM.md")
THIS_PATH = os.path.abspath(__file__)
CAL_PY = os.path.join(PACK_DIR, "mondrian_triage_calibrator.py")
SNAP_PATH = os.path.join(ROUTE_DIR, "mondrian_eval_snapshot.json")
INDEX_PATH = os.path.join(ROUTE_DIR, "index.html")
MANIFEST_PATH = os.path.join(ROUTE_DIR, "MANIFEST.json")
LOCAL_TRAIN_CSV = os.path.join(COMP, "data", "raw", "train.csv")

BASE_COMMIT = "e2a029280092"
ITEM886_COMMIT = "80e9b2368414"
ITEM890_COMMIT = "cef48668f8c1"
PACK873_SUMS_SHA12 = "643cf05f4aff"
SELFTEST_SHA12 = "a5081048a7ef"
EVAL_SHA12 = "4dd9b9043f62"
TRAIN_ID_TOTAL = 20588
V59_HREF = "../v59_mondrian_triage/index.html"

PACK873_FILES = {
    "V59_JUDGE_IMPACT_NOTES.md": "34ea90accd465d42eca93426340ca98a24ba4b640e5f8cd58f4ed4125b9624e3",
    "mondrian_triage_calibrator.py": "1bf312fb5d406cb5fd194821035fc6269f06b0b38b38b08ae12cdc36d20d0724",
    "test_pf59_mondrian.py": "d4ad869c6fbbaf357904836c922c5190e674ff3cd8ae7eab3dfea09d67b6d021",
}

EXPECTED_ADDED_PATHS = frozenset((
    "scripts/v59_mondrian/SHA256SUMS",
    "scripts/v59_mondrian/V59_JUDGE_IMPACT_NOTES.md",
    "scripts/v59_mondrian/mondrian_triage_calibrator.py",
    "scripts/v59_mondrian/test_pf59_mondrian.py",
    "web/v59_mondrian_triage/MANIFEST.json",
    "web/v59_mondrian_triage/index.html",
    "web/v59_mondrian_triage/mondrian_eval_snapshot.json",
    "docs/V59_MONDRIAN_WRITEUP_ADDENDUM.md",
    "tests/test_v59_mondrian_wire.py",
    "tests/test_v59_promote_readiness.py",
))

# Item 890 promote/re-pin modifications relative to BASE_COMMIT e2a029280092 (all other live files untouched).
PROMOTED_V59_CHANGES = {
    "web/v56_portal/index.html": "M",
    "web/v56_portal/MANIFEST.json": "M",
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
}

LIVE_V58_PINS = {
    "web/v56_portal/index.html":
        "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
    "web/v56_portal/MANIFEST.json":
        "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14",  # PR1 (Item 989)
    "web/v56_portal/app.css":
        "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d",
    "scripts/v58_impact/SHA256SUMS":
        "1ec16ddd8acc38e36160724f76a7d7df684455c9aee26a404ff8b88c4e7daf76",
    "web/v58_shelter_posters/index.html":
        "4ac753795eb40a89746d8d019c0911d35a97114eed09785b8af1ac55558c4abe",
    "tests/test_v58_impact_wire.py":
        "d9ad05613f643b4c9f17beeeeb6d543c351f88fcb5ab082eb059f4aaa7a1c2ab",  # PR1 (Item 989)
    "tests/test_v58_promote_readiness.py":
        "e6d5750e872a42fa20fd86a93c4565171e68a65f125988fec00eea2f6249178a",  # PR1 (Item 989)
    "writeup/WRITEUP_V56_UNIFIED.md":
        "96efcddff806d1881fecee30aef1cc1b23734c68c0b79e22e5a821b4d81b2d71",
    "writeup/WRITEUP_V58_ADDENDUM_STAGING.md":
        "9ee77273be38332794f7fb6687228ff4bdb8217fe1c7d6bd7c4354d07bf6ea53",
}

CDEM1_HOLDS = ("HOLD_KOKORO_WEIGHTS_MISSING", "MP4_HOLD_PENDING_KOKORO")
ARM_NAMES = (
    "baseline_abs",
    "baseline_norm",
    "mondrian_tier",
    "mondrian_tier_type_age",
    "mondrian_tier_photo_health",
    "mondrian_adaptive",
)
SHELTER_TIERS = ("singleton", "small", "medium", "large")
VOID_TAGS = frozenset((
    "meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "wbr",
))
URL_ATTRS = frozenset((
    "href", "src", "action", "formaction", "srcset", "poster", "data", "xlink:href", "background",
))
EXTERNAL_RE = re.compile(
    r"(?i)(https?:|ftp:|file:|data:|javascript:|//[a-z0-9]|url\(|\x40import|"
    r"<script|<img|<link|<iframe|<object|<embed|\son[a-z]+\s*=)"
)
ALLOWED_WIRE_IMPORTS = frozenset((
    "ast", "csv", "hashlib", "html", "json", "os", "re", "shutil", "subprocess", "sys", "unittest",
    "xml",
))


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _run_cal(args):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-W", "error", CAL_PY] + list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=PACK_DIR,
        check=False,
    )


def _find_train_csv():
    """Locate read-only train.csv in this checkout or via git common dir for worktrees."""
    if os.path.isfile(LOCAL_TRAIN_CSV):
        return LOCAL_TRAIN_CSV
    git = shutil.which("git")
    if git is None:
        return None
    res = subprocess.run(
        [git, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=COMP,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if res.returncode != 0:
        return None
    main_root = os.path.dirname(res.stdout.decode("utf-8").strip())
    cand = os.path.join(main_root, "competitions", os.path.basename(COMP), "data", "raw", "train.csv")
    return cand if os.path.isfile(cand) else None


def _all_added_file_paths():
    return [os.path.join(COMP, rel) for rel in sorted(EXPECTED_ADDED_PATHS)]


class _StrictHTMLParser(html.parser.HTMLParser):
    """Collect tags, URL/event attributes, and nesting errors for offline HTML checks."""

    def __init__(self):
        html.parser.HTMLParser.__init__(self, convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.urls = []
        self.tags = []
        self.meta_csp = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attr_map = dict(attrs)
        if tag == "meta" and attr_map.get("http-equiv", "").lower() == "content-security-policy":
            self.meta_csp.append(attr_map.get("content", ""))
        for k, v in attrs:
            if k in URL_ATTRS or k.startswith("on"):
                self.urls.append((tag, k, v))
        if tag not in VOID_TAGS:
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
    parser = _StrictHTMLParser()
    parser.feed(text)
    parser.close()
    if parser.stack:
        parser.errors.append("unclosed %r" % parser.stack)
    return parser


class VendoredPack873Tests(unittest.TestCase):
    def test_vendored_pack873_directory_and_checksums(self):
        expected_names = sorted(list(PACK873_FILES.keys()) + ["SHA256SUMS"])
        self.assertEqual(sorted(os.listdir(PACK_DIR)), expected_names)
        sums_raw = _read_bytes(os.path.join(PACK_DIR, "SHA256SUMS"))
        self.assertEqual(_sha256(sums_raw)[:12], PACK873_SUMS_SHA12)
        sums_lines = sums_raw.decode("ascii").splitlines()
        self.assertEqual(len(sums_lines), 3)
        parsed = {}
        for line in sums_lines:
            digest, name = line.split("  ", 1)
            parsed[name] = digest
        self.assertEqual(parsed, PACK873_FILES)
        for name, digest in PACK873_FILES.items():
            actual = _sha256(_read_bytes(os.path.join(PACK_DIR, name)))
            self.assertEqual(actual, digest, name)

    def test_cli_selftest_hash_and_determinism(self):
        r1 = _run_cal(["--selftest"])
        r2 = _run_cal(["--selftest"])
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr)
        self.assertEqual(r1.stdout, r2.stdout)
        self.assertEqual(_sha256(r1.stdout)[:12], SELFTEST_SHA12)
        obj = json.loads(r1.stdout.decode("ascii"))
        self.assertEqual(obj["schema"], "pf59-mondrian-triage-selftest-v1")
        self.assertTrue(obj["selftest_ok"])

    def test_cli_eval_reproduces_snapshot_hash(self):
        train_csv = _find_train_csv()
        if train_csv is None:
            self.skipTest("local train.csv absent")
        res = _run_cal(["--eval", "--train-csv", train_csv, "--alpha", "0.10", "--seed", "873"])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(_sha256(res.stdout)[:12], EVAL_SHA12)
        snap_bytes = _read_bytes(SNAP_PATH)
        self.assertEqual(res.stdout, snap_bytes)

    def test_cli_refuses_invalid_args_rc2(self):
        for args in (["--bogus"], ["--selftest", "--alpha", "0.0"], ["--eval"]):
            res = _run_cal(args)
            self.assertEqual(res.returncode, 2, args)
            self.assertEqual(res.stdout, b"", args)
            self.assertIn(b"REFUSED:", res.stderr, args)


class EvalSnapshotTests(unittest.TestCase):
    snap = None

    def _setup(cls):
        raw = _read_bytes(SNAP_PATH)
        cls.snap_sha = _sha256(raw)
        cls.snap = json.loads(raw.decode("ascii"))

    setUpClass = classmethod(_setup)

    def test_snapshot_protocol_and_dataset_counts(self):
        self.assertEqual(self.snap_sha[:12], EVAL_SHA12)
        self.assertEqual(self.snap["schema"], "pf59-mondrian-triage-eval-v1")
        ds = self.snap["dataset"]
        self.assertEqual(ds["n_rows"], 14993)
        self.assertEqual(ds["n_unique_rescuers"], 5595)
        self.assertEqual(ds["photo_health_row_counts"]["no_photo"], 323)
        proto = self.snap["protocol"]
        self.assertEqual(proto["group_overlap_pairs"], 0)
        self.assertEqual(proto["alpha"], 0.1)
        self.assertEqual(proto["target_coverage"], 0.9)
        self.assertEqual(proto["seed"], 873)
        self.assertEqual(proto["min_group_n"], 30)
        self.assertEqual(len(self.snap["folds"]), 5)
        self.assertEqual(sum(f["n_test"] for f in self.snap["folds"]), 14993)

    def test_snapshot_six_arms_and_tier_spread(self):
        arms = self.snap["arms"]
        self.assertEqual(sorted(arms.keys()), sorted(ARM_NAMES))
        expected_spread = {
            "baseline_abs": 0.0702,
            "baseline_norm": 0.0466,
            "mondrian_tier": 0.0088,
            "mondrian_tier_type_age": 0.0058,
            "mondrian_tier_photo_health": 0.0090,
            "mondrian_adaptive": 0.0150,
        }
        for arm, want_spread in expected_spread.items():
            tiers = arms[arm]["per_shelter_tier_coverage"]
            self.assertEqual(sorted(tiers.keys()), sorted(SHELTER_TIERS))
            spread = round(max(tiers.values()) - min(tiers.values()), 4)
            self.assertEqual(spread, want_spread, arm)
        base_abs = arms["baseline_abs"]["worst_shelter_tier_coverage"]
        base_norm = arms["baseline_norm"]["worst_shelter_tier_coverage"]
        for arm in ("mondrian_tier", "mondrian_tier_type_age", "mondrian_tier_photo_health", "mondrian_adaptive"):
            self.assertGreater(arms[arm]["worst_shelter_tier_coverage"], base_abs, arm)
            self.assertGreater(arms[arm]["worst_shelter_tier_coverage"], base_norm, arm)

    def test_snapshot_no_photo_and_shrinkage_honesty(self):
        arms = self.snap["arms"]
        self.assertEqual(arms["baseline_abs"]["per_photo_health_coverage"]["no_photo"], 0.8452)
        self.assertEqual(arms["mondrian_tier_photo_health"]["per_photo_health_coverage"]["no_photo"], 0.8731)
        for arm in ARM_NAMES:
            cov = arms[arm]["per_photo_health_coverage"]["no_photo"]
            self.assertLess(cov, 0.90, arm)
            self.assertIn("photo_health:no_photo", arms[arm]["subgroups_below_target"], arm)
        self.assertEqual(arms["mondrian_tier"]["shrinkage"]["shrinkage_activations"], 0)
        self.assertEqual(arms["mondrian_tier_type_age"]["shrinkage"]["shrinkage_activations"], 1)
        ph_sh = arms["mondrian_tier_photo_health"]["shrinkage"]
        self.assertEqual((ph_sh["total_cells"], ph_sh["shrinkage_activations"], ph_sh["fallback_only_activations"]),
                         (60, 29, 8))

    def test_snapshot_base_oof_and_urgency_queue(self):
        bm = self.snap["base_predictor_oof"]
        self.assertEqual(bm["ordinal_qwk_prior_matched"], 0.3061)
        self.assertEqual(bm["mae_ordinal_classes"], 0.9449)
        self.assertEqual(bm["brier_long_stay_ridge"], 0.1735)
        self.assertEqual(bm["ece_long_stay_ridge"], 0.0098)
        uq = self.snap["urgency_queue"]
        self.assertEqual(uq["long_stay_n"], 4197)
        self.assertGreater(
            uq["mondrian_tier_upper_ranking"]["critical_precision_long_stay"],
            uq["point_ranking"]["critical_precision_long_stay"],
        )


class StagingRouteAndDocsTests(unittest.TestCase):
    def test_manifest_integrity_and_route_listing(self):
        self.assertEqual(
            sorted(os.listdir(ROUTE_DIR)),
            ["MANIFEST.json", "index.html", "mondrian_eval_snapshot.json"],
        )
        raw = _read_bytes(MANIFEST_PATH).decode("ascii")
        man = json.loads(raw)
        self.assertEqual(raw, json.dumps(man, indent=2, sort_keys=True) + "\n")
        self.assertEqual(man["pack873_sums_sha12"], PACK873_SUMS_SHA12)
        self.assertEqual(man["eval_sha12"], EVAL_SHA12)
        self.assertIs(man["staged_only"], False)
        self.assertEqual(sorted(man["holds"]), list(CDEM1_HOLDS))
        self.assertEqual(sorted(man["files"].keys()), ["index.html", "mondrian_eval_snapshot.json"])
        for name, entry in man["files"].items():
            data = _read_bytes(os.path.join(ROUTE_DIR, name))
            self.assertEqual(entry, {"bytes": len(data), "sha256": _sha256(data)}, name)

    def test_index_html_strict_parse_and_csp(self):
        text = _read_bytes(INDEX_PATH).decode("ascii")
        parsed = _parse_html(text)
        self.assertEqual(parsed.errors, [])
        self.assertIn('<html lang="en">', text)
        self.assertEqual(parsed.meta_csp, ["default-src 'none'; style-src 'unsafe-inline'"])
        forbidden = {"script", "img", "link", "iframe", "object", "embed", "form"}
        self.assertTrue(set(parsed.tags).isdisjoint(forbidden))

    def test_index_html_zero_external_urls_and_local_links_only(self):
        text = _read_bytes(INDEX_PATH).decode("ascii")
        self.assertNotIn("://", text)
        self.assertIsNone(EXTERNAL_RE.search(text))
        parsed = _parse_html(text)
        local_files = set(os.listdir(ROUTE_DIR))
        for tag, attr, val in parsed.urls:
            self.assertEqual((tag, attr), ("a", "href"))
            self.assertIsNotNone(val)
            self.assertFalse(val.startswith("/"), val)
            self.assertNotIn("/", val)
            self.assertNotIn("..", val)
            self.assertIn(val, local_files)

    def test_index_html_valid_inline_svg_chart(self):
        text = _read_bytes(INDEX_PATH).decode("ascii")
        start = text.index("<svg ")
        end = text.index("</svg>") + len("</svg>")
        svg_src = text[start:end]
        root = ET.fromstring(svg_src)
        self.assertEqual(root.tag, "svg")
        self.assertTrue(root.get("viewBox"))
        svg_text = " ".join(root.itertext())
        for needle in ARM_NAMES + SHELTER_TIERS + ("0.90 target", "7.02 pp", "0.88 pp", "0.58 pp"):
            self.assertIn(needle, svg_text, needle)

    def test_index_html_required_notices_holds_and_disclosures(self):
        text = _read_bytes(INDEX_PATH).decode("ascii")
        self.assertNotIn("not yet linked", text.lower())
        self.assertNotIn("staging route", text.lower())
        for needle in (
            "Linked from the v5.9 judge portal (../v56_portal/index.html).",
            "MP4_HOLD_PENDING_KOKORO",
            "HOLD_KOKORO_WEIGHTS_MISSING",
            "photo_health:no_photo",
            "n=323",
            "0.8452",
            "0.8731",
            "&lt; 0.90",
            "7.02 pp",
            "0.88 pp",
            "0.58 pp",
        ):
            self.assertIn(needle, text, needle)

    def test_index_html_numbers_match_snapshot(self):
        text = _read_bytes(INDEX_PATH).decode("ascii")
        snap = json.loads(_read_bytes(SNAP_PATH).decode("ascii"))
        for arm in ARM_NAMES:
            st = snap["arms"][arm]
            for val in (
                st["overall_coverage"],
                st["mean_interval_width_classes"],
                st["worst_shelter_tier_coverage"],
            ):
                self.assertIn("%.4f" % val, text, (arm, val))
            for tier in SHELTER_TIERS:
                tval = st["per_shelter_tier_coverage"][tier]
                self.assertIn("%.4f" % tval, text, (arm, tier, tval))

    def test_writeup_addendum_required_sections_and_facts(self):
        text = _read_bytes(DOC_PATH).decode("ascii")
        for needle in (
            "staging route not yet linked from v56_portal",
            "e2a029280092",
            "643cf05f4aff",
            "4dd9b9043f62",
            "a5081048a7ef",
            "14,993",
            "5,595",
            "CLOSE_GO (0B/0I/4N)",
            "Item 881",
            "photo_health:no_photo",
            "0.8452",
            "0.8731",
            "< 0.90",
            "24-feature ablation",
            "0.3035",
            "0.9009",
            "MP4_HOLD_PENDING_KOKORO",
            "HOLD_KOKORO_WEIGHTS_MISSING",
        ):
            self.assertIn(needle, text, needle)


class IsolationPrivacyAndHygieneTests(unittest.TestCase):
    def test_zero_train_id_leakage_across_all_added_files(self):
        train_csv = _find_train_csv()
        if train_csv is None:
            self.skipTest("local train.csv absent")
        ids = set()
        with open(train_csv, "r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = csv.reader(fh)
            header = next(rows)
            ri, pi = header.index("RescuerID"), header.index("PetID")
            for row in rows:
                if len(row) > max(ri, pi):
                    ids.add(row[ri].strip().casefold())
                    ids.add(row[pi].strip().casefold())
        ids.discard("")
        self.assertEqual(len(ids), TRAIN_ID_TOTAL)
        lengths = sorted({len(v) for v in ids})
        self.assertEqual(lengths, [9, 32])
        run_re = re.compile(r"[0-9a-f]{9,}")
        hits = []
        surfaces = _all_added_file_paths()
        self.assertEqual(len(surfaces), 10)
        for path in surfaces:
            text = _read_bytes(path).decode("ascii").casefold()
            for match in run_re.finditer(text):
                tok = match.group(0)
                tlen = len(tok)
                for n in lengths:
                    if tlen >= n:
                        for i in range(tlen - n + 1):
                            if tok[i:i + n] in ids:
                                hits.append((os.path.relpath(path, COMP), tok[i:i + n]))
        self.assertEqual(hits, [])

    def test_live_v58_pins_and_portal_promoted_link(self):
        for rel, want_sha in LIVE_V58_PINS.items():
            actual = _sha256(_read_bytes(os.path.join(COMP, rel)))
            self.assertEqual(actual, want_sha, rel)
        portal = _read_bytes(os.path.join(COMP, "web", "v56_portal", "index.html")).decode("ascii")
        self.assertEqual(portal.count('<a href="%s">' % V59_HREF), 1)
        self.assertEqual(portal.count(V59_HREF), 1)
        man = json.loads(_read_bytes(os.path.join(COMP, "web", "v56_portal", "MANIFEST.json")).decode("ascii"))
        pbytes = portal.encode("ascii")
        self.assertEqual(man["files"]["index.html"], {"bytes": len(pbytes), "sha256": _sha256(pbytes)})

    def test_git_diff_against_base_is_exactly_scoped(self):
        git = shutil.which("git")
        repo_root = os.path.dirname(os.path.dirname(COMP))
        if git is None or not os.path.exists(os.path.join(repo_root, ".git")):
            self.skipTest("not a git checkout")
        chk = subprocess.run(
            [git, "cat-file", "-e", BASE_COMMIT + "^{commit}"],
            cwd=COMP,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if chk.returncode != 0:
            self.skipTest("base commit not available")
        chk890 = subprocess.run(
            [git, "cat-file", "-e", ITEM890_COMMIT + "^{commit}"],
            cwd=COMP,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if chk890.returncode != 0:
            self.skipTest("Item 890 commit not available")
        diff = subprocess.run(
            [git, "diff", "--no-renames", "--name-status", BASE_COMMIT + ".." + ITEM890_COMMIT, "--", "."],
            cwd=COMP,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(diff.returncode, 0, diff.stderr)
        modified = {}
        added = set()
        for line in diff.stdout.decode("utf-8").splitlines():
            status, path = line.split("\t", 1)
            rel = path.split("competitions/petfinder-ai-fur-good/", 1)[-1]
            if rel in EXPECTED_ADDED_PATHS:
                self.assertEqual(status, "A", line)
                added.add(rel)
            else:
                modified[rel] = status
        self.assertEqual(added, EXPECTED_ADDED_PATHS)
        self.assertEqual(modified, PROMOTED_V59_CHANGES)
        chk886 = subprocess.run(
            [git, "cat-file", "-e", ITEM886_COMMIT + "^{commit}"],
            cwd=COMP,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if chk886.returncode == 0:
            wdiff = subprocess.run(
                [git, "diff", "--no-renames", "--name-status", ITEM886_COMMIT + ".." + ITEM890_COMMIT, "--", "web"],
                cwd=COMP,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(wdiff.returncode, 0, wdiff.stderr)
            web = sorted(
                tuple(line.replace("competitions/petfinder-ai-fur-good/", "", 1).split("\t", 1))
                for line in wdiff.stdout.decode("utf-8").splitlines()
            )
            self.assertEqual(web, [
                ("M", "web/v56_portal/MANIFEST.json"),
                ("M", "web/v56_portal/index.html"),
                ("M", "web/v59_mondrian_triage/MANIFEST.json"),
                ("M", "web/v59_mondrian_triage/index.html"),
            ])
        porc = subprocess.run(
            [git, "status", "--porcelain", "--", "."],
            cwd=COMP,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(porc.returncode, 0, porc.stderr)
        allowed_dirty = set(PROMOTED_V59_CHANGES) | EXPECTED_ADDED_PATHS
        for line in porc.stdout.decode("utf-8").splitlines():
            code, path = line[:2], line[3:]
            rel = path.split("competitions/petfinder-ai-fur-good/", 1)[-1]
            self.assertNotIn("D", code, line)
            self.assertNotIn("R", code, line)
            self.assertIn(rel, allowed_dirty, line)

    def test_hygiene_all_added_files_ascii_lf_col120(self):
        at_ch = chr(64)
        dlt = "<" + "<"
        for path in _all_added_file_paths():
            raw = _read_bytes(path)
            rel = os.path.relpath(path, COMP)
            self.assertNotIn(b"\r", raw, rel)
            self.assertNotIn(b"\x00", raw, rel)
            self.assertTrue(raw.endswith(b"\n"), rel)
            self.assertFalse(raw.endswith(b"\n\n"), rel)
            text = raw.decode("ascii")
            self.assertNotIn(at_ch, text, rel)
            self.assertNotIn(dlt, text, rel)
            for idx, line in enumerate(text.splitlines(), 1):
                self.assertLessEqual(len(line), 120, "%s:%d len=%d" % (rel, idx, len(line)))

    def test_wire_suite_ast_python39_and_stdlib_only(self):
        src = _read_bytes(THIS_PATH).decode("ascii")
        tree = ast.parse(src, filename=THIS_PATH, feature_version=(3, 9))
        self.assertIsInstance(tree, ast.Module)
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertTrue(found.issubset(ALLOWED_WIRE_IMPORTS), sorted(found - ALLOWED_WIRE_IMPORTS))


if __name__ == "__main__":
    unittest.main(verbosity=1)
