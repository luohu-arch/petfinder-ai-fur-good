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
        self.assertEqual(len(p["plan"]["cues"]), 41)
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
        self.assertEqual(shown, set(range(41)))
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


if __name__ == "__main__":
    unittest.main()
