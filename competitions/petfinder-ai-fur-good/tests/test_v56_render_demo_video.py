"""Offline tests for scripts/v56_render_demo_video.py (stdlib unittest only, 0 network, 0 subprocess).

Sockets and process spawning are blocked for the whole module, so only the pure parts run: the 13-shot plan and its
storyboard pins, honesty labels, timing-claim scan, captions, frame timeline, train-ID and leak scans, ffmpeg filter
guards, path guards, Kokoro preflight, probe checks, the ReDoS bench and the command line refusals. Nothing is
written into the checkout; scratch files live in a private temp dir removed after each test.
"""

import ast
import contextlib
import importlib.util
import io
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v56_render_demo_video.py"
RUNBOOK = COMP / "docs" / "v56_demo_video_runbook.md"


def _load():
    spec = importlib.util.spec_from_file_location("v56_render_demo_video_ut", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load()
R = M.R
_PATCHES = []


def _blocked(*a, **kw):
    raise RuntimeError("network and subprocess are blocked in these tests")


def setUpModule():
    for target in ("socket.socket", "socket.create_connection", "subprocess.run", "subprocess.Popen"):
        p = mock.patch(target, _blocked)
        p.start()
        _PATCHES.append(p)


def tearDownModule():
    for p in _PATCHES:
        p.stop()


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = M.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="i709.ut.", dir=M.tmp_root()))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = M.build_plan()

    def test_plan_is_sound(self):
        self.assertEqual(M.validate_plan(self.plan), [])
        self.assertEqual(len(self.plan["slots"]), 13)
        self.assertEqual(self.plan["slots"][-1]["end_ms"], M.TOTAL_MS)
        self.assertLessEqual(M.TOTAL_MS, M.HARD_CAP_MS)
        self.assertEqual(M.HARD_CAP_MS, 175000)

    def test_storyboard_pins(self):
        text = M.script_text(self.plan)
        for pin in ("v5.1 -> v5.6", "First load 42,704 B / cap 65,536 B", "connect-src 'none'",
                    "petfinder-v56-offline.zip", "103,183 B, 9 entries", "sha256sum -c SHA256SUMS", "8/8 OK",
                    "42522554dc85", "[recorded demo; real-phone check NOT_YET_RUN]", "bf84f90a4bc8",
                    "SIM-0001..SIM-0012 [simulated]", "Make poster", "Prefilled from SIM-0003 [simulated]",
                    "Photo stays on the device", "Download poster (PNG)", "3 required actions", "EN | BM | ZH",
                    "BM/ZH: NEEDS_NATIVE_REVIEW", "UNMEASURED_PENDING_PILOT", M.LIVE_URL,
                    "Kokoro-82M, Apache-2.0"):
            self.assertIn(pin, text)
        self.assertEqual([s["id"] for s in self.plan["slots"]], ["S%02d" % i for i in range(1, 14)])

    def test_labels_on_every_surface(self):
        for surface in (M.script_text(self.plan), M.cue_text(self.plan), self.plan["srt"],
                        M.all_slides_text(self.plan)):
            for lab in M.LABELS:
                self.assertIn(lab, surface)
        pres = M.label_presence(self.plan, json.dumps({"honesty_labels": list(M.LABELS)}))
        self.assertTrue(all(all(v.values()) for v in pres.values()))
        pres = M.label_presence(self.plan, "{}")
        self.assertFalse(any(v["qa"] for v in pres.values()))

    def test_spoken_forms_are_digit_free(self):
        for s in self.plan["slots"]:
            spoken = R.spoken_text(s["narration"])
            self.assertTrue(spoken.isascii())
            self.assertFalse(any(c.isdigit() for c in spoken), s["id"])
            self.assertNotIn("_", spoken)

    def test_cues(self):
        prev = 0
        for a, b, lines, _ in self.plan["cues"]:
            self.assertEqual(a, prev)
            self.assertLess(a, b)
            self.assertTrue(1 <= len(lines) <= M.MAX_LINES)
            self.assertTrue(all(0 < len(x) <= M.MAX_LINE for x in lines))
            prev = b
        self.assertEqual(prev, M.TOTAL_MS)
        srt = self.plan["srt"]
        self.assertTrue(srt.isascii())
        self.assertNotIn("\r", srt)
        self.assertEqual(srt.count(" --> "), len(self.plan["cues"]))
        self.assertTrue(srt.startswith("1\n00:00:00,000 --> "))
        self.assertIn("00:02:54,500", srt)

    def test_timeline_covers_every_frame_once(self):
        runs = M.timeline(self.plan)
        f = 0
        for f0, f1, si, ci in runs:
            self.assertEqual(f0, f)
            self.assertLess(f0, f1)
            slot = self.plan["slots"][si]
            cue = self.plan["cues"][ci]
            self.assertTrue(slot["start_ms"] * 30 // 1000 <= f0 < slot["end_ms"] * 30 // 1000)
            self.assertEqual(cue[3], slot["id"])
            f = f1
        self.assertEqual(f, M.TOTAL_MS * M.FPS // 1000)

    def test_mutations_are_caught(self):
        def mutated(**kw):
            p = M.build_plan()
            p["slots"] = [dict(s) for s in p["slots"]]
            for k, v in kw.items():
                p["slots"][11][k] = v
            return p
        p = mutated(onscreen=["nothing here"])
        self.assertTrue(any("slides lacks" in x for x in M.validate_plan(p)))
        p = mutated(narration="The poster took 12 s on the phone.")
        self.assertTrue(any("timing claims" in x for x in M.validate_plan(p)))
        p = mutated(narration="Rendered in 0:42 flat.")
        self.assertTrue(any("timing claims" in x for x in M.validate_plan(p)))
        p = mutated(end_ms=171600)
        self.assertTrue(M.validate_plan(p))
        p = M.build_plan()
        p["cues"] = list(p["cues"])
        p["cues"][0] = (0, p["cues"][0][1], ["x" * 43], "S01")
        self.assertTrue(any("cue exceeds" in x for x in M.validate_plan(p)))
        p = M.build_plan()
        p["slots"] = p["slots"][:-1]
        self.assertTrue(M.validate_plan(p))

    def test_timing_claims(self):
        for t in ("took 12 s", "3.4 seconds", "250 ms", "2 min", "0:12", "1,5 sec", "1 hour"):
            self.assertTrue(M.timing_claims(t), t)
        for t in ("360 px", "8/8 OK", "v5.1", "3 steps", "42,704 B", "SIM-0003", "Step 2: clear", "9 entries"):
            self.assertEqual(M.timing_claims(t), [], t)
        with self.assertRaises(M.RenderFail):
            M.timing_claims("1" * (M.MAX_CLAIM_TEXT + 1))


class LeakTests(TmpCase):
    IDS = ["abc123def", "0123456789abcdef0123456789abcdef"]

    def ids(self):
        return {"cs": {9: {self.IDS[0]}, 32: {self.IDS[1]}}, "ci": {9: {self.IDS[0]}, 32: {self.IDS[1]}}, "n": 2}

    def test_id_views(self):
        ids = self.ids()
        self.assertEqual(M.id_hits("x abc123def y", ids), {"cs": 1, "ci": 1, "nfkc": 1})
        self.assertEqual(M.id_hits("ABC123DEF", ids), {"cs": 0, "ci": 1, "nfkc": 1})
        full = "".join(chr(ord(c) + 0xFEE0) for c in "abc123def")
        self.assertEqual(M.id_hits(full, ids), {"cs": 0, "ci": 0, "nfkc": 1})
        self.assertIsNone(M.id_hits("abc123def", None))

    def test_plan_surfaces_have_zero_leaks(self):
        plan = M.build_plan()
        for text in (M.script_text(plan), plan["srt"], M.all_slides_text(plan)):
            row = M.leak_row(text, self.ids())
            self.assertEqual(sum(row.values()), 0, row)

    def test_leak_row_classes(self):
        home = "/" + "Users/x"
        tmp = "/" + "private/tmp/x"
        com = "fiv" + "err"
        row = M.leak_row("a@b.example %s %s %s caf\u00e9" % (home, tmp, com), None)
        self.assertEqual((row["emails"], row["home_paths"], row["temp_paths"], row["commercial_terms"],
                          row["non_ascii"]), (1, 1, 2, 1, 1))

    def test_load_train_ids(self):
        p = os.path.join(self.tmp, "train.csv")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write("PetID,RescuerID\nabc123def,0123456789abcdef0123456789abcdef\n")
        with self.assertRaises(M.Unsafe):
            M.load_train_ids(p)
        with mock.patch.object(M, "TRAIN_ID_COUNTS", (1, 1)):
            ids = M.load_train_ids(p)
        self.assertEqual(ids["n"], 2)
        link = os.path.join(self.tmp, "link.csv")
        os.symlink(p, link)
        with self.assertRaises(M.Unsafe):
            M.load_train_ids(link)
        bad = os.path.join(self.tmp, "bad.csv")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("A,B\n1,2\n")
        with mock.patch.object(M, "TRAIN_ID_COUNTS", (1, 1)), self.assertRaises(M.Unsafe):
            M.load_train_ids(bad)


class FfmpegGuardTests(unittest.TestCase):
    def test_allowed(self):
        M.guard_ffmpeg(["ffmpeg", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"])
        M.guard_ffmpeg(["ffmpeg", "-af", "aresample=48000,adelay=150:all=1,apad"])
        M.guard_ffmpeg(["ffmpeg", "-af", "[0:a]volume=-1.0dB"])
        M.guard_ffmpeg(["ffmpeg", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        self.assertEqual(M.filter_names("[in]scale@a=1:2[out];format=yuv420p"), ["scale", "format"])

    def test_refused(self):
        for argv in (["ffmpeg", "-vf", "drawtext=text=x"], ["ffmpeg", "-vf", "subtitles=a.srt"],
                     ["ffmpeg", "-af", "amovie=x.wav"], ["ffmpeg", "-vf", "scale=1:1,movie=x"],
                     ["ffmpeg", "-f", "lavfi", "-i", "movie=x.mp4"], ["ffmpeg", "-filter_complex", "ass=x"],
                     ["ffmpeg", "-vf"], ["ffmpeg", "-i", "a\nb"], ["ffmpeg", "-vf", "scale=" + "1" * 5000],
                     ["ffmpeg", "-lavfi", "sendcmd=f=x"]):
            with self.assertRaises(M.RenderFail, msg=repr(argv)[:60]):
                M.guard_ffmpeg(argv)


class PathTests(TmpCase):
    def test_out_dir_ok(self):
        out = os.path.join(self.tmp, "pack")
        self.assertEqual(M.check_out_dir(out), out)
        os.mkdir(out)
        self.assertEqual(M.check_out_dir(out + "/"), out)

    def test_out_dir_refused(self):
        os.mkdir(os.path.join(self.tmp, "full"))
        with open(os.path.join(self.tmp, "full", "x"), "w") as f:
            f.write("x")
        with open(os.path.join(self.tmp, "file"), "w") as f:
            f.write("x")
        os.symlink(self.tmp, os.path.join(self.tmp, "link"))
        os.mkdir(os.path.join(self.tmp, "repo"))
        os.mkdir(os.path.join(self.tmp, "repo", ".git"))
        for bad in ("rel/dir", self.tmp + "/a/../b", self.tmp + "/x\x01", "/", self.tmp + "/full",
                    self.tmp + "/file", self.tmp + "/link", self.tmp + "/link/sub", self.tmp + "/nope/sub",
                    self.tmp + "/repo/out", self.tmp + "/repo", str(COMP / "never")):
            with self.assertRaises(M.Unsafe, msg=bad):
                M.check_out_dir(bad)

    def test_write_new(self):
        p = os.path.join(self.tmp, "a")
        M.write_new(p, b"x")
        with self.assertRaises(OSError):
            M.write_new(p, b"y")
        os.symlink(p, os.path.join(self.tmp, "l"))
        with self.assertRaises(OSError):
            M.write_new(os.path.join(self.tmp, "l"), b"y")
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"x")


class KokoroTests(TmpCase):
    def test_missing(self):
        k = M.kokoro_preflight(None, find_spec=lambda m: None)
        self.assertEqual(k["status"], M.KOKORO_MISSING)
        self.assertIn("--kokoro-model-dir not given", k["missing"])
        for m in M.KOKORO_PY_MODULES:
            self.assertIn("python package %s" % m, k["missing"])
        k = M.kokoro_preflight(self.tmp, find_spec=lambda m: None)
        self.assertIn("model file kokoro-v1.0.int8.onnx", k["missing"])

    def test_hash_mismatch_and_ready(self):
        files = []
        for name, _ in R.KOKORO_FILES:
            with open(os.path.join(self.tmp, name), "wb") as f:
                f.write(name.encode("ascii"))
            files.append((name, M.sha256_hex(name.encode("ascii"))))
        spec = object()
        k = M.kokoro_preflight(self.tmp, find_spec=lambda m: spec if m in M.KOKORO_PY_MODULES else None)
        self.assertEqual(k["status"], M.KOKORO_MISSING)
        self.assertTrue(all("!= pinned" in x for x in k["missing"]))
        with mock.patch.object(R, "KOKORO_FILES", tuple(files)), mock.patch("shutil.which", lambda b: None):
            k = M.kokoro_preflight(self.tmp, find_spec=lambda m: spec if m in M.KOKORO_PY_MODULES else None)
        self.assertEqual(k["status"], M.KOKORO_READY, k["missing"])
        self.assertEqual(R.KOKORO_VOICE, "am_michael")
        self.assertEqual(R.KOKORO_FILES[0][1][:12], "6e742170d309")
        self.assertEqual(R.KOKORO_FILES[1][1][:12], "bca610b8308e")


class ProbeTests(unittest.TestCase):
    def probe(self, dur="174.500000", tags=None):
        return {"format": {"duration": dur, "tags": tags or {"major_brand": "isom"}},
                "streams": [{"codec_type": "video", "codec_name": "h264", "profile": "High", "pix_fmt": "yuv420p",
                             "width": 1920, "height": 1080, "r_frame_rate": "30/1", "avg_frame_rate": "30/1",
                             "nb_frames": "5235"},
                            {"codec_type": "audio", "codec_name": "aac", "profile": "LC", "sample_rate": "48000",
                             "channels": 2}]}

    def test_ok(self):
        checks, summary = M.check_probe(self.probe())
        self.assertTrue(all(c["status"] == "pass" for c in checks), checks)
        self.assertEqual(summary["duration_s"], 174.5)

    def test_bad(self):
        for p in (self.probe(dur="175.2"), self.probe(dur="nan?"), self.probe(tags={"title": "x"})):
            checks, _ = M.check_probe(p)
            self.assertTrue(any(c["status"] == "fail" for c in checks))


class BenchTests(unittest.TestCase):
    def test_redos_bench(self):
        rep = M.redos_bench()
        self.assertTrue(rep["ok"], rep["worst_ms"])
        for v in rep["probes"].values():
            self.assertLessEqual(v["cpu_ms"], M.REDOS_MAX_MS)
            self.assertLessEqual(v["wall_ms"], M.REDOS_MAX_MS)


class CliTests(TmpCase):
    def refusals(self):
        os.mkdir(os.path.join(self.tmp, "full"))
        with open(os.path.join(self.tmp, "full", "x"), "w") as f:
            f.write("x")
        with open(os.path.join(self.tmp, "f.csv"), "w") as f:
            f.write("PetID,RescuerID\na,b\n")
        os.symlink(os.path.join(self.tmp, "f.csv"), os.path.join(self.tmp, "l.csv"))
        os.symlink(self.tmp, os.path.join(self.tmp, "ld"))
        ok = os.path.join(self.tmp, "new")
        return [
            [], ["bogus"], ["-h"], ["plan", "--unknown"], ["pack"], ["pack", "--out-dir", "rel/dir"],
            ["pack", "--out-dir", self.tmp + "/a/../b"], ["pack", "--out-dir", self.tmp + "/x\x01"],
            ["pack", "--out-dir", "/"], ["pack", "--out-dir", str(COMP / "never-here")],
            ["pack", "--out-dir", self.tmp + "/full"], ["pack", "--out-dir", self.tmp + "/ld"],
            ["pack", "--out-dir", self.tmp + "/f.csv"], ["pack", "--out-dir", self.tmp + "/nope/x"],
            ["pack", "--out-dir", ok, "--voice", "x;rm"], ["pack", "--out-dir", ok, "--asr-python", "/bin/sh"],
            ["pack", "--out-dir", ok, "--kokoro-model-dir", "rel/m"],
            ["pack", "--out-dir", ok, "--kokoro-model-dir", self.tmp + "/../m"],
            ["plan", "--train-csv", "rel.csv"], ["plan", "--train-csv", self.tmp + "/missing.csv"],
            ["plan", "--train-csv", self.tmp + "/f.csv"], ["plan", "--train-csv", self.tmp + "/l.csv"],
            ["scan"], ["scan", "--file", self.tmp], ["scan", "--file", "rel.txt"],
            ["redos-bench", "--x"],
        ]

    def test_refusals_rc2_no_traceback(self):
        cases = self.refusals()
        self.assertGreaterEqual(len(cases), 15)
        for argv in cases:
            rc, out, err = run_cli(argv)
            self.assertEqual(rc, 2, (argv, err))
            self.assertEqual(out, "", argv)
            self.assertTrue(err.startswith("error: "), (argv, err))
            self.assertNotIn("Traceback", err)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "new")))

    def test_plan_and_scan_without_ids_are_not_ok(self):
        rc, out, err = run_cli(["plan"])
        self.assertEqual((rc, err), (1, ""))
        rep = json.loads(out)
        self.assertEqual((rep["problems"], rep["id_scan"], rep["shots"]), ([], "not_run", 13))
        p = os.path.join(self.tmp, "r.md")
        with open(p, "w") as f:
            f.write("clean text\n")
        rc, out, _ = run_cli(["scan", "--file", p])
        self.assertEqual(rc, 1)
        self.assertEqual(sum(json.loads(out)["leak_scan"].values()), 0)

    def test_redos_cli(self):
        rc, out, err = run_cli(["redos-bench"])
        self.assertEqual((rc, err), (0, ""))
        self.assertTrue(json.loads(out)["ok"])


class HygieneTests(unittest.TestCase):
    def test_code_hygiene(self):
        for path in (SCRIPT, Path(__file__).resolve()):
            raw = path.read_bytes()
            self.assertTrue(raw.isascii(), path.name)
            self.assertNotIn(b"\r", raw)
            self.assertTrue(raw.endswith(b"\n"))
            self.assertLessEqual(max(len(x) for x in raw.decode("ascii").split("\n")), 120, path.name)
            tree = ast.parse(raw.decode("ascii"))
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, ast.Assert)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, ("eval", "exec", "compile", "__import__"), path.name)

    def test_runbook(self):
        if not RUNBOOK.exists():
            self.skipTest("runbook not present")
        raw = RUNBOOK.read_bytes()
        self.assertTrue(raw.isascii())
        self.assertNotIn(b"\r", raw)
        text = raw.decode("ascii")
        self.assertLessEqual(max(len(x) for x in text.split("\n")), 120)
        for lab in M.LABELS:
            self.assertIn(lab, text)


def png_bytes(w=1920, h=1080, tail=b""):
    """A structurally valid PNG (IHDR, empty IDAT, IEND) plus optional trailing bytes; no Pillow needed."""
    def chunk(typ, body):
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"") + tail)


class FakeSlides:
    PNG = png_bytes()

    def contact_sheet(self, plan):
        return self.PNG


class FakeEngine:
    def __init__(self, model_dir, voice):
        self.voice = voice

    def post_check(self):
        return None

    def info(self):
        return {"voice": self.voice}


class FakeTools:
    def version(self):
        return "ffmpeg fake"


class Delta1Tests(TmpCase):
    """Delta-1: every R0 PoC of I-1..I-8, N-1, N-2 and N-4 (blind review 129dd325b24b)."""

    IDS = {"cs": {9: {"zq9zq9zq9"}}, "ci": {9: {"zq9zq9zq9"}}, "n": 1}

    def pack(self, ids=None, voice=None, slides=FakeSlides, **patches):
        out = os.path.join(self.tmp, "out%d" % len(os.listdir(self.tmp)))
        ctx = [mock.patch.object(M, "Slides", slides)] + [mock.patch.object(*p) for p in patches.get("extra", ())]
        with contextlib.ExitStack() as st:
            for c in ctx:
                st.enter_context(c)
            return M.build_pack(out, ids, None, voice), out

    # I-1
    def test_i1_filter_and_script_flags_refused(self):
        for argv in (["ffmpeg", "-filter:v:0", "movie=x.mp4"], ["ffmpeg", "-filter:a:0", "amovie=x.wav"],
                     ["ffmpeg", "-filter", "sendcmd=f=x"], ["ffmpeg", "-filter_script:v", "s.txt"],
                     ["ffmpeg", "-filter_complex_script", "s.txt"], ["ffmpeg", "-/vf", "s.txt"],
                     ["ffmpeg", "-/filter_complex", "s.txt"], ["ffmpeg", "-filter_script", "s.txt"],
                     ["ffmpeg", "-vf:0", "movie=x"], ["ffmpeg", "-/af", "s.txt"]):
            with self.assertRaises(M.RenderFail, msg=repr(argv)):
                M.guard_ffmpeg(argv)
        M.guard_ffmpeg(["ffmpeg", "-filter:v:0", "scale=1920:1080", "-filter", "format=yuv420p",
                        "-filter_threads", "1", "-filter_complex_threads", "1"])

    # I-2
    def test_i2_verdict_hold_without_train_csv_and_voice_threaded(self):
        qa, out = self.pack(ids=None, voice="bf_emma")
        self.assertEqual(qa["verdict"], M.VERDICT_HOLD)
        self.assertEqual(qa["counts"]["not_run"], 2)
        self.assertEqual(qa["kokoro"]["voice"], "bf_emma")
        with open(os.path.join(out, M.OUT_QA), "rb") as f:
            self.assertEqual(json.loads(f.read().decode("ascii"))["verdict"], M.VERDICT_HOLD)
        qa, _ = self.pack(ids=self.IDS)
        self.assertEqual(qa["verdict"], M.VERDICT_NO_MP4)
        self.assertEqual(qa["kokoro"]["voice"], "am_michael")

    def test_i2_preflight_voice(self):
        k = M.kokoro_preflight(None, find_spec=lambda m: None, voice="bf_emma")
        self.assertEqual(k["voice"], "bf_emma")
        with self.assertRaises(M.Unsafe):
            M.kokoro_preflight(None, find_spec=lambda m: None, voice="x;rm")

    # N-4
    def ready_patches(self, asr_status):
        def fake_encode(tools, plan, audio, out_mp4, work):
            M.write_new(out_mp4, b"fake-mp4")
            return {"frames": 0}
        ready = dict(M.kokoro_preflight(None, find_spec=lambda m: None), status=M.KOKORO_READY, missing=[])
        return [(M, "kokoro_preflight", lambda *a, **k: ready), (M, "Tools", FakeTools),
                (R, "KokoroEngine", FakeEngine), (M, "synth_audio", lambda *a: ("n.wav", [], {})),
                (R, "run_asr", lambda *a, **k: {"status": asr_status, "wer": 0.0}),
                (R, "normalise_audio", lambda *a: ("a.wav", [])), (M, "encode_video", fake_encode),
                (M, "mp4_qa", lambda t, p: ([{"check": "probe", "status": "pass", "detail": ""}],
                                            {"ffprobe": {"duration_s": 174.5}}, {"mp4_tags": ""}))]

    def test_n4_asr_omitted_is_pending_owner_listen(self):
        qa, _ = self.pack(ids=self.IDS, extra=self.ready_patches(R.ASR_PENDING))
        self.assertEqual(qa["verdict"], "V56_PACK_GO_PENDING_OWNER_LISTEN")
        self.assertEqual(M.VERDICT_GO_LISTEN, "V56_PACK_GO_PENDING_OWNER_LISTEN")
        qa, _ = self.pack(ids=self.IDS, extra=self.ready_patches(R.ASR_PASS))
        self.assertEqual(qa["verdict"], M.VERDICT_GO)
        self.assertIn("V56_PACK_GO_PENDING_OWNER_LISTEN", RUNBOOK.read_text(encoding="ascii"))

    # I-3
    def test_i3_non_finite_duration(self):
        for dur in ("NaN", "Infinity", "-Infinity", "inf", True, 10 ** 400, float("nan"), [1]):
            checks, summary = M.check_probe({"format": {"duration": dur}, "streams": []})
            self.assertEqual(summary["duration_s"], -1.0, repr(dur)[:20])
            json.dumps(summary, allow_nan=False)
            self.assertEqual([c["status"] for c in checks if c["check"] == "duration"], ["fail"])
        tree = ast.parse(SCRIPT.read_text(encoding="ascii"))
        dumps = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "dumps"]
        self.assertGreaterEqual(len(dumps), 3)
        for n in dumps:
            kw = {k.arg: k.value for k in n.keywords}
            self.assertIn("allow_nan", kw)
            self.assertIs(kw["allow_nan"].value, False)

    # I-4
    def test_i4_timing_claim_bypasses(self):
        for t in ("took 12  s", "took 12  seconds", "took 12\t\tseconds", "a 12-second render", "rendered in .5 s",
                  "took 250 milliseconds", "took 500 us", "took 12\u200bs", "took \uff11\uff12 s", "took 12+ s",
                  "took 3 microseconds", "took 9 ns", "took 1 millisecond", "took 12\u00ads", "took 12 - min"):
            self.assertTrue(M.timing_claims(t), repr(t))
        plan = M.build_plan()
        for text in (M.script_text(plan), M.cue_text(plan), M.all_slides_text(plan)):
            self.assertEqual(M.timing_claims(text), [])
        for t in ("360 px", "8/8 OK", "v5.1 -> v5.6", "3 steps", "SIM-0003", "S01  -  title", "9 entries"):
            self.assertEqual(M.timing_claims(t), [], t)
        with self.assertRaises(M.RenderFail):
            M.timing_claims("\ufdfa" * (M.MAX_CLAIM_TEXT // 4))

    def test_i4_every_format_char_is_stripped(self):
        cf = [chr(c) for c in range(0x110000) if unicodedata.category(chr(c)) == "Cf"]
        self.assertGreater(len(cf), 100)
        for c in cf:
            self.assertTrue(M.timing_claims("took 12" + c + "s"), hex(ord(c)))

    # I-5
    def test_i5_cli_empty_flags_files_and_symlinks(self):
        f = os.path.join(self.tmp, "f.txt")
        with open(f, "w") as fh:
            fh.write("clean\n")
        d = os.path.join(self.tmp, "m")
        os.mkdir(d)
        os.symlink(d, os.path.join(self.tmp, "ml"))
        ok = os.path.join(self.tmp, "new")
        for argv in (["plan", "--train-csv", ""], ["scan", "--file", f, "--train-csv", ""],
                     ["pack", "--out-dir", ok, "--train-csv", ""], ["pack", "--out-dir", ok, "--kokoro-model-dir", ""],
                     ["pack", "--out-dir", ok, "--kokoro-model-dir", f],
                     ["pack", "--out-dir", ok, "--kokoro-model-dir", self.tmp + "/ml"],
                     ["pack", "--out-dir", ok, "--kokoro-model-dir", self.tmp + "/nope"],
                     ["pack", "--out-dir", ok, "--asr-python", "", "--asr-model-dir", d],
                     ["pack", "--out-dir", ok, "--asr-python", f, "--asr-model-dir", ""],
                     ["pack", "--out-dir", ok, "--asr-python", f, "--asr-model-dir", f],
                     ["pack", "--out-dir", ok, "--asr-python", f, "--asr-model-dir", self.tmp + "/ml"],
                     ["pack", "--out-dir", ok, "--voice", ""], ["pack", "--out-dir", ""], ["scan", "--file", ""]):
            rc, out, err = run_cli(argv)
            self.assertEqual((rc, out), (2, ""), (argv, err))
            self.assertTrue(err.startswith("error: ") and err.count("\n") == 1, (argv, err))
        self.assertFalse(os.path.exists(ok))

    def test_i5_preflight_strict_dir_and_unreadable_file(self):
        name = R.KOKORO_FILES[0][0]
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as fh:
            fh.write(b"x")
        os.chmod(p, 0)
        try:
            k = M.kokoro_preflight(self.tmp, find_spec=lambda m: None)
        finally:
            os.chmod(p, 0o600)
        self.assertEqual(k["status"], M.KOKORO_MISSING)
        self.assertIn("model file %s is unreadable" % name, k["missing"])
        os.symlink(self.tmp, os.path.join(self.tmp, "ln"))
        for bad in (p, os.path.join(self.tmp, "ln"), "rel/m", "", os.path.join(self.tmp, "nope")):
            with self.assertRaises(M.Unsafe, msg=bad):
                M.kokoro_preflight(bad, find_spec=lambda m: None)

    # I-6
    def test_i6_validate_plan_ids_ascii_and_alignment(self):
        def slots_mut(fn):
            p = M.build_plan()
            p["slots"] = [dict(s) for s in p["slots"]]
            fn(p)
            return M.validate_plan(p)
        self.assertTrue(slots_mut(lambda p: [s.update(id="S99") for s in p["slots"]]))
        self.assertTrue(slots_mut(lambda p: p["slots"][5].update(label="caf\u00e9 NOT_YET_RUN")))
        self.assertTrue(slots_mut(lambda p: p["slots"][2].update(chapter="K1 \u00e9")))
        p = M.build_plan()
        p["cues"] = list(p["cues"])
        a, b, lines, sid = p["cues"][0]
        p["cues"][0] = (a, b, lines, "S02")
        self.assertTrue(any("not inside slot" in x for x in M.validate_plan(p)))
        p["cues"][0] = (a, b, ["caf\u00e9"], sid)
        self.assertTrue(any("not ASCII" in x for x in M.validate_plan(p)))
        p = M.build_plan()
        p["cues"] = list(p["cues"])
        a0, b0, l0, s0 = p["cues"][0]
        a1, b1, l1, s1 = p["cues"][1]
        p["cues"][0], p["cues"][1] = (a0, b0, l0, "S13"), (a1, b1, l1, s1)
        self.assertTrue(any("not inside slot" in x for x in M.validate_plan(p)))

    def test_i6_public_api_domain_errors(self):
        for plan in (None, {}, {"slots": None, "cues": []}, {"slots": [1], "cues": []},
                     {"slots": [{"id": 1}], "cues": [(0, 1)]}, []):
            bad = M.validate_plan(plan)
            self.assertTrue(isinstance(bad, list) and bad, repr(plan)[:40])
        calls = ((M.check_probe, (None,)), (M.check_probe, ({"streams": [123], "format": "bad"},)),
                 (M.check_probe, ({"streams": "x"},)), (M.check_probe, ({"format": {"tags": 5}},)),
                 (M.timing_claims, (None,)), (M.wrap, (None,)), (M.wrap, ("a", 0)), (M.filter_names, (None,)),
                 (M.guard_ffmpeg, (None,)), (M.guard_ffmpeg, ([None],)), (M.guard_ffmpeg, ([],)),
                 (M.leak_row, (None, None)), (M.id_hits, (None, None)), (M.plan_report, ({}, None)),
                 (M.png_info_strict, (None,)), (M.pack_verdict, (None, M.KOKORO_READY)))
        for fn, args in calls:
            with self.assertRaises(M.RenderFail, msg="%s%r" % (fn.__name__, args)):
                fn(*args)
        for bad in (123, b"/x", ["/x"]):
            with self.assertRaises(M.Unsafe):
                M.kokoro_preflight(bad, find_spec=lambda m: None)

    # I-7
    def test_i7_tmp_root_respects_tmpdir(self):
        with mock.patch.dict(os.environ, {"TMPDIR": self.tmp + "/"}):
            self.assertEqual(M.tmp_root(), os.path.realpath(self.tmp))
        with mock.patch.dict(os.environ, {"TMPDIR": os.path.join(self.tmp, "missing")}):
            self.assertNotEqual(M.tmp_root(), os.path.join(self.tmp, "missing"))
        env_tmp = os.environ.get("TMPDIR")
        if env_tmp and os.path.isdir(env_tmp):
            self.assertEqual(M.tmp_root(), os.path.realpath(env_tmp))

    # I-8
    def test_i8_email_count_matches_frozen_and_is_fast(self):
        flood = "a@" * 131072
        best = min(M._cpu_wall(lambda: M.leak_row(flood, None)) for _ in range(3))
        self.assertLessEqual(max(best), M.REDOS_MAX_MS)
        self.assertIn("leak_at_flood_256k", M.redos_bench()["probes"])
        corpus = ["a@b.example", "x a@b.c@d.e y", "a@b", "@b.c", "a@" + "b" * 63 + ".c", "a@" + "b" * 64 + ".c",
                  "a@b." + "c" * 70, "a@b.c.d.e.f.g.h.i.j.k", "a..@-.-", "a@b.c" * 5, "user.name+tag@mail.example.org",
                  "%@1.2", "a@b.c a@b.c", "\u00e9@b.c", "a@\u00e9.c", "a@b.\n"]
        rnd = random.Random(709)
        alpha = "a@.-_%+Z9 \n\u00e9"
        corpus += ["".join(rnd.choice(alpha) for _ in range(rnd.randint(0, 64))) for _ in range(2000)]
        for s in corpus:
            self.assertEqual(M.email_count(s), R.email_count(s), repr(s)[:80])
            row = R.leak_hits(s, None, M._COMMERCIAL)
            row.pop("ids")
            self.assertEqual(M.leak_hits(s), row, repr(s)[:80])
            lrow = M.leak_row(s, None)
            self.assertEqual(lrow, row, repr(s)[:80])

    # N-1
    def test_n1_avg_frame_rate_and_ascii_frames(self):
        base = ProbeTests().probe()
        checks, _ = M.check_probe(base)
        self.assertTrue(all(c["status"] == "pass" for c in checks), checks)
        for k, v in (("avg_frame_rate", "25/1"), ("nb_frames", "\uff15\uff12\uff13\uff15"),
                     ("nb_frames", "\u0665\u0662\u0663\u0665"), ("nb_frames", True), ("nb_frames", 5235.0)):
            p = json.loads(json.dumps(base))
            p["streams"][0][k] = v
            checks, summary = M.check_probe(p)
            self.assertTrue(any(c["status"] == "fail" for c in checks), (k, v))
            json.dumps(summary, allow_nan=False)

    # N-2
    def test_n2_png_trailing_bytes_refused(self):
        tail = struct.pack(">I", 23) + b"tEXt" + b"secret\x00trailing_data" + b"\x00" * 4

        class TailSlides(FakeSlides):
            PNG = png_bytes(tail=tail)
        with self.assertRaises(M.RenderFail):
            self.pack(ids=self.IDS, slides=TailSlides)
        self.assertEqual(M.png_info_strict(png_bytes())[:2], (1920, 1080))
        for t in (tail, b"junk", b"\x00"):
            with self.assertRaises(M.RenderFail):
                M.png_info_strict(png_bytes(tail=t))


class Delta2Tests(TmpCase):
    """Delta-2: every PoC of D1-I-1, D1-I-2 and D1-N-1..D1-N-3 (Delta-1 blind review 5df21586ea69)."""

    IDS = Delta1Tests.IDS

    def setUp(self):
        TmpCase.setUp(self)
        self.fallback = os.path.join(self.tmp, "fallback")
        os.mkdir(self.fallback)
        self.repo = os.path.join(self.tmp, "repo")
        self.sub = os.path.join(self.repo, "sub")
        os.makedirs(os.path.join(self.repo, ".git"))
        os.mkdir(self.sub)

    def root_with(self, env):
        with mock.patch.dict(os.environ, {"TMPDIR": env}), mock.patch.object(M, "TMP_ROOT_MAC", self.fallback):
            return M.tmp_root()

    # D1-I-1
    def test_d1_i1_tmp_root_relative_tmpdir_falls_back(self):
        cwd = os.getcwd()
        try:
            os.chdir(self.sub)
            for env in (".", "sub", "./", "..", "rel/dir"):
                self.assertEqual(self.root_with(env), self.fallback, repr(env))
        finally:
            os.chdir(cwd)

    def test_d1_i1_tmp_root_inside_git_checkout_falls_back(self):
        for env in (self.sub, self.repo, self.sub + "/", os.path.join(self.repo, ".git")):
            self.assertEqual(self.root_with(env), self.fallback, env)
        self.assertEqual(self.root_with(self.tmp), os.path.realpath(self.tmp))
        seen = []
        real_mkdtemp = tempfile.mkdtemp

        def spy_mkdtemp(*a, **kw):
            seen.append(kw.get("dir"))
            return real_mkdtemp(*a, **kw)
        out = os.path.join(self.tmp, "out")
        with mock.patch.dict(os.environ, {"TMPDIR": self.sub}), mock.patch.object(M, "TMP_ROOT_MAC", self.fallback), \
                mock.patch.object(M, "Slides", FakeSlides), mock.patch.object(tempfile, "mkdtemp", spy_mkdtemp):
            M.build_pack(out, self.IDS, None, None)
        self.assertEqual(seen, [self.fallback])
        self.assertEqual(os.listdir(self.sub), [])
        self.assertEqual(os.listdir(self.fallback), [])

    def test_d1_i1_tmp_root_control_chars_fall_back(self):
        for name in ("bad\ndir", "bad\x01dir", "bad\x7fdir", "bad\tdir", "bad\rdir"):
            d = os.path.join(self.tmp, name)
            os.mkdir(d)
            root = self.root_with(d)
            self.assertEqual(root, self.fallback, repr(name))
            self.assertFalse(any(ord(c) < 0x20 or ord(c) == 0x7F for c in root))
            link = os.path.join(self.tmp, "link%d" % len(os.listdir(self.tmp)))
            os.symlink(d, link)
            self.assertEqual(self.root_with(link), self.fallback, repr(name))

    # D1-I-2
    POCS = ("a 12\u2010second render", "a 12\u2011second render", "a 12\u2013second render", "12\u2014s",
            "12\u2212s", "took 1e3 ms", "took 1.5e2 s", "took 1E3 s", "took 12\u0301s", "took 12\u20dd s")

    def test_d1_i2_timing_claim_bypasses_caught(self):
        for t in self.POCS:
            self.assertTrue(M.timing_claims(t), repr(t))
        for t in ("12\u2012s", "12\u2015 min", "1e-3 s", "2.5E+1 ms", "1\u03012 s", "\uff11e\uff13 ms",
                  "took 12\u0301\u20dd\u2013 s", "12\U0001d167s", "12\U000e0100s"):
            self.assertTrue(M.timing_claims(t), repr(t))

    def test_d1_i2_no_false_positives(self):
        plan = M.build_plan()
        for text in (M.script_text(plan), M.cue_text(plan), M.all_slides_text(plan)):
            self.assertEqual(M.timing_claims(text), [])
        self.assertEqual(M.validate_plan(plan), [])
        for t in ("v5.1 \u2192 v5.6", "SIM-0003 \u2013 listing", "1e3", "e3 ms", "x1e3 ms", "4e5x s",
                  "caf\u00e9 3 steps", "8/8 OK \u2014 done", "bf84f90a4bc8", "42522554dc85", "1e3sx"):
            self.assertEqual(M.timing_claims(t), [], repr(t))

    def test_d1_i2_bench_probes(self):
        rep = M.redos_bench()
        for name in ("timing_unicode_hyphen_cap", "timing_dash_mix_cap", "timing_sci_notation_cap",
                     "timing_sci_exp_run_cap", "timing_combining_mark_cap", "timing_enclosing_mark_cap",
                     "timing_mark_run_cap", "timing_unicode_hyphen_256k", "timing_sci_notation_256k",
                     "timing_combining_mark_256k", "timing_astral_mark_256kib_utf8",
                     "timing_math_digit_sci_256kib_utf8", "filter_names_label_run_cap",
                     "filter_names_label_tail_cap"):
            self.assertIn(name, rep["probes"])
            self.assertLessEqual(max(rep["probes"][name].values()), M.REDOS_MAX_MS, name)

    # D1-N-1
    def test_d1_n1_pack_verdict_asr_fail_holds(self):
        checks = [{"check": "plan", "status": "pass"}]
        self.assertEqual(M.pack_verdict(checks, M.KOKORO_READY, R.ASR_FAIL)[0], M.VERDICT_HOLD)
        self.assertEqual(M.pack_verdict(checks, M.KOKORO_READY, R.ASR_PASS)[0], M.VERDICT_GO)
        self.assertEqual(M.pack_verdict(checks, M.KOKORO_READY, None)[0], M.VERDICT_GO_LISTEN)

    # D1-N-2
    def test_d1_n2_public_api_domain_errors(self):
        plan = M.build_plan()
        plan["srt"] = plan["srt"] + "\u00e9"
        with self.assertRaises(M.RenderFail):
            M.plan_report(plan, None)
        for ids in ({"cs": {"bad": {"a"}}, "ci": {}}, {"cs": {1: 123}, "ci": {}}, {"cs": {}, "ci": {1: ["a"]}},
                    {"cs": {1: {1}}, "ci": {}}, {"cs": {True: {"a"}}, "ci": {}}, {"cs": {0: {""}}, "ci": {}},
                    {"cs": {2: {"a"}}, "ci": {}}, {"cs": {1: "a"}, "ci": {}}):
            with self.assertRaises(M.RenderFail, msg=repr(ids)):
                M.id_hits("hello", ids)
        self.assertEqual(M.id_hits("x zq9zq9zq9", self.IDS), {"cs": 1, "ci": 1, "nfkc": 1})
        self.assertTrue(M.plan_report(M.build_plan(), self.IDS)["ok"])

    # D1-N-3
    def test_d1_n3_filter_names_text_after_label(self):
        for g in ("scale[out]movie=x.mp4", "scale[a] movie=x", "[in]scale[a][b]x", "scale[a", "scale=1:2[o]amovie",
                  "format[a]]x"):
            with self.assertRaises(M.RenderFail, msg=g):
                M.filter_names(g)
            with self.assertRaises(M.RenderFail, msg=g):
                M.guard_ffmpeg(["ffmpeg", "-vf", g])
        self.assertEqual(M.filter_names("[in]scale@a=1:2[out];format=yuv420p"), ["scale", "format"])
        self.assertEqual(M.filter_names("[0:a]aresample=48000[a] [b];[a]volume=1[c]"), ["aresample", "volume"])


class Delta3Tests(unittest.TestCase):
    """Delta-3: D2-I-1, D2-N-1 and D2-N-2 of the Delta-2 blind review (145165470def)."""

    IDS = Delta1Tests.IDS
    UNIT_MARK_POCS = ("took 12 s\u0301", "took 12 ms\u0301", "took 12 m\u0301s", "took 12 h\u0302r",
                      "took 12 s\u0323")
    FLOODS = {"f07_diverse_marks_64k": "".join(chr(0x0300 + (i % 112)) for i in range(65536)),
              "alt_marks_64k": "\u0301\u0323" * 32768, "mc_nonstarter_64k": "\u302e\u1b44" * 32768,
              "mc_lm_nonstarter_64k": "\u302e\uff9e" * 32768}

    # D2-I-1 (b): NFKC no longer composes a unit letter with a mark
    def test_d2_i1_unit_letter_mark_bypass_caught(self):
        for t in self.UNIT_MARK_POCS:
            self.assertTrue(M.timing_claims(t), repr(t))
        for t in ("took 12 s\u0300", "12 \uff53\u0301", "1" + "\u0301\u0323" * 4 + "2 s", "12 s\uff9e",
                  "12 \u302e\u1b44ms", "12 h\u0302\u0323r"):
            self.assertTrue(M.timing_claims(t), repr(t))

    def test_d2_i1_claim_table_covers_every_non_starter(self):
        table = M._CLAIM_TABLE
        for c in (0x302E, 0x1B44, 0xFF9E, 0xFF9F, 0x0301, 0x0323, 0x20DD):
            self.assertIn(c, table, hex(c))
            self.assertIsNone(table[c], hex(c))
        for c in list(range(0x20000)) + list(range(0xE0000, 0xE1000)):
            ch = chr(c)
            if unicodedata.combining(ch) > 0 or unicodedata.category(ch) in ("Mn", "Me"):
                self.assertIn(c, table, hex(c))
        self.assertEqual(table[0x2013], "-")

    def test_d2_i1_no_false_positives(self):
        plan = M.build_plan()
        for text in (M.script_text(plan), M.cue_text(plan), M.all_slides_text(plan)):
            self.assertEqual(M.timing_claims(text), [])
        self.assertEqual(M.validate_plan(plan), [])
        for t in ("v5.1 \u2192 v5.6", "SIM-0003 \u2013 listing", "caf\u00e9 3 steps", "na\u00efve 2 cats",
                  "\u00e5ngstr\u00f6m 4 dogs", "12 \u015bmiles", "3 \u1e3fx", "1e3", "x1e3 ms", "1e3sx",
                  "\u30ac\u30a4\u30c9 5 \uff76\uff9e", "bf84f90a4bc8"):
            self.assertEqual(M.timing_claims(t), [], repr(t))

    # D2-I-1 (a): mixed-CCC / Mc / Lm non-starter floods stay linear (quadratic NFKC sort on CPython 3.9)
    def test_d2_i1_non_starter_floods_fast(self):
        for name, s in self.FLOODS.items():
            self.assertEqual(len(s), M.MAX_CLAIM_TEXT)
            best = min(M._cpu_wall(lambda: M.timing_claims(s)) for _ in range(3))
            self.assertLessEqual(max(best), M.REDOS_MAX_MS, name)
            self.assertEqual(M.timing_claims(s), [], name)
        rep = M.redos_bench()
        for name in self.FLOODS:
            self.assertIn(name, rep["probes"])
            self.assertLessEqual(max(rep["probes"][name].values()), M.REDOS_MAX_MS, name)

    # D2-N-1
    def test_d2_n1_plan_report_ids_without_n(self):
        for ids in ({"cs": {1: {"a"}}, "ci": {1: {"a"}}}, {"cs": {}, "ci": {}, "n": "1"},
                    {"cs": {}, "ci": {}, "n": True}, {"cs": {}, "ci": {}, "n": -1}):
            with self.assertRaises(M.RenderFail, msg=repr(ids)):
                M.plan_report(M.build_plan(), ids)
            with self.assertRaises(M.RenderFail, msg=repr(ids)):
                M.id_hits("hello", ids)
        self.assertTrue(M.plan_report(M.build_plan(), self.IDS)["ok"])

    # D2-N-2
    def test_d2_n2_filter_names_nested_bracket(self):
        for g in ("scale[a[b]", "scale[a][b[c]", "[in]scale[a[b]];format=yuv420p", "scale[[a]"):
            with self.assertRaises(M.RenderFail, msg=g):
                M.filter_names(g)
            with self.assertRaises(M.RenderFail, msg=g):
                M.guard_ffmpeg(["ffmpeg", "-vf", g])
        self.assertEqual(M.filter_names("[in]scale=1:2[a] [b];[b]format=yuv420p[c]"), ["scale", "format"])


@unittest.skipUnless(importlib.util.find_spec("PIL") is not None, "Pillow not installed")
class SheetTests(unittest.TestCase):
    def test_contact_sheet(self):
        png = M.Slides().contact_sheet(M.build_plan())
        w, h, texts = R.png_info(png)
        self.assertEqual((w, h, texts), (1920, 1080, []))


if __name__ == "__main__":
    unittest.main()
