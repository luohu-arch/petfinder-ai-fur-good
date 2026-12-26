"""Offline tests for scripts/v52_launch_preflight.py and src/launch_guard_io.py (stdlib only, 0 network).

The four surfaces are checked against this checkout (web/v52, WRITEUP_V52.md, the v5.1 notebook, the 27
rollback pins). The sealed Item 458 video kit lives outside the repository, so the tests build a small synthetic
kit with the same layout and point the module's pins at it; the real kit is checked by the CLI run recorded in
the commit message.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v52_launch_preflight.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GIO = _load("t_launch_guard_io", COMP / "src" / "launch_guard_io.py")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
ENV.pop("PYTHONWARNINGS", None)

FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42synthetic-test-mp4" * 64
GOOD_URL = "https://youtu.be/AbCdEfGhIj0"
LAUNCH_COMMIT = "0123456789ab"  # synthetic; the real lineage commits are refused
FALSE_CLAIM = "(bundle unchanged since v5.1 `bb04c28c3c21`; later commits docs only)"
FIXED_CLAIM = "(model bundle `bf84f90a4bc8` unchanged since v5.1 `bb04c28c3c21`)"


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v52pf-"))
        self.pf = _load("t_v52_launch_preflight_%d" % id(self), SCRIPT)
        self.kit = self.tmp / "kit458"
        self.build_kit()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build_kit(self, pin_overrides=None, extra=None):
        pf = self.pf
        sha = _sha(FAKE_MP4)
        pin = {
            "schema": "petfinder-v52-v10-launch-pin/1",
            "mp4": {"sha256": sha, "sha12": sha[:12], "duration_s": 168.433, "bytes": len(FAKE_MP4)},
            "av_gates": {"g%d" % i: True for i in range(10)},
            "readiness": {"machine_gates_pass": True, "youtube_url": None},
            "item446_pin_bump": {"owner_audio_signoff_value": sha[:12]},
            "public_urls_on_closing_card": {"live_v52": pf.LIVE_V52, "live_v51": pf.LIVE_V51,
                                            "source": pf.SOURCE_URL, "cpu_notebook": pf.CPU_NOTEBOOK},
        }
        for k, v in (pin_overrides or {}).items():
            pin[k] = v
        files = {"README.md": b"synthetic kit\n", "launch_pin_v10.json": json.dumps(pin, indent=1).encode(),
                 pf.MP4_REL: FAKE_MP4}
        files.update(extra or {})
        if self.kit.exists():
            shutil.rmtree(self.kit)
        for rel, data in files.items():
            _write(self.kit / rel, data)
        sums = "".join("%s  %s\n" % (_sha(files[r]), r) for r in sorted(files)).encode()
        _write(self.kit / "SHA256SUMS", sums)
        pf.ITEM458_SUMS = _sha(sums)
        pf.ITEM458_ENTRIES = len(files)
        pf.MP4_SHA256 = sha
        pf.MP4_BYTES = len(FAKE_MP4)
        pf.H0_SIGNOFF = sha[:12]

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.pf.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def preflight(self, *extra, root=None, commit=True):
        """Default root: a copy of this checkout (its Writeup line 5 is fixed since Item 473 I-3)."""
        if root is None:
            root = self.fixed_root()
        if commit and "--youtube-url" in extra and "--code-commit" not in extra:
            extra = extra + ("--code-commit", LAUNCH_COMMIT)
        return self.run_main("preflight", "--repo-root", str(root), "--item458-kit", str(self.kit), *extra)

    def fixed_root(self):
        if getattr(self, "_fixed", None) is None:
            self._fixed = self.copy_repo(fixed=True)
        return self._fixed

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT)] + list(args), capture_output=True, text=True,
                           env=ENV, timeout=120)
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, p.stdout, p.stderr

    def copy_repo(self, fixed=True, name="repo"):
        """Copy the surfaces (web/v52 is non-doc code changed since 11b49a27979a, so the I-1 gate applies).

        fixed=False puts the superseded fb9a08d6fccb line 5 ("later commits docs only") back.
        """
        dst = self.tmp / name
        for rel in ([p for p, _, _ in self.pf.V52_PINS] + [p for p, _, _ in self.pf.V51_PINS]):
            _write(dst / "web" / rel, (COMP / "web" / rel).read_bytes())
        for rel in (self.pf.WRITEUP_REL, self.pf.WRITEUP_V51_REL, self.pf.CHECKER_REL, self.pf.NOTEBOOK_REL,
                    self.pf.LAUNCH_CARD_REL):
            _write(dst / rel, (COMP / rel).read_bytes())
        p = dst / self.pf.WRITEUP_REL
        text = p.read_text(encoding="utf-8")
        self.assertEqual(text.count(FIXED_CLAIM), 1)
        if not fixed:
            p.write_bytes(text.replace(FIXED_CLAIM, FALSE_CLAIM).encode("utf-8"))
        return dst


class TestHumanGates(Base):
    def test_pins_command(self):
        code, out, _ = self.run_main("pins")
        self.assertEqual(code, 0)
        rep = json.loads(out)
        self.assertEqual(rep["item457_commit"][:12], "fb9a08d6fccb")
        self.assertEqual(rep["item458_kit_version"], "1.1.0")
        self.assertEqual(len(rep["v52_pins"]), 9)
        self.assertEqual(rep["v51_rollback_pins"], 27)

    def test_real_pins_are_the_task_values(self):
        pf = _load("t_pf_pristine", SCRIPT)
        self.assertEqual(pf.ITEM458_SUMS[:12], "0c757cf55a38")
        self.assertEqual(pf.MP4_SHA256[:12], "ecbeb7cb2e03")
        self.assertEqual(pf.H0_SIGNOFF, "ecbeb7cb2e03")
        self.assertEqual(pf.ITEM429_SUMS[:12], "ace0ea99109b")
        self.assertEqual(pf.ITEM446_SUMS[:12], "c788718c98e1")
        self.assertEqual(pf.BUNDLE_SHA256[:12], "bf84f90a4bc8")

    def test_no_human_gates_exit_5(self):
        code, out, _ = self.preflight()
        rep = json.loads(out)
        self.assertEqual(code, 5, rep)
        self.assertEqual(rep["verdict"], "HOLD_H0_AND_H1")
        self.assertEqual(rep["counts"]["fail"], 0)

    def test_h0_only_exit_4_and_h1_only_exit_3(self):
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF)
        self.assertEqual(code, 4, out)
        code, out, _ = self.preflight("--youtube-url", GOOD_URL)
        self.assertEqual(code, 3, out)

    def test_go_writes_filled_writeup_and_leaves_repo_unchanged(self):
        before = _sha((COMP / self.pf.WRITEUP_REL).read_bytes())
        out_md = self.tmp / "filled.md"
        out_json = self.tmp / "report.json"
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL,
                                      "--filled-writeup-out", str(out_md), "--out", str(out_json))
        self.assertEqual(code, 0, out)
        rep = json.loads(out_json.read_text())
        self.assertEqual(rep["verdict"], "LAUNCH_GO")
        text = out_md.read_text(encoding="utf-8")
        self.assertNotIn("[[PENDING_", text)
        self.assertEqual(text.count(GOOD_URL), 1)
        self.assertIn("commit `%s`" % LAUNCH_COMMIT, text)
        self.assertIn("402-key", text)
        self.assertEqual(_sha((COMP / self.pf.WRITEUP_REL).read_bytes()), before)

    def test_filled_writeup_not_written_on_hold(self):
        out_md = self.tmp / "filled.md"
        code, _, _ = self.preflight("--youtube-url", GOOD_URL, "--filled-writeup-out", str(out_md))
        self.assertEqual(code, 3)
        self.assertFalse(out_md.exists())

    def test_superseded_or_wrong_signoff_exit_3(self):
        for bad in ("707a92c7775b", "ecbeb7cb2e0", self.pf.H0_SIGNOFF.upper(), "yes"):
            code, out, _ = self.preflight("--owner-audio-signoff", bad, "--youtube-url", GOOD_URL)
            self.assertEqual(code, 3, bad)
        _, out, _ = self.preflight("--owner-audio-signoff", "707a92c7775b", "--youtube-url", GOOD_URL)
        self.assertIn("superseded", json.loads(out)["human_gates"]["H0_owner_audio_signoff"]["detail"])

    def test_bad_youtube_urls_exit_4(self):
        bad = ["http://youtu.be/AbCdEfGhIj0", "https://www.youtube.com/watch?v=AbCdEfGhIj0",
               "https://youtu.be/AbCdEfGhIj", "https://youtu.be/AbCdEfGhIj0x", "https://youtu.be/AbCdEfGhIj0/",
               "https://youtu.be/rQQIAKekwXc", "https://youtu.be/Y35bec1mdpA", "https://youtu.be/d-c_Busf5Fs",
               " https://youtu.be/AbCdEfGhIj0"]
        for url in bad:
            code, _, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", url)
            self.assertEqual(code, 4, url)

    def test_machine_gate_failure_wins(self):
        self.build_kit(pin_overrides={"readiness": {"machine_gates_pass": False}})
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
        self.assertEqual(code, 1)
        code, _, _ = self.preflight()
        self.assertEqual(code, 1)


class TestVideoKit(Base):
    def _expect(self, code_want, **kw):
        self.build_kit(**kw)
        code, out, err = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
        self.assertEqual(code, code_want, out + err)
        return out, err

    def test_bool_strictness_in_av_gates(self):
        gates = {"g%d" % i: True for i in range(10)}
        gates["g3"] = 1
        self._expect(1, pin_overrides={"av_gates": gates})

    def test_closing_card_url_mismatch(self):
        urls = {"live_v52": self.pf.LIVE_V51, "live_v51": self.pf.LIVE_V51, "source": self.pf.SOURCE_URL,
                "cpu_notebook": self.pf.CPU_NOTEBOOK}
        self._expect(1, pin_overrides={"public_urls_on_closing_card": urls})

    def test_duration_over_cap(self):
        self._expect(1, pin_overrides={"mp4": {"sha256": _sha(FAKE_MP4), "sha12": _sha(FAKE_MP4)[:12],
                                               "duration_s": 176.0}})

    def test_extra_file_and_modified_entry(self):
        self.build_kit()
        _write(self.kit / "extra.txt", b"x")
        code, _, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
        self.assertEqual(code, 1)
        self.build_kit()
        _write(self.kit / "README.md", b"changed\n")
        code, _, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
        self.assertEqual(code, 1)

    def test_unsafe_kit_trees_exit_2(self):
        for kind in ("empty_dir", "pycache", "pyc", "symlink", "fifo"):
            self.build_kit()
            if kind == "empty_dir":
                (self.kit / "emptydir").mkdir()
            elif kind == "pycache":
                _write(self.kit / "__pycache__" / "x.txt", b"x")
            elif kind == "pyc":
                _write(self.kit / "x.pyc", b"x")
            elif kind == "symlink":
                os.symlink(self.kit / "README.md", self.kit / "link.md")
            else:
                os.mkfifo(self.kit / "pipe")
            code, _, err = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
            self.assertEqual(code, 2, kind)
            self.assertIn("FAIL_CLOSED", err)

    def test_bad_json_in_pin_exit_2(self):
        for blob in (b'{"a": 1, "a": 2}', b'{"a": NaN}', b'{"a": Infinity}', b"[" * 65 + b"]" * 65,
                     b'{"a": 1e309}', b'{"a": ' + b"1" * 4301 + b"}"):
            self.build_kit(extra={"launch_pin_v10.json": blob})
            code, _, err = self.preflight()
            self.assertEqual(code, 2, blob[:20])


class TestSurfaces(Base):
    def test_real_surfaces_pass(self):
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL)
        rep = json.loads(out)
        self.assertEqual(code, 0)
        gates = {r["gate"] for r in rep["rows"]}
        self.assertEqual(gates, {"youtube_video", "pages_v52", "writeup_v52", "kaggle_notebook", "launch_card"})
        # Item 473: the Writeup is byte-pinned again, so every row passes.
        self.assertEqual([r["check"] for r in rep["rows"] if r["status"] != "pass"], [])
        self.assertEqual(rep["counts"]["fail"], 0)

    def test_stale_banner_fails(self):
        root = self.copy_repo(fixed=True, name="r2")
        p = root / "web" / "v52" / "i18n_v52_app.js"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "The earlier version stays live at {path} for rollback",
            "The judged version stays at {path}"), encoding="utf-8")
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL,
                                      root=root)
        self.assertEqual(code, 1)
        failed = {r["check"] for r in json.loads(out)["rows"] if r["status"] == "fail"}
        self.assertIn("no_stale_launch_claims", failed)
        self.assertIn("banner_rollback_wording_3_languages", failed)

    def test_writeup_change_fails(self):
        root = self.copy_repo(fixed=True, name="r2")
        p = root / self.pf.WRITEUP_REL
        p.write_text(p.read_text(encoding="utf-8").replace("/v52/", "/v53/", 1), encoding="utf-8")
        code, out, _ = self.preflight("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL,
                                      root=root)
        self.assertEqual(code, 1)

    def test_rollback_target_drift_fails(self):
        root = self.copy_repo(fixed=True, name="r2")
        with open(root / "web" / "v51" / "index.html", "ab") as f:
            f.write(b" ")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        code, out, _ = self.run_main("rollback", "--repo-root", str(root))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["verdict"], "ROLLBACK_TARGET_DRIFTED")

    def test_rollback_plan_restores_v51(self):
        code, out, _ = self.run_main("rollback", "--repo-root", str(COMP))
        rep = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(rep["restores"], self.pf.LIVE_V51)
        self.assertEqual([s["id"] for s in rep["plan"]], ["R-0", "R-1", "R-2", "R-3", "R-4", "R-5"])
        self.assertNotIn("force", " ".join(s.get("cmd", "").replace("never force-push", "") for s in rep["plan"]))

    def test_kit446_stale_is_warning_unless_publishing(self):
        kit = self.tmp / "kit446"
        _write(kit / "pins.py", 'RC_COMMIT = "%s"\nMP4_SHA256 = "%s"\n' % ("9" * 40, "8" * 64))
        _write(kit / "out" / "petfinder-fur-good-v52-src.zip", b"PK\x05\x06" + b"\x00" * 18)
        sums = "".join("%s  %s\n" % (_sha((kit / r).read_bytes()), r)
                       for r in ("out/petfinder-fur-good-v52-src.zip", "pins.py")).encode()
        _write(kit / "SHA256SUMS", sums)
        self.pf.ITEM446_SUMS = _sha(sums)
        self.pf.ITEM446_ENTRIES = 2
        args = ("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL, "--item446-kit", str(kit))
        code, out, _ = self.preflight(*args)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["counts"]["warn"], 1)  # the superseded kit 446 artefacts
        code, _, _ = self.preflight(*args, "--publish-kit446-v52-artefacts")
        self.assertEqual(code, 1)


class TestScan(Base):
    def setUp(self):
        super().setUp()
        self.train = self.tmp / "train.csv"
        _write(self.train, "Name,RescuerID,PetID\nA,%s,%s\nB,%s,%s\n" % (
            "ab" * 16, "1a2b3c4d5", "cd" * 16, "9f8e7d6c5"))

    def test_clean_and_leaky(self):
        clean = self.tmp / "clean"
        _write(clean / "a.txt", b"nothing here 123\n")
        code, out, _ = self.run_main("scan", "--train-csv", str(self.train), "--path", str(clean))
        self.assertEqual(code, 0, out)
        leaky = self.tmp / "leaky"
        _write(leaky / "a.js", ("x=deadbeef%s01;" % ("ab" * 16)).encode())
        _write(leaky / "b.bin", b"\x00ff9f8e7d6c5ee\x00")
        code, out, _ = self.run_main("scan", "--train-csv", str(self.train), "--path", str(leaky))
        rep = json.loads(out)
        self.assertEqual(code, 1)
        self.assertGreaterEqual(rep["hits"]["rescuer_id"], 1)
        self.assertGreaterEqual(rep["hits"]["pet_id"], 1)

    def test_identity_and_home_path_terms(self):
        leaky = self.tmp / "t"
        _write(leaky / "a.md", ("see " + "/" + "Users" + "/someone and x" + "@" + "example.com\n").encode())
        code, out, _ = self.run_main("scan", "--train-csv", str(self.train), "--path", str(leaky))
        rep = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(rep["hits"]["home_path"], 1)
        self.assertEqual(rep["hits"]["email"], 1)

    def test_identity_terms_whole_words_only(self):
        d = self.tmp / "ident"
        _write(d / "a.js", ("function setUp" + "Work() { return startUp" + "Work; }\n").encode())
        code, _, _ = self.run_main("scan", "--train-csv", str(self.train), "--path", str(d))
        self.assertEqual(code, 0)
        _write(d / "b.md", ("hired on " + "Up" + "work and " + "~" + "/notes\n").encode())
        code, out, _ = self.run_main("scan", "--train-csv", str(self.train), "--path", str(d))
        rep = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual((rep["hits"]["identity_term"], rep["hits"]["home_path"]), (1, 1))

    def test_empty_dir_is_never_clean(self):
        (self.tmp / "empty").mkdir()
        code, _, err = self.run_main("scan", "--train-csv", str(self.train), "--path", str(self.tmp / "empty"))
        self.assertEqual(code, 2)


class TestCli(Base):
    def test_cli_refusals_exit_2_without_traceback(self):
        k = str(self.kit)
        cases = [
            ["preflight", "--repo", str(COMP), "--item458-kit", k],
            ["preflight", "--repo-root", str(COMP), "--repo-root", str(COMP), "--item458-kit", k],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", k, "--bogus"],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", k, "--key-count", "401"],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", k, "--code-commit", "FB9A08D6FCCB"],
            ["preflight", "--repo-root", str(COMP) + "/../x", "--item458-kit", k],
            ["preflight", "--repo-root", str(COMP) + "\u202e", "--item458-kit", k],
            ["preflight", "--repo-root", str(self.tmp / "missing"), "--item458-kit", k],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", str(self.kit / "README.md")],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", k, "--publish-kit446-v52-artefacts",
             "--publish-kit446-v52-artefacts"],
            ["preflight", "--repo-root", str(COMP), "--item458-kit", k, "--youtube-url", "https://youtu.be/a\u200b"],
            ["pins", "--out", str(self.kit / "README.md")],
            ["scan", "--train-csv", str(self.tmp / "nope.csv"), "--path", k],
            ["nope"],
            [],
        ]
        for args in cases:
            code, _, err = self.cli(*args)
            self.assertEqual(code, 2, (args, err))

    def test_cli_pins_and_hold(self):
        code, out, _ = self.cli("pins")
        self.assertEqual(code, 0)
        self.assertIn("fb9a08d6fccb", out)

    def test_atomic_out_refuses_existing_and_symlink(self):
        target = self.tmp / "o.json"
        target.write_text("x")
        with self.assertRaises(GIO.Unsafe):
            GIO.write_new_file(str(target), "y")
        link = self.tmp / "l.json"
        os.symlink(self.tmp / "nowhere", link)
        with self.assertRaises(GIO.Unsafe):
            GIO.write_new_file(str(link), "y")
        self.assertEqual(target.read_text(), "x")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.name.startswith(("o.json.", "l.json."))), [])


class TestDelta1(Base):
    """Dedicated regressions for the Item 464 blind-review findings I-1..I-5 and N-1..N-5."""

    H = property(lambda self: ("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL))

    def failed(self, out):
        return {r["check"] for r in json.loads(out)["rows"] if r["status"] == "fail"}

    # I-1 ---------------------------------------------------------------------------------------------------
    def test_i1_real_checkout_goes_and_false_claim_fails_closed(self):
        out_md = self.tmp / "filled.md"
        code, out, _ = self.preflight(*self.H, "--filled-writeup-out", str(out_md), root=COMP)
        self.assertEqual(code, 0, out)
        self.assertTrue(out_md.exists())
        out_md2 = self.tmp / "filled2.md"
        code, out, _ = self.preflight(*self.H, "--filled-writeup-out", str(out_md2),
                                      root=self.copy_repo(fixed=False, name="unfixed"))
        self.assertEqual(code, 1, out)
        self.assertIn("no_false_docs_only_claim", self.failed(out))
        self.assertNotEqual(json.loads(out)["verdict"], "LAUNCH_GO")
        self.assertFalse(out_md2.exists())

    def test_i1_unfixed_copy_fails_and_fixed_copy_goes(self):
        code, out, _ = self.preflight(*self.H, root=self.copy_repo(fixed=False, name="unfixed"))
        self.assertEqual(code, 1, out)
        self.assertEqual(self.failed(out), {"no_false_docs_only_claim", "writeup_sha256_pinned",
                                            "line5_model_bundle_claim"})
        self.assertIn("superseded fb9a08d6fccb Writeup", out)
        code, out, _ = self.preflight(*self.H)
        self.assertEqual(code, 0, out)
        rows = {r["check"]: r["status"] for r in json.loads(out)["rows"]}
        self.assertEqual(rows["no_false_docs_only_claim"], "pass")
        self.assertEqual(rows["writeup_sha256_pinned"], "pass")

    def test_i1_fullwidth_and_spaced_claims_detected(self):
        for claim in ("later commits are docs only", "ｌａｔｅｒ ｃｏｍｍｉｔｓ ｄｏｃｓ ｏｎｌｙ", "Later  Commits  Doc  Only"):
            rows = self.pf.Rows()
            self.pf.gate_docs_only_claim(rows, str(self.fixed_root()), "x (%s) y" % claim)
            self.assertEqual([r["status"] for r in rows.rows], ["fail"], claim)

    def test_i1_claim_true_when_no_non_doc_file_present(self):
        empty = self.tmp / "docs_only"
        _write(empty / "README.md", b"x\n")
        rows = self.pf.Rows()
        self.pf.gate_docs_only_claim(rows, str(empty), "later commits docs only")
        self.assertEqual([r["status"] for r in rows.rows], ["pass"])

    # I-2 ---------------------------------------------------------------------------------------------------
    def test_i2_rollback_reverts_full_range(self):
        code, out, _ = self.run_main("rollback", "--repo-root", str(COMP))
        self.assertEqual(code, 0)
        r1 = {s["id"]: s for s in json.loads(out)["plan"]}["R-1"]
        self.assertIn("git revert --no-edit 11b49a27979a6cf1efd2c1dba9defa20dfc0e754..HEAD", r1["cmd"])
        self.assertIn("git diff --stat 11b49a27979a6cf1efd2c1dba9defa20dfc0e754 HEAD", r1["verify"])

    # I-3 ---------------------------------------------------------------------------------------------------
    def test_i3_card_notebook_mismatch_fails_agree(self):
        urls = {"live_v52": self.pf.LIVE_V52, "live_v51": self.pf.LIVE_V51, "source": self.pf.SOURCE_URL,
                "cpu_notebook": "https://www.kaggle.com/code/someone/other-notebook"}
        self.build_kit(pin_overrides={"public_urls_on_closing_card": urls})
        code, out, _ = self.preflight(*self.H)
        self.assertEqual(code, 1)
        self.assertIn("writeup_and_video_notebook_agree", self.failed(out))

    def test_i3_second_writeup_notebook_fails_agree(self):
        root = self.copy_repo(fixed=True, name="r3")
        p = root / self.pf.WRITEUP_REL
        lines = p.read_text(encoding="utf-8").split("\n")
        lines[4] += " · https://www.kaggle.com/code/someone/other-notebook"
        p.write_text("\n".join(lines), encoding="utf-8")
        code, out, _ = self.preflight(*self.H, root=root)
        self.assertEqual(code, 1)
        self.assertIn("writeup_and_video_notebook_agree", self.failed(out))

    def _kit446(self, members):
        import zipfile
        kit = self.tmp / "kit446"
        if kit.exists():
            shutil.rmtree(kit)
        _write(kit / "pins.py", 'RC_COMMIT = "%s"\nMP4_SHA256 = "%s"\n' % (self.pf.ITEM457_COMMIT, self.pf.MP4_SHA256))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
        _write(kit / "out" / "petfinder-fur-good-v52-src.zip", buf.getvalue())
        sums = "".join("%s  %s\n" % (_sha((kit / r).read_bytes()), r)
                       for r in ("out/petfinder-fur-good-v52-src.zip", "pins.py")).encode()
        _write(kit / "SHA256SUMS", sums)
        self.pf.ITEM446_SUMS = _sha(sums)
        self.pf.ITEM446_ENTRIES = 2
        return kit

    def test_i3_kit446_missing_or_oversized_member_refused(self):
        member = "competitions/petfinder-ai-fur-good/web/v52/i18n_v52_app.js"
        for members, reason in (({"other.txt": "x"}, "zip lacks"), ({member: "x" * 64}, "larger than")):
            self.pf.MAX_ZIP_MEMBER = 32
            kit = self._kit446(members)
            code, out, _ = self.preflight(*self.H, "--item446-kit", str(kit), "--publish-kit446-v52-artefacts")
            self.assertEqual(code, 1, out)
            self.assertIn(reason, out)

    # I-4 ---------------------------------------------------------------------------------------------------
    def test_i4_tmp_alias_outputs_refused_without_files(self):
        alias = Path(os.path.realpath(self.tmp))
        self.assertNotEqual(str(alias), str(self.tmp))  # mkdtemp lives under a symlinked OS root on macOS
        code, _, err = self.preflight(*self.H, "--out", str(self.tmp / "x.json"),
                                      "--filled-writeup-out", str(alias / "x.json"))
        self.assertEqual(code, 2, err)
        self.assertFalse((self.tmp / "x.json").exists())

    def test_i4_failure_after_filled_write_leaves_no_orphan(self):
        out_md = self.tmp / "filled.md"

        def boom(report, out):
            raise self.pf.Unsafe("simulated report failure")

        self.pf._emit = boom
        code, _, err = self.preflight(*self.H, "--filled-writeup-out", str(out_md))
        self.assertEqual(code, 2, err)
        self.assertFalse(out_md.exists())
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith("filled")], [])

    # I-5 ---------------------------------------------------------------------------------------------------
    def test_i5_scan_folds_fullwidth(self):
        train = self.tmp / "train.csv"
        _write(train, "Name,RescuerID,PetID\nA,%s,%s\n" % ("ab" * 16, "1a2b3c4d5"))
        d = self.tmp / "fw"
        fw = "".join(chr(ord(c) + 0xFEE0) for c in "1a2b3c4d5")
        _write(d / "a.md", ("id " + fw + " and hired on " + "".join(chr(ord(c) + 0xFEE0) for c in "Up" + "work")
                            + "\n").encode())
        code, out, _ = self.run_main("scan", "--train-csv", str(train), "--path", str(d))
        rep = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual((rep["hits"]["pet_id"], rep["hits"]["identity_term"]), (1, 1))

    # N-1 / N-4 ---------------------------------------------------------------------------------------------
    def test_n4_go_requires_code_commit(self):
        code, out, _ = self.preflight(*self.H, commit=False)
        self.assertEqual(code, 1, out)
        self.assertIn("code_commit_given", self.failed(out))


OLD_BANNERS = ('"v52.preview_banner": "Preview build: the judged version stays at {path}"',
               '"v52.preview_banner": "Binaan pratonton: versi yang dinilai kekal di {path}"',
               '"v52.preview_banner": "\u9884\u89c8\u7248\u672c\uff1a\u53c2\u8bc4\u7248\u672c\u4ecd\u4f4d\u4e8e {path}"')


class TestItem473(Base):
    """Item 473 I-1..I-4: successor pins, one Writeup line, the staging zip and the single notebook."""

    H = property(lambda self: ("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL))

    def failed(self, out):
        return {r["check"] for r in json.loads(out)["rows"] if r["status"] == "fail"}

    # I-3 ---------------------------------------------------------------------------------------------------
    def test_i3_line5_fixed_pinned_and_checker_passes_both_modes(self):
        raw = (COMP / self.pf.WRITEUP_REL).read_bytes()
        self.assertEqual(_sha(raw), self.pf.WRITEUP_SHA256)
        lines = raw.decode("utf-8").split("\n")
        self.assertIn(FIXED_CLAIM, lines[4])
        self.assertNotIn("docs only", raw.decode("utf-8"))
        checker = self.pf.load_checker(str(COMP))
        self.assertIsNotNone(checker)
        rep = checker.evaluate(raw.decode("utf-8"), launched=False)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["words"], self.pf.WRITEUP_WORDS)
        self.assertLessEqual(rep["words"], 1500)
        filled = self.pf.fill_writeup(raw.decode("utf-8"), LAUNCH_COMMIT, self.pf.KEY_COUNT, GOOD_URL)
        self.assertTrue(checker.evaluate(filled, launched=True)["ok"])

    def test_i3_other_writeup_bytes_fail(self):
        root = self.copy_repo(name="w")
        p = root / self.pf.WRITEUP_REL
        p.write_bytes(p.read_bytes() + b"\n")
        code, out, _ = self.preflight(*self.H, root=root)
        self.assertEqual(code, 1)
        self.assertEqual(self.failed(out), {"writeup_sha256_pinned"})

    # I-1 ---------------------------------------------------------------------------------------------------
    def test_i1_successor_pins(self):
        pf = _load("t_pf_pristine_473", SCRIPT)
        pins = {name: (old[:12], new[:12]) for name, old, new in pf.SUCCESSOR_PINS}
        self.assertEqual(pins, {"rc_commit": ("98bddabe2d60", "fb9a08d6fccb"),
                                "mp4_sha256": ("707a92c7775b", "ecbeb7cb2e03"),
                                "owner_audio_signoff": ("707a92c7775b", "ecbeb7cb2e03"),
                                "video_kit_sha256sums": ("ace0ea99109b", "0c757cf55a38"),
                                "writeup_sha256": ("e9031e4d5e4d", "97dedcfb770a")})
        self.assertEqual(pf.ITEM458_SUMS, "0c757cf55a383068255b6ace50345f6613a9a3687818d8db95da1fc5d25c7339")
        self.assertEqual([c[:12] for c in pf.RC_LINEAGE], ["fb9a08d6fccb", "7c36f0e1dc9c", "f77461eeaa53"])
        code, out, _ = self.run_main("pins")
        rep = json.loads(out)
        self.assertEqual(rep["successor_pins"]["rc_commit"]["current"], pf.ITEM457_COMMIT)
        self.assertEqual(rep["canonical_notebook"], pf.CPU_NOTEBOOK)
        self.assertEqual(rep["stage_zip"]["sha256"], pf.STAGE_ZIP_SHA256)

    def test_i1_no_human_gates_hold_5_and_go_0(self):
        code, out, _ = self.preflight(root=COMP)
        self.assertEqual((code, json.loads(out)["verdict"]), (5, "HOLD_H0_AND_H1"))
        self.assertEqual(json.loads(out)["counts"]["fail"], 0)
        code, out, _ = self.preflight(*self.H, root=COMP)
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "LAUNCH_GO"))

    def test_i1_lineage_and_superseded_commits_refused_as_fill(self):
        for full in self.pf.NON_LAUNCH_COMMITS:
            for commit in (full[:12], full):
                code, out, _ = self.preflight(*self.H, "--code-commit", commit)
                self.assertEqual(code, 1, commit)
                self.assertEqual(self.failed(out), {"code_commit_is_launch_commit"}, commit)

    def test_i1_launch_card_must_match_pins(self):
        root = self.copy_repo(name="c1")
        card = root / self.pf.LAUNCH_CARD_REL
        text = card.read_text(encoding="utf-8")
        card.write_text(text.replace("`0c757cf55a38`", "`0c757cf55a39`"), encoding="utf-8")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        self.assertIn("names_current_successor_pins", self.failed(out))
        card.write_text(text + "\nRelease candidate `98bddabe2d60` is the one to push.\n", encoding="utf-8")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        # Item 476 I-1: the card is byte-pinned as well, so every edit also fails the pin row.
        self.assertEqual(self.failed(out), {"superseded_values_marked", "launch_card_sha256_pinned"})
        card.write_text(text.replace("default-off", "default off"), encoding="utf-8")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(self.failed(out), {"v53_default_off", "launch_card_sha256_pinned"})

    # I-2 ---------------------------------------------------------------------------------------------------
    def test_i2_stage_real_checkout_is_pinned_and_clean(self):
        z = self.tmp / "stage.zip"
        code, out, _ = self.run_main("stage", "--repo-root", str(COMP), "--out-zip", str(z))
        rep = json.loads(out)
        self.assertEqual((code, rep["verdict"]), (0, "STAGE_READY"), out)
        blob = z.read_bytes()
        self.assertEqual(_sha(blob), self.pf.STAGE_ZIP_SHA256)
        self.assertEqual(rep["zip"]["sha256"], _sha(blob))
        self.assertNotEqual(_sha(blob), self.pf.ITEM446_ZIP_SHA256)
        import zipfile
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            names = zf.namelist()
            i18n = zf.read(self.pf.STAGE_PREFIX + "web/v52/i18n_v52_app.js").decode("utf-8")
            self.assertEqual({i.date_time for i in zf.infolist()}, {self.pf.STAGE_DATE})
        self.assertEqual(len(names), 12)
        self.assertFalse([n for n in names if "v53" in n])
        self.assertIn(self.pf.STAGE_PREFIX + self.pf.NOTEBOOK_REL, names)
        for old in OLD_BANNERS:
            self.assertNotIn(old, i18n)
        self.assertEqual(len(self.pf.BANNER_KEY_RE.findall(i18n)), 3)
        z2 = self.tmp / "stage2.zip"
        self.assertEqual(self.run_main("stage", "--repo-root", str(COMP), "--out-zip", str(z2))[0], 0)
        self.assertEqual(z2.read_bytes(), blob)

    def test_i2_old_banner_fails_wording_and_stage_refuses(self):
        rows = self.pf.Rows()
        texts = {"v52/i18n_v52_app.js": "\n".join(OLD_BANNERS) + "\n"}
        self.pf.wording_rows(rows, "t", texts)
        bad = {r["check"] for r in rows.rows if r["status"] == "fail"}
        self.assertIn("no_visible_preview_wording", bad)
        self.assertIn("no_stale_launch_claims", bad)
        # A banner that only says "preview" (no stale phrase) is still caught.
        rows = self.pf.Rows()
        self.pf.wording_rows(rows, "t", {"v52/i18n_v52_app.js": "\n".join(
            '    "v52.preview_banner": "Preview: older copy at {path} for rollback %s",' % w
            for w in ("pemulihan", "\u56de\u9000", "x")) + "\n"})
        self.assertEqual([r["check"] for r in rows.rows if r["status"] == "fail"], ["no_visible_preview_wording"])
        root = self.copy_repo(name="s1")
        p = root / "web" / "v52" / "i18n_v52_app.js"
        text = p.read_text(encoding="utf-8")
        for new, old in zip(self.pf.BANNER_KEY_RE.findall(text), OLD_BANNERS):
            text = text.replace('"v52.preview_banner": "%s"' % new, old)
        p.write_text(text, encoding="utf-8")
        z = self.tmp / "bad.zip"
        code, out, _ = self.run_main("stage", "--repo-root", str(root), "--out-zip", str(z))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["verdict"], "STAGE_REFUSED")
        self.assertFalse(z.exists())
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        self.assertIn("no_visible_preview_wording", self.failed(out))

    def test_i2_html_ids_and_keys_are_not_visible_wording(self):
        self.assertEqual(self.pf.visible_preview_hits("v52/index.html",
                                                      '<span id="preview-badge" class="badge warn"></span>'), [])
        self.assertEqual(self.pf.visible_preview_hits("v52/index.html", "<p>Preview</p>"), ["v52/index.html:Preview"])

    def test_i2_stage_outputs_fail_closed(self):
        z = self.tmp / "x.zip"
        z.write_bytes(b"keep")
        code, _, err = self.run_main("stage", "--repo-root", str(COMP), "--out-zip", str(z))
        self.assertEqual(code, 2, err)
        self.assertEqual(z.read_bytes(), b"keep")
        alias = Path(os.path.realpath(self.tmp))
        code, _, err = self.run_main("stage", "--repo-root", str(COMP), "--out-zip", str(self.tmp / "y.zip"),
                                     "--out", str(alias / "y.zip"))
        self.assertEqual(code, 2, err)
        self.assertFalse((self.tmp / "y.zip").exists())
        code, _, err = self.run_main("stage", "--repo-root", str(COMP))
        self.assertEqual(code, 2)
        code, _, err = self.cli("stage", "--repo-root", str(COMP), "--out-z", str(self.tmp / "z.zip"))
        self.assertEqual(code, 2)

    def test_i2_failure_after_zip_write_leaves_no_orphan(self):
        def boom(report, out):
            raise self.pf.Unsafe("simulated report failure")

        self.pf._emit = boom
        z = self.tmp / "o.zip"
        code, _, err = self.run_main("stage", "--repo-root", str(COMP), "--out-zip", str(z))
        self.assertEqual(code, 2, err)
        self.assertFalse(z.exists())

    # I-4 ---------------------------------------------------------------------------------------------------
    def test_i4_single_canonical_notebook(self):
        code, out, _ = self.preflight(root=COMP)
        rows = {r["check"]: r["status"] for r in json.loads(out)["rows"]}
        for check in ("single_canonical_notebook:writeup", "single_canonical_notebook:launch_card",
                      "writeup_names_no_v52_kaggle_artefact", "writeup_and_video_notebook_agree"):
            self.assertEqual(rows[check], "pass", check)
        root = self.copy_repo(name="n1")
        card = root / self.pf.LAUNCH_CARD_REL
        card.write_text(card.read_text(encoding="utf-8")
                        + "\nAlso https://www.kaggle.com/code/kaee0088/petfinder-v52-cpu-repro\n", encoding="utf-8")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        self.assertEqual(self.failed(out), {"single_canonical_notebook:launch_card", "launch_card_sha256_pinned",
                                            "launch_card_names_no_v52_kaggle_artefact"})

    def test_i4_writeup_naming_a_v52_kaggle_artefact_fails(self):
        root = self.copy_repo(name="n2")
        p = root / self.pf.WRITEUP_REL
        text = p.read_text(encoding="utf-8")
        p.write_text(text.replace("## 1. Problem", "Dataset petfinder-fur-good-v52-src.\n\n## 1. Problem", 1),
                     encoding="utf-8")
        code, out, _ = self.preflight(root=root)
        self.assertEqual(code, 1)
        self.assertIn("writeup_names_no_v52_kaggle_artefact", self.failed(out))

    def test_i4_rollback_and_launch_order_name_one_notebook(self):
        code, out, _ = self.run_main("rollback", "--repo-root", str(COMP))
        r4 = {s["id"]: s for s in json.loads(out)["plan"]}["R-4"]
        self.assertIn("one canonical notebook", r4["do"])
        code, out, _ = self.preflight(root=COMP)
        order = json.loads(out)["launch_order"]
        self.assertTrue(any(s.startswith("L-5") and self.pf.CPU_NOTEBOOK in s for s in order))


#: Item 476 I-1: the Round-0 bypass lines (each one exited 0 LAUNCH_GO before the fix).
KAGGLE_BYPASSES = (
    "http://www.kaggle.com/code/kaee0088/petfinder-v52-cpu-repro",
    "https://kaggle.com/code/kaee0088/petfinder-v52-cpu-repro",
    "HTTPS://WWW.KAGGLE.COM/CODE/kaee0088/petfinder-v52-cpu-repro",
    "https://www.kaggle.com/datasets/kaee0088/petfinder-fur-good-v52-src",
    "See petfinder-v52-cpu-repro and petfinder-fur-good-v52-src",
    "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro?scriptVersionId=999",
    "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro/edit",
    "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro/",
    # Variants beyond the report: http:// on the canonical slug, apex host, fragment, fullwidth, bare host.
    "http://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
    "https://kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
    "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro#cell-3",
    "https://www.kaggle.com/code/kaee0088/\uff50etfinder-v51-cpu-repro2",
    "kaggle.com/kaee0088",
    "https://www.kaggle.com/datasets/kaee0088/petfinder-fur-good-v51-src",
    "www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
    "ftp://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
    "https://other.www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
    "https://www.kaggle.com/code/kaee0088/petfinder%2Dv51%2Dcpu%2Drepro%2Fedit",
)
SLUG_VARIANTS = ("PETFINDER-V52-CPU-REPRO", "Petfinder-v52-cpu-repro", "petfinder%2Dv52%2Dcpu%2Drepro",
                 "\uff50etfinder-v52-cpu-repro", "petfinder\u2011v52\u2011cpu\u2011repro",
                 "petfinder-v52\u200b-cpu-repro", "petfinder_v52_cpu_repro", "petfinder v52 cpu repro",
                 "petfinder%252Dv52%252Dcpu%252Drepro", "PETFINDER-FUR-GOOD-V52-SRC", "petfinder%2dfur-good-v52-src")


class TestItem476(Base):
    """Item 476 Round-0 I-1, I-2 and N-1..N-5: fail-closed hardening of the launch-card and Writeup checks."""

    H = property(lambda self: ("--owner-audio-signoff", self.pf.H0_SIGNOFF, "--youtube-url", GOOD_URL))

    def failed(self, out):
        return {r["check"] for r in json.loads(out)["rows"] if r["status"] == "fail"}

    def card_root(self, extra, name):
        """A copy whose card has ``extra`` appended and whose card pin is moved to the new bytes, so only the
        semantic checks can refuse it (the byte pin alone would already fail closed)."""
        root = self.copy_repo(name=name)
        card = root / self.pf.LAUNCH_CARD_REL
        data = card.read_bytes() + ("\n" + extra + "\n").encode("utf-8")
        card.write_bytes(data)
        self.pf.LAUNCH_CARD_SHA256 = _sha(data)
        return root

    # I-1 ---------------------------------------------------------------------------------------------------
    def test_i1_real_card_pinned_and_go(self):
        self.assertEqual(_sha((COMP / self.pf.LAUNCH_CARD_REL).read_bytes()), self.pf.LAUNCH_CARD_SHA256)
        code, out, _ = self.preflight(*self.H, root=COMP)
        rows = {r["check"]: r["status"] for r in json.loads(out)["rows"]}
        self.assertEqual(code, 0, out)
        for check in ("launch_card_sha256_pinned", "launch_card_names_no_v52_kaggle_artefact",
                      "single_canonical_notebook:launch_card", "single_canonical_notebook:writeup"):
            self.assertEqual(rows[check], "pass", check)

    def test_i1_any_card_edit_fails_the_pin(self):
        root = self.copy_repo(name="cp")
        card = root / self.pf.LAUNCH_CARD_REL
        card.write_bytes(card.read_bytes() + b"\n")
        code, out, _ = self.preflight(*self.H, root=root)
        self.assertEqual((code, self.failed(out)), (1, {"launch_card_sha256_pinned"}))

    def test_i1_card_kaggle_bypasses_fail_closed(self):
        want = {"single_canonical_notebook:launch_card", "launch_card_names_no_v52_kaggle_artefact"}
        for i, line in enumerate(KAGGLE_BYPASSES):
            root = self.card_root(line, "k%d" % i)
            code, out, _ = self.preflight(*self.H, root=root)
            self.assertEqual(code, 1, line)
            got = self.failed(out)
            self.assertTrue(got and got <= want, (line, got))

    def test_i1_writeup_kaggle_bypasses_fail_closed(self):
        want = {"single_canonical_notebook:writeup", "writeup_names_no_v52_kaggle_artefact"}
        for i, line in enumerate(KAGGLE_BYPASSES[:6] + KAGGLE_BYPASSES[9:11]):
            root = self.copy_repo(name="w%d" % i)
            p = root / self.pf.WRITEUP_REL
            data = p.read_bytes() + ("\n" + line + "\n").encode("utf-8")
            p.write_bytes(data)
            self.pf.WRITEUP_SHA256 = _sha(data)
            code, out, _ = self.preflight(*self.H, root=root)
            self.assertEqual(code, 1, line)
            self.assertTrue(self.failed(out) & want, (line, self.failed(out)))

    def test_i1_kaggle_refs_and_slug_folding(self):
        cpu = self.pf.CPU_NOTEBOOK
        for line in KAGGLE_BYPASSES:
            refs = self.pf.kaggle_refs(line)
            self.assertTrue(self.pf.v52_kaggle_slug_hits(line) or (refs and set(refs) != {cpu}), line)
        for s in SLUG_VARIANTS:
            self.assertTrue(self.pf.v52_kaggle_slug_hits("See " + s + " now."), s)
        for ok in (cpu, "(" + cpu + ")", cpu + ".", "<" + cpu + ">", "`" + cpu + "`", cpu + ",", "*" + cpu + "*"):
            self.assertEqual(self.pf.kaggle_refs(ok), [cpu], ok)
        self.assertEqual(self.pf.v52_kaggle_slug_hits("petfinder-v51-cpu-repro petfinder-fur-good-v51-src"), [])

    def test_i1_folded_checks_linear_on_72kib(self):
        import time
        n = 72 * 1024
        for unit in ("a" * 62 + ".", "kaggle.com/", "x" * 99 + "kaggle.com", "%2D%25%", "\u200b\u2011",
                     "https://www.kaggle.com/code/kaee0088/petfinder-v52-cpu-repro "):
            text = (unit * (n // len(unit) + 1))[:n]
            for fn in (self.pf.kaggle_refs, self.pf.v52_kaggle_slug_hits, self.pf.fold_text):
                t = time.perf_counter()
                fn(text)
                self.assertLess((time.perf_counter() - t) * 1000, 40.0, (fn.__name__, unit[:12]))

    # I-2 ---------------------------------------------------------------------------------------------------
    def card_rows(self, extra):
        text = (COMP / self.pf.LAUNCH_CARD_REL).read_text(encoding="utf-8") + "\n" + extra + "\n"
        rows = self.pf.Rows()
        self.pf.gate_launch_card(rows, text)
        return {r["check"]: r for r in rows.rows if r["status"] == "fail" and r["check"] != "launch_card_sha256_pinned"}

    def test_i2_real_card_marks_every_superseded_value(self):
        rows = self.pf.Rows()
        self.pf.gate_launch_card(rows, (COMP / self.pf.LAUNCH_CARD_REL).read_text(encoding="utf-8"))
        self.assertEqual([r for r in rows.rows if r["status"] != "pass"], [])
        names = {n for n, _ in self.pf.SUPERSEDED_VALUES}
        self.assertIn("item446_zip_sha256", names)
        self.assertIn("item446_notebook_sha256", names)
        self.assertEqual(dict(self.pf.SUPERSEDED_VALUES)["item446_zip_sha256"], "7e57a97d8253")
        self.assertEqual(dict(self.pf.SUPERSEDED_VALUES)["item446_notebook_sha256"], "561f769fc565")

    def test_i2_unmarked_superseded_values_fail(self):
        cases = {
            "Release candidate 98BDDABE2D60 is active.": "rc_commit",
            "Ship zip 7e57a97d8253 and notebook 561f769fc565.": "item446_zip_sha256",
            "Ship notebook 561F769FC565.": "item446_notebook_sha256",
            "Release candidate %s ships." % "".join(chr(ord(c) + 0xFEE0) for c in "98bddabe2d60"): "rc_commit",
            "Writeup E9031E4D5E4D (not superseded) is current.": "writeup_sha256",
            "Video kit ace0ea99109b is the one to use.": "video_kit_sha256sums",
            "MP4 707a92c7775b ships; the superseded one is gone.": "mp4_sha256",
        }
        for line, name in cases.items():
            bad = self.card_rows(line)
            self.assertEqual(set(bad), {"superseded_values_marked"}, line)
            self.assertIn(name, bad["superseded_values_marked"]["detail"], line)
        self.assertEqual(self.card_rows("An old zip (superseded: `7E57A97D8253`) is not shipped."), {})

    def test_i2_v53_default_on_contradiction_fails(self):
        for line in ("v5.3 is default-on for this launch.", "The v5.3 card is on by default.",
                     "v5.3 ships Default On.", "v5.3 is enabled by default.", "v5.3 default\u2011on"):
            self.assertEqual(set(self.card_rows(line)), {"v53_default_off"}, line)
        self.assertEqual(self.card_rows("v5.3 is default-only-for-tests? no: it stays default-off."), {})

    def test_i2_end_to_end_bypasses_exit_1(self):
        for i, line in enumerate(("Release candidate 98BDDABE2D60 is active.",
                                  "Ship zip 7e57a97d8253 and notebook 561f769fc565.")):
            code, out, _ = self.preflight(*self.H, root=self.card_root(line, "s%d" % i))
            self.assertEqual((code, self.failed(out)), (1, {"superseded_values_marked"}), line)

    # N-1 ---------------------------------------------------------------------------------------------------
    def test_n1_trailing_separator_out_zip_refused(self):
        for p in (str(self.tmp / "new_trailing_dir") + "/", str(self.tmp / "nd2") + "/.",
                  str(self.tmp / "nd3") + "\\"):
            code, out, err = self.run_main("stage", "--repo-root", str(COMP), "--out-zip", p)
            self.assertEqual(code, 2, p)
            self.assertIn("directory syntax", err)
        self.assertEqual(sorted(x.name for x in self.tmp.iterdir()), ["kit458"])
        for p in ("a/", "a/.", "/tmp/x/", "x\\"):
            with self.assertRaises(GIO.Unsafe, msg=p):
                GIO.canonical_output(p)

    # N-2 ---------------------------------------------------------------------------------------------------
    def test_n2_docs_only_variants_fail(self):
        root = str(self.fixed_root())
        for claim in ("later commits docs-only", "later commits documentation only", "later commits were docs only",
                      "later     commits     docs     only", "later\u200bcommits docs only",
                      "Later commits have been docs only", "later commit doc only", "later commits docs\u2011only",
                      "later commits is documentation-only", "later%20commits%20docs%20only"):
            rows = self.pf.Rows()
            self.pf.gate_docs_only_claim(rows, root, claim)
            self.assertEqual(rows.rows[0]["status"], "fail", claim)
        for fine in ("later commits changed the app", "docs only later"):
            rows = self.pf.Rows()
            self.pf.gate_docs_only_claim(rows, root, fine)
            self.assertEqual(rows.rows[0]["status"], "pass", fine)

    # N-3 ---------------------------------------------------------------------------------------------------
    def test_n3_forbidden_commit_fails_fast_without_h1(self):
        for extra in ((), ("--owner-audio-signoff", self.pf.H0_SIGNOFF)):
            code, out, _ = self.preflight(*extra, "--code-commit", "fb9a08d6fccb")
            self.assertEqual((code, json.loads(out)["verdict"]), (1, "NO_GO_MACHINE_GATE"), extra)
            self.assertEqual(self.failed(out), {"code_commit_is_launch_commit"})
        code, out, _ = self.preflight("--code-commit", LAUNCH_COMMIT)
        self.assertEqual(code, 5)
        rows = {r["check"]: r["status"] for r in json.loads(out)["rows"]}
        self.assertEqual(rows["code_commit_is_launch_commit"], "pass")
        code, out, _ = self.preflight(*self.H)
        self.assertEqual(code, 0)
        checks = [r["check"] for r in json.loads(out)["rows"]]
        self.assertEqual(checks.count("code_commit_is_launch_commit"), 1)

    # N-4 ---------------------------------------------------------------------------------------------------
    def test_n4_visible_attribute_preview_caught(self):
        f = self.pf.visible_preview_hits
        for html in ('<button aria-label="Preview"></button>', "<abbr title='Preview'>x</abbr>",
                     '<input placeholder = "Pratonton">', '<img alt="\u9884\u89c8">', '<meta content="preview">',
                     '<input value="PREVIEW">'):
            self.assertTrue(f("v52/index.html", html), html)
        for html in ('<span id="preview-badge" class="badge preview"></span>', '<a data-title="preview">x</a>',
                     '<a href="#preview">x</a>'):
            self.assertEqual(f("v52/index.html", html), [], html)
        texts = {rel: (COMP / "web" / rel).read_text(encoding="utf-8") for rel in self.pf.WORDING_FILES}
        self.assertEqual([h for rel, t in texts.items() for h in f(rel, t)], [])

    # N-5 ---------------------------------------------------------------------------------------------------
    def test_n5_twelve_char_prefix_collisions_refused(self):
        for full in self.pf.NON_LAUNCH_COMMITS:
            other = "0" if full[12] != "0" else "1"
            for commit in (full[:12] + other, full[:12] + other * 28):
                self.assertTrue(self.pf.non_launch_hits(commit), commit)
                code, out, _ = self.preflight(*self.H, "--code-commit", commit)
                self.assertEqual((code, self.failed(out)), (1, {"code_commit_is_launch_commit"}), commit)
        self.assertEqual(self.pf.non_launch_hits(LAUNCH_COMMIT), [])
        self.assertEqual(self.pf.non_launch_hits("fb9a08d6fcc0"), [])


class TestGuardIO(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gio-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_loads_strict(self):
        self.assertEqual(GIO.loads_strict('{"a": [1, 2.5, "x"]}'), {"a": [1, 2.5, "x"]})
        self.assertEqual(GIO.loads_strict("\ufeff[1]"), [1])
        GIO.loads_strict("[" * 64 + "]" * 64)
        bad = ['{"a":1,"a":2}', "[NaN]", "[Infinity]", "[-Infinity]", "[1e309]", "[1e-400]",
               "[" + "1" * 4301 + "]", "[" * 65 + "]" * 65, "[" * 5000, '{"a\u202e": 1}', '["\x7f"]',
               '["\\u0000"]', '["\\ud800"]', "", "[1,]"]
        for b in bad:
            with self.assertRaises(GIO.Unsafe, msg=b[:20]):
                GIO.loads_strict(b)
        with self.assertRaises(GIO.Unsafe):
            GIO.loads_strict(b"[1]")
        self.assertEqual(GIO.loads_strict('["a\\nb"]', allow_text_whitespace=True), ["a\nb"])
        with self.assertRaises(GIO.Unsafe):
            GIO.loads_strict('{"a\\nb": 1}', allow_text_whitespace=True)
        GIO.loads_strict("[" + "1" * 4300 + "]")
        self.assertTrue(GIO.is_number(1.5) and not GIO.is_number(True) and not GIO.is_int(False))

    def test_depth_same_on_every_python(self):
        for depth in (65, 1000, 100000):
            with self.assertRaises(GIO.Unsafe) as cm:
                GIO.loads_strict("[" * depth + "]" * depth)
            self.assertIn("deeper than 64", str(cm.exception))

    def test_check_path(self):
        for bad in (b"/tmp/x", "", "a\x00b", "a/../b", "..", "a\u0085b", "a\u202eb", "a\u200bb", "a\ud800b",
                    "a\ue000b", "a\u0378b", "a\u2028b", "a\u2029b", "a\x1bb"):
            with self.assertRaises(GIO.Unsafe, msg=repr(bad)):
                GIO.check_path(bad)
        real = self.tmp / "real"
        real.mkdir()
        os.symlink(real, self.tmp / "ln")
        with self.assertRaises(GIO.Unsafe):
            GIO.check_path(str(self.tmp / "ln" / "x"))
        with self.assertRaises(GIO.Unsafe):
            GIO.check_dir(str(self.tmp / "ln"))
        if os.path.islink("/tmp"):
            self.assertEqual(GIO.check_dir("/tmp"), "/private/tmp")

    def test_read_bytes_refusals(self):
        f = self.tmp / "f"
        f.write_bytes(b"abc")
        self.assertEqual(GIO.read_bytes(str(f)), b"abc")
        os.symlink(f, self.tmp / "lf")
        os.mkfifo(self.tmp / "fifo")
        for p in ("lf", "fifo", "missing"):
            with self.assertRaises(GIO.Unsafe):
                GIO.read_bytes(str(self.tmp / p))
        with self.assertRaises(GIO.Unsafe):
            GIO.read_bytes(str(f), max_bytes=2)
        (self.tmp / "bad.txt").write_bytes(b"\xff\xfe")
        with self.assertRaises(GIO.Unsafe):
            GIO.read_text(str(self.tmp / "bad.txt"))

    def test_parse_sums(self):
        ok = GIO.parse_sums("%s  a/b.txt\n" % ("0" * 64))
        self.assertEqual(list(ok), ["a/b.txt"])
        for bad in ("", "x  y\n", "%s  ../x\n" % ("0" * 64), "%s  /x\n" % ("0" * 64),
                    "%s  a\n%s  a\n" % ("0" * 64, "1" * 64), "%s  a\u202e\n" % ("0" * 64)):
            with self.assertRaises(GIO.Unsafe, msg=bad[:10]):
                GIO.parse_sums(bad)

    def test_n1_parse_sums_rejects_odd_paths(self):
        z = "0" * 64
        for rel in ("a\\b", "./a", "a//b", "a/./b", "a/", "SHA256SUMS", "x/../y"):
            with self.assertRaises(GIO.Unsafe, msg=rel):
                GIO.parse_sums("%s  %s\n" % (z, rel))

    def test_i4_canonical_output_folds_aliases(self):
        real = os.path.realpath(self.tmp)
        self.assertEqual(GIO.canonical_output(str(self.tmp / "o.json")), os.path.join(real, "o.json"))
        self.assertEqual(GIO.canonical_output(os.path.join(real, "o.json")), os.path.join(real, "o.json"))
        with self.assertRaises(GIO.Unsafe):
            GIO.canonical_output("/")


if __name__ == "__main__":
    unittest.main()
