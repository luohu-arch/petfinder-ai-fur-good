"""Offline tests for the v5.4 poster/crop addendum and the v5.4 GroupCV ablation helpers (stdlib only).

Run: python3 -I -B -W error tests/test_v54_poster_bundle.py
Sockets are blocked for the whole module. No test writes into the repository.
"""

import copy
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True


class _NoSocket(socket.socket):
    def __init__(self, *args, **kwargs):
        raise OSError("network disabled in tests")


socket.socket = _NoSocket
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network disabled in tests"))

COMP = Path(__file__).resolve().parent.parent
LIMIT_S = 0.025
KIB72 = 72 * 1024


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(COMP / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load("v54_poster_verify_t", "scripts/v54_poster_verify.py")
A = _load("v54_groupcv_ablation_t", "scripts/v54_groupcv_ablation.py")


def _train_csv():
    """Locate the main checkout's gitignored train.csv (read only); None when absent."""
    root = COMP.parents[1]
    dot = root / ".git"
    if dot.is_file():
        line = dot.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            root = Path(line[len("gitdir:"):].strip()).parents[2]
    p = root / "competitions" / COMP.name / "data" / "raw" / "train.csv"
    return p if p.is_file() else None


def _bundle_text(name):
    return (COMP / "web" / "v54_poster" / name).read_bytes().decode("ascii")


def _timed(fn, arg):
    worst_cpu = worst_wall = 0.0
    for _ in range(5):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        worst_cpu = max(worst_cpu, time.process_time() - c0)
        worst_wall = max(worst_wall, time.perf_counter() - w0)
    return worst_cpu, worst_wall


class BundleTests(unittest.TestCase):
    def test_full_check_go(self):
        ok, out = V.run_check(None)
        self.assertTrue(ok, out["checks"])
        self.assertEqual(out["status"], "V54_POSTER_GO")
        self.assertEqual(out["groupcv_verdict"], "KEEP_BASELINE_V522")
        self.assertEqual(out["html_errors"], [])
        self.assertEqual(out["i18n_errors"], [])

    def test_hygiene_all_added(self):
        for rel in V.ADDED:
            data = V.read_regular(rel)
            self.assertTrue(V.text_hygiene(data), rel)
            self.assertFalse(os.path.islink(str(COMP / rel)), rel)
        self.assertFalse(V.text_hygiene(b"a\r\n"))
        self.assertFalse(V.text_hygiene(b"a\tb\n"))
        self.assertFalse(V.text_hygiene(b"a\n\n"))
        self.assertFalse(V.text_hygiene(b"a"))
        self.assertFalse(V.text_hygiene(bytes([0x61, 0xc3, 0xa9, 0x0a])))

    def test_manifest_parity_and_pin(self):
        files = {n: V.read_regular("web/v54_poster/" + n) for n in V.BUNDLE_FILES}
        man = V.read_regular("web/v54_poster/MANIFEST.json")
        self.assertEqual(man.decode("ascii"), V.manifest_text(files))
        self.assertEqual(V.sha256_bytes(man), V.MANIFEST_SHA256)
        parsed = V.strict_json(man.decode("ascii"))
        self.assertEqual(parsed["identity"], "luohu-arch")
        self.assertEqual(sorted(parsed["files"]), sorted(V.BUNDLE_FILES))

    def test_strict_json(self):
        with self.assertRaises(ValueError):
            V.strict_json('{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            V.strict_json('{"a": NaN}')
        with self.assertRaises(ValueError):
            V.strict_json('{"a": Infinity}')

    def test_csp_and_html(self):
        html = _bundle_text("index.html")
        self.assertEqual(V.check_html(html), [])
        self.assertIn("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:;", html)
        bad = [
            html.replace("<button", "<button onclick=\"x()\"", 1),
            html.replace(V.CSP_TAG, ""),
            html.replace(V.CSP_TAG, V.CSP_TAG.replace("'none'", "*", 1)),
            html.replace("<main>", "<main><style>p{}</style>", 1),
            html.replace("<main>", "<main><!-- c -->", 1),
            html.replace("<main>", "<main><img src=\"x.png\">", 1),
            html.replace("<main>", "<main><div style=\"color:red\">", 1),
            html.replace(V.SCRIPT_TAG, V.SCRIPT_TAG + "\n<script>x()</script>", 1),
            html.replace("<main>", "<main><ifr" + "ame></ifr" + "ame>", 1),
        ]
        for b in bad:
            self.assertNotEqual(V.check_html(b), [], b[:80])

    def test_security_scans_raw_and_decoded(self):
        for name in ("index.html", "app.css", "app.js", "MANIFEST.json"):
            text = _bundle_text(name)
            self.assertEqual(V.count_banned(text), 0, name)
            self.assertEqual(V.count_external_urls(text), 0, name)
            self.assertEqual(V.count_privacy(text), 0, name)
        js = _bundle_text("app.js")
        probes = [
            "fe" + "tch(x)", "\\u0066etch(x)", "\\x66etch(x)", "\\u{66}etch(x)", "f e t c h (x)",
            "el.inner" + "HTML = s", "new " + "Function('x')", "ev" + "al('1')", "window.op" + "en('x')",
            "document.coo" + "kie", "new Web" + "Socket(u)", "new XMLHttp" + "Request()", "&#x66;etch(x)",
            "local" + "Storage.x", "navigator.sendBeacon(u)", "setTimeout(" + "\"x()\", 1)",
        ]
        for p in probes:
            self.assertGreater(V.count_banned(js + "\n" + p), 0, p)
        for p in ("http" + ":" + "/" * 2 + "x", "h\\u0074tps" + ":" + "/" * 2 + "x", "www" + ".x.org", "src='" + "/" * 2 + "x'",
                  "https:\\/" + "\\/x"):
            self.assertGreater(V.count_external_urls(p), 0, p)
        for p in ("a" + "@" + "example.org", "/" + "Users/x", "xu" + "luohu", "gh" + "p_abc", "a&#" + "64;b.org",
                  "/" + "home/x"):
            self.assertGreater(V.count_privacy(p), 0, p)

    def test_trilingual_and_templates(self):
        js = _bundle_text("app.js")
        html = _bundle_text("index.html")
        i18n = V.extract_json_block(js, "I18N")
        self.assertEqual(sorted(i18n), ["en", "ms", "zh"])
        self.assertEqual(set(i18n["en"]), set(i18n["ms"]))
        self.assertEqual(set(i18n["en"]), set(i18n["zh"]))
        self.assertEqual(V.check_i18n(i18n, html), [])
        self.assertTrue(any(0x4e00 <= ord(c) <= 0x9fff for c in i18n["zh"]["head_adopt"]))
        self.assertTrue(all(ord(c) < 128 for c in js))
        broken = copy.deepcopy(i18n)
        del broken["ms"]["footer"]
        self.assertNotEqual(V.check_i18n(broken, html), [])
        broken = copy.deepcopy(i18n)
        broken["zh"]["head_fund"] = broken["zh"]["head_fund"].replace("{shelter}", "")
        self.assertNotEqual(V.check_i18n(broken, html), [])
        broken = copy.deepcopy(i18n)
        broken["zh"] = dict(broken["en"])
        self.assertNotEqual(V.check_i18n(broken, html), [])
        self.assertNotEqual(V.check_i18n(i18n, html + '<p data-i18n="nope_key"></p>'), [])
        presets = V.extract_json_block(js, "PRESETS")
        self.assertEqual(presets, V.PRESETS)
        sizes = sorted((p["platform"], p["w"], p["h"]) for p in presets.values())
        self.assertEqual(sizes, [("instagram", 1080, 1350), ("instagram", 1080, 1920), ("whatsapp", 1080, 1080),
                                 ("whatsapp", 1080, 1350)])
        self.assertTrue(V.check_badges(V.extract_json_block(js, "BADGES"), set(i18n["en"])))
        with self.assertRaises(ValueError):
            V.extract_json_block(js + "/*PRESETS-BEGIN*/{}/*PRESETS-END*/", "PRESETS")

    def test_crop_retouch_invariants(self):
        low = V.compact(_bundle_text("app.js"))
        for tok in V.CANVAS_TOKENS:
            self.assertTrue(tok.replace(" ", "") in low, tok)
        self.assertEqual(low.count(".src="), 1)
        for tok in ("img.src=url", 'vartypes=["image/png","image/jpeg","image/webp"];', "max_bytes=20*1024*1024",
                    "url.revokeobjecturl(url)", "g.rotate(rot*math.pi/180)", "lut[v]=math.round((v-128)*c+128+e.bright)"):
            self.assertTrue(tok in low, tok)

    def test_frozen_pins(self):
        for rel, pin in V.FROZEN.items():
            self.assertEqual(V.sha256_bytes(V.read_regular(rel)), pin, rel)

    def test_train_id_scan(self):
        ids = {"abc123xyz", "0123456789abcdef0123456789abcdef"}
        self.assertEqual(V.id_hits("nothing here", ids, [9, 32]), 0)
        self.assertEqual(V.id_hits("x ABC123XYZ y", ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("zzabc123xyzzz", ids, [9, 32]), 1)
        self.assertEqual(V.id_hits("\\u0061bc123xyz", ids, [9, 32]), 1)
        csv_path = _train_csv()
        if csv_path is not None:
            real = V.load_train_ids(str(csv_path))
            self.assertEqual(len(real), 20588)
            lengths = sorted({len(i) for i in real})
            for rel in V.ADDED:
                self.assertEqual(V.id_hits(V.read_regular(rel).decode("ascii"), real, lengths), 0, rel)

    def test_cli(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        script = str(COMP / "scripts" / "v54_poster_verify.py")
        r = subprocess.run([sys.executable, "-I", "-B", "-W", "error", script, "check"], capture_output=True,
                           env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.decode("ascii"))["status"], "V54_POSTER_GO")
        r2 = subprocess.run([sys.executable, "-I", "-B", script, "bogus"], capture_output=True, env=env, timeout=60)
        self.assertEqual(r2.returncode, 2)
        self.assertEqual(r2.stdout, b"")
        r3 = subprocess.run([sys.executable, "-I", "-B", script, "check", "--train-csv", ""], capture_output=True,
                            env=env, timeout=60)
        self.assertEqual(r3.returncode, 2)


class GroupCVTests(unittest.TestCase):
    def test_x54_is_label_free(self):
        seen = set()

        class Spy(dict):
            def get(self, key, default=None):
                seen.add(key)
                return dict.get(self, key, default)

            def __getitem__(self, key):
                seen.add(key)
                return dict.__getitem__(self, key)

        row = Spy(Age="24", Quantity="2", Fee="0", PhotoAmt="5", VideoAmt="1", Vaccinated="1", Dewormed="3",
                  Sterilized="1", Name="", Description="Call 12", Breed1="307", Breed2="0", RescuerID="r",
                  PetID="p", AdoptionSpeed="4")
        vals = A.x54_row(row)
        self.assertEqual(len(vals), len(A.X54_NAMES))
        self.assertFalse(seen & {"RescuerID", "PetID", "AdoptionSpeed"})
        self.assertEqual(vals[0], 1.0)
        self.assertEqual(vals[2], 2.0)
        self.assertEqual(vals[3], 1.0)
        self.assertEqual(vals[6], 1.0)
        self.assertEqual(vals[8], 1.0)
        self.assertEqual(A.x54_row({"Age": "nan", "Fee": "inf"})[7], 0.0)

    def test_repo_splitter_zero_overlap(self):
        groups = ["g%02d" % (i % 37) for i in range(400)]
        labels = [(i * 7 // 3) % 2 for i in range(400)]
        splits = A.repo_splits(labels, groups)
        proof = A.overlap_proof(groups, splits)
        self.assertEqual(len(proof), 5)
        self.assertEqual(sum(p["shared_groups"] for p in proof), 0)
        self.assertEqual(sum(p["n_val"] for p in proof), 400)
        self.assertEqual(splits, A.repo_splits(labels, groups))
        bad = [(list(range(0, 300)), list(range(299, 400)))]
        with self.assertRaises(ValueError):
            A.overlap_proof(groups, bad)
        with self.assertRaises(ValueError):
            A.overlap_proof(["a", "b", "c", "d"], [([0, 1], [2])])

    def test_committed_report(self):
        rep = A.load_report(str(COMP / "docs" / "v54_groupcv_ablation_report.json"))
        res = A.check_report(rep)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["verdict"], "KEEP_BASELINE_V522")
        self.assertEqual(rep["pooled"]["base_teacher"]["auc"], 0.7072)
        self.assertEqual(rep["pooled"]["base_student"]["auc"], 0.7038)
        self.assertEqual(rep["data"]["rows"], 14993)
        self.assertEqual(rep["data"]["groups"], 5595)
        for p in rep["overlap_proof"]:
            self.assertEqual(p["shared_groups"], 0)
            self.assertEqual(p["inner_shared_groups_max"], 0)
        tampered = copy.deepcopy(rep)
        tampered["overlap_proof"][2]["shared_groups"] = 1
        self.assertFalse(A.check_report(tampered)["ok"])
        tampered = copy.deepcopy(rep)
        tampered["gate"]["verdict"] = "ADOPT_CANDIDATE_FOR_REVIEW"
        self.assertFalse(A.check_report(tampered)["ok"])
        tampered = copy.deepcopy(rep)
        tampered["pooled"]["x54_student"]["auc"] = 0.75
        self.assertFalse(A.check_report(tampered)["ok"])

    def test_gate_rule(self):
        rep = A.load_report(str(COMP / "docs" / "v54_groupcv_ablation_report.json"))
        per_fold = copy.deepcopy(rep["per_fold"])
        pooled = copy.deepcopy(rep["pooled"])
        for f in per_fold["x54_student"]:
            f["auc"] = round(f["auc"] + 0.01, 6)
        pooled["x54_student"]["auc"] = pooled["base_student"]["auc"] + 0.002
        g = A.gate(per_fold, pooled)
        self.assertEqual(g["verdict"], "ADOPT_CANDIDATE_FOR_REVIEW")
        self.assertEqual(g["recommended"], ["x54_student"])
        pooled["x54_student"]["auc"] = pooled["base_student"]["auc"] + 0.0005
        self.assertEqual(A.gate(per_fold, pooled)["verdict"], "KEEP_BASELINE_V522")


class ReDoSTests(unittest.TestCase):
    def test_72kib_cpu_and_wall(self):
        ids = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
        lengths = [9, 32]
        alnum = ("a1" * KIB72)[:KIB72]
        cases = {
            "urls_js_escapes": (V.count_external_urls, ("\\u" * KIB72)[:KIB72]),
            "urls_entities": (V.count_external_urls, ("&#x" * KIB72)[:KIB72]),
            "banned_braces": (V.count_banned, ("\\u{" * KIB72)[:KIB72]),
            "banned_ws": (V.count_banned, (" \t\n" * KIB72)[:KIB72]),
            "privacy_at": (V.count_privacy, (("a" + "@" + "b" * 62 + ".") * 2000)[:KIB72]),
            "privacy_ent": (V.count_privacy, ("&#1" * KIB72)[:KIB72]),
            "html_tags": (V.check_html, ("<a" * KIB72)[:KIB72]),
            "html_handlers": (V.check_html, (" on" * KIB72)[:KIB72]),
            "html_attrs": (V.check_html, (" src " * KIB72)[:KIB72]),
            "decode_named": (V.decoded_view, ("&am" * KIB72)[:KIB72]),
            "placeholders": (V._PH_RE.findall, ("{" + "a" * 15) * (KIB72 // 16)),
            "ids_long_run": (lambda s: V.id_hits(s, ids, lengths), alnum),
            "ids_short_runs": (lambda s: V.id_hits(s, ids, lengths), ("abcdefghi " * KIB72)[:KIB72]),
        }
        for name, (fn, arg) in sorted(cases.items()):
            self.assertGreaterEqual(len(arg), KIB72 - 16, name)
            cpu, wall = _timed(fn, arg)
            self.assertLessEqual(cpu, LIMIT_S, "%s cpu %.4f" % (name, cpu))
            self.assertLessEqual(wall, LIMIT_S, "%s wall %.4f" % (name, wall))


if __name__ == "__main__":
    unittest.main(verbosity=0)
