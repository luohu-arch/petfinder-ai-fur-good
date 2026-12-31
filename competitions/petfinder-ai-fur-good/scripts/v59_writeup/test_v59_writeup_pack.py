#!/usr/bin/env python3
"""Stdlib unittest suite for the PetFinder v5.9 Kaggle Writeup pack (Item 908). Python 3.9+.

Run directly: python3 -I -B -W error test_v59_writeup_pack.py
The verifier is loaded from this directory through an O_NOFOLLOW descriptor and executed in memory (no bytecode).
Temp fixtures live under TMPDIR and are removed; nothing is written to the pack, the repo or the frozen packs.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFIER_PATH = os.path.join(HERE, "verify_v59_writeup_pack.py")
_CACHE = {}


def _load_verifier():
    if "v" not in _CACHE:
        fd = os.open(VERIFIER_PATH, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            data = f.read()
        mod = types.ModuleType("verify_v59_writeup_pack")
        mod.__file__ = VERIFIER_PATH
        exec(compile(data, VERIFIER_PATH, "exec", dont_inherit=True), mod.__dict__)
        _CACHE["v"] = mod
        _CACHE["kit"] = mod.load_kit(mod.KIT_PATH)
        _CACHE["ids"] = mod.synthetic_ids()
    return _CACHE["v"], _CACHE["kit"], _CACHE["ids"]


def _read(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read().decode("ascii")


def _cli(*args):
    cmd = [sys.executable, "-I", "-B", "-W", "error", VERIFIER_PATH] + list(args)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    return p.returncode, p.stdout, p.stderr


class WriteupGateTests(unittest.TestCase):
    """In-memory content gate on the shipped writeup and fail-closed mutations (frozen kit scanners)."""

    def setUp(self):
        self.v, self.kit, self.ids = _load_verifier()
        self.base = _read(self.v.WRITEUP)

    def codes(self, text, name=None):
        found = self.v.doc_findings(self.kit, name or self.v.WRITEUP, text, self.ids)
        return sorted({f.split(":", 1)[0] for f in found})

    def test_shipped_writeup_and_walkthrough_pass(self):
        self.assertEqual(self.codes(self.base), [])
        self.assertEqual(self.codes(_read(self.v.WALKTHROUGH), self.v.WALKTHROUGH), [])

    def test_word_counts_in_target(self):
        wc = self.v.word_counts(self.kit, self.base)
        self.assertTrue(1300 <= wc["whitespace"] <= 1480, wc)
        self.assertLessEqual(wc["regex"], 1500)

    def test_1500_words_pass_1501_fail_closed(self):
        t1500 = self.v._pad_to(self.kit, self.base, 1500)
        t1501 = self.v._pad_to(self.kit, self.base, 1501)
        self.assertEqual(self.v.word_counts(self.kit, t1500)["whitespace"], 1500)
        self.assertEqual(self.v.word_counts(self.kit, t1501)["whitespace"], 1501)
        self.assertEqual(self.codes(t1500), [])
        self.assertIn("WORD_LIMIT", self.codes(t1501))

    def test_missing_no_photo_0_8731_rejected(self):
        self.assertIn("MISSING_FACT", self.codes(self.base.replace("no_photo 0.8731", "no_photo 0.87")
                                                  .replace("0.8731", "0.87")))

    def test_removed_mp4_hold_rejected(self):
        self.assertIn("MISSING_FACT", self.codes(self.base.replace("MP4_HOLD_PENDING_KOKORO", "MP4_HOLD_LIFTED")))

    def test_broken_cdem1_75_5_rejected(self):
        self.assertIn("MISSING_FACT", self.codes(self.base.replace("75/5", "74/5")))
        self.assertIn("MISSING_FACT", self.codes(self.base.replace("HOLD_KOKORO_WEIGHTS_MISSING", "HOLD_GONE")))

    def test_required_facts_each_rejected_when_removed(self):
        for fact in ("cef48668f8c1", "52971726325", "0.8713", "0.8929", "3.1040"):
            self.assertIn("MISSING_FACT", self.codes(self.base.replace(fact, "REDACTED")), fact)

    def test_missing_honesty_label_rejected(self):
        for lab in self.kit.LABELS:
            self.assertIn("MISSING_LABEL", self.codes(self.base.replace(lab, "LABEL")), lab)

    def test_video_link_rejected(self):
        self.assertIn("VIDEO_LINK", self.codes(self.base + "Demo: https://youtu.be/abc\n"))
        self.assertIn("URL", self.codes(self.base + "Demo: https://youtu.be/abc\n"))
        self.assertIn("VIDEO_LINK", self.codes(self.base + "See demo_v59.mp4 now.\n"))
        self.assertIn("VIDEO_CLAIM", self.codes(self.base + "The demo video is ready.\n"))

    def test_invented_testimonial_rejected(self):
        self.assertIn("TESTIMONIAL", self.codes(self.base + "A volunteer said it was a lifesaver.\n"))
        self.assertIn("TESTIMONIAL", self.codes(self.base + "Rescuers rated it 5/5.\n"))

    def test_invented_timing_rejected(self):
        self.assertIn("TIMING_CLAIM", self.codes(self.base + "Triage of one listing takes 3 seconds.\n"))
        self.assertIn("TIMING_CLAIM", self.codes(self.base + "Setup takes about five minutes.\n"))

    def test_invented_shelter_count_rejected(self):
        self.assertIn("SHELTER_COUNT", self.codes(self.base + "It is already used by 12 shelters.\n"))
        self.assertIn("SHELTER_COUNT", self.codes(self.base + "It led to forty adoptions.\n"))

    def test_pii_and_off_list_url_rejected(self):
        self.assertIn("PII", self.codes(self.base + "Mail rescue" + chr(64) + "example.org today.\n"))
        self.assertIn("URL", self.codes(self.base + "More at https://example.org/x\n"))

    def test_synthetic_train_id_leak_rejected(self):
        leak = sorted(self.ids["cs"][9])[0]
        self.assertTrue(leak.startswith("zq"))
        self.assertIn("TRAIN_ID", self.codes(self.base + "Listing " + leak + " waits.\n"))
        self.assertIn("TRAIN_ID", self.codes(self.base + "Listing " + leak.upper() + " waits.\n"))

    def test_hygiene_rejections(self):
        self.assertIn("HYGIENE_NON_ASCII", self.codes(self.base + "Caf\u00e9.\n"))
        self.assertIn("HYGIENE_CR", self.codes(self.base.replace("\n", "\r\n", 1)))
        self.assertIn("HYGIENE_MAX_COL", self.codes(self.base + "x" * 120 + "\n"))
        self.assertIn("HYGIENE_AT_SIGN", self.codes(self.base + "a " + chr(64) + " b\n"))
        self.assertIn("HYGIENE_DOUBLE_LT", self.codes(self.base + "a " + chr(60) * 2 + " b\n"))


class CliTests(unittest.TestCase):
    """Subprocess CLI: shipped pack GO, judge-kit pin refusals (rc 2), tampered pack copies, determinism."""

    def setUp(self):
        self.v = _load_verifier()[0]
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="i908."))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_shipped_pack_verify_go(self):
        rc, out, err = _cli("--verify")
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["status"], "V59_WRITEUP_PACK_GO")
        self.assertEqual(rep["findings"], [])
        self.assertEqual(rep["seal"], {"ok": 4, "total": 4})
        self.assertEqual(rep["judge_kit"]["sha256"], self.v.KIT_SHA256)
        self.assertEqual(rep["train_ids"]["hits"], 0)
        if os.path.exists(self.v.TRAIN_CSV):
            self.assertEqual(rep["train_ids"]["ids_checked"], 20588)
            self.assertEqual(rep["train_ids"]["files_scanned"], 5)

    def test_sha256sums_4_of_4(self):
        with open(os.path.join(HERE, "SHA256SUMS"), "rb") as f:
            rows = self.v.parse_sums(f.read())
        self.assertEqual(sorted(rows), list(self.v.SEALED))
        for name, h in rows.items():
            with open(os.path.join(HERE, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h, name)

    def _refused(self, kit_path):
        rc, out, err = _cli("--verify", "--kit", kit_path)
        self.assertEqual(rc, 2)
        self.assertEqual(out, b"")
        self.assertTrue(err.startswith(b"error: "), err)

    def test_tampered_kit_rc2(self):
        with open(self.v.KIT_PATH, "rb") as f:
            data = bytearray(f.read())
        data[100] ^= 1
        p = os.path.join(self.tmp, "v56_judge_kit.py")
        with open(p, "wb") as f:
            f.write(bytes(data))
        self._refused(p)
        with open(p, "wb") as f:
            f.write(bytes(data[:-1]))
        self._refused(p)

    def test_symlink_kit_rc2(self):
        p = os.path.join(self.tmp, "v56_judge_kit.py")
        os.symlink(self.v.KIT_PATH, p)
        self._refused(p)

    def test_fifo_and_missing_kit_rc2(self):
        p = os.path.join(self.tmp, "fifo_kit.py")
        os.mkfifo(p)
        self._refused(p)
        self._refused(os.path.join(self.tmp, "missing_kit.py"))
        self._refused("relative/v56_judge_kit.py")

    def test_exact_copy_of_kit_is_accepted(self):
        p = os.path.join(self.tmp, "v56_judge_kit.py")
        shutil.copyfile(self.v.KIT_PATH, p)
        rc, out, err = _cli("--word-count", "--kit", p)
        self.assertEqual(rc, 0, err)

    def _pack_copy(self):
        d = os.path.join(self.tmp, "pack")
        os.mkdir(d)
        for n in self.v.PACK_FILES:
            shutil.copyfile(os.path.join(HERE, n), os.path.join(d, n))
        return d

    def test_pack_copy_tamper_and_extra_file_fail(self):
        d = self._pack_copy()
        rc, out, _ = _cli("--verify", "--pack-dir", d)
        self.assertEqual(rc, 0)
        with open(os.path.join(d, self.v.WRITEUP), "ab") as f:
            f.write(b"It is already used by 12 shelters.\n")
        with open(os.path.join(d, "extra.txt"), "wb") as f:
            f.write(b"x\n")
        rc, out, _ = _cli("--verify", "--pack-dir", d)
        self.assertEqual(rc, 1)
        codes = {x.split(":", 1)[0] for x in json.loads(out)["findings"]}
        self.assertTrue({"SEAL_MISMATCH", "PACK_FILE_SET", "SHELTER_COUNT"} <= codes, codes)

    def test_pack_dir_symlink_rc2(self):
        p = os.path.join(self.tmp, "packlink")
        os.symlink(HERE, p)
        rc, out, _ = _cli("--verify", "--pack-dir", p)
        self.assertEqual(rc, 2)
        self.assertEqual(out, b"")

    def test_selftest_go(self):
        rc, out, err = _cli("--selftest")
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["status"], "SELFTEST_GO")
        self.assertEqual(rep["passed"], rep["total"])

    def test_cli_two_run_byte_identical(self):
        for mode in ("--verify", "--selftest", "--word-count"):
            a = _cli(mode)
            b = _cli(mode)
            self.assertEqual(a[0], 0, mode)
            self.assertEqual(a, b, mode)


if __name__ == "__main__":
    unittest.main(verbosity=1)
