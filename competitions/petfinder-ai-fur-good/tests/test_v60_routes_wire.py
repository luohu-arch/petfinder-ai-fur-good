"""Item 959 / 966 / 979 W-PF60-ROUTES-WIRE: stdlib unittest for PetFinder v6.0 routes staging wire.

Run from competitions/petfinder-ai-fur-good/:
  python3 -I -B -W error -m unittest discover -s tests -t . -p test_v60_routes_wire.py

Pure Python 3.9+ standard library, offline CPU only, zero network, zero writes inside the repo.
Verifies bounded 42 A-only wire commit 21b4e6ca3415..a9c59be52cbd, post-wire immutability of the
40 staged files (5 in scripts/v60_routes/ + 35 in web/v60_*), byte-exact vendored PACK949 parity
(5b82e53dc9be), deterministic fake-pinned-repo rebuild parity for all 35 web/v60_* route files
(e0b1af4ed039 / d1f87caac4be), 0/20,588 streaming train-ID leak scan (raw/casefold/NFKC), intact
C-DEM-1 75/5 pre-v5.9 baseline plus v6.0 hold disclosures, untouched live v5.6/v5.8/v5.9 pins,
staging doc disclosures, AST(3,9) + stdlib-only checks, strict hygiene (allowlisting only the 2
CSS page rules in print.css), Delta1Tests (I1, I2a, I2b, negative guards), and Delta2Tests (I3).
"""

import ast
import csv
import hashlib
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
PACK_DIR = os.path.join(COMP, "scripts", "v60_routes")
WEB_DIR = os.path.join(COMP, "web")
DOC_PATH = os.path.join(COMP, "docs", "V60_ROUTES_WIRE_STAGING.md")
THIS_PATH = os.path.abspath(__file__)
LOCAL_TRAIN_CSV = os.path.join(COMP, "data", "raw", "train.csv")

POSTER_GEN = os.path.join(PACK_DIR, "v60_fundraising_poster_gen.py")
COACH_GEN = os.path.join(PACK_DIR, "v60_photo_coach_and_bridge_gen.py")

BASE_COMMIT = "21b4e6ca3415"
BASE_COMMIT_FULL = "21b4e6ca3415007892d724f8b22401731b91f9c5"
WIRE_COMMIT = "a9c59be52cbdbeec66ace0df3652ee7d6083df74"
SCRATCH_DEFAULT = (
    "/Users/luogu/Library/Application Support/orca/chat-scratch/43634630836dce190448a5fb6112f03f"
)
PACK949_DIRNAME = "petfinder-v60-trilingual-routes-pack"
PACK949_SUMS_SHA256 = "5b82e53dc9be1523280af12b5d92d3bfe0eefbd51eddfd9639dc0958ec3b28e6"
POSTER_SORTED_TREE_SHA12 = "e0b1af4ed039"
POSTER_MANIFEST_TREE_SHA12 = "fc7219d29a42"
COACH_SORTED_TREE_SHA12 = "d1f87caac4be"
COACH_MANIFEST_TREE_SHA12 = "e6165850f400"

TRAIN_CSV_SHA256 = "589f0edc5cac690b64e123528025f7a5a571ffa096f620260187917b1c7c6e2b"
TRAIN_ID_TOTAL = 20588

PACK949_FILES = {
    "V60_ROUTES_RUNBOOK.md": "82fa8202062d3accff16f178f5b76bcdf2a6039723c99de0d541f03e43db94da",
    "test_v60_routes_pack.py": "017bfef2b2669ba76e7224bb45d561de169927d3b782379a6bea74ae37d91343",
    "v60_fundraising_poster_gen.py":
        "b7fa3f0c33fc16c30d7fbc17611f1d71a40ba20bb6376b8c7e17e9cd5998e609",
    "v60_photo_coach_and_bridge_gen.py":
        "ebd4998bc95abe529fdeb06e990064e1c952beb21ad30468dc2f7ba8db52bd9d",
}

POSTER_ROUTE_FILES = (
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
)

COACH_BRIDGE_ROUTE_FILES = (
    "web/v60_action_bridge/MANIFEST.json",
    "web/v60_action_bridge/bridge.css",
    "web/v60_action_bridge/index.html",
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

VENDORED_PACK_PATHS = (
    "scripts/v60_routes/SHA256SUMS",
    "scripts/v60_routes/V60_ROUTES_RUNBOOK.md",
    "scripts/v60_routes/test_v60_routes_pack.py",
    "scripts/v60_routes/v60_fundraising_poster_gen.py",
    "scripts/v60_routes/v60_photo_coach_and_bridge_gen.py",
)

IMMUTABLE_STAGED_PATHS = frozenset(
    VENDORED_PACK_PATHS + POSTER_ROUTE_FILES + COACH_BRIDGE_ROUTE_FILES
)

MUTABLE_WIRE_META_PATHS = frozenset((
    "docs/V60_ROUTES_WIRE_STAGING.md",
    "tests/test_v60_routes_wire.py",
))

EXPECTED_ADDED_PATHS = IMMUTABLE_STAGED_PATHS | MUTABLE_WIRE_META_PATHS

# Pre-v5.9 C-DEM-1 hold baseline excludes the 18 v5.9 files added after e2a029280092.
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

SNAPSHOT_REL = "web/v59_mondrian_triage/mondrian_eval_snapshot.json"

LIVE_UNTOUCHED_PINS = {
    "web/v56_portal/index.html":
        "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
    "web/v56_portal/MANIFEST.json":
        "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14",  # PR1 (Item 989)
    "web/v58_shelter_posters/index.html":
        "4ac753795eb40a89746d8d019c0911d35a97114eed09785b8af1ac55558c4abe",
    "web/v59_mondrian_triage/index.html":
        "2dad906e94216ecfd7fa51074cccaf636ec77365e2281db5eb07ffe0b592b5ec",
    "web/v59_mondrian_triage/MANIFEST.json":
        "a14eaecbdad02b20ef04c77afce5833afeb55bf9a42751afb57004731999a103",
    SNAPSHOT_REL:
        "4dd9b9043f62055b1dadc55ddfc8346b72ad2e1dd4e7053edbf3b1f154725cbe",
    "docs/KAGGLE_WRITEUP_V59_FINAL.md":
        "f54daed9a78db3a6d57ba76ecf6e5de9ab33c745d17ad38f3b209cda7364c091",
}

CDEM1_HOLDS = ("MP4_HOLD_PENDING_KOKORO", "HOLD_KOKORO_WEIGHTS_MISSING")
PRINT_CSS_AT_ALLOW = {
    "web/v60_fundraising_poster/print.css": 4,
    "web/v60_photo_coach/print.css": 3,
}
ALLOWED_WIRE_IMPORTS = frozenset((
    "ast", "csv", "hashlib", "io", "json", "os", "re", "shutil", "subprocess", "sys",
    "tempfile", "unicodedata", "unittest",
))
CORE_TEST_CLASSES = (
    "VendoredPack949Tests",
    "DeterministicRebuildTests",
    "Cdem1AndStagingDocTests",
    "IsolationLeakAndHygieneTests",
)


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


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


def _main_repo_root():
    res = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if res is None or res.returncode != 0:
        return None
    return os.path.dirname(res.stdout.decode("utf-8").strip())


def _find_train_csv():
    if os.path.isfile(LOCAL_TRAIN_CSV):
        return LOCAL_TRAIN_CSV
    main_root = _main_repo_root()
    if main_root is None:
        return None
    cand = os.path.join(
        main_root, "competitions", os.path.basename(COMP), "data", "raw", "train.csv"
    )
    return cand if os.path.isfile(cand) else None


def _make_fake_pinned_repo(base_dir):
    """Create an isolated temporary repo matching scripts/v60_routes/test_v60_routes_pack.py."""
    repo = os.path.join(base_dir, "_fake_repo")
    os.makedirs(os.path.join(repo, ".git", "refs", "heads"))
    with open(os.path.join(repo, ".git", "HEAD"), "wb") as fh:
        fh.write(b"ref: refs/heads/main\n")
    with open(os.path.join(repo, ".git", "refs", "heads", "main"), "wb") as fh:
        fh.write(BASE_COMMIT_FULL.encode("ascii") + b"\n")
    snap_src = os.path.join(COMP, *SNAPSHOT_REL.split("/"))
    snap_bytes = _read_bytes(snap_src)
    if _sha256(snap_bytes) != LIVE_UNTOUCHED_PINS[SNAPSHOT_REL]:
        raise AssertionError("snapshot pin mismatch: " + snap_src)
    snap_dst = os.path.join(
        repo, "competitions", "petfinder-ai-fur-good", *SNAPSHOT_REL.split("/")
    )
    os.makedirs(os.path.dirname(snap_dst))
    with open(snap_dst, "wb") as fh:
        fh.write(snap_bytes)
    return repo


def _sorted_shasum_tree_sha12(root_dir):
    rels = []
    for cur, _, files in os.walk(root_dir):
        for fname in files:
            full = os.path.join(cur, fname)
            rel = "./" + os.path.relpath(full, root_dir).replace(os.sep, "/")
            rels.append((rel, full))
    rels.sort(key=lambda pair: pair[0])
    lines = ["%s  %s\n" % (_sha256(_read_bytes(full)), rel) for rel, full in rels]
    return _sha256("".join(lines).encode("ascii"))[:12], rels


def _manifest_tree_sha12(root_dir):
    rels = []
    for cur, _, files in os.walk(root_dir):
        for fname in files:
            full = os.path.join(cur, fname)
            rel = os.path.relpath(full, root_dir).replace(os.sep, "/")
            rels.append((rel, full))
    rels.sort(key=lambda pair: pair[0])
    lines = ["%s  %s\n" % (_sha256(_read_bytes(full)), rel) for rel, full in rels]
    return _sha256("".join(lines).encode("ascii"))[:12]


def _walk_rel_files(base_dir, prefix):
    out = []
    for cur, _, files in os.walk(base_dir):
        for fname in files:
            full = os.path.join(cur, fname)
            rel = os.path.relpath(full, base_dir).replace(os.sep, "/")
            out.append(prefix + "/" + rel)
    return sorted(out)


class VendoredPack949Tests(unittest.TestCase):
    def test_exact_file_set_and_no_pyc(self):
        self.assertEqual(len(EXPECTED_ADDED_PATHS), 42)
        names = sorted(os.listdir(PACK_DIR))
        self.assertEqual(names, sorted(list(PACK949_FILES) + ["SHA256SUMS"]))
        pyc = [
            f for _, ds, fs in os.walk(PACK_DIR) for f in ds + fs
            if f == "__pycache__" or f.endswith((".pyc", ".pyo"))
        ]
        self.assertEqual(pyc, [])

    def test_sha256sums_sorted_and_4_of_4_ok(self):
        sums_raw = _read_bytes(os.path.join(PACK_DIR, "SHA256SUMS"))
        self.assertEqual(_sha256(sums_raw), PACK949_SUMS_SHA256)
        lines = sums_raw.decode("ascii").splitlines()
        self.assertEqual(len(lines), 4)
        names = [ln.split("  ", 1)[1] for ln in lines]
        self.assertEqual(names, sorted(names))
        for ln in lines:
            digest, name = ln.split("  ", 1)
            self.assertEqual(PACK949_FILES[name], digest, name)
            actual = _sha256(_read_bytes(os.path.join(PACK_DIR, name)))
            self.assertEqual(actual, digest, name)

    def test_byte_exact_parity_with_frozen_pack949_if_present(self):
        pack949_dir = os.path.join(SCRATCH_DEFAULT, PACK949_DIRNAME)
        if not os.path.isdir(pack949_dir):
            self.skipTest("SCRATCH PACK949 dir absent")
        for fname in sorted(list(PACK949_FILES) + ["SHA256SUMS"]):
            self.assertEqual(
                _read_bytes(os.path.join(PACK_DIR, fname)),
                _read_bytes(os.path.join(pack949_dir, fname)),
                fname,
            )


class DeterministicRebuildTests(unittest.TestCase):
    def test_staged_route_file_inventory_exact_35(self):
        poster = _walk_rel_files(
            os.path.join(WEB_DIR, "v60_fundraising_poster"), "web/v60_fundraising_poster"
        )
        coach = _walk_rel_files(
            os.path.join(WEB_DIR, "v60_photo_coach"), "web/v60_photo_coach"
        )
        bridge = _walk_rel_files(
            os.path.join(WEB_DIR, "v60_action_bridge"), "web/v60_action_bridge"
        )
        self.assertEqual(poster, sorted(POSTER_ROUTE_FILES))
        self.assertEqual(sorted(coach + bridge), sorted(COACH_BRIDGE_ROUTE_FILES))
        self.assertEqual(len(poster) + len(coach) + len(bridge), 35)

    def test_rebuild_poster_and_coach_bridge_byte_exact(self):
        if not os.path.isdir(SCRATCH_DEFAULT):
            self.skipTest("SCRATCH absent for pinned generator build")
        with tempfile.TemporaryDirectory(prefix="i966_wire_rebuild_") as tmp:
            fake_repo = _make_fake_pinned_repo(tmp)
            p_out = os.path.join(tmp, "poster")
            c_out = os.path.join(tmp, "coach")
            r1 = subprocess.run(
                [
                    sys.executable, "-I", "-B", "-W", "error", POSTER_GEN,
                    "--build", "--out-dir", p_out, "--repo", fake_repo,
                    "--scratch", SCRATCH_DEFAULT,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual((r1.returncode, r1.stderr), (0, b""), r1.stderr)
            p_sorted, p_rels = _sorted_shasum_tree_sha12(p_out)
            self.assertEqual(len(p_rels), 22)
            self.assertEqual(p_sorted, POSTER_SORTED_TREE_SHA12)
            self.assertEqual(_manifest_tree_sha12(p_out), POSTER_MANIFEST_TREE_SHA12)
            for rel, full in p_rels:
                staged = os.path.join(WEB_DIR, *rel[2:].split("/"))
                self.assertEqual(_read_bytes(full), _read_bytes(staged), rel)

            r2 = subprocess.run(
                [
                    sys.executable, "-I", "-B", "-W", "error", COACH_GEN,
                    "--build", "--out-dir", c_out, "--repo", fake_repo,
                    "--scratch", SCRATCH_DEFAULT,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual((r2.returncode, r2.stderr), (0, b""), r2.stderr)
            c_sorted, c_rels = _sorted_shasum_tree_sha12(c_out)
            self.assertEqual(len(c_rels), 13)
            self.assertEqual(c_sorted, COACH_SORTED_TREE_SHA12)
            self.assertEqual(_manifest_tree_sha12(c_out), COACH_MANIFEST_TREE_SHA12)
            for rel, full in c_rels:
                staged = os.path.join(WEB_DIR, *rel[2:].split("/"))
                self.assertEqual(_read_bytes(full), _read_bytes(staged), rel)
        self.assertFalse(os.path.exists(tmp))


class Cdem1AndStagingDocTests(unittest.TestCase):
    def test_pre_v59_cdem1_baseline_75_5_intact(self):
        res = _git(
            "ls-tree", "-r", "--full-tree", "--name-only", BASE_COMMIT, "--",
            "competitions/petfinder-ai-fur-good",
        )
        if res is None or res.returncode != 0:
            self.skipTest("git base tree unavailable")
        prefix = "competitions/petfinder-ai-fur-good/"
        mp4_count = 0
        wt_count = 0
        for line in res.stdout.decode("utf-8").splitlines():
            if not line.startswith(prefix):
                continue
            rel = line[len(prefix):]
            if rel in POST_BASELINE_ADDED:
                continue
            raw = _read_bytes(os.path.join(COMP, *rel.split("/")))
            mp4_count += raw.count(b"MP4_HOLD_PENDING_KOKORO")
            wt_count += raw.count(b"HOLD_KOKORO_WEIGHTS_MISSING")
        self.assertEqual((mp4_count, wt_count), (75, 5))

    def test_hold_strings_in_v60_manifests_bridge_and_doc(self):
        for route in ("v60_fundraising_poster", "v60_photo_coach", "v60_action_bridge"):
            man = json.loads(
                _read_bytes(os.path.join(WEB_DIR, route, "MANIFEST.json")).decode("ascii")
            )
            self.assertEqual(man["c_dem_1"]["baseline"], "75/5", route)
            for hold in CDEM1_HOLDS:
                self.assertIn(hold, man["c_dem_1"].values(), (route, hold))
        bridge = _read_bytes(os.path.join(WEB_DIR, "v60_action_bridge", "index.html")).decode("ascii")
        doc = _read_bytes(DOC_PATH).decode("ascii")
        for hold in CDEM1_HOLDS:
            self.assertIn(hold, bridge, hold)
            self.assertIn(hold, doc, hold)

    def test_staging_doc_disclosures_and_nits(self):
        doc = _read_bytes(DOC_PATH).decode("ascii")
        for needle in (
            "OFFLINE STAGING ONLY",
            "NOT yet promoted to live `web/v56_portal/` or `origin/main`",
            "CLOSE_GO (`0B / 0I / 5N`)",
            "c3513666407c",
            "N1",
            "#2e6b3f",
            "STANDARD",
            "N2",
            "N3",
            "N4",
            "N5",
            "NEEDS_NATIVE_REVIEW",
            "NOT_YET_RUN",
            "offline static JS audit only",
            "UNMEASURED_PENDING_PILOT",
            "MP4_HOLD_PENDING_KOKORO",
            "HOLD_KOKORO_WEIGHTS_MISSING",
            "75/5",
            "0.8731",
            "V60_RUBRIC_REDTEAM_AND_BLUEPRINT.md:109",
            "v60_fundraising_poster_gen.py:193-226",
            ".github/workflows/pages.yml",
            "sealed pre-merge record",
            "URL.revokeObjectURL",
            "coach.js:123",
            "poster.js:363",
            "fast-forward or true merge-commit",
            "squash or rebase",
            "expected FF workflow only",
        ):
            self.assertIn(needle, doc, needle)
        self.assertNotIn("V60_RUBRIC_REDTEAM_AND_BLUEPRINT.md:111", doc)
        self.assertNotIn("v60_fundraising_poster_gen.py:176-206", doc)

    def test_live_files_untouched_byte_exact(self):
        for rel, want in LIVE_UNTOUCHED_PINS.items():
            actual = _sha256(_read_bytes(os.path.join(COMP, *rel.split("/"))))
            self.assertEqual(actual, want, rel)


class IsolationLeakAndHygieneTests(unittest.TestCase):
    def test_git_diff_strictly_42_a_only(self):
        top_res = _git("rev-parse", "--show-toplevel")
        if top_res is None or top_res.returncode != 0:
            self.skipTest("not a git checkout")
        chk = _git("cat-file", "-e", BASE_COMMIT + "^{commit}")
        if chk is None or chk.returncode != 0:
            self.skipTest("base commit unavailable")
        head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()
        prefix = "competitions/petfinder-ai-fur-good/"
        if head_sha == BASE_COMMIT_FULL:
            porc = _git("status", "--porcelain", "--untracked-files=all")
            self.assertEqual(porc.returncode, 0, porc.stderr)
            seen = set()
            for line in porc.stdout.decode("utf-8").splitlines():
                code, path = line[:2], line[3:]
                self.assertIn(code, ("??", "A ", "AM"), line)
                self.assertTrue(path.startswith(prefix), line)
                seen.add(path[len(prefix):])
            self.assertEqual(seen, EXPECTED_ADDED_PATHS)
        else:
            anc = _git("merge-base", "--is-ancestor", WIRE_COMMIT, "HEAD")
            if anc is not None and anc.returncode == 0:
                diff = _git(
                    "diff", "--no-renames", "--name-status", BASE_COMMIT + ".." + WIRE_COMMIT
                )
                self.assertEqual(diff.returncode, 0, diff.stderr)
                seen = set()
                for line in diff.stdout.decode("utf-8").splitlines():
                    status, path = line.split("\t", 1)
                    self.assertEqual(status, "A", line)
                    self.assertTrue(path.startswith(prefix), line)
                    seen.add(path[len(prefix):])
                self.assertEqual(seen, EXPECTED_ADDED_PATHS)

                post = _git("diff", "--no-renames", "--name-status", WIRE_COMMIT + "..HEAD")
                self.assertEqual(post.returncode, 0, post.stderr)
                for line in post.stdout.decode("utf-8").splitlines():
                    status, path = line.split("\t", 1)
                    if not path.startswith(prefix):
                        continue
                    rel = path[len(prefix):]
                    self.assertNotIn(
                        rel, IMMUTABLE_STAGED_PATHS,
                        "immutable staged file modified or deleted after WIRE_COMMIT: " + line,
                    )
                    if rel in MUTABLE_WIRE_META_PATHS:
                        self.assertEqual(status, "M", line)
            else:
                # Wire suite assumes fast-forward or true merge-commit integration keeping
                # WIRE_COMMIT as an ancestor of HEAD; squash or rebase merges fall back to
                # this non-ancestor branch (expected FF workflow only).
                diff = _git("diff", "--no-renames", "--name-status", BASE_COMMIT + "..HEAD")
                self.assertEqual(diff.returncode, 0, diff.stderr)
                seen = set()
                for line in diff.stdout.decode("utf-8").splitlines():
                    status, path = line.split("\t", 1)
                    self.assertEqual(status, "A", line)
                    self.assertTrue(path.startswith(prefix), line)
                    seen.add(path[len(prefix):])
                self.assertEqual(seen, EXPECTED_ADDED_PATHS)
            if os.environ.get("PF60_REQUIRE_CLEAN_WORKTREE") == "1":
                porc = _git("status", "--porcelain", "--untracked-files=all")
                self.assertEqual(porc.returncode, 0, porc.stderr)
                self.assertEqual(porc.stdout, b"")

    def test_zero_train_id_leakage_streaming_raw_casefold_nfkc(self):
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
        self.assertEqual(len(ids_cf), TRAIN_ID_TOTAL)
        lengths = sorted({len(v) for v in ids_cf})
        self.assertEqual(lengths, [9, 32])
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]+", v) for v in ids_cf))
        del pets, resc

        run_raw = re.compile(r"[0-9A-Fa-f]{9,}")
        run_cf = re.compile(r"[0-9a-f]{9,}")

        def scan_views(text):
            hits = []
            for m in run_raw.finditer(text):
                tok = m.group(0)
                for n in lengths:
                    for i in range(len(tok) - n + 1):
                        if tok[i:i + n] in ids_raw:
                            hits.append(("raw", tok[i:i + n]))
            for label, view in (
                ("casefold", text.casefold()),
                ("nfkc", unicodedata.normalize("NFKC", text).casefold()),
            ):
                for m in run_cf.finditer(view):
                    tok = m.group(0)
                    for n in lengths:
                        for i in range(len(tok) - n + 1):
                            if tok[i:i + n] in ids_cf:
                                hits.append((label, tok[i:i + n]))
            return hits

        all_hits = []
        for rel in sorted(EXPECTED_ADDED_PATHS):
            text = _read_bytes(os.path.join(COMP, *rel.split("/"))).decode("ascii")
            for view_name, tok in scan_views(text):
                all_hits.append((rel, view_name, tok))
        self.assertEqual(all_hits, [])

    def test_hygiene_all_42_added_files(self):
        at_ch = chr(64)
        dlt = "<" + "<"
        em_dash = "\u2014"
        for rel in sorted(EXPECTED_ADDED_PATHS):
            raw = _read_bytes(os.path.join(COMP, *rel.split("/")))
            self.assertNotIn(b"\r", raw, rel)
            self.assertNotIn(b"\x00", raw, rel)
            self.assertNotIn(b"\t", raw, rel)
            self.assertTrue(raw.endswith(b"\n"), rel)
            self.assertFalse(raw.endswith(b"\n\n"), rel)
            text = raw.decode("ascii")
            self.assertNotIn(dlt, text, rel)
            self.assertNotIn(em_dash, text, rel)
            lines = text.splitlines()
            for idx, line in enumerate(lines, 1):
                self.assertLessEqual(len(line), 119, "%s:%d len=%d" % (rel, idx, len(line)))
                if rel in PRINT_CSS_AT_ALLOW and idx == PRINT_CSS_AT_ALLOW[rel]:
                    self.assertEqual(line.count(at_ch), 1, "%s:%d" % (rel, idx))
                    self.assertTrue(line.startswith(at_ch + "page {"), "%s:%d" % (rel, idx))
                else:
                    self.assertNotIn(at_ch, line, "%s:%d" % (rel, idx))

    def test_ast_python39_and_stdlib_only(self):
        for path in (
            THIS_PATH,
            POSTER_GEN,
            COACH_GEN,
            os.path.join(PACK_DIR, "test_v60_routes_pack.py"),
        ):
            src = _read_bytes(path).decode("ascii")
            tree = ast.parse(src, filename=path, feature_version=(3, 9))
            self.assertIsInstance(tree, ast.Module)
        wire_tree = ast.parse(
            _read_bytes(THIS_PATH).decode("ascii"), filename=THIS_PATH, feature_version=(3, 9)
        )
        found = set()
        for node in ast.walk(wire_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertTrue(
            found.issubset(ALLOWED_WIRE_IMPORTS), sorted(found - ALLOWED_WIRE_IMPORTS)
        )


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
    def _setup_sandbox(cls):
        cls._tmp = None
        cls._skip_reason = None
        top_res = _git("rev-parse", "--show-toplevel")
        if top_res is None or top_res.returncode != 0:
            cls._skip_reason = "not a git checkout"
            return
        anc = _git("merge-base", "--is-ancestor", WIRE_COMMIT, "HEAD")
        if anc is None or anc.returncode != 0:
            cls._skip_reason = "WIRE_COMMIT not ancestor of HEAD"
            return
        if not os.path.isdir(SCRATCH_DEFAULT):
            cls._skip_reason = "SCRATCH absent"
            return
        top_dir = top_res.stdout.decode("utf-8").strip()
        head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()

        cls._tmp = tempfile.TemporaryDirectory(prefix="i966_d1_sb_")
        try:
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
            _sb_git(cls._sb_main, "checkout", "-q", "-B", "main", BASE_COMMIT_FULL)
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

            # Sync working-tree D1/D2 test/doc into sandbox if run prior to committing.
            changed = False
            for rel, src_path in (
                ("tests/test_v60_routes_wire.py", THIS_PATH),
                ("docs/V60_ROUTES_WIRE_STAGING.md", DOC_PATH),
            ):
                dst_path = os.path.join(cls._wt_comp, *rel.split("/"))
                src_bytes = _read_bytes(src_path)
                if _read_bytes(dst_path) != src_bytes:
                    with open(dst_path, "wb") as fh:
                        fh.write(src_bytes)
                    _sb_git(cls._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + rel)
                    changed = True
            if changed:
                _sb_git(
                    cls._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "d1 sandbox sync"
                )
            cls._feat_sha = _sb_git(cls._sb_wt, "rev-parse", "HEAD")
        except Exception:
            cls._tmp.cleanup()
            cls._tmp = None
            raise

    def _teardown_sandbox(cls):
        if cls._tmp is not None:
            tmp_path = cls._tmp.name
            cls._tmp.cleanup()
            cls._tmp = None
            if os.path.exists(tmp_path):
                raise AssertionError("sandbox tempdir remained: " + tmp_path)

    setUpClass = classmethod(_setup_sandbox)
    tearDownClass = classmethod(_teardown_sandbox)

    def _reset_sandbox(self):
        _sb_git(self._sb_main, "reset", "--hard", BASE_COMMIT_FULL)
        _sb_git(self._sb_main, "clean", "-fd")
        _sb_git(self._sb_wt, "reset", "--hard", self._feat_sha)
        _sb_git(self._sb_wt, "clean", "-fd")

    def _run_core(self, comp_dir, targets=None, extra_env=None):
        env = dict(os.environ)
        env.pop("PF60_REQUIRE_CLEAN_WORKTREE", None)
        if extra_env:
            env.update(extra_env)
        script = os.path.join(comp_dir, "tests", "test_v60_routes_wire.py")
        args = [sys.executable, "-I", "-B", "-W", "error", script]
        args.extend(CORE_TEST_CLASSES if targets is None else targets)
        res = subprocess.run(
            args,
            cwd=comp_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        return res.returncode, res.stderr.decode("utf-8", "replace")

    def test_delta1_i1_additive_pr1_commit_passes(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        try:
            pr1_doc = os.path.join(self._wt_comp, "docs", "I966_SIM_PR1.md")
            with open(pr1_doc, "wb") as fh:
                fh.write(b"# Simulated additive PR1 commit\n")
            _sb_git(self._sb_wt, "add", "competitions/petfinder-ai-fur-good/docs/I966_SIM_PR1.md")
            _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "sim pr1 additive")

            rc, err = self._run_core(self._wt_comp)
            self.assertEqual(rc, 0, err)
            self.assertIn("Ran 13 tests", err)
            if self._has_train_csv:
                self.assertIn("\nOK\n", err)
                self.assertNotIn("skipped", err)

            untracked = os.path.join(self._wt_comp, "docs", "I966_UNTRACKED.tmp")
            with open(untracked, "wb") as fh:
                fh.write(b"dirty worktree opt-in check\n")
            target = ["IsolationLeakAndHygieneTests.test_git_diff_strictly_42_a_only"]
            rc_def, err_def = self._run_core(self._wt_comp, targets=target)
            self.assertEqual(rc_def, 0, err_def)
            rc_strict, err_strict = self._run_core(
                self._wt_comp, targets=target, extra_env={"PF60_REQUIRE_CLEAN_WORKTREE": "1"}
            )
            self.assertNotEqual(rc_strict, 0, err_strict)
            self.assertIn("FAILED (failures=1)", err_strict)
        finally:
            self._reset_sandbox()

    def test_delta1_i2a_sandbox_main_advance_passes(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        try:
            adv = os.path.join(self._sb_main, "I966_MAIN_ADVANCE.txt")
            with open(adv, "wb") as fh:
                fh.write(b"unrelated main advance\n")
            _sb_git(self._sb_main, "add", "I966_MAIN_ADVANCE.txt")
            _sb_git(self._sb_main, "-c", "commit.gpgsign=false", "commit", "-m", "sim main advance")

            rc, err = self._run_core(self._wt_comp)
            self.assertEqual(rc, 0, err)
            self.assertIn("Ran 13 tests", err)
            if self._has_train_csv:
                self.assertIn("\nOK\n", err)
                self.assertNotIn("skipped", err)
        finally:
            self._reset_sandbox()

    def test_delta1_i2b_sandbox_main_ff_merge_passes(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        try:
            _sb_git(self._sb_main, "merge", "--ff-only", "feat_d1")
            self.assertEqual(_sb_git(self._sb_main, "rev-parse", "main"), self._feat_sha)

            rc, err = self._run_core(self._main_comp)
            self.assertEqual(rc, 0, err)
            self.assertIn("Ran 13 tests", err)
            if self._has_train_csv:
                self.assertIn("\nOK\n", err)
                self.assertNotIn("skipped", err)
        finally:
            self._reset_sandbox()

    def test_delta1_negative_guard_immutable_40_modify_or_delete_fails(self):
        if self._skip_reason:
            self.skipTest(self._skip_reason)
        self.assertEqual(len(IMMUTABLE_STAGED_PATHS), 40)
        self.assertEqual(len(MUTABLE_WIRE_META_PATHS), 2)
        self.assertEqual(IMMUTABLE_STAGED_PATHS | MUTABLE_WIRE_META_PATHS, EXPECTED_ADDED_PATHS)
        self.assertTrue(IMMUTABLE_STAGED_PATHS.isdisjoint(MUTABLE_WIRE_META_PATHS))

        target = ["IsolationLeakAndHygieneTests.test_git_diff_strictly_42_a_only"]
        try:
            # 1. Modify an immutable web/v60_* file after WIRE_COMMIT -> must FAIL.
            css_rel = "web/v60_action_bridge/bridge.css"
            css_path = os.path.join(self._wt_comp, *css_rel.split("/"))
            with open(css_path, "ab") as fh:
                fh.write(b"/* illegal post-wire edit */\n")
            _sb_git(self._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + css_rel)
            _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "neg modify web")
            rc1, err1 = self._run_core(self._wt_comp, targets=target)
            self.assertNotEqual(rc1, 0, err1)
            self.assertIn("FAILED (failures=1)", err1)
            self._reset_sandbox()

            # 2. Modify an immutable scripts/v60_routes/ file after WIRE_COMMIT -> must FAIL.
            rb_rel = "scripts/v60_routes/V60_ROUTES_RUNBOOK.md"
            rb_path = os.path.join(self._wt_comp, *rb_rel.split("/"))
            with open(rb_path, "ab") as fh:
                fh.write(b"<!-- illegal post-wire edit -->\n")
            _sb_git(self._sb_wt, "add", "competitions/petfinder-ai-fur-good/" + rb_rel)
            _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "neg modify pack")
            rc2m, err2m = self._run_core(self._wt_comp, targets=target)
            self.assertNotEqual(rc2m, 0, err2m)
            self.assertIn("FAILED (failures=1)", err2m)
            self._reset_sandbox()

            # 3. Delete an immutable scripts/v60_routes/ file after WIRE_COMMIT -> must FAIL.
            _sb_git(self._sb_wt, "rm", "competitions/petfinder-ai-fur-good/" + rb_rel)
            _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "neg delete pack")
            rc2, err2 = self._run_core(self._wt_comp, targets=target)
            self.assertNotEqual(rc2, 0, err2)
            self.assertIn("FAILED (failures=1)", err2)
            self._reset_sandbox()

            # 4. Delete an immutable web/v60_* file after WIRE_COMMIT -> must FAIL.
            tok_rel = "web/v60_fundraising_poster/tokens.json"
            _sb_git(self._sb_wt, "rm", "competitions/petfinder-ai-fur-good/" + tok_rel)
            _sb_git(self._sb_wt, "-c", "commit.gpgsign=false", "commit", "-m", "neg delete web")
            rc3, err3 = self._run_core(self._wt_comp, targets=target)
            self.assertNotEqual(rc3, 0, err3)
            self.assertIn("FAILED (failures=1)", err3)
        finally:
            self._reset_sandbox()


class Delta2Tests(unittest.TestCase):
    def test_delta2_i3_full_suite_on_merged_sandbox_main_passes(self):
        if os.environ.get("PF60_SKIP_D2_NESTED") == "1":
            # Guard against recursive nested execution; keep 0S in full-file nested run.
            return
        top_res = _git("rev-parse", "--show-toplevel")
        if top_res is None or top_res.returncode != 0:
            self.skipTest("not a git checkout")
        anc = _git("merge-base", "--is-ancestor", WIRE_COMMIT, "HEAD")
        if anc is None or anc.returncode != 0:
            self.skipTest("WIRE_COMMIT not ancestor of HEAD")
        if not os.path.isdir(SCRATCH_DEFAULT):
            self.skipTest("SCRATCH absent")
        top_dir = top_res.stdout.decode("utf-8").strip()
        head_sha = _git("rev-parse", "HEAD").stdout.decode("utf-8").strip()

        tmp = tempfile.TemporaryDirectory(prefix="i979_d2_sb_")
        tmp_path = tmp.name
        try:
            sb_main = os.path.join(tmp_path, "main")
            git = shutil.which("git")
            clone_res = subprocess.run(
                [git, "--no-optional-locks", "clone", "--no-hardlinks", "--no-checkout",
                 top_dir, sb_main],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if clone_res.returncode != 0:
                raise AssertionError(clone_res.stderr.decode("utf-8", "replace"))
            _sb_git(sb_main, "remote", "remove", "origin")
            _sb_git(sb_main, "checkout", "-q", "-B", "main", BASE_COMMIT_FULL)
            _sb_git(sb_main, "branch", "-f", "feat_d2", head_sha)
            _sb_git(sb_main, "merge", "--ff-only", "feat_d2")

            main_comp = os.path.join(sb_main, "competitions", "petfinder-ai-fur-good")
            changed = False
            for rel, src_path in (
                ("tests/test_v60_routes_wire.py", THIS_PATH),
                ("docs/V60_ROUTES_WIRE_STAGING.md", DOC_PATH),
            ):
                dst_path = os.path.join(main_comp, *rel.split("/"))
                src_bytes = _read_bytes(src_path)
                if _read_bytes(dst_path) != src_bytes:
                    with open(dst_path, "wb") as fh:
                        fh.write(src_bytes)
                    _sb_git(sb_main, "add", "competitions/petfinder-ai-fur-good/" + rel)
                    changed = True
            if changed:
                _sb_git(sb_main, "-c", "commit.gpgsign=false", "commit", "-m", "d2 sandbox sync")

            has_train_csv = False
            train_src = _find_train_csv()
            if train_src is not None:
                train_dst = os.path.join(main_comp, "data", "raw", "train.csv")
                os.makedirs(os.path.dirname(train_dst), exist_ok=True)
                shutil.copyfile(train_src, train_dst)
                has_train_csv = True

            self.assertEqual(_sb_git(sb_main, "rev-parse", "--abbrev-ref", "HEAD"), "main")
            env = dict(os.environ)
            env.pop("PF60_REQUIRE_CLEAN_WORKTREE", None)
            env["PF60_SKIP_D2_NESTED"] = "1"
            res = subprocess.run(
                [
                    sys.executable, "-I", "-B", "-W", "error", "-m", "unittest", "discover",
                    "-v", "-s", "tests", "-t", ".", "-p", "test_v60_routes_wire.py",
                ],
                cwd=main_comp,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            err = res.stderr.decode("utf-8", "replace")
            self.assertEqual(res.returncode, 0, err)
            self.assertNotIn("ResourceWarning", err)
            self.assertIn("Ran 18 tests", err)
            for d1_name in (
                "test_delta1_i1_additive_pr1_commit_passes",
                "test_delta1_i2a_sandbox_main_advance_passes",
                "test_delta1_i2b_sandbox_main_ff_merge_passes",
                "test_delta1_negative_guard_immutable_40_modify_or_delete_fails",
            ):
                self.assertIn(d1_name, err)
            if has_train_csv:
                self.assertIn("\nOK\n", err)
                self.assertNotIn("skipped", err)
        finally:
            tmp.cleanup()
        self.assertFalse(os.path.exists(tmp_path))


if __name__ == "__main__":
    unittest.main(verbosity=1)
