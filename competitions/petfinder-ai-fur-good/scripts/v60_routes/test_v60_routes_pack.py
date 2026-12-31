"""Item 949 sealed verification suite for the v6.0 PR2+PR3 routes pack (gates G1..G7 plus hygiene).

Run: python3 -I -B -W error -m unittest discover -s <pack dir> -p 'test_*.py'
Pure standard library, offline, read-only against kaggle-ops and the frozen packs. Temporary build trees
live in tempfile directories that are removed when the suite ends. No skips: every gate runs or fails.
"""
import ast
import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import types
import unicodedata
import unittest
import zlib

PACK_DIR = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.path.dirname(PACK_DIR)
REPO = "/Users/luogu/orca/kaggle-ops"
COMP = REPO + "/competitions/petfinder-ai-fur-good"
POSTER_GEN = "v60_fundraising_poster_gen.py"
COACH_GEN = "v60_photo_coach_and_bridge_gen.py"
TEST_FILE = "test_v60_routes_pack.py"
RUNBOOK = "V60_ROUTES_RUNBOOK.md"
PACK_FILES = tuple(sorted((POSTER_GEN, COACH_GEN, TEST_FILE, RUNBOOK)))
SUMS = "SHA256SUMS"
REPORT = os.path.join(SCRATCH, "item949-petfinder-v60-routes-pack-report.md")
SNAPSHOT = COMP + "/web/v59_mondrian_triage/mondrian_eval_snapshot.json"
SNAPSHOT_SHA256 = "4dd9b9043f62055b1dadc55ddfc8346b72ad2e1dd4e7053edbf3b1f154725cbe"
TRAIN_CSV = COMP + "/data/raw/train.csv"
TRAIN_CSV_SHA256 = "589f0edc5cac690b64e123528025f7a5a571ffa096f620260187917b1c7c6e2b"
HEAD_SHA = "21b4e6ca3415007892d724f8b22401731b91f9c5"
PACK944 = "petfinder-v60-rubric-redteam-blueprint"
HOLDS = ("MP4_HOLD_PENDING_KOKORO", "HOLD_KOKORO_WEIGHTS_MISSING")
CSP = ("default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; "
       "form-action 'none'")
SVG_NS_ATTR = 'xmlns="http://www.w3.org/2000/svg"'
SVG_NS_JS = 'const SVG_NS = "http://www.w3.org/2000/svg";'
AT = "\x40"
DLT = "<" * 2
PY = [sys.executable, "-I", "-B", "-W", "error"]
EXPECTED = {"pooled_worst_tier": "0.8713", "mondrian_worst_tier": "0.8929", "spread_before_pp": "7.02",
            "spread_after_pp": "0.88", "no_photo": "0.8731", "no_photo_n": "323", "healthy_photo": "0.8974",
            "target": "0.90", "folds": "5"}
# forbidden claims, split so this file never contains them verbatim
FORBIDDEN = tuple(a + b for a, b in (
    ("rest", "ores 0.90"), ("rest", "ore 0.90"), ("rest", "oring 0.90"), ("rest", "ores coverage"),
    ("will be ", "adopted"), ("pets ", "were adopted"), ("adoption rate ", "rose"), ("adoptions ", "rose"),
    ("donations ", "received"), ("raised ", "RM"), ("pilot ", "ran"), ("pilot ", "showed"),
    ("pilot ", "results"), ("video ", "is live"), ("watch the ", "video"), ("testimon", "ial"),
    ("guarant", "ee"), ("proven to ", "increase"), ("we ", "raised"), ("donors ", "gave")))
FORBIDDEN_RE = (re.compile(r"\b\d[\d,]*\s+(?:pets|animals|dogs|cats)\s+(?:were\s+|got\s+)?adopted"),
                re.compile(r"\b\d[\d,]*\s+(?:donors|donations|adopters|shelters\s+joined)"),
                re.compile(r"\"[^\"\n]{3,80}\"\s*(?:-|said)\s*[A-Z][a-z]+"))
NET_TOKENS = ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "serviceWorker", "localStorage",
              "sessionStorage", "indexedDB", "document.cookie", "cookie", "EventSource", "importScripts",
              "navigator.", "window.open", "postMessage", "RTCPeerConnection", "import(", "<iframe",
              "<embed", "<object", "<form", "font-face", "url(")


def load(name):
    path = os.path.join(PACK_DIR, name)
    with open(path, "rb") as fh:
        src = fh.read().decode("ascii")
    mod = types.ModuleType(name[:-3])
    mod.__file__ = path
    exec(compile(src, path, "exec"), mod.__dict__)
    return mod


P = load(POSTER_GEN)
C = load(COACH_GEN)
STATE = {}


def run(args, timeout=300):
    proc = subprocess.run(PY + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def setUpModule():
    STATE["tmp"] = tempfile.TemporaryDirectory(prefix="i949_t_")
    files = dict(P.build_files())
    files.update(C.build_files(C.read_snapshot(REPO)))
    STATE["routes"] = files


def tearDownModule():
    STATE["tmp"].cleanup()


def tmpdir(name):
    path = os.path.join(STATE["tmp"].name, name)
    os.mkdir(path)
    return path


def routes():
    return STATE["routes"]


def pack_blobs():
    blobs = dict((n, read(os.path.join(PACK_DIR, n))) for n in PACK_FILES)
    if os.path.isfile(os.path.join(PACK_DIR, SUMS)):
        blobs[SUMS] = read(os.path.join(PACK_DIR, SUMS))
    return blobs


def hygiene(name, data, generated=False):
    errs = []
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return [name + " non-ASCII"]
    if "\r" in text or "\t" in text:
        errs.append(name + " CR/TAB")
    if not text.endswith("\n") or text.endswith("\n\n"):
        errs.append(name + " trailing LF")
    body = text.replace(AT + "page {", "", 1) if (generated and name.endswith("print.css")) else text
    if AT in body:
        errs.append(name + " at-sign")
    if DLT in text:
        errs.append(name + " double less-than")
    if "\u2014" in text:
        errs.append(name + " em dash")
    if max(len(x) for x in text.split("\n")) > 119:
        errs.append(name + " max_col")
    return errs


# ------------------------------------------------------------------ G1 pre-locked invariants
class G1Invariants(unittest.TestCase):
    def test_head_pin(self):
        self.assertEqual(P.verify_head(REPO), "PIN kaggle-ops HEAD refs/heads/main " + HEAD_SHA[:12])

    def test_six_frozen_packs(self):
        lines = P.verify_frozen_packs(SCRATCH)
        self.assertEqual(len(lines), 6)
        self.assertEqual([ln.split()[1] for ln in lines],
                         ["PACK823", "PACK837", "PACK847", "PACK873", "PACK908", "PACK944"])

    def test_snapshot_pin(self):
        self.assertEqual(sha256(P.safe_read(SNAPSHOT)), SNAPSHOT_SHA256)

    def test_repo_index_clean_and_cdem1_75_5(self):
        sums = P.safe_read_pinned(os.path.join(SCRATCH, PACK944, SUMS), P.FROZEN_PACKS[5][2]).decode("ascii")
        pins = dict((ln.partition("  ")[2], ln.partition("  ")[0]) for ln in sums.splitlines())
        path = os.path.join(SCRATCH, PACK944, "audit_v60_blueprint.py")
        src = P.safe_read_pinned(path, pins["audit_v60_blueprint.py"]).decode("ascii")
        audit = types.ModuleType("pack944_audit")
        audit.__file__ = path
        exec(compile(src, path, "exec"), audit.__dict__)
        entries = audit.index_entries(REPO)
        n, modified, missing = audit.tracked_clean(REPO, entries)
        self.assertGreater(n, 300)
        self.assertEqual((modified, missing), (0, 0))
        prefix = audit.COMP_REL + "/"
        base = [p[len(prefix):] for p in sorted(entries) if p.startswith(prefix)
                and p[len(prefix):] not in audit.POST_BASELINE_ADDED]
        counts = audit.hold_counts(read(os.path.join(COMP, *rel.split("/"))) for rel in base)
        self.assertEqual(counts, (("HOLD_KOKORO_WEIGHTS_MISSING", 5), ("MP4_HOLD_PENDING_KOKORO", 75)))

    def test_routes_not_in_repo(self):
        for route in ("v60_fundraising_poster", "v60_photo_coach", "v60_action_bridge"):
            self.assertFalse(os.path.lexists(os.path.join(COMP, "web", route)))


# ------------------------------------------------------------------ G2 holds and forbidden claims
class G2HoldsAndClaims(unittest.TestCase):
    def test_hold_strings_in_generators_runbook_and_manifests(self):
        for h in HOLDS:
            self.assertIn(h, P.C_DEM_1.values())
            self.assertIn(h, C.C_DEM_1.values())
            self.assertIn(h, read(os.path.join(PACK_DIR, RUNBOOK)).decode("ascii"))
            for gen in (POSTER_GEN, COACH_GEN):
                self.assertIn(h, read(os.path.join(PACK_DIR, gen)).decode("ascii"))
            for route in ("v60_fundraising_poster", "v60_photo_coach", "v60_action_bridge"):
                meta = json.loads(routes()[route + "/MANIFEST.json"].decode("ascii"))
                self.assertIn(h, meta["c_dem_1"].values())
            self.assertIn(h, routes()["v60_action_bridge/index.html"].decode("ascii"))
        self.assertEqual(P.C_DEM_1["baseline"], "75/5")

    def _targets(self):
        t = dict(pack_blobs())
        t.update(routes())
        if os.path.isfile(REPORT):
            t["REPORT"] = read(REPORT)
        return t

    def test_zero_forbidden_claims(self):
        hits = []
        for name, data in sorted(self._targets().items()):
            low = data.decode("ascii", "replace").casefold()
            hits.extend((name, f) for f in FORBIDDEN if f.casefold() in low)
            hits.extend((name, rx.pattern) for rx in FORBIDDEN_RE if rx.search(data.decode("ascii", "replace")))
        self.assertEqual(hits, [])

    def test_forbidden_scan_negative_control(self):
        probe = ("A photo " + FORBIDDEN[0] + " coverage; 120 pets " + "were adopted.").casefold()
        self.assertTrue(any(f.casefold() in probe for f in FORBIDDEN))
        self.assertTrue(FORBIDDEN_RE[0].search("120 pets " + "were adopted"))

    def test_bridge_honest_photo_sentence(self):
        page = routes()["v60_action_bridge/index.html"].decode("ascii")
        self.assertIn("also below the", page)
        self.assertIn("a photo does not fix", page)
        self.assertIn("UNMEASURED_PENDING_PILOT", page)
        self.assertIn("[simulated]", page)
        self.assertIn("listing-count tier", page)
        self.assertNotIn("intake-volume", page)


# ------------------------------------------------------------------ G3 train-ID firewall
def load_train_ids():
    h = hashlib.sha256()
    with open(TRAIN_CSV, "rb") as fh:
        while True:
            chunk = fh.read(1048576)
            if not chunk:
                break
            h.update(chunk)
    pets, resc = set(), set()
    with open(TRAIN_CSV, "rb") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
            csv.field_size_limit(1048576)
            for row in csv.DictReader(text):
                pid, rid = (row.get("PetID") or "").strip(), (row.get("RescuerID") or "").strip()
                if pid:
                    pets.add(pid)
                if rid:
                    resc.add(rid)
    return h.hexdigest(), pets, resc


def id_index(ids):
    out = {}
    for i in ids:
        out.setdefault(len(i), set()).add(i.casefold())
    return out


def leak_hits(data, index):
    text = data.decode("utf-8", "replace")
    found = set()
    for view in sorted({text, text.casefold(), unicodedata.normalize("NFKC", text).casefold()}):
        view = view.casefold()
        for length, ids in sorted(index.items()):
            for pos in range(len(view) - length + 1):
                if view[pos:pos + length] in ids:
                    found.add(view[pos:pos + length])
    return len(found)


class G3TrainIdFirewall(unittest.TestCase):
    def test_leak_scan_0_of_20588(self):
        digest, pets, resc = load_train_ids()
        self.assertEqual(digest, TRAIN_CSV_SHA256)
        self.assertEqual((len(pets), len(resc), len(pets | resc)), (14993, 5595, 20588))
        index = id_index(pets | resc)
        del pets, resc
        targets = dict(pack_blobs())
        targets.update(routes())
        if os.path.isfile(REPORT):
            targets["REPORT"] = read(REPORT)
        hits = dict((n, leak_hits(d, index)) for n, d in sorted(targets.items()))
        self.assertEqual(sum(hits.values()), 0, [n for n, v in hits.items() if v])
        self.assertGreaterEqual(len(targets), 4 + 35)

    def test_dummy_zq_controls(self):
        index = id_index(["zq9k7x5w3", "zq" + "x" * 30])
        self.assertEqual(leak_hits(b"nothing here zq9k7x5w", index), 0)
        self.assertEqual(leak_hits(b"aZQ9K7X5W3b", index), 1)
        self.assertEqual(leak_hits("\uff5a\uff519k7x5w3".encode("utf-8"), index), 1)
        self.assertEqual(leak_hits(b"id=ZQ" + b"X" * 30, index), 1)


# ------------------------------------------------------------------ G4 CSP and no network
class G4CspAndNetwork(unittest.TestCase):
    def test_every_html_has_csp_and_referrer(self):
        pages = [n for n in routes() if n.endswith(".html")]
        self.assertEqual(len(pages), 5)
        for n in pages:
            t = routes()[n].decode("ascii")
            self.assertIn('<meta http-equiv="Content-Security-Policy"\ncontent="%s">' % CSP, t, n)
            self.assertIn('<meta name="referrer" content="no-referrer">', t, n)
            self.assertIsNone(re.search(r"<script(?![^>]*\ssrc=\"[a-z_]+\.js\")", t), n)
            self.assertIsNone(re.search(r"\son[a-z]+=", t), n)
            self.assertNotIn(" style=", t, n)

    def test_zero_external_urls(self):
        for n, d in sorted(routes().items()):
            t = d.decode("ascii").replace(SVG_NS_ATTR, "").replace(SVG_NS_JS, "")
            self.assertNotIn("http:", t, n)
            self.assertNotIn("https:", t, n)
            for ref in re.findall(r"(?:href|src)=\"([^\"]*)\"", t):
                self.assertNotIn(":", ref, n)
                self.assertFalse(ref.startswith("//"), n)
        js = routes()["v60_fundraising_poster/poster.js"].decode("ascii")
        self.assertEqual(js.count("http://www.w3.org/2000/svg"), 1)

    def test_zero_network_and_storage_apis(self):
        for n, d in sorted(routes().items()):
            if n.endswith((".html", ".js", ".css")):
                t = d.decode("ascii")
                bad = [tok for tok in NET_TOKENS if tok in t]
                self.assertEqual(bad, [], n)

    def test_bridge_has_zero_scripts(self):
        t = routes()["v60_action_bridge/index.html"].decode("ascii").lower()
        self.assertNotIn("<script", t)
        self.assertNotIn("javascript", t)

    def test_downloads_fixed_names_and_revoked(self):
        pj = routes()["v60_fundraising_poster/poster.js"].decode("ascii")
        cj = routes()["v60_photo_coach/coach.js"].decode("ascii")
        self.assertIn('"v60-poster-" + state.model.fmt + "-" + state.model.lang + "." + ext', pj)
        self.assertIn('const EXPORT_NAME = "v60-photo-coach.png";', cj)
        for js in (pj, cj):
            self.assertEqual(js.count("URL.createObjectURL("), 1)
            self.assertEqual(js.count("URL.revokeObjectURL("), 1)
            self.assertNotIn("file.name", js)
            self.assertNotIn(".name)", js)
        self.assertIn('accept="image/png,image/jpeg,image/webp"',
                      routes()["v60_photo_coach/index.html"].decode("ascii"))
        self.assertIn('const ALLOWED_TYPES = ["image/png", "image/jpeg", "image/webp"];', cj)
        self.assertIn('toBlob(', cj)
        self.assertIn('"image/png"', cj)

    def test_honest_export_line(self):
        self.assertIn("Camera data such as location is removed on export.",
                      routes()["v60_photo_coach/index.html"].decode("ascii"))
        self.assertIn("NOT_YET_RUN", routes()["v60_photo_coach/index.html"].decode("ascii"))


# ------------------------------------------------------------------ G5 bridge numeric parity
def figures_from_snapshot(snap):
    arms = snap["arms"]
    bt = arms["baseline_abs"]["per_shelter_tier_coverage"]
    mt = arms["mondrian_tier"]["per_shelter_tier_coverage"]
    ph = arms["mondrian_tier_photo_health"]["per_photo_health_coverage"]
    return {"pooled_worst_tier": "%.4f" % min(bt.values()), "mondrian_worst_tier": "%.4f" % min(mt.values()),
            "spread_before_pp": "%.2f" % round((max(bt.values()) - min(bt.values())) * 100, 2),
            "spread_after_pp": "%.2f" % round((max(mt.values()) - min(mt.values())) * 100, 2),
            "no_photo": "%.4f" % ph["no_photo"],
            "no_photo_n": "%d" % snap["dataset"]["photo_health_row_counts"]["no_photo"],
            "healthy_photo": "%.4f" % ph["healthy_photo"], "target": "%.2f" % snap["protocol"]["target_coverage"],
            "folds": "%d" % snap["protocol"]["folds"]}


class G5BridgeParity(unittest.TestCase):
    def test_every_figure_equals_snapshot(self):
        snap = json.loads(P.safe_read_pinned(SNAPSHOT, SNAPSHOT_SHA256).decode("utf-8"))
        want = figures_from_snapshot(snap)
        self.assertEqual(want, EXPECTED)
        page = routes()["v60_action_bridge/index.html"].decode("ascii")
        found = re.findall(r"<span class=\"fig\" data-fig=\"([a-z_]+)\">([0-9.]+)</span>", page)
        self.assertGreaterEqual(len(found), 30)
        self.assertEqual(sorted(set(k for k, _ in found)), sorted(EXPECTED))
        for k, v in found:
            self.assertEqual(v, want[k], k)
        self.assertEqual(page.count('data-fig="'), len(found))
        meta = json.loads(routes()["v60_action_bridge/MANIFEST.json"].decode("ascii"))
        self.assertEqual(meta["figures"], want)
        self.assertEqual(meta["snapshot_sha256"], SNAPSHOT_SHA256)

    def test_honesty_invariants_hold_in_snapshot(self):
        self.assertLess(float(EXPECTED["healthy_photo"]), float(EXPECTED["target"]))
        self.assertLess(float(EXPECTED["no_photo"]), float(EXPECTED["target"]))

    def test_links_to_coach_and_poster(self):
        page = routes()["v60_action_bridge/index.html"].decode("ascii")
        self.assertIn('<a href="../v60_photo_coach/">', page)
        self.assertIn('<a href="../v60_fundraising_poster/">', page)
        self.assertLess(page.index('data-fig="no_photo"'), page.index('href="../v60_photo_coach/"'))


# ------------------------------------------------------------------ G6 poster rules R1..R5
def sample_svgs():
    return dict((n, d.decode("ascii")) for n, d in routes().items() if n.endswith(".svg"))


def svg_text(svg):
    runs = re.findall(r"<text[^>]*>(.*?)</text>", svg.replace("<!--\n-->", ""), re.S)
    out = []
    for r in runs:
        out.append(re.sub(r"&#x([0-9a-f]+);", lambda m: chr(int(m.group(1), 16)), r)
                   .replace("&#x27;", "'").replace("&amp;", "&"))
    return out


class G6PosterRules(unittest.TestCase):
    def test_tokens_pinned(self):
        t = json.loads(routes()["v60_fundraising_poster/tokens.json"].decode("ascii"))
        self.assertEqual((t["space.margin"], t["band.height"], t["type.title"], t["type.name"], t["type.body"],
                          t["type.fine"]), (60, 150, 64, 40, 30, 22))
        self.assertEqual((t["colour.bg"], t["colour.ink"], t["colour.fine"], t["colour.band"]),
                         ("#fffaf2", "#222222", "#555555", "#2e6b3f"))
        self.assertEqual("%.2f" % P.contrast_ratio("#555555", "#fffaf2"), "7.17")
        self.assertEqual(P.FORMATS, (("whatsapp", 1080, 1080), ("instagram", 1080, 1350),
                                     ("xiaohongshu", 1242, 1660), ("a4_print", 2480, 3508)))

    def test_twelve_samples_r1_r2_r4(self):
        svgs = sample_svgs()
        self.assertEqual(len(svgs), 12)
        for n, svg in sorted(svgs.items()):
            self.assertIn('role="img"', svg)
            self.assertIn("<title", svg)
            low = svg.lower()
            for c in ("#b3261e", "#b35c00"):
                self.assertNotIn(c, low, n)
            texts = svg_text(svg)
            lang = n.rsplit("-", 1)[1][:2]
            joined = ("" if lang == "zh" else " ").join(texts)
            for t in texts:
                self.assertEqual(P.r1_errors(t) + P.r2_errors(t), [], (n, t))
            self.assertIn(P.SAFETY[lang], joined, n)
            self.assertIn(P.STRINGS[lang]["qr_label"], joined, n)
            self.assertIn("MYR 5,000", joined, n)
            self.assertNotIn("<image", svg)
            self.assertNotIn("<path", svg)

    def test_r1_r2_negative_controls(self):
        for bad in ("Urgency: CRITICAL", "Keutamaan: TINGGI", "\u7d27\u6025", "HIGH priority"):
            self.assertTrue(P.r1_errors(bad), bad)
            self.assertRaises(P.RuleError, P.poster_model, "whatsapp", "en", bad[:40], "")
        for bad in ("Anggaran menunggu 21-64 hari (selang 90%)", "adopted within 30 days", "21\u5929"):
            self.assertTrue(P.r2_errors(bad), bad)
            self.assertRaises(P.RuleError, P.validate_name, bad[:40])
        mdl = P.poster_model("whatsapp", "en", P.SAMPLE_NAME, "5000")
        self.assertEqual(P.public_output_errors(mdl, P.render_svg(mdl)), [])
        self.assertTrue(P.public_output_errors(mdl, P.render_svg(mdl).replace("#2e6b3f", "#b3261e")))
        mdl["els"].append({"kind": "text", "x": 0, "y": 0, "size": 22, "fill": "#555555", "weight": 400,
                           "text": "Wait 21-64 days", "role": "fine"})
        self.assertTrue(P.public_output_errors(mdl, P.render_svg(mdl)))

    def test_r3_goal_and_refusals(self):
        self.assertIsNone(P.validate_goal(""))
        self.assertEqual(P.validate_goal("1"), 1)
        self.assertEqual(P.validate_goal("100000"), 100000)
        for bad in ("0", "100001", "-1", "1.5", "5,000", "007", "RM5"):
            self.assertRaises(P.RuleError, P.validate_goal, bad)
        for bad in ("Maybank acct 5123 4567", "Call 012-345 6789", "+60 12 345 6789", "shelter.org.my",
                    "https x", "www.x", "a" + AT + "b.my", "DuitNow QR", "\u8f6c\u8d26", "bayar di sini"):
            self.assertRaises(P.RuleError, P.validate_name, bad)
        js = routes()["v60_fundraising_poster/poster.js"].decode("ascii")
        self.assertIn("const GOAL_MAX = 100000;", js)
        self.assertIn("String.fromCharCode(64)", js)
        idx = routes()["v60_fundraising_poster/index.html"].decode("ascii")
        self.assertIn("The QR box is\na placeholder and encodes nothing.", idx)

    def test_r4_r5_tables_on_disk(self):
        blobs = dict((lang, routes()["v60_fundraising_poster/strings/%s.json" % lang]) for lang in P.LANGS)
        self.assertEqual(P.table_file_errors(blobs), [])
        for lang in P.LANGS:
            entries = json.loads(blobs[lang].decode("ascii"))
            self.assertEqual([e["key"] for e in entries], sorted(P.REQUIRED_KEYS))
            for e in entries:
                self.assertEqual(sorted(e), ["key", "review_status", "reviewer_initials", "text"])
                self.assertEqual(e["reviewer_initials"], "")
                self.assertEqual(e["review_status"], "EN_SOURCE" if lang == "en" else "NEEDS_NATIVE_REVIEW")
            safety = [e["text"] for e in entries if e["key"] == "safety"]
            self.assertEqual(safety, [P.SAFETY[lang]])
        self.assertIn("Donate only through the shelter's official channel and verify in person.",
                      P.SAFETY["en"])

    def test_r5_negative_tampers(self):
        blobs = dict((lang, routes()["v60_fundraising_poster/strings/%s.json" % lang]) for lang in P.LANGS)

        def mutate(lang, fn):
            t = json.loads(blobs[lang].decode("ascii"))
            t = fn(t)
            b = dict(blobs)
            b[lang] = json.dumps(t, indent=1, sort_keys=True).encode("ascii")
            return P.table_file_errors(b)

        def set_text(key, text):
            def fn(t):
                for e in t:
                    if e["key"] == key:
                        e["text"] = text
                return t
            return fn
        self.assertTrue(mutate("bm", lambda t: [e for e in t if e["key"] != "safety"]))
        self.assertTrue(mutate("zh", lambda t: [e for e in t if e["key"] != "goal_label"]))
        self.assertTrue(mutate("bm", set_text("body", P.STRINGS["en"]["body"])))
        self.assertTrue(mutate("zh", set_text("title", P.STRINGS["en"]["title"])))
        self.assertTrue(mutate("bm", set_text("qr_label", "Zon pusat Klang Valley North (synthetic)")))
        self.assertTrue(mutate("en", set_text("title", "Urgency: CRITICAL")))
        self.assertTrue(mutate("en", set_text("body", "Expected wait 21-64 days")))
        self.assertTrue(mutate("zh", set_text("safety", "\u8bf7\u6350\u6b3e")))
        b = dict(blobs)
        b["zh"] = blobs["zh"].decode("ascii").encode("ascii").decode("unicode_escape").encode("utf-8")
        self.assertTrue(P.table_file_errors(b))
        b = dict(blobs)
        del b["bm"]
        self.assertTrue(P.table_file_errors(b))

    def test_contrast_negative_controls(self):
        self.assertEqual(P.contrast_errors(P.TOKENS), [])
        for key, value in (("colour.fine", "#8a8a8a"), ("colour.fine", "#aaaaaa"), ("colour.ink", "#bbbbbb"),
                           ("colour.band", "#b35c00"), ("type.fine", 18)):
            t = dict(P.TOKENS)
            t[key] = value
            self.assertTrue(P.contrast_errors(t), key)
        self.assertLess(P.contrast_ratio("#8a8a8a", "#fffaf2"), 4.5)
        self.assertGreater(P.contrast_ratio("#8a8a8a", "#fffaf2"), 3.0)

    def test_photo_card_tables(self):
        blobs = dict((lang, routes()["v60_photo_coach/strings/%s.json" % lang]) for lang in P.LANGS)
        self.assertEqual(C.card_table_errors(blobs), [])
        card = routes()["v60_photo_coach/card.html"].decode("ascii")
        self.assertEqual(card.count("NEEDS_NATIVE_REVIEW"), 2)
        self.assertIn('<link rel="stylesheet" href="print.css" media="print">', card)
        self.assertIn(AT + "page { size: A4;", routes()["v60_photo_coach/print.css"].decode("ascii"))


# ------------------------------------------------------------------ G7 EXIF strip fixture
def chunk_types(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos, out = 8, []
    while pos < len(png):
        n = struct.unpack(">I", png[pos:pos + 4])[0]
        kind = png[pos + 4:pos + 8]
        crc = struct.unpack(">I", png[pos + 8 + n:pos + 12 + n])[0]
        assert crc == zlib.crc32(png[pos + 4:pos + 8 + n])
        out.append(kind)
        pos += 12 + n
    return out


class G7ExifStrip(unittest.TestCase):
    def test_fixture_report_all_pass(self):
        rep = C.exif_fixture_report()
        self.assertGreaterEqual(len(rep), 15)
        self.assertEqual([n for n, ok in rep if not ok], [])

    def test_fixture_is_real_and_output_is_clean(self):
        jpg = C.build_exif_fixture_jpeg()
        self.assertEqual(jpg[:4], b"\xff\xd8\xff\xe0")
        self.assertIn(b"\xff\xe1", jpg)
        self.assertIn(b"Exif\x00\x00MM\x00\x2a", jpg)
        for s in C.SENTINELS[:3]:
            self.assertIn(s, jpg)
        self.assertIn(b"\xff\xc0", jpg)
        self.assertTrue(jpg.endswith(b"\xff\xd9"))
        out = C.export_png(jpg)
        self.assertEqual(chunk_types(out), [b"IHDR", b"IDAT", b"IEND"])
        for needle in (b"Exif", b"\xff\xe1", b"eXIf", b"tEXt", b"iTXt", b"zTXt", b"GPS", b"ZQ949") + C.SENTINELS:
            self.assertNotIn(needle, out)
        self.assertEqual(C.decode_gray_png(out)[2], C.fixture_pixels())

    def test_png_metadata_fixture_stripped(self):
        png = C.build_meta_fixture_png()
        self.assertEqual(sorted(k for k in chunk_types(png) if k in C.META_CHUNKS), sorted(C.META_CHUNKS))
        out = C.export_png(png)
        self.assertEqual(chunk_types(out), [b"IHDR", b"IDAT", b"IEND"])
        for needle in C.META_CHUNKS + C.SENTINELS:
            self.assertNotIn(needle, out)

    def test_identity_sanitizer_is_caught(self):
        self.assertTrue(C.metadata_findings(C.build_exif_fixture_jpeg()))
        self.assertTrue(C.metadata_findings(C.build_meta_fixture_png()))

    def test_coach_thresholds_pinned_in_js(self):
        cj = routes()["v60_photo_coach/coach.js"].decode("ascii")
        for line in ("const ANALYSIS_MAX_SIDE = 512;", "const LIGHT_MIN = 70;", "const LIGHT_MAX = 190;",
                     "const CLIP_LO = 5;", "const CLIP_HI = 250;", "const CLIP_MAX = 0.05;",
                     "const FOCUS_MIN = 60.0;", "const ASPECT_TOL = 0.02;", "const MAX_FILE_BYTES = 26214400;"):
            self.assertIn(line, cj)
        self.assertNotIn("will be", cj)


# ------------------------------------------------------------------ hygiene, AST, seal
class Hygiene(unittest.TestCase):
    def test_pack_files(self):
        errs = []
        for n, d in sorted(pack_blobs().items()):
            errs.extend(hygiene(n, d))
        self.assertEqual(errs, [])

    def test_generated_routes(self):
        errs = []
        for n, d in sorted(routes().items()):
            errs.extend(hygiene(n, d, generated=True))
        self.assertEqual(errs, [])
        self.assertEqual(len(routes()), 35)

    def test_report_if_present(self):
        if os.path.isfile(REPORT):
            self.assertEqual(hygiene("REPORT", read(REPORT)), [])

    def test_ast_39(self):
        for n in (POSTER_GEN, COACH_GEN, TEST_FILE):
            ast.parse(read(os.path.join(PACK_DIR, n)).decode("ascii"), feature_version=(3, 9))
        self.assertRaises(SyntaxError, ast.parse, "match x:\n    case 1:\n        pass\n", feature_version=(3, 9))

    def test_runbook_content(self):
        t = read(os.path.join(PACK_DIR, RUNBOOK)).decode("ascii")
        for s in ("NEEDS_NATIVE_REVIEW", "NOT_YET_RUN", "UNMEASURED_PENDING_PILOT", "MP4_HOLD_PENDING_KOKORO",
                  "HOLD_KOKORO_WEIGHTS_MISSING", "75/5", "0/20,588", "4dd9b9043f62", "PR2", "PR3",
                  "--emit-manifest", "--verify-pins", "--selftest", "--build --out-dir", "-I -B -W error"):
            self.assertIn(s, t)

    def test_seal(self):
        names = sorted(os.listdir(PACK_DIR))
        self.assertEqual(names, sorted(PACK_FILES + (SUMS,)))
        lines = read(os.path.join(PACK_DIR, SUMS)).decode("ascii").splitlines()
        self.assertEqual([ln.partition("  ")[2] for ln in lines], list(PACK_FILES))
        for ln in lines:
            digest, _, name = ln.partition("  ")
            self.assertEqual(sha256(read(os.path.join(PACK_DIR, name))), digest, name)
        pyc = [os.path.join(r, f) for r, ds, fs in os.walk(PACK_DIR) for f in fs + ds
               if f.endswith((".pyc", ".pyo")) or f == "__pycache__"]
        self.assertEqual(pyc, [])


# ------------------------------------------------------------------ CLI: determinism, refusals, tamper
class Cli(unittest.TestCase):
    def test_selftests_go(self):
        for gen in (POSTER_GEN, COACH_GEN):
            rc, out, err = run([os.path.join(PACK_DIR, gen), "--selftest"])
            self.assertEqual((rc, err), (0, b""), gen)
            self.assertIn(b"SELFTEST GO", out)
            self.assertNotIn(b"FAIL", out)

    def test_build_matches_in_process_and_is_deterministic(self):
        for gen, prefix in ((POSTER_GEN, "v60_fundraising_poster/"), (COACH_GEN, "v60_")):
            outs = []
            for k in range(2):
                d = os.path.join(STATE["tmp"].name, "b_%s_%d" % (gen[:8], k))
                rc, out, err = run([os.path.join(PACK_DIR, gen), "--build", "--out-dir", d])
                self.assertEqual((rc, err), (0, b""), gen)
                outs.append(out)
                for rel, data in routes().items():
                    if rel.startswith(prefix) and (gen == POSTER_GEN) == rel.startswith("v60_fundraising"):
                        self.assertEqual(read(os.path.join(d, *rel.split("/"))), data, rel)
                rc2, out2, _ = run([os.path.join(PACK_DIR, gen), "--build", "--out-dir", d])
                self.assertEqual((rc2, out2), (2, b""))
            self.assertEqual(outs[0], outs[1])
            rc, em1, err = run([os.path.join(PACK_DIR, gen), "--emit-manifest"])
            self.assertEqual((rc, err), (0, b""))
            tree = json.loads(em1.decode("ascii"))["tree_sha256"]
            self.assertIn(("tree=" + tree).encode("ascii"), outs[0])

    def test_out_dir_refusals(self):
        base = tmpdir("refuse")
        full = os.path.join(base, "full")
        os.mkdir(full)
        with open(os.path.join(full, "x"), "wb") as fh:
            fh.write(b"x\n")
        empty = os.path.join(base, "empty")
        os.mkdir(empty)
        link = os.path.join(base, "link")
        os.symlink(empty, link)
        repo_link = os.path.join(base, "repo_link")
        os.symlink(os.path.join(COMP, "web"), repo_link)
        afile = os.path.join(base, "afile")
        with open(afile, "wb") as fh:
            fh.write(b"x\n")
        cases = (full, link, afile, os.path.join(base, "nope", "deeper"), os.path.join(PACK_DIR, "out949"),
                 os.path.join(COMP, "web", "i949_out"), os.path.join(SCRATCH, PACK944, "out949"), SCRATCH,
                 os.path.join(repo_link, "i949_sub"))
        for gen in (POSTER_GEN, COACH_GEN):
            for d in cases:
                rc, out, err = run([os.path.join(PACK_DIR, gen), "--build", "--out-dir", d])
                self.assertEqual((rc, out), (2, b""), (gen, d))
                self.assertIn(b"REFUSED", err)
            rc, out, _ = run([os.path.join(PACK_DIR, gen), "--build"])
            self.assertEqual((rc, out), (2, b""))
        self.assertEqual(os.listdir(empty), [])
        for d in cases[4:7] + cases[8:]:
            self.assertFalse(os.path.lexists(d), d)

    def _fake_repo(self, name):
        repo = tmpdir(name)
        os.makedirs(os.path.join(repo, ".git", "refs", "heads"))
        with open(os.path.join(repo, ".git", "HEAD"), "wb") as fh:
            fh.write(b"ref: refs/heads/main\n")
        with open(os.path.join(repo, ".git", "refs", "heads", "main"), "wb") as fh:
            fh.write(HEAD_SHA.encode("ascii") + b"\n")
        snap_dir = os.path.join(repo, "competitions", "petfinder-ai-fur-good", "web", "v59_mondrian_triage")
        os.makedirs(snap_dir)
        return repo, os.path.join(snap_dir, "mondrian_eval_snapshot.json")

    def test_snapshot_pin_tamper_symlink_fifo(self):
        gen = os.path.join(PACK_DIR, COACH_GEN)
        rc, real_out, err = run([gen, "--verify-pins"])
        self.assertEqual((rc, err), (0, b""))
        repo, snap = self._fake_repo("fr_ok")
        shutil.copyfile(SNAPSHOT, snap)
        rc, out, err = run([gen, "--verify-pins", "--repo", repo])
        self.assertEqual((rc, out, err), (0, real_out, b""))
        repo, snap = self._fake_repo("fr_flip")
        data = bytearray(read(SNAPSHOT))
        data[data.index(b"0.8731")] = ord("1")
        with open(snap, "wb") as fh:
            fh.write(bytes(data))
        repo2, snap2 = self._fake_repo("fr_link")
        os.symlink(SNAPSHOT, snap2)
        repo3, snap3 = self._fake_repo("fr_fifo")
        os.mkfifo(snap3)
        repo4, _ = self._fake_repo("fr_missing")
        repo5, snap5 = self._fake_repo("fr_head")
        shutil.copyfile(SNAPSHOT, snap5)
        with open(os.path.join(repo5, ".git", "refs", "heads", "main"), "wb") as fh:
            fh.write(b"0" * 40 + b"\n")
        repo6, snap6 = self._fake_repo("fr_headlink")
        shutil.copyfile(SNAPSHOT, snap6)
        os.remove(os.path.join(repo6, ".git", "HEAD"))
        os.symlink(os.path.join(REPO, ".git", "HEAD"), os.path.join(repo6, ".git", "HEAD"))
        for r in (repo, repo2, repo3, repo4, repo5, repo6):
            for mode in (["--verify-pins"], ["--emit-manifest"],
                         ["--build", "--out-dir", os.path.join(STATE["tmp"].name, "never_" + os.path.basename(r))]):
                rc, out, err = run([gen] + mode + ["--repo", r], timeout=60)
                self.assertEqual((rc, out), (2, b""), (r, mode))
                self.assertIn(b"REFUSED PinError", err)
        self.assertFalse(any(n.startswith("never_") for n in os.listdir(STATE["tmp"].name)))

    def test_frozen_pack_pin_tamper(self):
        fake = tmpdir("fake_scratch")
        for _, d, _ in P.FROZEN_PACKS:
            shutil.copytree(os.path.join(SCRATCH, d), os.path.join(fake, d))
        for gen in (POSTER_GEN, COACH_GEN):
            rc, out, err = run([os.path.join(PACK_DIR, gen), "--verify-pins", "--scratch", fake])
            self.assertEqual((rc, err), (0, b""), gen)
        member = os.path.join(fake, "petfinder-v59-mondrian-triage-and-cv-gain", "mondrian_triage_calibrator.py")
        os.chmod(member, stat.S_IRUSR | stat.S_IWUSR)
        with open(member, "ab") as fh:
            fh.write(b"# tamper\n")
        for gen in (POSTER_GEN, COACH_GEN):
            rc, out, err = run([os.path.join(PACK_DIR, gen), "--verify-pins", "--scratch", fake])
            self.assertEqual((rc, out), (2, b""), gen)
        os.remove(member)
        shutil.copyfile(os.path.join(SCRATCH, "petfinder-v59-mondrian-triage-and-cv-gain",
                                     "mondrian_triage_calibrator.py"), member)
        rc, out, err = run([os.path.join(PACK_DIR, POSTER_GEN), "--verify-pins", "--scratch", fake])
        self.assertEqual((rc, err), (0, b""))
        sums = os.path.join(fake, PACK944, SUMS)
        os.remove(sums)
        os.symlink(os.path.join(SCRATCH, PACK944, SUMS), sums)
        rc, out, _ = run([os.path.join(PACK_DIR, POSTER_GEN), "--verify-pins", "--scratch", fake])
        self.assertEqual((rc, out), (2, b""))


if __name__ == "__main__":
    unittest.main()
