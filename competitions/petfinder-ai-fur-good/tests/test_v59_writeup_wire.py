"""Item 918 W-PF59-KAGGLE-WRITEUP-WIRE: stdlib unittest for the vendored PetFinder v5.9 Writeup pack.

Run from competitions/petfinder-ai-fur-good/:
  python3 -I -B -W error -m unittest discover -s tests -t . -p test_v59_writeup_wire.py

Pure Python 3.9+ standard library, offline CPU only, zero network, zero writes. Verifies the vendored
PACK908 (SHA256SUMS d70f38f540c9, 4/4 OK), byte-exact parity with the docs/ copies, the pack verifier
--verify exit 0 and output hash 8f01b88dc2c4 against the pinned scripts/v56_judge_kit.py, honest content
(<= 1,500 words, no_photo 0.8731, C-DEM-1 75/5, MP4_HOLD_PENDING_KOKORO, 0/20,588), a 0/20,588 raw
train-ID leak scan across every added file, untouched live route and portal pins, a strictly additive
git diff off cef48668f8c1, and file hygiene (ASCII, LF-only, single trailing LF, col<=119, no at/dlt).
"""

import ast
import csv
import hashlib
import os
import shutil
import subprocess
import sys
import unittest

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK_DIR = os.path.join(COMP, "scripts", "v59_writeup")
DOCS_DIR = os.path.join(COMP, "docs")
THIS_PATH = os.path.abspath(__file__)
VERIFY_PY = os.path.join(PACK_DIR, "verify_v59_writeup_pack.py")
LOCAL_KIT = os.path.join(COMP, "scripts", "v56_judge_kit.py")
LOCAL_TRAIN_CSV = os.path.join(COMP, "data", "raw", "train.csv")

BASE_COMMIT = "cef48668f8c1"
ITEM918_COMMIT = "b3e35f8a331c"
PACK908_SUMS_SHA256 = "d70f38f540c9907f8097a07543d7e55f30271a2bf3bd675c0bd2112e56c292ca"
VERIFY_OUT_SHA12 = "8f01b88dc2c4"
KIT_SHA256 = "7b423561714a47cd2d97fbe2b5cf0b240e678f33be35a2d57df5770bbb320faa"
KIT_BYTES = 93716
TRAIN_ID_TOTAL = 20588
WORD_CAP = 1500

PACK908_FILES = {
    "JUDGE_60S_WALKTHROUGH_V59.md": "38bbcd91d4fac4551f955fb5ed56c6330fa52f872dad315b4fcdeec83a012f21",
    "KAGGLE_WRITEUP_V59_FINAL.md": "f54daed9a78db3a6d57ba76ecf6e5de9ab33c745d17ad38f3b209cda7364c091",
    "test_v59_writeup_pack.py": "a2b2fc3bb2d51ee29c284f2433baba1cb000e0270ebe6b923d3cfcce9a5e78b8",
    "verify_v59_writeup_pack.py": "c317795af4f32d95242da6d728eeb14c23f5746e56c296f8abeef5ee7b26985a",
}
DOC_COPIES = ("KAGGLE_WRITEUP_V59_FINAL.md", "JUDGE_60S_WALKTHROUGH_V59.md")

EXPECTED_ADDED_PATHS = frozenset((
    "scripts/v59_writeup/JUDGE_60S_WALKTHROUGH_V59.md",
    "scripts/v59_writeup/KAGGLE_WRITEUP_V59_FINAL.md",
    "scripts/v59_writeup/SHA256SUMS",
    "scripts/v59_writeup/test_v59_writeup_pack.py",
    "scripts/v59_writeup/verify_v59_writeup_pack.py",
    "docs/KAGGLE_WRITEUP_V59_FINAL.md",
    "docs/JUDGE_60S_WALKTHROUGH_V59.md",
    "tests/test_v59_writeup_wire.py",
))

LIVE_ROUTE_PINS = {
    "web/index.html": "e4507f0c02d660e2f275cc86531e2715b5474ee1af931b4b77e99fbdf2ec7de0",
    "web/v56_portal/index.html":
        "3b9d7869b1b0dfe5980570670aef81203896938a3f74ef7872d79a2e3623f881",  # PR1 (Item 989)
    "web/v56_portal/MANIFEST.json":
        "1580877503fd23e6f265a7baf8d31a90f277d6b660e8a9072e862facc0eaac14",  # PR1 (Item 989)
    "web/v58_shelter_posters/index.html": "4ac753795eb40a89746d8d019c0911d35a97114eed09785b8af1ac55558c4abe",
    "web/v59_mondrian_triage/index.html": "2dad906e94216ecfd7fa51074cccaf636ec77365e2281db5eb07ffe0b592b5ec",
    "web/v59_mondrian_triage/MANIFEST.json": "a14eaecbdad02b20ef04c77afce5833afeb55bf9a42751afb57004731999a103",
    "scripts/v56_judge_kit.py": KIT_SHA256,
}

ALLOWED_WIRE_IMPORTS = frozenset((
    "ast", "csv", "hashlib", "os", "shutil", "subprocess", "sys", "unittest",
))


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _git(*args):
    git = shutil.which("git")
    if git is None:
        return None
    return subprocess.run([git] + list(args), cwd=COMP, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=False)


def _main_comp():
    """Return the main checkout's competition dir (worktree-aware), or None."""
    res = _git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if res is None or res.returncode != 0:
        return None
    main_root = os.path.dirname(res.stdout.decode("utf-8").strip())
    return os.path.join(main_root, "competitions", os.path.basename(COMP))


def _find_train_csv():
    if os.path.isfile(LOCAL_TRAIN_CSV):
        return LOCAL_TRAIN_CSV
    main = _main_comp()
    if main is None:
        return None
    cand = os.path.join(main, "data", "raw", "train.csv")
    return cand if os.path.isfile(cand) else None


def _run_verify(extra):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-W", "error", VERIFY_PY, "--verify"] + list(extra),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=PACK_DIR,
        check=False,
    )


def _writeup_text():
    return _read_bytes(os.path.join(DOCS_DIR, "KAGGLE_WRITEUP_V59_FINAL.md")).decode("ascii")


def _walkthrough_text():
    return _read_bytes(os.path.join(DOCS_DIR, "JUDGE_60S_WALKTHROUGH_V59.md")).decode("ascii")


class VendoredPackTests(unittest.TestCase):
    def test_pack_directory_file_set(self):
        names = sorted(n for n in os.listdir(PACK_DIR) if n != "__pycache__")
        self.assertEqual(names, sorted(list(PACK908_FILES) + ["SHA256SUMS"]))

    def test_sha256sums_sorted_and_4_of_4_ok(self):
        raw = _read_bytes(os.path.join(PACK_DIR, "SHA256SUMS"))
        self.assertEqual(_sha256(raw), PACK908_SUMS_SHA256)
        lines = raw.decode("ascii").splitlines()
        self.assertEqual(len(lines), 4)
        names = [ln.split("  ", 1)[1] for ln in lines]
        self.assertEqual(names, sorted(names))
        ok = 0
        for ln in lines:
            digest, name = ln.split("  ", 1)
            self.assertEqual(PACK908_FILES[name], digest, name)
            self.assertEqual(_sha256(_read_bytes(os.path.join(PACK_DIR, name))), digest, name)
            ok += 1
        self.assertEqual(ok, 4)

    def test_docs_copies_byte_exact(self):
        for name in DOC_COPIES:
            vend = _read_bytes(os.path.join(PACK_DIR, name))
            doc = _read_bytes(os.path.join(DOCS_DIR, name))
            self.assertEqual(vend, doc, name)
            self.assertEqual(_sha256(doc), PACK908_FILES[name], name)


class VerifierCliTests(unittest.TestCase):
    def test_repo_kit_pin(self):
        raw = _read_bytes(LOCAL_KIT)
        self.assertEqual(len(raw), KIT_BYTES)
        self.assertEqual(_sha256(raw), KIT_SHA256)

    def test_verify_rc0_with_local_kit(self):
        extra = ["--kit", LOCAL_KIT]
        csv_path = _find_train_csv()
        if csv_path is not None:
            extra += ["--train-csv", csv_path]
        res = _run_verify(extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.decode("ascii")
        self.assertIn('"status": "V59_WRITEUP_PACK_GO"', out)
        self.assertIn('"findings": []', out)
        if csv_path is not None:
            self.assertEqual(_sha256(res.stdout)[:12], VERIFY_OUT_SHA12)

    def test_verify_rc0_default_kit_hash(self):
        main = _main_comp()
        if main is None or not os.path.isfile(os.path.join(main, "scripts", "v56_judge_kit.py")):
            self.skipTest("main checkout kit absent")
        if _find_train_csv() is None:
            self.skipTest("train.csv absent")
        res = _run_verify([])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(_sha256(res.stdout)[:12], VERIFY_OUT_SHA12)


class ContentHonestyTests(unittest.TestCase):
    def test_word_cap(self):
        for text in (_writeup_text(), _walkthrough_text()):
            self.assertLessEqual(len(text.split()), WORD_CAP)

    def test_required_honest_facts(self):
        w = _writeup_text()
        j = _walkthrough_text()
        for text in (w, j):
            for needle in ("no_photo 0.8731", "C-DEM-1", "75/5", "MP4_HOLD_PENDING_KOKORO", "0/20,588"):
                self.assertIn(needle, text, needle)
        self.assertRegex(w, r"C-DEM-1 hold baseline `75/5`")
        self.assertIn("`MP4_HOLD_PENDING_KOKORO` 75, `HOLD_KOKORO_WEIGHTS_MISSING` 5", j)


class IsolationPrivacyAndHygieneTests(unittest.TestCase):
    def test_zero_train_id_leakage_across_all_added_files(self):
        train_csv = _find_train_csv()
        if train_csv is None:
            self.skipTest("train.csv absent")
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
        self.assertEqual(sorted({len(v) for v in ids}), [9, 32])
        hits = []
        for rel in sorted(EXPECTED_ADDED_PATHS):
            text = _read_bytes(os.path.join(COMP, rel)).decode("ascii").casefold()
            for tok in ids:
                if tok in text:
                    hits.append((rel, tok))
        self.assertEqual(hits, [])

    def test_live_route_and_portal_pins_untouched(self):
        for rel, want in LIVE_ROUTE_PINS.items():
            self.assertEqual(_sha256(_read_bytes(os.path.join(COMP, rel))), want, rel)

    def test_git_diff_strictly_additive(self):
        if not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(COMP)), ".git")):
            self.skipTest("not a git checkout")
        chk = _git("cat-file", "-e", BASE_COMMIT + "^{commit}")
        if chk is None or chk.returncode != 0:
            self.skipTest("base commit not available")
        chk918 = _git("cat-file", "-e", ITEM918_COMMIT + "^{commit}")
        if chk918 is None or chk918.returncode != 0:
            self.skipTest("Item 918 commit not available")
        rev_range = BASE_COMMIT + ".." + ITEM918_COMMIT
        diff = _git("diff", "--no-renames", "--name-status", rev_range, "--", ".")
        self.assertEqual(diff.returncode, 0, diff.stderr)
        for line in diff.stdout.decode("utf-8").splitlines():
            status, path = line.split("\t", 1)
            rel = path.split("competitions/petfinder-ai-fur-good/", 1)[-1]
            self.assertEqual(status, "A", line)
            self.assertIn(rel, EXPECTED_ADDED_PATHS, line)
        top = _git("rev-parse", "--show-toplevel").stdout.decode("utf-8").strip()
        whole = _git("-C", top, "diff", "--no-renames", "--name-status", rev_range)
        self.assertEqual(whole.returncode, 0, whole.stderr)
        for line in whole.stdout.decode("utf-8").splitlines():
            self.assertTrue(line.startswith("A\t"), line)
        web = _git("diff", "--no-renames", "--name-status", rev_range, "--", "web")
        self.assertEqual(web.stdout, b"")
        porc = _git("status", "--porcelain", "--untracked-files=all", "--", ".")
        self.assertEqual(porc.returncode, 0, porc.stderr)
        for line in porc.stdout.decode("utf-8").splitlines():
            code, path = line[:2], line[3:]
            rel = path.split("competitions/petfinder-ai-fur-good/", 1)[-1]
            self.assertIn(code, ("??", "A ", "AM"), line)
            self.assertIn(rel, EXPECTED_ADDED_PATHS, line)

    def test_hygiene_all_added_files_ascii_lf_col119(self):
        at_ch = chr(64)
        dlt = "<" + "<"
        for rel in sorted(EXPECTED_ADDED_PATHS):
            raw = _read_bytes(os.path.join(COMP, rel))
            self.assertNotIn(b"\r", raw, rel)
            self.assertNotIn(b"\x00", raw, rel)
            self.assertTrue(raw.endswith(b"\n"), rel)
            self.assertFalse(raw.endswith(b"\n\n"), rel)
            text = raw.decode("ascii")
            self.assertNotIn(at_ch, text, rel)
            self.assertNotIn(dlt, text, rel)
            for idx, line in enumerate(text.splitlines(), 1):
                self.assertLessEqual(len(line), 119, "%s:%d len=%d" % (rel, idx, len(line)))

    def test_wire_suite_ast_python39_and_stdlib_only(self):
        src = _read_bytes(THIS_PATH).decode("ascii")
        tree = ast.parse(src, filename=THIS_PATH, feature_version=(3, 9))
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
