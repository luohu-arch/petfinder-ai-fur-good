"""Offline tests for scripts/v521_render_demo_video.py (stdlib unittest only, 0 network, 0 subprocess).

Sockets and process spawning are blocked for the whole module, so only the pure parts run: path guards, timing and
fit math, the frame timeline, SRT alignment, the QA parsers (fed synthetic ffmpeg/ffprobe text and synthetic MP4 and
PNG bytes) and the leak scanner. The real checkout is read in place for the preflight; nothing is written into it.
"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v521_render_demo_video.py"


def _load():
    spec = importlib.util.spec_from_file_location("v521_render_demo_video_ut", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load()
PACK = R.load_pack(str(COMP / "scripts"))
_PATCHES = []


def _blocked(*a, **k):
    raise RuntimeError("network and subprocess are blocked in these tests")


def setUpModule():
    for target in ("socket.socket", "socket.create_connection", "subprocess.run", "subprocess.Popen",
                   "subprocess.call", "subprocess.check_output"):
        p = mock.patch(target, _blocked)
        p.start()
        _PATCHES.append(p)


def tearDownModule():
    while _PATCHES:
        _PATCHES.pop().stop()


_PLAN = {}


def plan():
    if not _PLAN:
        ok, rep, p = R.preflight(str(COMP), PACK)
        _PLAN.update({"ok": ok, "rep": rep, "plan": p})
    return _PLAN


def _slot(i, a, b, narr="one two three"):
    return {"id": "S%02d" % i, "chapter": "hook", "start_ms": a, "end_ms": b, "narration": narr, "onscreen": "x",
            "visual": "v"}


class TestBlocked(unittest.TestCase):
    def test_socket_and_subprocess_blocked(self):
        with self.assertRaises(RuntimeError):
            socket.socket()
        with self.assertRaises(RuntimeError):
            subprocess.run(["true"])
        with self.assertRaises(RuntimeError):
            subprocess.Popen(["true"])


class TestPreflight(unittest.TestCase):
    def test_real_repo_go(self):
        p = plan()
        self.assertTrue(p["ok"], p["rep"])
        self.assertEqual(p["rep"]["verdict"], "V521_RENDER_PREFLIGHT_GO")
        self.assertEqual(p["plan"]["srt12"], R.EXPECT_SRT12)
        self.assertEqual(p["plan"]["manifest12"], R.EXPECT_MANIFEST12)
        self.assertEqual(len(p["plan"]["slots"]), 11)
        self.assertEqual(len(p["plan"]["cues"]), R.EXPECT_CUES)
        self.assertEqual(p["plan"]["slots"][-1]["end_ms"], 172500)

    def test_pins_fail_closed_on_drift(self):
        with mock.patch.object(R, "EXPECT_SRT12", "000000000000"):
            ok, rep, pl = R.preflight(str(COMP), PACK)
        self.assertFalse(ok)
        self.assertIsNone(pl)
        self.assertEqual(rep["verdict"], "V521_RENDER_PREFLIGHT_HOLD")

    def test_manifest_pin_drift(self):
        with mock.patch.object(R, "EXPECT_MANIFEST12", "ffffffffffff"):
            ok, _, _ = R.preflight(str(COMP), PACK)
        self.assertFalse(ok)

    def test_cli_preflight(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = R.main(["preflight", "--repo-root", str(COMP)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["verdict"], "V521_RENDER_PREFLIGHT_GO")


class TestTiming(unittest.TestCase):
    def manifest(self, times, narr=True):
        shots = []
        for i, (a, b) in enumerate(times):
            shots.append({"id": "S%02d" % i, "chapter": "c", "start": a, "end": b,
                          "narration": "" if i == 0 or not narr else "w", "onscreen": "o", "visual": "v"})
        return {"shots": shots}

    def real_times(self):
        return [(s["start"], s["end"]) for s in plan()["plan"]["manifest"]["shots"]]

    def test_real_slots(self):
        slots = R.shot_slots(plan()["plan"]["manifest"])
        self.assertEqual(sum(s["end_ms"] - s["start_ms"] for s in slots), 172500)

    def test_gap_overlap_total(self):
        t = self.real_times()
        gap = list(t)
        gap[3] = ("37.0", gap[3][1])
        with self.assertRaises(R.RenderFail):
            R.shot_slots(self.manifest(gap))
        over = list(t)
        over[3] = ("36.0", over[3][1])
        with self.assertRaises(R.RenderFail):
            R.shot_slots(self.manifest(over))
        short = list(t)
        short[-1] = (short[-1][0], "172.4")
        with self.assertRaises(R.RenderFail):
            R.shot_slots(self.manifest(short))
        with self.assertRaises(R.RenderFail):
            R.shot_slots(self.manifest(t[:-1]))

    def test_tenths(self):
        self.assertEqual(R.tenths_to_ms("172.5"), 172500)
        self.assertEqual(R.tenths_to_ms("0.0"), 0)
        for bad in ("01.0", "1.25", "1", "-1.0", "1e3", None, 1.5, "1.0 "):
            with self.assertRaises(R.RenderFail):
                R.tenths_to_ms(bad)

    def test_budget(self):
        self.assertEqual(R.fit_budget_ms(_slot(1, 3000, 16500)), 13500 - 150 - 100)

    def test_check_fit(self):
        ok = [{"id": "S01", "slot_ms": 13500, "speech_ms": 13250}]
        self.assertEqual(R.check_fit(ok), [])
        over = [{"id": "S01", "slot_ms": 13500, "speech_ms": 13251}]
        self.assertTrue(R.check_fit(over))
        empty = [{"id": "S01", "slot_ms": 13500, "speech_ms": 0}]
        self.assertTrue(R.check_fit(empty))
        many = [{"id": "S%02d" % i, "slot_ms": 100000, "speech_ms": 20000} for i in range(9)]
        self.assertTrue(any("total" in b for b in R.check_fit(many)))

    def test_fit_shot_converges(self):
        words = 48
        calls = []

        def synth(rate):
            calls.append(rate)
            return int(words * 60000 * 1.1 / rate)

        budget = 20000 - 250
        rate, d = R.fit_shot(synth, budget)
        self.assertLessEqual(d, budget)
        self.assertGreaterEqual(d, budget * 0.85)
        self.assertLessEqual(len(calls), R.FIT_ITERS)
        self.assertTrue(R.RATE_MIN <= rate <= R.RATE_MAX)

    def test_fit_shot_fails_closed(self):
        with self.assertRaises(R.RenderFail):
            R.fit_shot(lambda r: 10 ** 9, 13000)
        with self.assertRaises(R.RenderFail):
            R.fit_shot(lambda r: 1000, 0)

    def test_fit_shot_short_text_keeps_best(self):
        rate, d = R.fit_shot(lambda r: 2000, 13000)
        self.assertEqual(d, 2000)
        self.assertTrue(R.RATE_MIN <= rate <= R.RATE_MAX)

    def test_real_script_fits_at_reasonable_rate(self):
        for s in plan()["plan"]["slots"]:
            if not s["narration"]:
                continue
            words = len(s["narration"].split())
            rate, d = R.fit_shot(lambda r, w=words: int(w * 60000 / r), R.fit_budget_ms(s))
            self.assertLessEqual(d, R.fit_budget_ms(s), s["id"])


class TestTimeline(unittest.TestCase):
    def test_frames_cover_cut(self):
        p = plan()["plan"]
        runs = R.segment_timeline(p["slots"], p["cues"])
        self.assertEqual(R.frame_count(), 5175)
        self.assertEqual(runs[0][0], 0)
        self.assertEqual(runs[-1][1], 5175)
        for a, b in zip(runs, runs[1:]):
            self.assertEqual(a[1], b[0])
        for f0, f1, si, ci in runs:
            t = R.frame_ms(f0)
            s = p["slots"][si]
            self.assertTrue(s["start_ms"] <= t < s["end_ms"])
            if ci is not None:
                self.assertTrue(p["cues"][ci][0] <= t < p["cues"][ci][1])
        shown = {ci for _, _, _, ci in runs if ci is not None}
        self.assertEqual(shown, set(range(R.EXPECT_CUES)))
        self.assertEqual({si for _, _, si, _ in runs}, set(range(11)))

    def test_title_has_no_caption(self):
        p = plan()["plan"]
        runs = R.segment_timeline(p["slots"], p["cues"])
        self.assertTrue(all(ci is None for f0, f1, si, ci in runs if si == 0))


class TestCues(unittest.TestCase):
    def test_real_cues_valid(self):
        p = plan()["plan"]
        self.assertEqual(R.validate_cues(p["cues"], p["slots"]), [])

    def mutate(self, fn):
        p = plan()["plan"]
        cues = [list(c) for c in p["cues"]]
        fn(cues)
        return R.validate_cues([tuple(c) for c in cues], p["slots"])

    def test_three_lines(self):
        self.assertTrue(self.mutate(lambda c: c[0].__setitem__(2, ["a", "b", "c"])))

    def test_long_line(self):
        self.assertTrue(self.mutate(lambda c: c[1].__setitem__(2, ["x" * 43])))

    def test_non_ascii(self):
        self.assertTrue(self.mutate(lambda c: c[1].__setitem__(2, ["caf\u00e9"])))

    def test_overlap(self):
        self.assertTrue(self.mutate(lambda c: c[2].__setitem__(0, c[1][1] - 50)))

    def test_misaligned_start(self):
        self.assertTrue(self.mutate(lambda c: c[0].__setitem__(0, c[0][0] + 200)))

    def test_crosses_boundary(self):
        self.assertTrue(self.mutate(lambda c: c[0].__setitem__(1, 17000)))

    def test_missing_cue(self):
        p = plan()["plan"]
        self.assertTrue(R.validate_cues(p["cues"][:-1], p["slots"]))

    def test_outside_cut(self):
        self.assertTrue(self.mutate(lambda c: c[-1].__setitem__(1, 172600)))


class TestPaths(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521ut-"))
        self.comp = os.path.join(self.tmp, "repo", "comp")
        os.makedirs(self.comp)
        os.mkdir(os.path.join(self.tmp, "repo", ".git"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def chk(self, out):
        return R.check_out_dir(out, self.comp, PACK)

    def test_new_and_empty_ok(self):
        new = os.path.join(self.tmp, "out")
        self.assertEqual(self.chk(new), new)
        os.mkdir(new)
        self.assertEqual(self.chk(new), new)

    def test_relative_and_dotdot(self):
        for bad in ("out", "./out", os.path.join(self.tmp, "a", "..", "out"), os.path.join(self.tmp, ".", "out"),
                    "", "/", self.tmp + "/o\x00ut", self.tmp + "/o\nut"):
            with self.assertRaises(R.Unsafe, msg=repr(bad)):
                self.chk(bad)

    def test_in_repo(self):
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(self.comp, "render"))
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(self.tmp, "repo", "render"))
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(self.tmp, "repo"))

    def test_symlink_leaf_and_parent(self):
        real = os.path.join(self.tmp, "real")
        os.mkdir(real)
        link = os.path.join(self.tmp, "link")
        os.symlink(real, link)
        with self.assertRaises(R.Unsafe):
            self.chk(link)
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(link, "out"))
        inrepo = os.path.join(self.tmp, "sneak")
        os.symlink(self.comp, inrepo)
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(inrepo, "out"))

    def test_fifo_file_nonempty(self):
        fifo = os.path.join(self.tmp, "fifo")
        os.mkfifo(fifo)
        with self.assertRaises(R.Unsafe):
            self.chk(fifo)
        f = os.path.join(self.tmp, "file")
        with open(f, "w") as h:
            h.write("x")
        with self.assertRaises(R.Unsafe):
            self.chk(f)
        d = os.path.join(self.tmp, "full")
        os.mkdir(d)
        with open(os.path.join(d, "x"), "w") as h:
            h.write("x")
        with self.assertRaises(R.Unsafe):
            self.chk(d)

    def test_missing_parent(self):
        with self.assertRaises(R.Unsafe):
            self.chk(os.path.join(self.tmp, "nope", "out"))

    def test_system_alias_allowed(self):
        if sys.platform != "darwin":
            self.skipTest("macOS alias")
        alias = "/" + "tmp"
        if not os.path.islink(alias):
            self.skipTest("no alias")
        d = tempfile.mkdtemp(prefix="v521ut-", dir=alias)
        try:
            self.assertEqual(self.chk(os.path.join(d, "out")), os.path.join(os.path.realpath(d), "out"))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_cli_rc2_and_empty_stdout(self):
        cases = [
            ["render", "--repo-root", str(COMP), "--out-dir", "relative"],
            ["render", "--repo-root", str(COMP), "--out-dir", str(COMP / "render")],
            ["render", "--repo-root", str(COMP), "--out-dir", os.path.join(self.tmp, "x", "..", "y")],
            ["render", "--repo-root", str(COMP), "--out-dir", os.path.join(self.tmp, "o"), "--voice", "-x;y"],
            ["qa", "--repo-root", str(COMP), "--out-dir", os.path.join(self.tmp, "missing")],
            ["render", "--repo-root", str(COMP)],
            ["bogus"],
            [],
        ]
        for argv in cases:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = R.main(argv)
            self.assertEqual(rc, 2, argv)
            self.assertEqual(out.getvalue(), "", argv)

    def test_cli_symlinked_parent_is_rc2(self):
        real = os.path.join(self.tmp, "real")
        os.mkdir(real)
        link = os.path.join(self.tmp, "link")
        os.symlink(real, link)
        for argv in (["render", "--repo-root", str(COMP), "--out-dir", os.path.join(link, "out")],
                     ["qa", "--repo-root", str(COMP), "--out-dir", os.path.join(link, "out")]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = R.main(argv)
            self.assertEqual((rc, out.getvalue()), (2, ""), argv)

    def test_qa_dir_guards(self):
        d = os.path.join(self.tmp, "render")
        os.mkdir(d)
        with self.assertRaises((R.Unsafe, OSError)):
            R.check_qa_dir(d, self.comp, PACK)
        for n in (R.OUT_MP4, R.OUT_SRT):
            with open(os.path.join(d, n), "wb") as h:
                h.write(b"x")
        self.assertEqual(R.check_qa_dir(d, self.comp, PACK), d)
        with open(os.path.join(d, R.OUT_QA), "wb") as h:
            h.write(b"{}")
        with self.assertRaises(R.Unsafe):
            R.check_qa_dir(d, self.comp, PACK)


EBUR = """[Parsed_ebur128_0 @ 0x1] t: 172.4  TARGET:-23 LUFS    M: -17.0 S: -16.2     I: -16.0 LUFS
[Parsed_ebur128_0 @ 0x1] Summary:

  Integrated loudness:
    I:         -16.1 LUFS
    Threshold: -26.4 LUFS

  Loudness range:
    LRA:         2.3 LU
    Threshold: -36.2 LUFS
    LRA low:   -17.4 LUFS
    LRA high:  -15.1 LUFS

  True peak:
    Peak:       -4.0 dBFS
"""

LOUDNORM = """[Parsed_loudnorm_0 @ 0x2]
{
	"input_i" : "-16.52",
	"input_tp" : "-4.54",
	"input_lra" : "2.40",
	"input_thresh" : "-26.61",
	"output_i" : "-15.95",
	"output_tp" : "-4.04",
	"output_lra" : "2.30",
	"output_thresh" : "-26.03",
	"normalization_type" : "linear",
	"target_offset" : "-0.05"
}
"""


def _box(t, payload=b""):
    return struct.pack(">I4s", 8 + len(payload), t) + payload


def _png(w, h, chunks=()):
    def chunk(t, body):
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xffffffff)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    for t, b in chunks:
        out += chunk(t, b)
    return out + chunk(b"IEND", b"")


def _probe(**over):
    v = {"codec_type": "video", "codec_name": "h264", "profile": "High", "pix_fmt": "yuv420p", "width": 1920,
         "height": 1080, "r_frame_rate": "30/1", "avg_frame_rate": "30/1", "nb_frames": "5175",
         "tags": {"language": "und", "handler_name": "VideoHandler", "vendor_id": "[0][0][0][0]"}}
    a = {"codec_type": "audio", "codec_name": "aac", "profile": "LC", "sample_rate": "48000", "channels": 2,
         "channel_layout": "stereo", "tags": {"language": "und", "handler_name": "SoundHandler"}}
    f = {"duration": "172.500000", "tags": {"major_brand": "isom", "minor_version": "512",
                                            "compatible_brands": "isomiso2avc1mp41"}}
    v.update(over.get("v", {}))
    a.update(over.get("a", {}))
    f.update(over.get("f", {}))
    return {"streams": [v, a] + over.get("extra", []), "format": f}


def _failed(checks):
    return {c["check"] for c in checks if c["status"] == "fail"}


class TestParsers(unittest.TestCase):
    def test_ebur128(self):
        e = R.parse_ebur128(EBUR)
        self.assertEqual(e, {"integrated_lufs": -16.1, "lra_lu": 2.3, "true_peak_dbtp": -4.0})
        with self.assertRaises(R.RenderFail):
            R.parse_ebur128("no summary here")
        with self.assertRaises(R.RenderFail):
            R.parse_ebur128("Summary:\n I: -16.0 LUFS\n")

    def test_loudnorm(self):
        d = R.parse_loudnorm_json("noise " + LOUDNORM)
        self.assertEqual(d["normalization_type"], "linear")
        for bad in ("", "{oops}", '{"input_i": "1"}'):
            with self.assertRaises(R.RenderFail):
                R.parse_loudnorm_json(bad)

    def test_silence(self):
        txt = ("[silencedetect @ 0x3] silence_start: 0\n"
               "[silencedetect @ 0x3] silence_end: 3.15 | silence_duration: 3.15\n"
               "[silencedetect @ 0x3] silence_start: 170.0\n")
        runs = R.parse_silence(txt)
        self.assertEqual(len(runs), 2)
        self.assertAlmostEqual(runs[0][2], 3.15)
        self.assertAlmostEqual(runs[1][2], 2.5)
        self.assertEqual(R.parse_silence("nothing"), [])

    def test_black(self):
        txt = "[blackdetect @ 0x4] black_start:10.0 black_end:10.8 black_duration:0.8\n"
        self.assertEqual(R.parse_black(txt), [(10.0, 10.8, 0.8)])
        self.assertEqual(R.parse_black(""), [])

    def test_maxvol(self):
        self.assertEqual(R.parse_maxvol("[Parsed_volumedetect_0] max_volume: -4.1 dB\n"), -4.1)
        self.assertEqual(R.parse_maxvol("max_volume: -9.0 dB\nmax_volume: 0.0 dB\n"), 0.0)
        with self.assertRaises(R.RenderFail):
            R.parse_maxvol("")

    def test_atoms_faststart(self):
        good = _box(b"ftyp", b"isom") + _box(b"moov", b"x" * 20) + _box(b"free") + _box(b"mdat", b"y" * 50)
        bad = _box(b"ftyp", b"isom") + _box(b"mdat", b"y" * 50) + _box(b"moov", b"x" * 20)
        self.assertEqual(R.mp4_top_atoms(good), ["ftyp", "moov", "free", "mdat"])
        self.assertTrue(R.faststart_ok(R.mp4_top_atoms(good)))
        self.assertFalse(R.faststart_ok(R.mp4_top_atoms(bad)))
        self.assertFalse(R.faststart_ok(["ftyp", "mdat"]))
        self.assertEqual(R.mp4_top_atoms(struct.pack(">I4s", 4, b"junk") + b"rest"), [])
        tmp = tempfile.mkdtemp(prefix="v521ut-")
        try:
            p = os.path.join(tmp, "a.mp4")
            with open(p, "wb") as h:
                h.write(good)
            types, moov = R.mp4_atoms_file(p)
            self.assertEqual(types, ["ftyp", "moov", "free", "mdat"])
            self.assertEqual(len(moov), 28)
        finally:
            shutil.rmtree(tmp)

    def test_png_info(self):
        w, h, texts = R.png_info(_png(2880, 1350))
        self.assertEqual((w, h, texts), (2880, 1350, []))
        z = b"Comment\x00\x00" + zlib.compress(b"hello")
        _, _, texts = R.png_info(_png(1, 1, [(b"tEXt", b"Software\x00x"), (b"zTXt", z)]))
        self.assertEqual(len(texts), 2)
        self.assertIn("hello", texts[1])
        with self.assertRaises(R.RenderFail):
            R.png_info(b"GIF89a")

    def test_probe_good(self):
        checks, summary = R.check_probe(_probe())
        self.assertEqual(_failed(checks), set())
        self.assertEqual(summary["duration_s"], 172.5)

    def test_probe_bad_variants(self):
        cases = {
            "video_codec": {"v": {"profile": "Main"}},
            "video_size": {"v": {"width": 1280}},
            "video_pix_fmt": {"v": {"pix_fmt": "yuv444p"}},
            "video_fps": {"v": {"r_frame_rate": "30000/1001"}},
            "audio_codec": {"a": {"profile": "HE-AAC"}},
            "audio_format": {"a": {"channels": 1}},
            "duration": {"f": {"duration": "172.7"}},
            "metadata_stripped": {"f": {"tags": {"title": "x", "major_brand": "isom"}}},
            "stream_count": {"extra": [{"codec_type": "subtitle"}]},
        }
        for name, over in cases.items():
            checks, _ = R.check_probe(_probe(**over))
            self.assertIn(name, _failed(checks), name)
        checks, _ = R.check_probe({"streams": [], "format": {}})
        self.assertIn("duration", _failed(checks))

    def test_probe_text(self):
        t = R.probe_text(_probe())
        self.assertIn("major_brand=isom", t)
        self.assertIn("handler_name=VideoHandler", t)

    def test_guard_filters(self):
        R.guard_filters(["-vf", "fps=1/6,scale=480:-2,tile=6x5"])
        R.guard_filters(["-af", "loudnorm=I=-16:TP=-2.0", "-c:a", "aac"])
        for bad in ("subtitles=a.srt", "fps=30,drawtext=text=x", "[0:v]ass=a.ass", "scale=1:1, subtitles =x"):
            with self.assertRaises(R.RenderFail, msg=bad):
                R.guard_filters(["-vf", bad])


class TestLeaks(unittest.TestCase):
    def test_clean(self):
        hits = R.leak_hits("AI Fur Good v5.2.1 demo, 41 cues", None, PACK._COMMERCIAL)
        self.assertEqual(sum(hits.values()), 0)

    def test_each_class(self):
        home = "/" + "Users/someone/x"
        temp = "/" + "var/folders/ab/T/x"
        tmp2 = "/" + "tmp/x"
        com = PACK._COMMERCIAL[1].upper()
        h = R.leak_hits("a" + "@" + "b.org " + home + " " + temp + " " + tmp2 + " " + com + " caf\u00e9", None,
                        PACK._COMMERCIAL)
        self.assertEqual(h["emails"], 1)
        self.assertEqual(h["home_paths"], 1)
        self.assertEqual(h["temp_paths"], 2)
        self.assertEqual(h["commercial_terms"], 1)
        self.assertEqual(h["non_ascii"], 1)

    def test_ids_case_insensitive(self):
        ids = {6: {"abc123"}, 9: {"zz9900aa1"}}
        h = R.leak_hits("x ABC123 y zz9900aa1", ids, ())
        self.assertEqual(h["ids"], 2)
        self.assertEqual(R.leak_hits("no ids", ids, ())["ids"], 0)


class TestHygiene(unittest.TestCase):
    def test_no_assert_and_ascii(self):
        import ast
        for p in (SCRIPT, Path(__file__)):
            src = p.read_text(encoding="utf-8")
            if p == SCRIPT:
                self.assertFalse(any(isinstance(n, ast.Assert) for n in ast.walk(ast.parse(src))))
            self.assertTrue(all(ord(c) < 128 for c in src), p.name)
            h = R.leak_hits(src, None, PACK._COMMERCIAL)
            self.assertEqual((h["emails"], h["home_paths"], h["temp_paths"], h["commercial_terms"]), (0, 0, 0, 0),
                             p.name)

    def test_no_network_imports(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for mod in ("socket", "urllib", "http.client", "requests", "ssl"):
            self.assertNotIn("import " + mod, src)

    def test_never_uses_text_filters(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for f in ("drawtext=", "subtitles=", "ass="):
            self.assertNotIn('"' + f, src)
            self.assertNotIn("," + f, src)


# ------------------------------------------------------------------------------------------- Delta-1 regressions

def _band(n, bottom=988, light=244, dark=20, gap_ink=None):
    """n gray caption-band crops: rows up to `bottom` carry a dark box, the rest are light; gap_ink puts one dark
    pixel on that row."""
    out = b""
    for _ in range(n):
        for r in range(R.BAND_ROWS):
            y = R.BAND_Y0 + r
            if bottom is not None and y <= bottom:
                row = bytes([dark]) * R.WIDTH
            else:
                row = bytes([light]) * R.WIDTH
            if gap_ink is not None and y == gap_ink:
                row = bytes([light]) * (R.WIDTH - 1) + bytes([dark])
            out += row
    return out


EBUR_OK = EBUR.replace("-16.1 LUFS\n    Threshold: -26.4", "-16.0 LUFS\n    Threshold: -26.4")


class FakeTools:
    """Stands in for ffmpeg/ffprobe: canned analysis text, a synthetic contact sheet, a synthetic caption band."""
    ffmpeg = "ffmpeg"

    def __init__(self, band, probe=None):
        self.band = band
        self.probe = probe or _probe()
        self.band_frames = None

    def probe_json(self, path):
        return self.probe

    def ff(self, *args, **kw):
        joined = " ".join(str(a) for a in args)
        if "ebur128" in joined:
            return "", EBUR_OK
        if "volumedetect" in joined:
            return "", "max_volume: -4.1 dB\n"
        if "tile=" in joined:
            with open(args[-1], "wb") as h:
                h.write(_png(2880, 1350))
        return "", ""

    def caption_band(self, path, frames):
        self.band_frames = list(frames)
        return self.band(len(frames)) if callable(self.band) else self.band

    def version(self):
        return "9.0.1"


class TestI1CaptionLayout(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521ut-"))
        with open(os.path.join(self.tmp, R.OUT_MP4), "wb") as h:
            h.write(_box(b"ftyp", b"isom") + _box(b"moov", b"x" * 20) + _box(b"free") + _box(b"mdat", b"y" * 50))
        with open(os.path.join(self.tmp, R.OUT_SRT), "wb") as h:
            h.write(plan()["plan"]["srt"].encode("utf-8"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def qa(self, band, render_info=None):
        tools = FakeTools(band)
        ok, qa = R.run_qa(tools, self.tmp, plan()["plan"], PACK, None, render_info)
        return tools, {c["check"]: c for c in qa["checks"]}, qa

    def test_caption_frames_one_per_cue(self):
        p = plan()["plan"]
        frames = R.caption_frames(p["cues"])
        self.assertEqual(len(frames), R.EXPECT_CUES)
        for f, (a, b, _) in zip(frames, p["cues"]):
            self.assertTrue(a <= R.frame_ms(f) < b)

    def test_standalone_qa_measures_and_passes_clean_video(self):
        tools, checks, qa = self.qa(lambda n: _band(n))
        self.assertEqual(checks["caption_layout"]["status"], "pass")
        self.assertIn("measured on %d decoded frames" % R.EXPECT_CUES, checks["caption_layout"]["detail"])
        self.assertEqual(len(tools.band_frames), R.EXPECT_CUES)
        self.assertIsNone(qa["render"])
        self.assertEqual(qa["caption_layout_measured"]["box_bottom_max_y"], 988)
        self.assertEqual(qa["upload_gate"]["status"], "HOLD_OWNER_REVIEW")

    def test_standalone_qa_never_false_passes(self):
        for band in (lambda n: _band(n, bottom=1000),             # box reaches into the footer gap
                     lambda n: _band(n, bottom=989),              # one row too low
                     lambda n: _band(n, gap_ink=998),             # caption ink in the gap
                     lambda n: _band(n, bottom=None),             # no caption burned at all
                     lambda n: _band(n)[:-1],                     # short decode
                     lambda n: b""):
            _, checks, qa = self.qa(band)
            self.assertEqual(checks["caption_layout"]["status"], "fail")
            self.assertEqual(qa["verdict"], "V521_RENDER_QA_HOLD")
            os.remove(os.path.join(self.tmp, R.OUT_QA))
            os.remove(os.path.join(self.tmp, R.OUT_SHEET))

    def test_render_mode_also_needs_drawn_bound(self):
        _, checks, _ = self.qa(lambda n: _band(n), {"video": {"caption_box_bottom_max_y": 990}})
        self.assertEqual(checks["caption_layout"]["status"], "fail")
        os.remove(os.path.join(self.tmp, R.OUT_QA))
        os.remove(os.path.join(self.tmp, R.OUT_SHEET))
        _, checks, _ = self.qa(lambda n: _band(n), {"video": {"caption_box_bottom_max_y": 988}})
        self.assertEqual(checks["caption_layout"]["status"], "pass")

    def test_measure_pure(self):
        ok, _, m = R.measure_caption_band(_band(3), 3)
        self.assertTrue(ok)
        self.assertEqual((m["frames_without_box"], m["footer_gap_min_gray"]), (0, 244))
        self.assertFalse(R.measure_caption_band(_band(3), 0)[0])
        mixed = _band(1) + _band(1, bottom=None)
        ok, _, m = R.measure_caption_band(mixed, 2)
        self.assertFalse(ok)
        self.assertEqual(m["frames_without_box"], 1)

    def test_band_command_is_filter_safe(self):
        frames = R.caption_frames(plan()["plan"]["cues"])
        vf = "select='%s',crop=%d:%d:0:%d,format=gray" % ("+".join("eq(n,%d)" % f for f in frames), R.WIDTH,
                                                         R.BAND_ROWS, R.BAND_Y0)
        R.guard_filters(["-vf", vf])


def _chars(size):
    """A Pillow-free width model close to Avenir Next Demi Bold (about 0.51 em a character)."""
    return lambda t: len(t) * size * 0.51


class TestI2Cards(unittest.TestCase):
    def slots(self):
        return plan()["plan"]["slots"]

    def test_s04_language_run_is_one_bullet(self):
        items = R.card_items(self.slots()[4], plan()["plan"]["links"])
        self.assertEqual(items[0], "EN, BM and ZH poster")
        self.assertEqual(len(items), 4)
        self.assertNotIn("EN", items[1:])
        self.assertNotIn("BM", items)

    def test_other_slots_split_as_before(self):
        links = plan()["plan"]["links"]
        counts = [len(R.card_items(s, links)) for s in self.slots()]
        self.assertEqual(counts, [3, 2, 3, 3, 4, 3, 3, 5, 3, 4, 6])
        self.assertEqual(R.card_items({"chapter": "hook", "onscreen": "EN | BM"}, links), ["EN | BM"])
        self.assertEqual(R.card_items({"chapter": "hook", "onscreen": "a | EN | b"}, links), ["a", "EN | b"])

    def test_s10_url_forces_a_smaller_size_and_fits(self):
        s10 = self.slots()[10]
        items = R.card_items(s10, plan()["plan"]["links"])
        size, blocks, lh, gap, h = R.fit_body(items, _chars, s10["id"])
        width = R.CARD_WIDTH - R.TEXT_INDENT
        self.assertLessEqual(size, 48)
        self.assertTrue(all(_chars(size)(ln) <= width for b in blocks for ln in b))
        self.assertLessEqual(h, R.CARD_BOTTOM - R.CARD_TOP)
        url = plan()["plan"]["links"][1]
        self.assertGreater(_chars(52)(url), width)

    def test_every_real_card_fits_both_ways(self):
        links = plan()["plan"]["links"]
        width = R.CARD_WIDTH - R.TEXT_INDENT
        for s in self.slots()[1:]:
            size, blocks, _, _, h = R.fit_body(R.card_items(s, links), _chars, s["id"])
            self.assertTrue(all(_chars(size)(ln) <= width for b in blocks for ln in b), s["id"])

    def test_long_token_fails_closed(self):
        with self.assertRaises(R.RenderFail):
            R.fit_body(["URL: https://example.com/" + "a" * 120], _chars, "S99")
        with self.assertRaises(R.RenderFail):
            R.fit_body([], _chars, "S99")

    def test_wrap(self):
        m = _chars(10)
        self.assertEqual(R.wrap_words("aa bb cc", m, 30), ["aa bb", "cc"])
        self.assertEqual(R.wrap_words("x" * 30, m, 50), ["x" * 30])


class TestN2TitleCaption(unittest.TestCase):
    def test_title(self):
        R.check_title(["AI Fur Good v5.2.1", "Academic entry", "All examples synthetic"], _chars(120), _chars(56))
        for items in ([], ["  "], ["x" * 50], ["ok", "y" * 70], ["ok", "fine", "z" * 60]):
            with self.assertRaises(R.RenderFail, msg=repr(items)):
                R.check_title(items, _chars(120), _chars(56))
        self.assertEqual(R.card_items({"chapter": "title", "onscreen": "  | "}, ["a", "b"]), [])

    def test_caption_rejects_blank_lines_before_drawing(self):
        cards = R.Cards.__new__(R.Cards)
        for lines in (["   "], ["ok", " "], [], ["a", "b", "c"], ["x" * 43]):
            with self.assertRaises(R.RenderFail, msg=repr(lines)):
                cards.caption(None, lines)


class TestI3QaDir(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521ut-"))
        self.comp = os.path.join(self.tmp, "repo", "comp")
        os.makedirs(self.comp)
        os.mkdir(os.path.join(self.tmp, "repo", ".git"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def media(self, d):
        os.makedirs(d)
        for n in (R.OUT_MP4, R.OUT_SRT):
            with open(os.path.join(d, n), "wb") as h:
                h.write(b"x")
        return d

    def test_other_git_checkouts_refused(self):
        other = os.path.join(self.tmp, "other_git_repo")
        os.makedirs(other)
        with open(os.path.join(other, ".git"), "w") as h:
            h.write("gitdir: elsewhere\n")
        sub = self.media(os.path.join(other, "sub"))
        with self.assertRaises(R.Unsafe):
            R.check_qa_dir(sub, self.comp, PACK)
        other2 = os.path.join(self.tmp, "other2")
        os.makedirs(os.path.join(other2, ".git"))
        with self.assertRaises(R.Unsafe):
            R.check_qa_dir(self.media(os.path.join(other2, "deep", "sub")), self.comp, PACK)

    def test_control_chars_and_root(self):
        for name in ("bad\ndir", "bad\x7fdir", "bad\x01dir"):
            d = self.media(os.path.join(self.tmp, name))
            with self.assertRaises(R.Unsafe, msg=repr(name)):
                R.check_qa_dir(d, self.comp, PACK)
        for bad in ("", "/", "relative", None):
            with self.assertRaises(R.Unsafe, msg=repr(bad)):
                R.check_qa_dir(bad, self.comp, PACK)

    def test_trailing_slash_ok(self):
        d = self.media(os.path.join(self.tmp, "render"))
        self.assertEqual(R.check_qa_dir(d + os.sep, self.comp, PACK), d)

    def test_abs_input_rejects_del(self):
        with self.assertRaises(R.Unsafe):
            R._abs_input(os.path.join(self.tmp, "foo\x7fbar"), "--repo-root")
        self.assertEqual(R._abs_input(self.tmp, "--repo-root"), self.tmp)

    def test_cli_rc2_empty_stdout(self):
        other = os.path.join(self.tmp, "other_git_repo")
        os.makedirs(os.path.join(other, ".git"))
        cases = [self.media(os.path.join(other, "sub")), self.media(os.path.join(self.tmp, "bad\ndir")),
                 self.media(os.path.join(self.tmp, "bad\x7fdir"))]
        for d in cases:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = R.main(["qa", "--repo-root", str(COMP), "--out-dir", d])
            self.assertEqual((rc, out.getvalue()), (2, ""), repr(d))
            self.assertFalse(os.path.exists(os.path.join(d, R.OUT_SHEET)))
            self.assertFalse(os.path.exists(os.path.join(d, R.OUT_QA)))


class TestI4Guards(unittest.TestCase):
    def test_guard_filters_instance_and_bare(self):
        for bad in ("drawtext@cap=text=hello", "subtitles@en=a.srt", "ass@1=a.ass", "drawtext", "fps=30,drawtext",
                    "drawtext,fps=30", "[0:v]ass[out]", "DrawText=text=x", "scale=1:1; subtitles @ x = y",
                    "fps=1,subtitles@x"):
            with self.assertRaises(R.RenderFail, msg=bad):
                R.guard_filters(["-vf", bad])
        for ok in ("fps=1/6,scale=480:-2,tile=6x5", "aresample=48000,adelay=150:all=1,apad", "/x/ass/a.mp4",
                   "class.wav", "-c:a", "aac", "anullsrc=r=48000:cl=stereo", "bass=g=3"):
            R.guard_filters(["-i", ok])

    def test_loudnorm_values_must_be_finite_numbers(self):
        base = {"input_i": "-16.52", "input_tp": "-4.54", "input_lra": "2.40", "input_thresh": "-26.61",
                "target_offset": "-0.05"}
        R.parse_loudnorm_json(json.dumps(base))
        for k, v in (("input_i", "-16,drawtext@a=text=pwn"), ("input_tp", "-inf"), ("input_lra", "inf"),
                     ("input_thresh", "nan"), ("target_offset", ""), ("input_i", -16.5), ("input_i", None),
                     ("input_tp", "1e3"), ("input_i", " -16")):
            d = dict(base)
            d[k] = v
            with self.assertRaises(R.RenderFail, msg="%s=%r" % (k, v)):
                R.parse_loudnorm_json(json.dumps(d))
        with self.assertRaises(R.RenderFail):
            R.parse_loudnorm_json("[1, 2]{}")

    def test_non_finite_analysis_values_fail_closed(self):
        with self.assertRaises(R.RenderFail):
            R.parse_ebur128("Summary:\n  I: -inf LUFS\n  LRA: 0.0 LU\n  True peak:\n    Peak: -inf dBFS\n")
        with self.assertRaises(R.RenderFail):
            R.parse_ebur128("Summary:\n  I: -16.0 LUFS\n  LRA: 0.0 LU\n  True peak:\n    Peak: -inf dBFS\n")
        with self.assertRaises(R.RenderFail):
            R.parse_maxvol("max_volume: -inf dB\n")
        with self.assertRaises(R.RenderFail):
            R.parse_silence("silence_start: -inf\n")
        with self.assertRaises(R.RenderFail):
            R.parse_black("black_start:inf black_end:inf black_duration:inf\n")

    def mp4(self, data, **kw):
        tmp = tempfile.mkdtemp(prefix="v521ut-")
        try:
            p = os.path.join(tmp, "a.mp4")
            with open(p, "wb") as h:
                h.write(data)
            return R.mp4_atoms_file(p, **kw)
        finally:
            shutil.rmtree(tmp)

    def test_mp4_atoms_fail_closed(self):
        good = _box(b"ftyp", b"isom") + _box(b"moov", b"x" * 20) + _box(b"mdat", b"y")
        self.assertEqual(self.mp4(good)[0], ["ftyp", "moov", "mdat"])
        big = struct.pack(">I4sQ", 1, b"ftyp", 24) + b"isomisom" + _box(b"moov", b"x") + _box(b"mdat")
        self.assertEqual(self.mp4(big)[0], ["ftyp", "moov", "mdat"])
        for bad in (struct.pack(">I4s", 1, b"ftyp") + b"\x00\x00",            # truncated 64-bit header
                    struct.pack(">I4sQ", 1, b"ftyp", 8) + _box(b"moov"),       # 64-bit size below its header
                    good + b"\x00\x00\x00",                                    # trailing junk
                    good[:-1],                                                 # box runs past the end
                    struct.pack(">I4s", 4, b"ftyp"),                           # size below header
                    good + _box(b"moov", b"z")):                               # second moov
            with self.assertRaises(R.RenderFail, msg=repr(bad[:24])):
                self.mp4(bad)
        with self.assertRaises(R.RenderFail):
            self.mp4(good, max_moov=16)
        self.assertEqual(R.MAX_MOOV, 64 * 1024 * 1024)

    def test_mp4_struct_error_is_rc1_not_traceback(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521ut-"))
        try:
            with open(os.path.join(tmp, R.OUT_MP4), "wb") as h:
                h.write(struct.pack(">I4s", 1, b"ftyp") + b"\x00\x00")
            with open(os.path.join(tmp, R.OUT_SRT), "wb") as h:
                h.write(plan()["plan"]["srt"].encode("utf-8"))
            with mock.patch.object(R, "Tools", lambda need_say=False: FakeTools(lambda n: _band(n))):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    rc = R.main(["qa", "--repo-root", str(COMP), "--out-dir", tmp])
            self.assertEqual((rc, out.getvalue()), (1, ""))
            self.assertIn("fail closed", err.getvalue())
            self.assertFalse(os.path.exists(os.path.join(tmp, R.OUT_QA)))
        finally:
            shutil.rmtree(tmp)

    def test_png_fail_closed(self):
        sig = b"\x89PNG\r\n\x1a\n"
        for bad in (sig + struct.pack(">I4s", 4, b"IHDR") + b"1234" + b"\x00" * 4,
                    _png(1, 1)[:-12],
                    _png(1, 1, [(b"zTXt", b"Key\x00\x00notzlib!")]),
                    _png(1, 1, [(b"zTXt", b"Key")]),
                    _png(1, 1, [(b"zTXt", b"Key\x00\x00" + zlib.compress(b"a" * (R.MAX_PNG_TEXT + 10)))]),
                    _png(1, 1, [(b"iTXt", b"Key\x00\x01\x00en\x00\x00" + b"garbage")]),
                    _png(1, 1, [(b"iTXt", b"Key\x00\x02\x00en\x00\x00x")]),
                    _png(1, 1, [(b"iTXt", b"Key")]),
                    _png(1, 1, [(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))]),
                    sig + b"\x00" * 5):
            with self.assertRaises(R.RenderFail, msg=repr(bad[:40])):
                R.png_info(bad)

    def test_compressed_itxt_is_scanned(self):
        leak = ("/" + "Users/someone/secret").encode("ascii")
        chunk = b"Comment\x00\x01\x00en\x00\x00" + zlib.compress(leak)
        _, _, texts = R.png_info(_png(1, 1, [(b"iTXt", chunk)]))
        self.assertEqual(R.leak_hits("\n".join(texts), None, ())["home_paths"], 1)
        plain = b"Comment\x00\x00\x00en\x00\x00" + leak
        _, _, texts = R.png_info(_png(1, 1, [(b"iTXt", plain)]))
        self.assertEqual(R.leak_hits("\n".join(texts), None, ())["home_paths"], 1)


class TestI5EscapedPaths(unittest.TestCase):
    def test_json_escaped_home_paths(self):
        bs = chr(92)
        win = json.dumps({"err": "C:" + bs + "Users" + bs + "alice" + bs + "file.txt"}, ensure_ascii=True)
        esc = bs + "/" + "Users" + bs + "/" + "alice"
        uni = bs + "u002f" + "Users" + bs + "u002f" + "alice"
        uni_win = "C:" + bs + "u005c" + "Users" + bs + "u005calice"
        runs = "C:" + bs * 4 + "Users" + bs * 8 + "alice"
        tmp = json.dumps({"p": "/" + "tmp/x"}).replace("/", bs + "/")
        for s in (win, esc, uni, uni_win, runs):
            self.assertEqual(R.leak_hits(s, None, PACK._COMMERCIAL)["home_paths"], 1, s)
        for s in (win, esc, runs):
            self.assertEqual(len(PACK.identity_hits(s)), 1, s)
        self.assertEqual(R.leak_hits(tmp, None, ())["temp_paths"], 1)
        self.assertEqual(R.path_view(bs + bs + "/" + "users"), "/" + "users")

    def test_qa_json_decoded_leaves_scanned(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521ut-"))
        try:
            with open(os.path.join(tmp, R.OUT_MP4), "wb") as h:
                h.write(_box(b"ftyp", b"isom") + _box(b"moov", b"x" * 20) + _box(b"mdat", b"y"))
            with open(os.path.join(tmp, R.OUT_SRT), "wb") as h:
                h.write(plan()["plan"]["srt"].encode("utf-8"))
            tools = FakeTools(lambda n: _band(n))
            tools.version = lambda: "C:" + chr(92) + "Users" + chr(92) + "x"
            with self.assertRaises(R.RenderFail):
                R.run_qa(tools, tmp, plan()["plan"], PACK, None, None)
            self.assertFalse(os.path.exists(os.path.join(tmp, R.OUT_QA)))
        finally:
            shutil.rmtree(tmp)


class TestN1FitShot(unittest.TestCase):
    def test_zero_or_negative_duration_fails_closed(self):
        for d in (0, -5):
            with self.assertRaises(R.RenderFail):
                R.fit_shot(lambda r, d=d: d, 13000)

    def test_rate_max_is_probed_before_failing(self):
        calls = []

        def synth(r):
            calls.append(r)
            return 10000 if r >= 260 else 13260

        rate, d = R.fit_shot(synth, 13250, start=140)
        self.assertEqual((rate, d), (260, 10000))
        self.assertIn(R.RATE_MAX, calls)
        with self.assertRaises(R.RenderFail):
            R.fit_shot(lambda r: 13260, 13250, start=140)


class TestN3N4(unittest.TestCase):
    def test_nb_frames_checked(self):
        self.assertNotIn("video_frames", _failed(R.check_probe(_probe())[0]))
        for nb in ("5174", "x", None, True, 5176):
            checks, _ = R.check_probe(_probe(v={"nb_frames": nb}))
            self.assertIn("video_frames", _failed(checks), repr(nb))
        self.assertNotIn("video_frames", _failed(R.check_probe(_probe(v={"nb_frames": 5175}))[0]))

    def test_silence_uses_probed_duration(self):
        runs = R.parse_silence("silence_start: 165.0\n", total_s=171.0)
        self.assertEqual(runs, [(165.0, 171.0, 6.0)])

    def test_encoder_threads_pinned(self):
        src = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"-threads", "1"', src)


class TestDelta2(unittest.TestCase):
    PROBES = (
        "drawtext" + " " * 72000 + "x",
        "drawtext@" + " " * 72000 + "]",
        "subtitles" + " " * 72000 + "x",
        "ass@" + " " * 72000 + "]",
        "fps=1," + "drawtext" + " " * 72000 + "]",
        "[0:v]" + "drawtext@" + "\t" * 72000 + "x",
    )

    def test_forbidden_re_linear_on_whitespace_runs(self):
        import time
        worst = 0.0
        for probe in self.PROBES:
            t0 = time.process_time()
            try:
                R.guard_filters(["-vf", probe])
            except R.RenderFail:
                pass
            worst = max(worst, time.process_time() - t0)
        self.assertLess(worst, 0.25, "guard_filters took %.3f s on a 72 KiB probe" % worst)

    def test_forbidden_re_still_catches_spaced_forms(self):
        for bad in ("drawtext" + " " * 5000 + "=text=x", "drawtext@" + " " * 5000 + "=x",
                    "fps=1,drawtext" + " " * 5000, "drawtext" + " " * 5000 + ",fps=1"):
            with self.assertRaises(R.RenderFail):
                R.guard_filters(["-vf", bad])

    def test_ztxt_method_byte_must_be_zero(self):
        good = b"Comment\x00\x00" + zlib.compress(b"hello")
        self.assertIn("hello", R.png_info(_png(1, 1, [(b"zTXt", good)]))[2][0])
        with self.assertRaises(R.RenderFail):
            R.png_info(_png(1, 1, [(b"zTXt", b"Comment\x00\x01" + zlib.compress(b"hello"))]))

    def test_truncated_zlib_stream_refused(self):
        cut = zlib.compress(b"hello world")[:-4]
        for chunk in ((b"zTXt", b"Comment\x00\x00" + cut), (b"iTXt", b"Comment\x00\x01\x00en\x00\x00" + cut)):
            with self.assertRaises(R.RenderFail, msg=chunk[0]):
                R.png_info(_png(1, 1, [chunk]))


class TestB1SpokenForm(unittest.TestCase):
    """Item 536 B-1: the Kokoro text is digit-free, so misaki never needs num2words (LGPL)."""

    def test_number_words(self):
        self.assertEqual(R.number_words(0), "zero")
        self.assertEqual(R.number_words(42), "forty two")
        self.assertEqual(R.number_words(100), "one hundred")
        self.assertEqual(R.number_words(4197), "four thousand one hundred ninety seven")
        self.assertEqual(R.number_words(15000), "fifteen thousand")
        self.assertEqual(R.number_words(20261227), "twenty million two hundred sixty one thousand two hundred "
                                                   "twenty seven")
        for bad in (-1, 10 ** 12, True, 1.5, "7"):
            with self.assertRaises(R.RenderFail):
                R.number_words(bad)

    def test_spoken_forms(self):
        cases = {
            "28% of listings": "twenty eight percent of listings",
            "holds 42.3% of all 100+ day waits": "holds forty two point three percent of all one hundred plus day "
                                                 "waits",
            "band R3, band R2": "band R three, band R two",
            "campaign, RM250, illustrative": "campaign, two hundred fifty ringgit, illustrative",
            "$0 hosting": "zero dollars hosting",
            "$0.0847 per 1,000 monthly users": "eight point four seven cents per one thousand monthly users",
            "In v5.3, the v5.3.1 teacher": "In version five point three, the version five point three point one "
                                           "teacher",
            "slope 1.169.": "slope one point one six nine.",
            "in 119.8 milliseconds": "in one hundred nineteen point eight milliseconds",
            "WCAG contrast": "W C A G contrast",
            "Bahasa Melayu": "Bah-hah-sah Mah-lie-you",
        }
        for text, want in cases.items():
            self.assertEqual(R.spoken_text(text), want, text)
        self.assertEqual(R.spoken_text("Bahasa Melayu, WCAG", respell=False), "Bahasa Melayu, WCAG")

    def test_whole_script_is_digit_free_and_ascii(self):
        for s in plan()["plan"]["slots"]:
            for sent in R.split_spoken_sentences(s["narration"]):
                out = R.spoken_text(sent)
                self.assertFalse(any(c.isdigit() for c in out), out)
                self.assertTrue(out.isascii())

    def test_surviving_digit_fails_closed(self):
        with self.assertRaises(R.RenderFail):
            R.spoken_text("version 1.2.3.4.5")
        with self.assertRaises(R.RenderFail):
            R.spoken_text("x1")


class TestI6AsrWer(unittest.TestCase):
    def test_asr_words_normalise_both_sides(self):
        self.assertEqual(R.asr_words("The app's card: 61%, band R3."),
                         ["the", "apps", "card", "sixty", "one", "percent", "band", "r", "three"])
        self.assertEqual(R.asr_words("the Writeup, the walkthrough"), ["the", "write", "up", "the", "walk", "through"])
        self.assertEqual(R.asr_words("the write-up, the walk through"), ["the", "write", "up", "the", "walk",
                                                                          "through"])
        self.assertEqual(R.asr_words("boosts 1,4 of 5"), ["boosts", "one", "four", "of", "five"])
        self.assertEqual(R.asr_words("$0.0847"), R.asr_words("8.47 cents"))

    def test_wer(self):
        self.assertEqual(R.word_error_rate(["a", "b", "c"], ["a", "b", "c"]), (0, 3))
        self.assertEqual(R.word_error_rate(["a", "b", "c"], ["a", "x", "c", "d"]), (2, 3))
        self.assertEqual(R.word_error_rate(["a", "b"], []), (2, 2))
        with self.assertRaises(R.RenderFail):
            R.word_error_rate([], ["a"])

    def _slots(self):
        return [{"id": "S00", "narration": ""}, {"id": "S01", "narration": "Band R3 has 61% risk."},
                {"id": "S02", "narration": "Nothing is published automatically."}]

    def test_run_asr_pending_without_interpreter(self):
        rec = R.run_asr(self._slots(), {}, None, None)
        self.assertEqual(rec["status"], R.ASR_PENDING)

    def _fake_run(self, stdout, rc=0):
        def run(argv, **kw):
            self.argv, self.env = argv, kw.get("env")
            return subprocess.CompletedProcess(argv, rc, stdout.encode("utf-8"), b"")
        return run

    def test_run_asr_pass_fail_and_malformed(self):
        wavs = {"S01": "/x/S01.wav", "S02": "/x/S02.wav"}
        good = json.dumps({"engine": "fake", "text": {"S01": "Band R3 has 61% risk.",
                                                      "S02": "Nothing is published automatically."}})
        with mock.patch.object(R.subprocess, "run", self._fake_run(good)):
            rec = R.run_asr(self._slots(), wavs, "/py", "/model")
        self.assertEqual((rec["status"], rec["edits"], rec["wer"]), (R.ASR_PASS, 0, 0.0))
        self.assertEqual(self.env["HF_HUB_OFFLINE"], "1")
        self.assertIn("--model-dir", self.argv)
        bad = json.dumps({"engine": "fake", "text": {"S01": "Banned are three has sixty risk.",
                                                     "S02": "Nothing is published."}})
        with mock.patch.object(R.subprocess, "run", self._fake_run(bad)):
            rec = R.run_asr(self._slots(), wavs, "/py", "/model")
        self.assertEqual(rec["status"], R.ASR_FAIL)
        self.assertGreater(rec["wer"], R.ASR_WER_MAX)
        for out, rc in (("not json", 0), (good, 1), (json.dumps({"text": {"S01": "x"}}), 0),
                        (json.dumps({"text": "x"}), 0)):
            with mock.patch.object(R.subprocess, "run", self._fake_run(out, rc)):
                rec = R.run_asr(self._slots(), wavs, "/py", "/model")
            self.assertEqual(rec["status"], R.ASR_PENDING, out)
        with mock.patch.object(R.subprocess, "run", side_effect=OSError("nope")):
            self.assertEqual(R.run_asr(self._slots(), wavs, "/py", "/model")["status"], R.ASR_PENDING)

    def test_transcript_is_ascii(self):
        out = json.dumps({"text": {"S01": "Band R3 has 61% risk\u2019s.", "S02": "Nothing is published automatically."}})
        with mock.patch.object(R.subprocess, "run", self._fake_run(out)):
            rec = R.run_asr(self._slots(), {"S01": "/a.wav", "S02": "/b.wav"}, "/py", "/model")
        self.assertTrue(all(v.isascii() for v in rec["transcript"].values()))


class TestB1UploadGate(unittest.TestCase):
    CLOSE = "MIT code | Narration: offline synthetic voice (Kokoro-82M, Apache-2.0)"

    def test_matrix(self):
        ok = {"status": R.ASR_PASS}
        self.assertEqual(R.upload_gate("kokoro", self.CLOSE, True, ok)["status"], R.GATE_READY)
        self.assertEqual(R.upload_gate("kokoro", self.CLOSE, True, {"status": R.ASR_PENDING})["status"],
                         R.GATE_LISTEN)
        self.assertEqual(R.upload_gate("kokoro", self.CLOSE, True, None)["status"], R.GATE_LISTEN)
        for args in (("macos_say_fallback", self.CLOSE, True, ok), ("kokoro", "Narration: voice", True, ok),
                     ("kokoro", self.CLOSE, False, ok), ("kokoro", self.CLOSE, True, {"status": R.ASR_FAIL}),
                     ("not_recorded", self.CLOSE, True, ok)):
            self.assertEqual(R.upload_gate(*args)["status"], R.GATE_HOLD, args)

    def test_ready_still_names_blind_review_and_pages(self):
        reasons = " ".join(R.upload_gate("kokoro", self.CLOSE, True, {"status": R.ASR_PASS})["reasons"])
        self.assertIn("blind review", reasons)
        self.assertIn("Pages /v52/", reasons)

    def test_say_backend_names_the_licence(self):
        reasons = " ".join(R.upload_gate("macos_say_fallback", self.CLOSE, True, {"status": R.ASR_PASS})["reasons"])
        self.assertIn("licence", reasons)

    def test_real_end_card_discloses_kokoro(self):
        close = [s for s in plan()["plan"]["slots"] if s["chapter"] == "close"][0]
        self.assertIn(R.DISCLOSURE_KOKORO, close["onscreen"])


class TestB1KokoroGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521k-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pins_are_full_sha256_with_item528_prefixes(self):
        pins = dict(R.KOKORO_FILES)
        self.assertEqual(sorted(pins), ["config.json", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin"])
        self.assertEqual([pins[k][:12] for k in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin", "config.json")],
                         ["6e742170d309", "bca610b8308e", "5abb01e2403b"])
        self.assertTrue(all(len(v) == 64 for v in pins.values()))

    def test_file_check_fails_closed(self):
        with self.assertRaises(R.Unsafe):
            R.check_kokoro_files("relative/dir")
        with self.assertRaises(R.RenderFail):
            R.check_kokoro_files(self.tmp)
        for name, _ in R.KOKORO_FILES:
            with open(os.path.join(self.tmp, name), "wb") as h:
                h.write(b"not the weights")
        with self.assertRaises(R.RenderFail) as cm:
            R.check_kokoro_files(self.tmp)
        self.assertIn("sha256", str(cm.exception))
        name = R.KOKORO_FILES[0][0]
        os.remove(os.path.join(self.tmp, name))
        os.symlink(os.path.join(self.tmp, "config.json"), os.path.join(self.tmp, name))
        with self.assertRaises(R.RenderFail):
            R.check_kokoro_files(self.tmp)

    def test_gpl_guard(self):
        self.assertEqual(R.kokoro_gpl_guard(lambda m: None, lambda b: None), [])
        found = R.kokoro_gpl_guard(lambda m: object() if m == "phonemizer" else None,
                                   lambda b: "/bin/espeak-ng" if b == "espeak-ng" else None)
        self.assertEqual(found, ["phonemizer", "espeak-ng"])

    def test_engine_refuses_gpl_front_end_before_loading(self):
        with mock.patch.object(R, "kokoro_gpl_guard", lambda: ["phonemizer"]):
            with self.assertRaises(R.RenderFail):
                R.KokoroEngine(self.tmp)

    def _engine(self, durations):
        eng = R.KokoroEngine.__new__(R.KokoroEngine)
        eng.speeds = {}
        eng.synth = lambda text, speed: (None, durations[speed])
        return eng

    def test_fit_picks_slowest_fitting_speed_and_fails_closed(self):
        eng = self._engine({1.20: 9000, 1.25: 8600, 1.30: 8000, 1.35: 7600, 1.40: 7000})
        with mock.patch.object(R, "pcm16_wav", lambda path, a, r: None):
            wav, ms, param = eng.fit("S01", "x", 8100, self.tmp)
        self.assertEqual((ms, param), (8000, {"speed": 1.30}))
        self.assertTrue(wav.endswith("S01_speech.wav"))
        with self.assertRaises(R.RenderFail):
            eng.fit("S01", "x", 6000, self.tmp)
        with self.assertRaises(R.RenderFail):
            eng.fit("S01", "x", 0, self.tmp)
        self.assertEqual(R.KOKORO_SPEEDS[0], 1.20)

    def test_post_check(self):
        eng = R.KokoroEngine.__new__(R.KokoroEngine)
        eng.calls = {"num2words": 0}
        eng.post_check()
        eng.calls = {"num2words": 1}
        with self.assertRaises(R.RenderFail):
            eng.post_check()


class TestN2Timings(unittest.TestCase):
    def test_synth_audio_reports_effective_wpm_not_rate(self):
        class Eng:
            backend = "kokoro"

            def fit(self, sid, text, budget, work):
                return "/w/%s.wav" % sid, budget - 500, {"speed": 1.3}

        class Tools:
            def ff(self, *a, **k):
                return "", ""

            def duration_ms(self, path):
                if path.endswith("narration.wav"):
                    return R.EXPECT_TOTAL_MS
                sid = os.path.basename(path).split("_")[0]
                s = [x for x in plan()["plan"]["slots"] if x["id"] == sid][0]
                return s["end_ms"] - s["start_ms"]

        d = tempfile.mkdtemp(prefix="v521t-")
        try:
            narr, timings, wavs = R.synth_audio(Tools(), plan()["plan"]["slots"], d, Eng())
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(len(timings), 10)
        self.assertEqual(sorted(wavs), ["S%02d" % i for i in range(1, 11)])
        for t in timings:
            self.assertNotIn("rate_wpm", t)
            self.assertEqual(t["speed"], 1.3)
            self.assertAlmostEqual(t["effective_wpm"], round(t["words"] * 60000.0 / t["speech_ms"], 1))

    def test_say_engine_reports_say_rate_param(self):
        class Tools:
            say = "say"

            def run(self, argv):
                self.rate = int(argv[argv.index("-r") + 1])
                return "", ""

            def duration_ms(self, path):
                return int(1000 * 600 / self.rate)

        d = tempfile.mkdtemp(prefix="v521t-")
        try:
            _, ms, param = R.SayEngine(Tools(), "Samantha").fit("S01", "hello there", 4000, d)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(list(param), ["say_rate_param"])
        self.assertLessEqual(ms, 4000)
        self.assertEqual(R.SayEngine(Tools(), "Samantha").info()["backend"], R.AUDIO_BACKEND_SAY)


class TestB1Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521c-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rc2_cases(self):
        out_dir = os.path.join(self.tmp, "o")
        base = ["render", "--repo-root", str(COMP), "--out-dir", out_dir]
        cases = [
            base + ["--voice-backend", "espeak"],
            base,
            base + ["--voice-backend", "kokoro", "--kokoro-model-dir", self.tmp, "--asr-python", "/usr/bin/python3"],
            base + ["--voice-backend", "kokoro", "--kokoro-model-dir", self.tmp, "--asr-model-dir", self.tmp],
            base + ["--voice-backend", "kokoro", "--kokoro-model-dir", "a\nb"],
            base + ["--voice", "am;michael", "--kokoro-model-dir", self.tmp],
        ]
        for argv in cases:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = R.main(argv)
            self.assertEqual((rc, out.getvalue()), (2, ""), argv)
            self.assertFalse(os.path.exists(out_dir), argv)


class TestDelta1EmailScanner(unittest.TestCase):
    """R0 I-5: leak_hits counts e-mails with a linear at-sign-anchored scanner that equals _EMAIL_RE.findall."""

    _CASES = ("", "a#b.org", "a" + "#" + "b", "x#y.z#w.v", "a#b.c.d.e.f.g.h.i.j.k", "#b.org", "a#.org", "a#b.",
             "a#-.-", "a.b%c+d-e_f#x-y.z1", "u#" + "a" * 63 + ".org", "u#" + "a" * 64 + ".org",
             "u#ab." + "c" * 70, "q" * 70 + "#x.io", "a#b.org#c.net", "a##b.org", "a#b..org", "a#b.org.",
             "1#2.3 4#5.6", "a#b.c" + ".d" * 12, "x" + "#" + "y.z" + "#" + "q.r")
    CASES = tuple(c.replace("#", chr(64)) for c in _CASES)

    def test_equals_regex_on_cases(self):
        for s in self.CASES:
            self.assertEqual(R.email_count(s), len(R._EMAIL_RE.findall(s)), s)

    def test_equals_regex_fuzz(self):
        import random
        rnd = random.Random(537)
        alphabet = "ab9.-_%+# ##..".replace("#", chr(64))
        for _ in range(3000):
            s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 30)))
            self.assertEqual(R.email_count(s), len(R._EMAIL_RE.findall(s)), s)
        for _ in range(200):
            parts = ["a" * rnd.randint(1, 70), ".", chr(64), "-", " "]
            s = "".join(rnd.choice(parts) for _ in range(rnd.randint(1, 12)))
            self.assertEqual(R.email_count(s), len(R._EMAIL_RE.findall(s)), s)

    def test_leak_hits_uses_scanner(self):
        self.assertEqual(R.leak_hits("contact a" + chr(64) + "b.org now", None, ())["emails"], 1)
        self.assertEqual(R.leak_hits("no address here", None, ())["emails"], 0)

    def test_72kib_timing(self):
        import time
        at = chr(64)
        probes = (("a" * 60 + at) * 1208, at * (72 * 1024), ("a" * 63 + at + "b" * 63 + ".") * 570,
                  ("a" + at + "b." * 8 + "c") * 3600, ("." + at) * (36 * 1024), "a" * (72 * 1024))
        for probe in probes:
            best = None
            for _ in range(3):
                t0 = time.process_time()
                R.leak_hits(probe, None, PACK._COMMERCIAL)
                dt = (time.process_time() - t0) * 1000.0
                best = dt if best is None else min(best, dt)
            self.assertLess(best, 40.0, (probe[:8], best))


class TestDelta1QaVerdict(unittest.TestCase):
    """R0 N-2: an ASR failure records verdict V521_RENDER_QA_HOLD, never GO beside a held upload gate."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="v521d1-"))
        with open(os.path.join(self.tmp, R.OUT_MP4), "wb") as h:
            h.write(_box(b"ftyp", b"isom") + _box(b"moov", b"x" * 20) + _box(b"free") + _box(b"mdat", b"y" * 50))
        with open(os.path.join(self.tmp, R.OUT_SRT), "wb") as h:
            h.write(plan()["plan"]["srt"].encode("utf-8"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_qa(self, asr):
        info = {"video": {"caption_box_bottom_max_y": 988}, "voice": {"backend": R.AUDIO_BACKEND_KOKORO},
                "asr": asr}
        ok, qa = R.run_qa(FakeTools(lambda n: _band(n)), self.tmp, plan()["plan"], PACK, {12: {"zz" * 6}}, info)
        with open(os.path.join(self.tmp, R.OUT_QA), encoding="ascii") as h:
            on_disk = json.load(h)
        os.remove(os.path.join(self.tmp, R.OUT_QA))
        os.remove(os.path.join(self.tmp, R.OUT_SHEET))
        return ok, qa, on_disk

    def test_asr_fail_is_hold(self):
        ok, qa, disk = self.run_qa({"status": R.ASR_FAIL, "wer": 0.05, "edits": 23, "ref_words": 461})
        self.assertFalse(ok)
        self.assertEqual(qa["verdict"], "V521_RENDER_QA_HOLD")
        self.assertEqual(disk["verdict"], "V521_RENDER_QA_HOLD")
        self.assertEqual(qa["upload_gate"]["status"], R.GATE_HOLD)
        self.assertEqual(qa["counts"]["fail"], 0)

    def test_asr_pass_stays_go(self):
        ok, qa, disk = self.run_qa({"status": R.ASR_PASS, "wer": 0.026, "edits": 12, "ref_words": 461})
        self.assertTrue(ok)
        self.assertEqual(disk["verdict"], "V521_RENDER_QA_GO")


class TestDelta1KokoroDir(unittest.TestCase):
    """R0 N-3: the Kokoro model directory and its parents are checked like every other input path."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="v521k-")
        self.real = os.path.join(self.tmp, "real")
        os.mkdir(self.real)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unsafe_dirs(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.real, link)
        parent_link = os.path.join(self.tmp, "plink")
        os.symlink(self.tmp, parent_link)
        for bad in (link, link + "/", os.path.join(parent_link, "real"), os.path.join(self.real, "..", "real"),
                    os.path.join(self.real, "."), self.real + "\x7f", self.real + "\x01", "relative/dir", "/", ""):
            with self.assertRaises(R.Unsafe, msg=repr(bad)):
                R.check_kokoro_files(bad)

    def test_real_dir_reaches_file_checks(self):
        with self.assertRaises(R.RenderFail):
            R.check_kokoro_files(self.real + "/")
        self.assertEqual(R.strict_model_dir(self.real + "/", "--x"), self.real)


def _load_asr():
    spec = importlib.util.spec_from_file_location("v521_asr_roundtrip_ut", str(COMP / "scripts" / R.ASR_HELPER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDelta1AsrHelper(unittest.TestCase):
    """R0 N-3: the ASR helper refuses unsafe paths and malformed or oversized WAVs with exit 2 and empty stdout."""

    def setUp(self):
        self.A = _load_asr()
        self.tmp = tempfile.mkdtemp(prefix="v521a-")
        self.model = os.path.join(self.tmp, "model")
        os.mkdir(self.model)
        with open(os.path.join(self.model, "model.bin"), "wb") as h:
            h.write(b"not a model")
        self.wav = os.path.join(self.tmp, "s01.wav")
        import wave
        w = wave.open(self.wav, "wb")
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 160)
        w.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def main(self, model, wavs):
        argv = ["--model-dir", model]
        for w in wavs:
            argv += ["--wav", w]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.A.main(argv)
        self.assertNotIn("Traceback", err.getvalue())
        self.last_err = err.getvalue()
        return rc, out.getvalue()

    def assert_refused_early(self, model, wavs):
        """Exit 2, empty stdout, and refused before the optional imports (numpy, faster-whisper)."""
        self.assertEqual(self.main(model, wavs), (2, ""), (model, wavs))
        self.assertNotIn("module", self.last_err, (model, wavs))

    def test_malformed_wav(self):
        bad = os.path.join(self.tmp, "bad.wav")
        for blob in (b"RIFF\x00\x00\x00\x00WAVEjunk", b"", b"not a wav at all"):
            with open(bad, "wb") as h:
                h.write(blob)
            self.assert_refused_early(self.model, ["S01=" + bad])
        with self.assertRaises(Exception):
            self.A.read_pcm16(bad)

    def test_wrong_format_wav(self):
        import wave
        bad = os.path.join(self.tmp, "st.wav")
        w = wave.open(bad, "wb")
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 320)
        w.close()
        self.assert_refused_early(self.model, ["S01=" + bad])

    def test_wav_byte_cap(self):
        big = os.path.join(self.tmp, "big.wav")
        with open(big, "wb") as h:
            h.truncate(self.A.MAX_WAV_BYTES + 1)
        self.assert_refused_early(self.model, ["S01=" + big])
        with self.assertRaises(ValueError):
            self.A.strict_path(big, "--wav", "wav")

    def test_unsafe_paths(self):
        mlink = os.path.join(self.tmp, "mlink")
        os.symlink(self.model, mlink)
        plink = os.path.join(self.tmp, "plink")
        os.symlink(self.tmp, plink)
        wlink = os.path.join(self.tmp, "wlink.wav")
        os.symlink(self.wav, wlink)
        good_wav = "S01=" + self.wav
        for model, wavs in ((mlink, [good_wav]), (mlink + "/", [good_wav]), (os.path.join(plink, "model"), [good_wav]),
                            (self.model + "/../model", [good_wav]), (self.model + "\x7f", [good_wav]),
                            ("model", [good_wav]), (self.tmp, [good_wav]),
                            (self.model, ["S01=" + wlink]), (self.model, ["S01=" + os.path.join(plink, "s01.wav")]),
                            (self.model, ["S01=" + self.tmp + "/../" + os.path.basename(self.tmp) + "/s01.wav"]),
                            (self.model, ["S01=" + self.wav + "\x01"]), (self.model, ["S01=s01.wav"]),
                            (self.model, ["S01=" + self.wav + "/"])):
            self.assert_refused_early(model, wavs)
        binreal = os.path.join(self.tmp, "real.bin")
        os.rename(os.path.join(self.model, "model.bin"), binreal)
        os.symlink(binreal, os.path.join(self.model, "model.bin"))
        self.assert_refused_early(self.model, [good_wav])

    def test_valid_inputs_reach_the_model_import(self):
        rc, out = self.main(self.model, ["S01=" + self.wav])
        # faster-whisper (and maybe numpy) is absent here, so the clean exit 2 happens at the import, after the
        # path and WAV checks passed.
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("module", self.last_err)
        self.assertEqual(self.A.strict_path(self.model + "/", "--model-dir", "dir"), self.model)


class TestDelta1Docstrings(unittest.TestCase):
    """R0 N-1: the module docstring states the current 40 caption cues."""

    def test_cue_count(self):
        self.assertIn("the %d caption" % R.EXPECT_CUES, " ".join(R.__doc__.split()))
        self.assertNotIn("41 caption", " ".join(R.__doc__.split()))


if __name__ == "__main__":
    unittest.main()
