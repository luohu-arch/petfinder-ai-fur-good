"""Offline tests for the PetFinder v5.5 shelter outreach addendum (stdlib only, ticket
PETFINDER-V55-SHELTER-OUTREACH).

Run: V55_TRAIN_CSV=<read-only train.csv> python3 -I -B -W error tests/test_v55_bundle.py
Without V55_TRAIN_CSV the main checkout's gitignored data/raw/train.csv is used; if neither exists the leak
tests fail (they never skip). Sockets are blocked for the whole module, no subprocess is started and no test
writes into the repository (sandboxes live in private temp dirs that are removed afterwards).
"""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import random
import shutil
import socket
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path

sys.dont_write_bytecode = True


class _NoSocket(socket.socket):
    def __init__(self, *args, **kwargs):
        raise OSError("network disabled in tests")


socket.socket = _NoSocket
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network disabled in tests"))

COMP = Path(__file__).resolve().parent.parent
SL2 = "/" * 2


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(COMP / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load("v55_verify_t", "scripts/v55_verify.py")
P = V.v54()


def _train_csv():
    """V55_TRAIN_CSV, else the main checkout's gitignored train.csv (read only); None when absent."""
    env = os.environ.get("V55_TRAIN_CSV", "")
    if env:
        return env
    root = COMP.parents[1]
    dot = root / ".git"
    if dot.is_file():
        line = dot.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            root = Path(line[len("gitdir:"):].strip()).parents[2]
    p = root / "competitions" / COMP.name / "data" / "raw" / "train.csv"
    return str(p) if p.is_file() else None


_FULL = {}


def _full():
    """(ok, out) of one full run_check, shared by the tests."""
    if "r" not in _FULL:
        csv_path = _train_csv()
        if csv_path is None:
            raise RuntimeError("V55_TRAIN_CSV is required (no train.csv found)")
        _FULL["r"] = V.run_check(csv_path)
    return _FULL["r"]


def _text(rel):
    return (COMP / rel).read_bytes().decode("utf-8")


def _tmpdir(case):
    d = Path(tempfile.mkdtemp(prefix="v55t_")).resolve()
    case.addCleanup(shutil.rmtree, str(d), True)
    return d


def _patched_gen(mod, **attrs):
    old = {k: getattr(mod, k) for k in attrs}
    for k, v in attrs.items():
        setattr(mod, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(mod, k, v)


_patched = contextlib.contextmanager(_patched_gen)


def _quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = V.main(argv)
    return rc, out.getvalue(), err.getvalue()


class V55BundleTests(unittest.TestCase):
    maxDiff = None

    def test_exact_file_set_and_frozen_hashes(self):
        """T-FILESET (G1, G9): exact 8 new files, 183 frozen files byte-identical, pinned manifest."""
        ok, out = _full()
        self.assertTrue(ok, out["gates"])
        self.assertEqual(out["status"], "V55_GO")
        for key in ("file_set_exact", "new_files_not_frozen", "frozen_aggregate", "key_pins", "manifest_pinned",
                    "manifest_parity"):
            self.assertIs(out["checks"][key], True, key)
        self.assertTrue(out["gates"]["G1_file_set_and_frozen"])
        self.assertTrue(out["gates"]["G9_hygiene"])
        self.assertEqual(out["checks"]["hygiene_errors"], [])
        self.assertEqual(out["frozen_files"], 183)
        self.assertEqual(sorted(out["bytes"]), sorted(V.NEW_FILES))
        self.assertEqual(len(V.NEW_FILES), 8)
        files, problems = V.walk_comp()
        self.assertEqual(problems, [])
        frozen = {p[len(V.COMP_PREFIX):] for p in V.FROZEN_PATHS if p.startswith(V.COMP_PREFIX)}
        self.assertEqual(sorted(set(files) - frozen), sorted(V.NEW_FILES))
        self.assertEqual(sorted(os.listdir(str(COMP / "web" / "v55"))),
                         ["MANIFEST.json", "app.css", "app.js", "index.html"])
        bundle = {n: (COMP / "web" / "v55" / n).read_bytes() for n in V.BUNDLE_FILES}
        self.assertEqual((COMP / "web" / "v55" / "MANIFEST.json").read_text(encoding="ascii"),
                         V.manifest_text(bundle))
        # Sandbox: a stray file, a symlink and bytecode are all reported by the walk.
        d = _tmpdir(self)
        (d / "a").mkdir()
        (d / "a" / "x.txt").write_text("x\n", encoding="ascii")
        (d / "__pycache__").mkdir()
        os.symlink(str(d / "a" / "x.txt"), str(d / "link"))
        with _patched(V, COMP=d):
            files2, problems2 = V.walk_comp()
        self.assertEqual(files2, ["a/x.txt"])
        self.assertEqual(sorted(p.split(":")[0] for p in problems2), ["bytecode", "symlink"])
        # Hygiene rules (G9).
        self.assertEqual(V.hygiene(b"a\n"), (True, ""))
        for bad in (b"a\r\n", b"a\tb\n", b"a\n\n", b"a", "\u00e9\n".encode("utf-8"), b"\xff\n"):
            self.assertFalse(V.hygiene(bad)[0], bad)
        zh = "x\n" + V.KIT_SECTIONS[2] + "\n\u4e2d\u6587\u3002\n## y\n"
        self.assertTrue(V.hygiene(zh.encode("utf-8"), True)[0])
        self.assertFalse(V.hygiene(zh.encode("utf-8"), False)[0])
        self.assertFalse(V.hygiene(zh.replace("\u3002", "\u00e9").encode("utf-8"), True)[0])
        self.assertFalse(V.hygiene(("\u4e2d" + zh).encode("utf-8"), True)[0])

    def test_zero_train_id_hits_requires_csv(self):
        """T-LEAK (G2): --train-csv required; 0/20,588 IDs case-sensitive and case-insensitive."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G2_train_ids_zero"])
        self.assertEqual(out["train_ids_checked"], 20588)
        self.assertEqual(out["train_id_hits_case_insensitive"], 0)
        self.assertEqual(out["train_id_hits_case_sensitive"], 0)
        rc, so, se = _quiet(["check"])
        self.assertEqual((rc, so, len(se.splitlines())), (2, "", 1))
        cased = V.load_train_ids_cased(_train_csv())
        lengths = sorted({len(i) for i in cased})
        lower = {i.lower() for i in cased}
        probe = sorted(cased)[0]
        for text in ("x " + probe + " y", "x" + probe.upper() + "y", "q" + probe.lower()):
            self.assertGreater(P.id_hits(text, lower, lengths), 0)
        self.assertGreater(V.cased_id_hits("[" + probe + "]", cased, lengths), 0)
        esc = "".join("\\u%04x" % ord(c) for c in probe)
        self.assertGreater(V.cased_id_hits(esc, cased, lengths), 0)
        if probe.lower() != probe:
            self.assertEqual(V.cased_id_hits(probe.swapcase(), cased, lengths), 0)
        for rel in V.NEW_FILES:
            text = _text(rel)
            self.assertEqual(P.id_hits(text, lower, lengths), 0, rel)
            self.assertEqual(V.cased_id_hits(text, cased, lengths), 0, rel)

    def test_exact_csp_and_zero_external_urls(self):
        """T-CSP (G3): exact CSP, v54 HTML structure, 0 URLs, bare hosts, IPv4 and network/storage APIs."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G3_network_zero"])
        self.assertEqual(out["csp"], V.CSP)
        self.assertEqual(V.CSP, P.CSP)
        html = _text("web/v55/index.html")
        self.assertEqual(html.count('content="' + V.CSP + '"'), 1)
        self.assertEqual(P.check_html(html), [])
        for k in ("external_urls", "bare_hosts_or_ipv4", "network_storage_api", "v54_banned_api"):
            self.assertEqual(out["counts"][k], 0, k)
        self.assertNotEqual(P.check_html(html.replace("connect-src 'none'", "connect-src *")), [])
        self.assertGreater(P.count_external_urls("a = 'https:" + SL2 + "x';"), 0)
        self.assertGreater(P.count_external_urls("a = '" + SL2 + "x';"), 0)
        self.assertGreater(V.host_hits("see ex" + "ample." + "org now"), 0)
        self.assertGreater(V.host_hits("go to shelter.example." + "my"), 0)
        self.assertGreater(V.host_hits("ip 10.1" + ".2.3 here"), 0)
        self.assertGreater(V.host_hits("x" + "\\u002e" + "com"), 0)
        for clean in ("app.js and app.css", "version 1.1.0", "x.toFixed(1)", "re.compile", "e.g. this"):
            self.assertEqual(V.host_hits(clean), 0, clean)
        for tok in ("fet" + "ch(u)", "navigator.send" + "Beacon(x)", "local" + "Storage.x", "new Web" + "Socket(u)",
                    "cach" + "es.open", "new Work" + "er(u)", "indexed" + "DB.open"):
            self.assertGreater(P.count_tokens(tok, V.NETWORK_TOKENS), 0, tok)
        for rel in sorted(V.WEB):
            self.assertEqual(P.count_tokens(_text(rel), V.NETWORK_TOKENS), 0, rel)
            self.assertEqual(P.count_banned(_text(rel)), 0, rel)
        for rel in V.NEW_FILES:
            text = _text(rel)
            self.assertEqual(P.count_external_urls(text, rel in V.WEB), 0, rel)
            self.assertEqual(V.host_hits(text), 0, rel)

    def test_zero_dom_and_network_sinks(self):
        """T-SINKS (G4): 0 raw-HTML, dynamic-code and DOM-parsing sinks; poster logic keeps the 2D canvas."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G4_dom_sinks_zero"])
        self.assertEqual(out["counts"]["dom_sinks"], 0)
        for tok in ("el.inner" + "HTML = s", "el.outer" + "HTML = s", "el.insertAdjacent" + "HTML(1, s)",
                    "document." + "write(s)", "ev" + "al(s)", "new Func" + "tion(s)", "el.setHTML" + "Unsafe(s)",
                    "new DOM" + "Parser()", "r.createContextual" + "Fragment(s)", "x.inner\\u0048TML = s"):
            self.assertGreater(P.count_tokens(tok, V.SINK_TOKENS, P.BANNED_CASE), 0, tok)
        js = _text("web/v55/app.js")
        for rel in sorted(V.WEB):
            self.assertEqual(P.count_tokens(_text(rel), V.SINK_TOKENS, P.BANNED_CASE), 0, rel)
        low = P.compact(js)
        self.assertTrue(all(t.replace(" ", "") in low for t in P.CANVAS_TOKENS))
        self.assertEqual(low.count(".src="), 1)
        self.assertIn("textcontent", low)
        self.assertNotIn("innerhtml", low)

    def test_simulated_labels_and_unmeasured_status(self):
        """T-HONEST (G5, G6): money only with [simulated], field metrics UNMEASURED_PENDING_PILOT, no identity."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G6_honesty"])
        self.assertTrue(out["gates"]["G5_identity_zero"])
        self.assertEqual(out["checks"]["honesty_errors"], [])
        for k in ("privacy", "phones", "at_handles", "denylisted_tokens", "money_without_simulated"):
            self.assertEqual(out["counts"][k], 0, k)
        self.assertEqual(V.money_unlabelled("net $" + "9.85\n"), 1)
        self.assertEqual(V.money_unlabelled("net $" + "9.85 [simulated]\n"), 0)
        self.assertEqual(V.money_unlabelled("RM" + "12 and 5 U" + "SD\n"), 1)
        js, protocol = _text("web/v55/app.js"), _text("docs/v55_pilot_protocol.md")
        metrics = P.extract_json_block(js, "METRICS")
        self.assertEqual([m["status"] for m in metrics if m["kind"] == "field"], [V.UNMEASURED] * 4)
        self.assertEqual(V.check_metrics(js, protocol, 4, 6), [])
        bad = protocol.replace("| M9 | Days to adoption for long-wait listings | field | " + V.UNMEASURED,
                               "| M9 | Days to adoption for long-wait listings | field | MEASURED")
        self.assertNotEqual(V.check_metrics(js, bad, 4, 6), [])
        self.assertNotEqual(V.check_metrics(js.replace('"M10", "key": "m10", "kind": "field", "status": "' +
                                                       V.UNMEASURED, '"M10", "key": "m10", "kind": "field", '
                                                       '"status": "MEASURED_LAB'), protocol, 4, 6), [])
        for text in ("call 01" + "2-345 6789", "tel +6" + "0 3-1234 5678", "+4" + "4 20 7946 0958"):
            self.assertGreater(V.phone_hits(text), 0, text)
        for text in ("1080 x 1350", "0.7072", "2026-12-28", "20,588", "249087"):
            self.assertEqual(V.phone_hits(text), 0, text)
        self.assertGreater(V.handle_hits("ping " + "@" + "someone"), 0)
        self.assertEqual(V.handle_hits("a" + "@" + "b"), 0)
        canary = "zzv55canary" + "handle"
        for text in (canary, "x " + canary.upper() + " y", "zzv55-canary_" + "handle", "a." + canary + ".b"):
            self.assertGreater(V.deny_hits(text), 0, text)
        self.assertEqual(V.deny_hits("contrast_label and contrastive"), 0)
        self.assertGreater(P.count_privacy("/ho" + "me/x"), 0)
        self.assertEqual(P.check_html(_text("web/v55/index.html")), [])
        self.assertEqual(out["groupcv_verdict"], "KEEP_BASELINE_V522")
        repro = P.extract_json_block(js, "REPRO")
        self.assertEqual([(r["key"], r["value"]) for r in repro], [tuple(x) for x in V.REPRO_EXPECTED])

    def test_donor_sensitivity_matches_cost_summary(self):
        """T-SENS (G6): 0/1/5/25 donors -> -1.50 / 9.85 / 55.26 / 282.30, every row [simulated]."""
        ok, out = _full()
        want = [["0", "0.00", "0.00", "1.50", "-1.50", "[simulated]"],
                ["1", "12.00", "0.65", "1.50", "9.85", "[simulated]"],
                ["5", "60.00", "3.24", "1.50", "55.26", "[simulated]"],
                ["25", "300.00", "16.20", "1.50", "282.30", "[simulated]"]]
        self.assertEqual(out["donor_sensitivity_simulated"], want)
        cost_summary = json.loads((COMP / "web" / "data" / "cost_summary.json").read_text(encoding="ascii"))
        arch = [a for a in cost_summary["architectures"] if a["key"] == "static_cached_classical"][0]
        self.assertEqual(arch["net_to_shelters_donor_only_usd"], 282.3)
        js, protocol = _text("web/v55/app.js"), _text("docs/v55_pilot_protocol.md")
        cost = P.extract_json_block(js, "COST")
        self.assertEqual(cost["avg_donation_usd"], cost_summary["assumptions"]["avg_donation_usd"])
        self.assertEqual(cost["payment_fee_rate"], cost_summary["assumptions"]["payment_fee_rate"])
        self.assertEqual(cost["payment_fee_fixed_usd"], cost_summary["assumptions"]["payment_fee_fixed_usd"])
        self.assertEqual(cost["hosting_usd"], arch["monthly_infra_total_usd"])
        self.assertEqual(V.money(V.sens_rows(cost)[-1]["net"]), "282.30")
        self.assertEqual([V.money(x) for x in (-1500, 9852, 55260, 5, 4, -5)],
                         ["-1.50", "9.85", "55.26", "0.01", "0.00", "-0.01"])
        good = V.check_sensitivity(js, cost_summary, protocol)
        self.assertEqual((good[0], good[2]), (True, []))
        self.assertFalse(V.check_sensitivity(js.replace('"payment_fee_rate": 0.029', '"payment_fee_rate": 0.03'),
                                             cost_summary, protocol)[0])
        self.assertFalse(V.check_sensitivity(js.replace("(Math.abs(mills) + 5)", "(Math.abs(mills) + 9)"),
                                             cost_summary, protocol)[0])
        self.assertFalse(V.check_sensitivity(js, cost_summary, protocol.replace("| $282.30 |", "| $282.31 |"))[0])
        cs2 = copy.deepcopy(cost_summary)
        cs2["assumptions"]["avg_donation_usd"] = 13.0
        self.assertFalse(V.check_sensitivity(js, cs2, protocol)[0])
        self.assertFalse(V.check_sensitivity(js.replace('"label": "[simulated]"', '"label": "[real]"'),
                                             cost_summary, protocol)[0])

    def test_trilingual_key_parity_and_review_flag(self):
        """T-I18N (G7): EN/BM/ZH parity, BM/ZH NEEDS_NATIVE_REVIEW in the page and the consent explainer."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G7_trilingual"])
        self.assertEqual(out["checks"]["i18n_errors"], [])
        js, html, kit = _text("web/v55/app.js"), _text("web/v55/index.html"), _text("docs/v55_outreach_kit.md")
        d = P.extract_json_block(js, "I18N")
        self.assertEqual(set(d["en"]), set(d["ms"]))
        self.assertEqual(set(d["en"]), set(d["zh"]))
        self.assertTrue(d["ms"]["review_status"].startswith(V.REVIEW_FLAG))
        self.assertTrue(d["zh"]["review_status"].startswith(V.REVIEW_FLAG))
        self.assertNotIn(V.REVIEW_FLAG, d["en"]["review_status"])
        self.assertEqual(V.check_kit(kit), [])
        self.assertIn("### BM (" + V.REVIEW_FLAG + ")", kit)
        self.assertIn("### ZH (" + V.REVIEW_FLAG + ")", kit)
        d2 = copy.deepcopy(d)
        del d2["ms"]["timer_h"]
        js2 = js.replace(js[js.index("/*I18N-BEGIN*/"):js.index("/*I18N-END*/")],
                         "/*I18N-BEGIN*/" + json.dumps(d2, indent=2, sort_keys=True))
        self.assertNotEqual(V.check_i18n_review(js2, html), [])
        d3 = copy.deepcopy(d)
        d3["zh"]["review_status"] = "\u5df2\u5ba1\u6821"
        js3 = js.replace(js[js.index("/*I18N-BEGIN*/"):js.index("/*I18N-END*/")],
                         "/*I18N-BEGIN*/" + json.dumps(d3, indent=2, sort_keys=True))
        self.assertIn("review_flag_zh", V.check_i18n_review(js3, html))
        self.assertNotEqual(V.check_kit(kit.replace("### ZH (" + V.REVIEW_FLAG + ")", "### ZH")), [])
        bm = kit.index("### BM")
        self.assertNotEqual(V.check_kit(kit[:bm] + kit[bm:].replace("- [C3] ", "- [C9] ", 1)), [])
        self.assertNotEqual(V.check_kit(kit.replace(V.SHEET_HEADER, V.SHEET_HEADER[:-1] + " card_number |")), [])

    def test_offline_step_count_deterministic(self):
        """T-STEPS (M7, lab): scripted steps from photo to downloaded poster, wired controls only."""
        ok, out = _full()
        js, html = _text("web/v55/app.js"), _text("web/v55/index.html")
        first = V.check_steps(js, html)
        self.assertEqual(first, (4, 6, []))
        self.assertEqual(V.check_steps(js, html), first)
        self.assertEqual((out["m7_lab_required_steps"], out["m7_lab_total_steps"]), (4, 6))
        steps = P.extract_json_block(js, "STEPS")
        self.assertEqual([s["control"] for s in steps if s["required"]], ["photo", "pet-name", "shelter",
                                                                          "dl-poster"])
        self.assertNotEqual(V.check_steps(js, html.replace('id="dl-poster"', 'id="dl-poster-x"'))[2], [])
        self.assertNotEqual(V.check_steps(js.replace('$("dl-poster").addEventListener("click"',
                                                     '$("dl-poster").addEventListener("dblclick"'), html)[2], [])
        self.assertIn(V.M7_DOC % (4, 6), _text("docs/v55_pilot_protocol.md"))

    def test_scanners_72kib_under_25ms(self):
        """T-REDOS (G8): the bench command times every scanner <= 25 ms best-of-5 (CPU and wall), GC off and
        on, >= 72 KiB inputs, on synthetic and real training IDs; check only verifies the registration."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G8_bench_cases_ge_72kib"])
        self.assertEqual((out["checks"]["bench_inputs_short"], out["checks"]["bench_cases_missing"]), ([], []))
        cased = V.load_train_ids_cased(_train_csv())
        lengths = sorted({len(i) for i in cased})
        cases = V.bench_cases(cased, lengths, cased)
        self.assertGreaterEqual(len(cases), V.BENCH_MIN_CASES)
        for name, (fn, arg) in sorted(cases.items()):
            self.assertGreaterEqual(len(arg), V.KIB72 - 16, name)
        rc, so, se = _quiet(["bench", "--train-csv", str(_train_csv())])
        doc = json.loads(so)
        self.assertEqual((rc, se, doc["status"], doc["over_budget"]), (0, "", "V55_BENCH_GO", []), doc["worst_cpu"])
        for name in ("cased_syn_zeros_esc", "scan_css_js", "real_ids_cs_zeros_esc", "deny_web_views"):
            self.assertIn(name, doc["worst_ms_cpu_wall"])
        for name, (cpu, wall) in sorted(doc["worst_ms_cpu_wall"].items()):
            self.assertLessEqual(cpu, 25.0, "%s cpu %.3f" % (name, cpu))
            self.assertLessEqual(wall, 25.0, "%s wall %.3f" % (name, wall))

    def test_fail_closed_cli_refusals(self):
        """T-REFUSE: missing/extra/empty args, symlinks, header-only, missing and non-regular CSV -> rc 2."""
        d = _tmpdir(self)
        header = d / "header.csv"
        header.write_text("PetID,RescuerID\n", encoding="ascii")
        nocols = d / "nocols.csv"
        nocols.write_text("A,B\n1,2\n", encoding="ascii")
        link = d / "link.csv"
        os.symlink(str(_train_csv()), str(link))
        (d / "sub").mkdir()
        os.symlink(str(d / "sub"), str(d / "dirlink"))
        (d / "sub" / "h.csv").write_text("PetID,RescuerID\nx,y\n", encoding="ascii")
        cases = [[], ["check"], ["check", "--train-csv"], ["check", "--train-csv", ""], ["check", "--train-csv", " "],
                 ["check", "--csv", str(header)], ["check", "--train-csv", str(header), "x"], ["manifest", "x"],
                 ["verify"], ["check", "--train-csv", str(header)], ["check", "--train-csv", str(nocols)],
                 ["check", "--train-csv", str(link)], ["check", "--train-csv", str(d / "dirlink" / "h.csv")],
                 ["check", "--train-csv", str(d / "missing.csv")], ["check", "--train-csv", str(d / "sub")]]
        for argv in cases:
            rc, so, se = _quiet(argv)
            self.assertEqual(rc, 2, argv)
            self.assertEqual(so, "", argv)
            self.assertEqual(len(se.splitlines()), 1, argv)
            self.assertTrue(se.startswith("REFUSED"), argv)
            self.assertTrue(se.endswith("\n"), argv)
        rc, so, se = _quiet(["manifest"])
        self.assertEqual((rc, se), (0, ""))
        self.assertEqual(so, (COMP / "web" / "v55" / "MANIFEST.json").read_text(encoding="ascii"))
        with _patched(V, V54_SHA256="0" * 64, P=None):
            rc, so, se = _quiet(["check", "--train-csv", str(_train_csv())])
        self.assertEqual((rc, so, len(se.splitlines())), (2, "", 1))
        self.assertIn("pin mismatch", se)


def _fw(s):
    """Full-width form of the printable ASCII characters of s."""
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in s)


def _zh_doc(payload):
    """The shipped outreach kit with payload appended to the [C8] line of the ZH section."""
    kit = _text("docs/v55_outreach_kit.md")
    zh = kit.index("### ZH (")
    i = kit.index("- [C8] ", zh)
    j = kit.index("\n", i)
    return kit[:j] + payload + kit[j:]


def _nf_total(fn, text):
    return sum(fn(v) for v in V.nfkc_views(text))


class Delta1Tests(unittest.TestCase):
    """Regression tests for the Delta-1 fixes (I-1..I-5, N-1, N-3) of the Round-0 blind review."""

    maxDiff = None

    def test_i1_cjk_allowlist_and_nfkc_views(self):
        """I-1 (G9): no full-width ASCII, half-width forms, U+FFA0 or unassigned code point; NFKC views."""
        for cp in range(0xFF01, 0xFF5F):
            if cp not in (0xFF01, 0xFF08, 0xFF09, 0xFF0C, 0xFF1A, 0xFF1B, 0xFF1F):
                self.assertFalse(V.cjk_ok(chr(cp)), hex(cp))
        for cp in list(range(0xFF61, 0xFFF0)) + [0xFF00, 0xFFA0, 0x9FFD, 0x9FFE, 0x9FFF, 0x303F, 0x3003, 0x3016,
                                                   0x200B, 0x202E, 0xFEFF, 0x2060, 0x00E9, 0x3400]:
            self.assertFalse(V.cjk_ok(chr(cp)), hex(cp))
        self.assertEqual(sum(1 for cp in range(0xFF01, 0xFF5F) if V.cjk_ok(chr(cp))), 7)
        self.assertEqual(sum(1 for cp in range(0xFF61, 0xFFDD) if V.cjk_ok(chr(cp))), 0)
        for cp in (0x4E00, 0x4E2D, 0x9FA5, 0x9FFC, 0x3000, 0x3001, 0x3002, 0x3008, 0x3011, 0x3014, 0x3015):
            self.assertTrue(V.cjk_ok(chr(cp)), hex(cp))
        kit = _text("docs/v55_outreach_kit.md")
        self.assertEqual(V.hygiene(kit.encode("utf-8"), True), (True, ""))
        nonascii = [c for c in kit if ord(c) > 0x7F]
        self.assertEqual(len(nonascii), 291)
        self.assertTrue(all(V.cjk_ok(c) for c in nonascii))
        for cp in (0xFF04, 0xFF20, 0xFF0E, 0xFF0F, 0xFFA0, 0xFF00, 0xFFEF, 0x9FFF, 0xFF71):
            doc = _zh_doc(chr(cp))
            self.assertEqual(V.hygiene(doc.encode("utf-8"), True), (False, "zh_codepoints"), hex(cp))
        cased = V.load_train_ids_cased(_train_csv())
        lengths = sorted({len(i) for i in cased})
        lower = {i.lower() for i in cased}
        probe = sorted(cased)[0]
        smuggled = {
            "url": (lambda t: P.count_external_urls(t, False), _fw("https:" + SL2 + "evil")),
            "host": (V.host_hits, _fw("evil." + "com")),
            "email": (lambda t: P.count_privacy(t, False), _fw("user" + "@" + "example." + "org")),
            "handle": (V.handle_hits, " " + _fw("@" + "someone")),
            "deny": (V.deny_hits, _fw("zzv55canary" + "handle")),
            "phone": (V.phone_hits, " " + _fw("012-345 " + "6789")),
            "money": (V.money_unlabelled, _fw("$500")),
            "ci_id": (lambda t: P.id_hits(t, lower, lengths), _fw(probe)),
            "cs_id": (lambda t: V.cased_id_hits(t, cased, lengths), _fw(probe)),
        }
        for name, (fn, payload) in sorted(smuggled.items()):
            doc = _zh_doc(payload)
            self.assertFalse(V.hygiene(doc.encode("utf-8"), True)[0], name)
            self.assertGreater(_nf_total(fn, doc), 0, name)
            self.assertGreater(_nf_total(fn, doc.replace(payload, payload.replace("\uff0e", "\u200b\uff0e"))), 0, name)
        self.assertEqual(V.nfkc_views("abc"), ["abc"])
        self.assertEqual(V.nfkc_views(_fw("ab")), [_fw("ab"), "ab"])

    def test_i2_cased_id_hits_affix_and_equivalence(self):
        """I-2 (G2/G8): cased_id_hits scans the decoded view only where it differs, with the same result."""
        cased = V.load_train_ids_cased(_train_csv())
        lengths = sorted({len(i) for i in cased})

        def naive(text, ids=cased, lens=lengths):
            m2, pref2 = P._id_index(ids, lens)
            seen, hits = set(), 0
            for v in (text, P.decoded_view(text)):
                for run in V._CASED_RUN_RE.findall(v):
                    if run not in seen:
                        seen.add(run)
                        hits += P._run_hits(run, ids, lens, m2, pref2)
            return hits

        probes = sorted(cased)[:3]
        esc = ["".join("\\u%04x" % ord(c) for c in p) for p in probes]
        texts = ["x " + probes[0] + " y", esc[0], "a" + esc[1] + "b", "\\u0061" + "0" * 5000,
                 probes[2][:5] + "".join("\\x%02x" % ord(c) for c in probes[2][5:]) + "Z",
                 "&#" + str(ord(probes[1][0])) + ";" + probes[1][1:], "q" * 40 + esc[2] + "q" * 40, "plain"]
        for t in texts:
            self.assertEqual(V.cased_id_hits(t, cased, lengths) > 0, naive(t) > 0, t[:40])
        self.assertGreater(V.cased_id_hits(esc[0], cased, lengths), 0)
        cases = V.bench_cases()
        fn, arg = cases["cased_syn_zeros_esc"]
        self.assertEqual(arg, "\\u0061" + "0" * V.KIB72)
        syn = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
        syn_cased = {i.upper() for i in syn}
        self.assertGreater(naive(arg, syn_cased, [9, 32]), 0)
        self.assertGreater(V.cased_id_hits(arg, syn_cased, [9, 32]), 0)
        self.assertEqual(fn(arg), V.cased_id_hits(arg, syn_cased, [9, 32]))
        self.assertEqual(V.cased_id_hits("\\u0061" + "1" * V.KIB72, syn_cased, [9, 32]), 0)
        self.assertIn("scan_css_js", cases)

    def test_i2_n3_check_is_deterministic_and_untimed(self):
        """I-2/N-3: check never runs the live bench, reads the GroupCV report from the pinned bytes, and two
        runs print byte-identical documents."""
        csv_path = str(_train_csv())

        def boom(*a, **k):
            raise RuntimeError("check must not time anything")

        with _patched(V, run_bench=boom, timed=boom):
            rc1, so1, se1 = _quiet(["check", "--train-csv", csv_path])
            rc2, so2, se2 = _quiet(["check", "--train-csv", csv_path])
        self.assertEqual((rc1, se1, rc2, se2), (0, "", 0, ""))
        self.assertEqual(so1, so2)
        doc = json.loads(so1)
        self.assertEqual(doc["status"], "V55_GO")
        self.assertNotIn("bench_over_budget", doc["checks"])
        self.assertNotIn("G8_scanners_72kib_le_25ms", doc["gates"])
        rep = (COMP / "docs" / "v54_groupcv_ablation_report.json").read_bytes()
        self.assertEqual(V.groupcv_verdict(rep), "KEEP_BASELINE_V522")
        for bad in (rep.replace(b"\n", b"\r\n"), rep + b"\n", rep[:-1], rep.replace(b"{", b"[", 1), b"", None):
            self.assertIsNone(V.groupcv_verdict(bad))
        opened = []
        real_open = os.open

        def spy(path, *a, **k):
            opened.append(str(path))
            return real_open(path, *a, **k)

        with _patched(os, open=spy):
            self.assertEqual(V.groupcv_verdict(rep), "KEEP_BASELINE_V522")
        self.assertFalse(any(p.endswith("v54_groupcv_ablation_report.json") for p in opened), opened)

    def test_i3_deny_glued_compound_and_folded(self):
        """I-3 (G5): denylisted entries inside glued, camelCase, prefixed/suffixed and long compounds, and in
        JS string concatenation or comment-split tokens of the web bundle."""
        c = "zzv55canary" + "handle"
        hits = [c, "zzv55-canary-" + "handle", "\\u007a" + c[1:], "&#122;" + c[1:], "my" + c, c + "2",
                "pre" + c + "post", "fooZzv55Canary" + "HandleBar", "my-zzv55-canary-" + "handle",
                "zzv55-canary-" + "handle-bot", "user_zzv55_canary_" + "handle", "sub.zzv55-canary-" + "handle",
                "a-" * 30 + "zzv55-canary-" + "handle", "x" * 100 + c + "y" * 100, c.upper()]
        for t in hits:
            self.assertGreaterEqual(V.deny_hits(t), 1, t[:60])
        for t in ('var a = "zzv55canary" + "' + 'handle";', "var a = zzv55canary/" + "*c*/handle;",
                  "var a = 'zzv55can' + 'ary' + '" + "handle';"):
            self.assertEqual(V.deny_hits(t), 0, t)
            self.assertGreaterEqual(V.deny_hits(t, True), 1, t)
        js = _text("web/v55/app.js")
        self.assertGreaterEqual(V.deny_hits(js + 'var q = "zzv55canary" + "' + 'handle";\n', True), 1)
        for t in ("contrast_label and contrastive", "zzv55canar" + "yhandl", "zzv55 canary " + "handle"):
            self.assertEqual(V.deny_hits(t), 0, t)
        for rel in V.NEW_FILES:
            for v in V.nfkc_views(_text(rel)):
                self.assertEqual(V.deny_hits(v, rel in V.WEB), 0, rel)

    def test_i4_bracket_sinks_and_folded_hosts(self):
        """I-4 (G3/G4): bracket-notation sinks and APIs; hosts and handles built by concatenation."""
        net = ['document["' + 'cookie"]', 'caches["' + 'open"]("v1");', 'window["' + 'open"]("x");',
               'var W = window["' + 'Worker"]; new W("x");', 'globalThis["' + 'location"] = "x";',
               'navigator["' + 'clipboard"].readText();', "document [ 'coo" + "kie' ]"]
        for t in net:
            self.assertGreater(P.count_tokens(t, V.NETWORK_TOKENS), 0, t)
        for t in ('document["' + 'write"]("x");', "document['" + "write']('x');"):
            self.assertGreater(P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE), 0, t)
        for t in ('var h = "evil" + ".com";', 'var ip = "10.1." + "2.3";', 'var e = "user@" + "ex" + ".com";'):
            self.assertEqual(V.host_hits(t), 0, t)
            self.assertGreater(V.host_hits(t, True), 0, t)
        t = 'var u = "@" + "someone";'
        self.assertEqual(V.handle_hits(t), 0)
        self.assertGreater(V.handle_hits(t, True), 0)
        for rel in sorted(V.WEB):
            text = _text(rel)
            self.assertEqual(P.count_tokens(text, V.NETWORK_TOKENS), 0, rel)
            self.assertEqual(P.count_tokens(text, V.SINK_TOKENS, P.BANNED_CASE), 0, rel)
            self.assertEqual(V.host_hits(text, True), 0, rel)
            self.assertEqual(V.handle_hits(text, True), 0, rel)

    def test_i5_money_variants_and_script(self):
        """I-5 (G6): lowercase codes, trailing RM, spaced amounts, entities, and the script outside I18N."""
        for t in ("Cost is usd 100\n", "Cost is rm 50\n", "Cost is myr 20\n", "Cost is 50 RM\n", "Cost is $ 50\n",
                  "Cost is USD  50\n", "<p>Cost is &#36;50</p>\n", "<p>Cost is &#x24;50</p>\n", "Cost 20 usd\n"):
            self.assertGreater(V.money_unlabelled(t), 0, t)
            self.assertEqual(V.money_unlabelled(t.replace("\n", " " + V.SIM + "\n")), 0, t)
        for t in ("form 2", "perform 3 steps", "2 rms", "x86", "version 1.0.0", "M7 is 4 of 6"):
            self.assertEqual(V.money_unlabelled(t), 0, t)
        js = _text("web/v55/app.js")
        self.assertEqual(V.money_unlabelled(js, True), 0)
        bad = js + 'function f(item) { return "$5' + '00 " + item.value; }\n'
        self.assertEqual(V.check_i18n_review(bad, _text("web/v55/index.html")), [])
        self.assertGreater(V.money_unlabelled(bad, True), 0)
        self.assertGreater(V.money_unlabelled('var a = "\\u0024' + '500";\n', True), 0)
        for rel in (V.PROTOCOL_REL, V.KITDOC_REL, "web/v55/index.html"):
            self.assertEqual(V.money_unlabelled(_text(rel)), 0, rel)

    def test_markup_ignorables_and_concatenated_money(self):
        """Beyond the review: markup-split and zero-width-split tokens, and money built by concatenation."""
        c1, c2 = "zzv55canary", "handle"
        for t in (c1 + "<b>" + c2 + "</b>", c1 + "**" + c2 + "**", c1 + "`" + c2 + "`",
                  '"' + c1 + "\\u200b" + c2 + '"', '"' + c1 + "\\u00ad" + c2 + '"', c1 + "&#8203;" + c2):
            self.assertGreaterEqual(V.deny_hits(t), 1, t)
            self.assertGreaterEqual(V.deny_hits("<p>" + t + "</p>", True), 1, t)
        for t in ("evil<i>" + ".co" + "m</i>", '"evil\\u200b' + '.co' + 'm"'):
            self.assertGreater(V.host_hits(t), 0, t)
        self.assertGreater(V.handle_hits('"\\u200b@' + 'someone"'), 0)
        self.assertGreater(V.money_unlabelled('var a = "$" + "5' + '00";\n', True), 0)
        self.assertGreater(V.money_unlabelled("cost $<b>5</b>0\n"), 0)
        self.assertGreater(V.money_unlabelled('"\\uff04\\uff15\\uff10"\n', True), 0)
        self.assertEqual(V.nfkc_views("a\u200bb"), ["a\u200bb", "ab"])

    def test_n1_single_table_and_bench_cli(self):
        """N-1 (G7): exactly one markdown table and no personal/payment column; bench CLI refusals."""
        kit = _text("docs/v55_outreach_kit.md")
        self.assertEqual(V.check_kit(kit), [])
        extra = kit.rstrip("\n") + "\n\n| donor_name | bank_account | card_number |\n|---|---|---|\n| a | b | c |\n"
        errs = V.check_kit(extra)
        self.assertIn("kit_tables", errs)
        self.assertIn("kit_table_forbidden_column", errs)
        self.assertIn("kit_table_forbidden_column", V.check_kit(kit.rstrip("\n") + "\n\n| email |\n"))
        self.assertIn("kit_tables", V.check_kit(kit.rstrip("\n") + "\n\n| a | b |\n| :-: | --- |\n"))
        for argv in (["bench", "x"], ["bench", "--train-csv"], ["bench", "--train-csv", ""],
                     ["bench", "--train-csv", " "], ["bench", "--csv", "x"], ["check", "bench"]):
            rc, so, se = _quiet(argv)
            self.assertEqual((rc, so, len(se.splitlines())), (2, "", 1), argv)
            self.assertTrue(se.startswith("REFUSED"), argv)


class Delta2Tests(unittest.TestCase):
    """Regression tests for the Delta-2 fixes (D1-I-1..D1-I-3) of the Delta-1 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = "zzv55canary"
    HND = "handle"
    CON = "con" + "tra"

    def _syn(self):
        syn = {"%09x" % (i * 7919) for i in range(10294)} | {"%032x" % (i * 104729) for i in range(10294)}
        return {i.upper() for i in syn}

    def test_d1_i1_bench_probes_registered(self):
        """D1-I-1 (G8): both 72 KiB probes are registered, required, and hold the review's exact inputs."""
        cases = V.bench_cases()
        uniq_sp = " ".join("%06x" % i for i in range(11000))[:73728]
        want_deny = "/" + "*x*/'\\u0061'+'b' " + uniq_sp[:73710]
        want_cased = "\\u0061" + "0" * 73728 + "\\u0062"
        self.assertEqual(cases["deny_uniq_js_multi_web"][1], want_deny)
        self.assertEqual(cases["cased_syn_two_end_esc"][1], want_cased)
        for name in ("deny_uniq_js_multi_web", "cased_syn_two_end_esc"):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertGreaterEqual(len(cases[name][1]), V.KIB72)
        syn_cased = self._syn()
        self.assertGreater(V.cased_id_hits(want_cased, syn_cased, [9, 32]), 0)
        self.assertEqual(cases["cased_syn_two_end_esc"][0](want_cased), V.cased_id_hits(want_cased, syn_cased, [9, 32]))
        self.assertEqual(V.cased_id_hits("\\u0061" + "1" * V.KIB72 + "\\u0062", syn_cased, [9, 32]), 0)
        # The delta-sliced views still find an entry anywhere in the long web input.
        self.assertEqual(V.deny_hits(want_deny, True), 0)
        for at in (20, 36000, len(want_deny) - 30):
            t = want_deny[:at] + " " + self.CAN + self.HND + " " + want_deny[at:]
            self.assertGreaterEqual(V.deny_hits(t, True), 1, at)
            t2 = want_deny[:at] + " '" + self.CAN + "'+'" + self.HND + "' " + want_deny[at:]
            self.assertGreaterEqual(V.deny_hits(t2, True), 1, at)

    def test_d1_i1_cased_site_windows_parity(self):
        """D1-I-1 (G2): decoded site windows find exactly what a full decoded scan finds (zero vs non-zero),
        with escapes at both ends, in the middle and far apart."""
        syn_cased = self._syn()
        lens = [9, 32]
        m2, pref2 = P._id_index(syn_cased, lens)

        def naive(text):
            seen, hits = set(), 0
            for v in (text, P.decoded_view(text)):
                for run in V._CASED_RUN_RE.findall(v):
                    if run not in seen:
                        seen.add(run)
                        hits += P._run_hits(run, syn_cased, lens, m2, pref2)
            return hits

        ids = sorted(syn_cased)[:6]
        fmts = ("\\u%04x", "&#%d;", "\\x%02x", "&#x%x;")
        texts = []
        for n, ident in enumerate(ids):
            for k in (0, 1, len(ident) // 2, len(ident) - 1):
                esc = "".join(fmts[(n + j) % 4] % ord(c) for j, c in enumerate(ident[k:]))
                for pad in (0, 3, 70, 400):
                    z = "1" * pad
                    texts.append("\\u0061" + z + ident[:k] + esc + z + "\\u0062")
                    texts.append("&amp;" + z + esc + "q" + z + "&#65;")
        texts.append("\\u0061" + "1" * 5000 + "\\u0062")
        texts.append("&#x5c;u0041" + "1" * 300)
        for t in texts:
            self.assertEqual(V.cased_id_hits(t, syn_cased, lens) > 0, naive(t) > 0, t[:60])
        self.assertGreater(sum(1 for t in texts if naive(t) > 0), 50)
        windows = V._site_windows("a\\u0062" + "x" * 1000 + "&amp;" + "y" * 10, 31)
        self.assertEqual(len(windows), 2)

    def test_d1_i2_nul_stripping(self):
        """D1-I-2 (G3/G5/G6): a decoded NUL (&#0; or \\u0000) never splits a token, host, handle or amount."""
        nul = "&#" + "0;"
        self.assertGreaterEqual(V.deny_hits(self.CAN + nul + self.HND), 1)
        self.assertGreaterEqual(V.deny_hits(self.CAN + "\\u" + "0000" + self.HND), 1)
        self.assertGreaterEqual(V.host_hits("evil" + nul + ".c" + "om"), 1)
        self.assertGreaterEqual(V.handle_hits("@" + nul + "someone"), 1)
        self.assertGreaterEqual(V.money_unlabelled("<p>Cost is $" + nul + "50</p>\n"), 1)
        self.assertEqual(V._clean("a\x00b"), "ab")
        self.assertEqual(V.nfkc_views("a\x00b"), ["a\x00b", "ab"])

    def test_d1_i2_composed_plain_views(self):
        """D1-I-2: decode, ignorable-strip and markup-strip compose (entities, U+200B raw and escaped)."""
        zw_raw, zw_esc = "\u200b", "\\u" + "200b"
        for web in (False, True):
            self.assertGreaterEqual(V.deny_hits(self.CAN + "<b>&#x" + "68;andle</b>", web), 1, web)
            self.assertGreaterEqual(V.deny_hits(self.CAN + "<b>" + zw_raw + self.HND + "</b>", web), 1, web)
            self.assertGreaterEqual(V.deny_hits(self.CAN + "<b>" + zw_esc + self.HND + "</b>", web), 1, web)
        self.assertGreaterEqual(V.host_hits("evil<b>&#" + "46;com</b>"), 1)
        self.assertGreaterEqual(V.handle_hits("<b>@</b>" + zw_raw + "someone"), 1)
        self.assertGreaterEqual(V.handle_hits("<b>@</b>" + zw_esc + "someone"), 1)
        self.assertGreaterEqual(V.money_unlabelled("<p>Cost is &#" + "36;<b>50</b></p>\n"), 1)
        self.assertGreaterEqual(V.money_unlabelled("<p>Cost is $<b>&#" + "53;0</b></p>\n"), 1)
        for t in ("<p>Cost is &#" + "36;<b>50</b> [simulated]</p>\n", "<b>a</b>" + zw_raw + "b"):
            self.assertEqual(V.money_unlabelled(t), 0, t)
        self.assertEqual(V.handle_hits("a<b>@</b>" + zw_raw + "b"), 0)

    def test_d1_i2_js_money_fold(self):
        """D1-I-2 (G6): JS comments stripped and literals folded with their inner spaces kept."""
        for t in ('var a = "cost USD " + "5' + '00";\n', 'var a = "price " + "5' + '0" + " RM only";\n',
                  'var a = "paid rm " + "5' + '0";\n', 'var a = "$" /' + '*c*/ + "5' + '00";\n',
                  'var a = "$" + "  5' + '00";\n', 'var a = "$" + /' + '*c*/ "5' + '00";\n'):
            self.assertGreaterEqual(V.money_unlabelled(t, True), 1, t)
            self.assertEqual(V.money_unlabelled(t.replace(";\n", ' + " ' + V.SIM + '";\n'), True), 0, t)
            # A label that only sits in a comment does not count once comments are stripped.
            self.assertGreaterEqual(V.money_unlabelled(t.replace(";\n", "; /" + "/ " + V.SIM + "\n"), True), 1, t)
        self.assertEqual(V.money_unlabelled(_text("web/v55/app.js"), True), 0)
        for t in ('var a = "M7 " + "is 4 of 6";\n', 'var a = "x" + "y";\n', 'var a = "form " + "2";\n'):
            self.assertEqual(V.money_unlabelled(t, True), 0, t)

    def test_d1_i3_bracket_sinks_any_receiver(self):
        """D1-I-3 (G3/G4): quoted and backtick bracket keys on any receiver or alias; clean bundle stays 0."""
        q, bq = '"', "`"
        pocs = ["document[" + bq + "wri" + "te" + bq + ']("x");', "document[" + bq + "coo" + "kie" + bq + "];",
                "window[" + bq + "loca" + "tion" + bq + "];"]
        for recv in ("self", "top", "parent", "frames"):
            pocs.append(recv + "[" + q + "op" + "en" + q + ']("x");')
        pocs += ["var d = document; d[" + q + "wri" + "te" + q + ']("x");',
                 "var d = document; d[" + q + "coo" + "kie" + q + "];",
                 "var w = window; w[" + q + "op" + "en" + q + ']("x");',
                 "document[" + q + "dom" + "ain" + q + '] = "x";',
                 "window[" + q + "setTime" + "out" + q + ']("x", 0);',
                 "window[" + q + "setInter" + "val" + q + "](fn, 0);"]
        self.assertEqual(len(pocs), 13)
        for t in pocs:
            for t2 in (t, t.replace('"', "'"), t.replace('["', "[ `").replace('"]', "` ]")):
                n = P.count_tokens(t2, V.NETWORK_TOKENS) + P.count_tokens(t2, V.SINK_TOKENS, P.BANNED_CASE)
                self.assertGreaterEqual(n, 1, t2)
        for rel in sorted(V.WEB):
            text = _text(rel)
            self.assertEqual(P.count_tokens(text, V.NETWORK_TOKENS), 0, rel)
            self.assertEqual(P.count_tokens(text, V.SINK_TOKENS, P.BANNED_CASE), 0, rel)
        for t in ('a["opened"]', "x.reopen(1)", 'k["domains"]', "write(1)"):
            n = P.count_tokens(t, V.NETWORK_TOKENS) + P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE)
            self.assertEqual(n, 0, t)

    def test_d1_i3_right_boundary_entry_at_separators(self):
        """D1-I-3 (G5): the right-boundary entry ends at "-", "_" or "." inside a compound; the 8 English
        superstrings stay clean (raw and web views)."""
        c = self.CON
        pos = ["my" + c + "-profile", "x-my" + c + "-profile", ("my" + c + "_profile").upper(), "my" + c + "_work",
               "my" + c + ".i" + "o", "my" + c[0].upper() + c[1:] + "_work"]
        for t in pos:
            self.assertGreaterEqual(V.deny_hits(t), 1, t)
            self.assertGreaterEqual(V.deny_hits(t, True), 1, t)
            self.assertGreaterEqual(V.deny_hits("<p>" + t + "</p>", True), 1, t)
        for t in ("my" + c + " profile", "my" + c + "\nprofile", "'my" + c + "' + 'x'"):
            self.assertGreaterEqual(V.deny_hits(t), 1, t)
            self.assertGreaterEqual(V.deny_hits(t, True), 1, t)
        neg = ["contrast", "contrast_label", "contrastive", "contrary", "contradiction", "subcontract", "high-contrast",
               "CONTRAST"]
        self.assertEqual(len(neg), 8)
        for t in neg:
            self.assertEqual(V.deny_hits(t), 0, t)
            self.assertEqual(V.deny_hits(t, True), 0, t)
            self.assertEqual(V.deny_hits("a " + t + " b", True), 0, t)
        for rel in V.NEW_FILES:
            for v in V.nfkc_views(_text(rel)):
                self.assertEqual(V.deny_hits(v, rel in V.WEB), 0, rel)
                self.assertEqual(V.host_hits(v, rel in V.WEB), 0, rel)
                self.assertEqual(V.handle_hits(v, rel in V.WEB), 0, rel)


class Delta3Tests(unittest.TestCase):
    """Regression tests for the Delta-3 fixes (D2-I-1..D2-I-3) of the Delta-2 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = "zzv55canary"
    HND = "handle"
    CON = "con" + "tra"
    NEG = ("contrast", "contrast_label", "contrastive", "contrary", "contradiction", "subcontract", "high-contrast",
           "CONTRAST")

    def test_d2_i1_bench_probes_registered(self):
        """D2-I-1 (G8): H4, H5, H10 and H11 of the review are registered, required, >= 72 KiB and byte-exact;
        the delta-sliced views still find an entry injected anywhere in them."""
        k = V.KIB72
        uniq_sep = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))[:k]
        uniq_comma = ",".join("%06x" % i for i in range(11000))[:k]
        op, cl = "/" + "*x*/'\\u0061'+'b'", "'c'+'\\u0064'/" + "*y*/"
        want = {
            "deny_sep_one_end_web": op + " " + uniq_sep[:73700],
            "deny_comma_two_end_web": op + "," + uniq_comma[:73690] + "," + cl,
            "deny_markup_two_end_web": "<b>" + op + " " + uniq_comma[:73680] + " " + cl + "</b>",
            "money_js_comment_cat": (("/" + '*c*/"a " + "b " ') * 4500)[:k],
        }
        cases = V.bench_cases()
        for name, arg in sorted(want.items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertGreaterEqual(len(arg), k - 16, name)
            self.assertEqual(cases[name][0](arg), 0, name)
        for name in ("deny_sep_one_end_web", "deny_comma_two_end_web", "deny_markup_two_end_web"):
            arg = want[name]
            for at in (40, len(arg) // 3, len(arg) // 2, len(arg) - 40):
                for ins in (" " + self.CAN + self.HND + " ", " '" + self.CAN + "'+'" + self.HND + "' ",
                            " my" + self.CON + "-x ", " '" + self.CON[:3] + "' + '" + self.CON[3:] + "' + ' ' + 'x' "):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))
        arg = want["money_js_comment_cat"]
        for at in (5, len(arg) // 2, len(arg) - 30):
            self.assertGreaterEqual(V.money_unlabelled(arg[:at] + '\n"$" + "5' + '0";\n' + arg[at:], True), 1, at)

    def test_d2_i1_sub_hits_matches_brute_force(self):
        """D2-I-1: the strided/record window passes of _sub_hits find exactly what a brute-force scan of every
        window of every span finds (whole entries, right boundary at span end, digit and camelCase hump)."""
        def naive(spans):
            found = set()
            for sp in spans:
                low = sp.lower().encode("ascii")
                for (size, crc), sha in V._SUB_FULL.items():
                    for p in range(len(low) - size + 1):
                        w = low[p:p + size]
                        if zlib.crc32(w) != crc or hashlib.sha256(w).hexdigest()[:32] != sha:
                            continue
                        if (size, crc) in V._SUB_RB:
                            e = p + size
                            nxt = sp[e] if e < len(sp) else "\x00"
                            if nxt.isalpha() and not (sp[e - 1].islower() and nxt.isupper()):
                                continue
                        found.add(w)
            return found

        rnd = random.Random(631)
        ins = (self.CAN + self.HND, self.CON, self.CON.capitalize() + "Q", self.CON + "q", self.CON + "7",
               (self.CAN + self.HND).upper())
        hits = 0
        for _ in range(400):
            spans = set()
            for _ in range(rnd.randint(1, 10)):
                s = "".join(rnd.choice("abzAZ019") for _ in range(rnd.choice((0, 3, 6, 7, 12, 23, 24, 25, 61))))
                if rnd.random() < 0.6:
                    p = rnd.randint(0, len(s))
                    s = s[:p] + rnd.choice(ins) + s[p:]
                if len(s) >= 6:
                    spans.add(s)
            spans = sorted(spans)
            got = V._sub_hits(spans)
            self.assertEqual(got, naive(spans), spans)
            hits += bool(got)
        self.assertGreater(hits, 100)

    def test_d2_i1_delta_regions_cover_every_new_compound(self):
        """D2-I-1: with edits at both ends and in the middle, every compound a view adds to its base view is
        read by _delta_compounds (the anchored multi-range diff)."""
        rnd = random.Random(1631)
        seps = (" ", ",", "-", ".", "_", "'", "+", "*", "/", "<", ">", "\n")
        edits = ("\\u0061", "<b>", "</b>", "*", "'+'", " ", "x", "", "&#97;", "-", ".")
        for trial in range(60):
            toks = ["%x" % rnd.randrange(1 << 24) for _ in range(rnd.choice((300, 1500, 3000)))]
            base = "".join(t + rnd.choice(seps) for t in toks)
            v = base
            for _ in range(rnd.randint(1, 6)):
                p = rnd.randrange(len(v) + 1)
                q = min(len(v), p + rnd.randint(0, 6))
                v = v[:p] + rnd.choice(edits) + v[q:]
            want = V._compounds(v) - V._compounds(base)
            self.assertLessEqual(want, V._delta_compounds(base, v), trial)
        self.assertEqual(V._delta_compounds("ab cd", "ab cd"), set())

    def test_d2_i1_strip_markup_equals_regex(self):
        """D2-I-1: the faster _strip_markup (tag pass, then C-level emphasis delete) equals _MARKUP_RE.sub."""
        rnd = random.Random(2631)
        for _ in range(3000):
            t = "".join(rnd.choice("<>ab*`~\n /") for _ in range(rnd.randint(0, 300)))
            self.assertEqual(V._strip_markup(t), V._MARKUP_RE.sub("", t), repr(t))
        long_tag = "<" + "a" * 300 + "*>"
        self.assertEqual(V._strip_markup(long_tag), V._MARKUP_RE.sub("", long_tag))

    def test_d2_i2_space_literal_fold(self):
        """D2-I-2 (G5): a space literal in a JS concatenation keeps the right boundary; the 8 English controls
        stay 0 in the same shape."""
        c = self.CON
        for pre in ("", "my"):
            t = "var s = '" + pre + c[:3] + "' + '" + c[3:] + "' + ' ' + 'foo';"
            self.assertGreaterEqual(V.deny_hits(t, True), 1, t)
            self.assertGreaterEqual(V.deny_hits(t.replace("'", '"'), True), 1, t)
            self.assertGreaterEqual(V.deny_hits(t.replace(" + ' '", " /" + "*c*/ + ' '"), True), 1, t)
        self.assertEqual(len(self.NEG), 8)
        for n in self.NEG:
            for t in ("var s = 'a' + ' ' + '" + n + "' + ' ' + 'b';", "var s = '" + n + "' + ' ' + 'foo';",
                      "var s = '" + n[:3] + "' + '" + n[3:] + "' + ' ' + 'b';"):
                self.assertEqual(V.deny_hits(t, True), 0, t)
                self.assertEqual(V.deny_hits(t), 0, t)

    def test_d2_i2_fold_composes_with_clean_and_markup(self):
        """D2-I-2 (G3/G5/G6): JS concatenation composed with ignorables (raw and entity), full-width forms and
        tags, in deny_hits, handle_hits, host_hits and money_unlabelled; labelled amounts stay 0."""
        zw, ent = "\u200b", "&#" + "8203;"
        can = self.CAN
        for x in (zw + self.HND, ent + self.HND, "\uff48" + self.HND[1:], "<b>" + self.HND + "</b>"):
            t = 'var s = "' + can + '" + "' + x + '";'
            self.assertGreaterEqual(V.deny_hits(t, True), 1, t)
        self.assertGreaterEqual(V.handle_hits('var u = "@" + "' + zw + 'someone";', True), 1)
        self.assertGreaterEqual(V.handle_hits('var u = "@" + "<b>someone</b>";', True), 1)
        self.assertGreaterEqual(V.host_hits('var h = "evil" + "\uff0ec' + 'om";', True), 1)
        self.assertGreaterEqual(V.host_hits('var h = "evil" + "<b>.c' + 'om</b>";', True), 1)
        money = ['var a = "$" + "' + ent + '5' + '00";\n', 'var a = "cost USD " + "' + ent + '5' + '00";\n',
                 'var a = "\uff04" + "5' + '00";\n', 'var a = "cost \uff35\uff33\uff24 " + "5' + '00";\n',
                 'var a = "$" + "<b>5' + '00</b>";\n']
        for t in money:
            self.assertGreaterEqual(V.money_unlabelled(t, True), 1, t)
            self.assertEqual(V.money_unlabelled(t.replace(";\n", ' + " ' + V.SIM + '";\n'), True), 0, t)
        self.assertEqual(V.money_unlabelled('var a = "M7 " + "is 4 of 6";\n', True), 0)
        self.assertEqual(V.handle_hits('var u = "a" + "' + zw + 'b";', True), 0)

    def test_d2_i3_bracket_keys_writeln_navigator_caches(self):
        """D2-I-3 (G3/G4): writeln, navigator and caches bracket keys on any receiver; clean bundle stays 0."""
        q, bq = '"', "`"
        wl, nv, ch = "writ" + "eln", "navi" + "gator", "cach" + "es"
        pocs = ["var d = document; d[" + q + wl + q + ']("x");', "document[" + bq + wl + bq + ']("x");',
                "window[" + q + nv + q + "].clipboard.readText();", "self[" + bq + nv + bq + "].storage.estimate();",
                "window[" + q + ch + q + "].match(r);"]
        for t in pocs:
            for t2 in (t, t.replace('"', "'")):
                n = P.count_tokens(t2, V.NETWORK_TOKENS) + P.count_tokens(t2, V.SINK_TOKENS, P.BANNED_CASE)
                self.assertGreaterEqual(n, 1, t2)
        keys = V._bracket_keys(wl, nv, ch)
        self.assertTrue(set(keys) <= set(V.NETWORK_TOKENS) | set(V.SINK_TOKENS))
        for rel in sorted(V.WEB):
            self.assertEqual(P.count_tokens(_text(rel), keys), 0, rel)


CMT = "/" + "*"


def _splice_n(s, ins, n):
    """s with ins at n evenly spaced cut points (independent of v55_verify._splice)."""
    out, last = [], 0
    for k in range(1, n + 1):
        cut = len(s) * k // (n + 1)
        out += [s[last:cut], ins]
        last = cut
    return "".join(out) + s[last:]


def _web_total(t):
    """Sum of the 10 web scanners of check on t read as web/v55/app.js."""
    return (P.count_external_urls(t, True) + V.host_hits(t, True) + P.count_tokens(t, V.NETWORK_TOKENS)
            + P.count_banned(t) + P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE) + P.count_privacy(t, True)
            + V.phone_hits(t) + V.handle_hits(t, True) + V.deny_hits(t, True) + V.money_unlabelled(t, True))


class Delta4Tests(unittest.TestCase):
    """Regression tests for the Delta-4 fixes (D3-I-1..D3-I-3) of the Delta-3 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = "zzv55canary"
    HND = "handle"
    CON = "con" + "tra"

    NEG = Delta3Tests.NEG

    def _probes(self):
        k = V.KIB72
        uniq_sep = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))[:k]
        uniq_comma = ",".join("%06x" % i for i in range(11000))[:k]
        op, cl = CMT + "x*/'\\u0061'+'b'", "'c'+'\\u0064'" + CMT[0] + "*y*/"
        mk, sp = "<i>" + CMT + "m*/</i>", " " + CMT + "m*/ "
        return {
            "F2_mid_markup_web": "<b>" + op + " " + _splice_n(uniq_comma[:73668], mk, 1) + " " + cl + "</b>",
            "F3_mid_sep_web": op + " " + _splice_n(uniq_sep[:73680], sp, 1) + " " + cl,
            "F6_17edit_markup_web": "<b>" + op + " " + _splice_n(uniq_comma[:73668], mk, 17) + " " + cl + "</b>",
            "F7_17edit_sep_web": op + " " + _splice_n(uniq_sep[:73680], sp, 17) + " " + cl,
        }

    def test_d3_i1_bench_probes_registered(self):
        """D3-I-1 (G8): F2, F3, F6 and F7 of the review are registered, required, >= 72 KiB and byte-exact, read
        0 and stay under 25 ms (best of 3, GC on); an entry injected next to any edit is still found."""
        cases = V.bench_cases()
        for name, arg in sorted(self._probes().items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertGreaterEqual(len(arg), V.KIB72 - 16, name)
            self.assertEqual(cases[name][0](arg), 0, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
            mid = len(arg) // 2
            for at in (40, len(arg) // 18, mid - 3, mid, mid + 9, len(arg) - 40):
                for ins in (" " + self.CAN + self.HND + " ", " '" + self.CAN + "'+'" + self.HND + "' ",
                            " my" + self.CON + "-x ", "-" + self.CON + "-", CMT + "q*/" + self.CAN + self.HND):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))
        for name in ("handle_lit_comment_tag_web", "money_annexb_comments"):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertGreaterEqual(len(cases[name][1]), V.KIB72 - 16, name)

    def test_d3_i1_anchor_fallback_keeps_regions_small(self):
        """D3-I-1: an edit at the midpoint (and edits on the midpoint/quarter lattice) no longer turn a whole
        view into one delta range: every secondary view of F2..F7 differs from its base in < 4 KiB of ranges."""
        m = P
        for name, arg in sorted(self._probes().items()):
            dec = m.decoded_view(arg)
            for v in (V._strip_markup(arg), m.strip_comments_naive(arg), V._JS_CAT_RE.sub("", arg)):
                got = sum(b - a for a, b in V._delta_regions(arg, v))
                self.assertLess(got, 4096, (name, got))
            c0 = m._squeeze(arg)
            for v in V._deep_views(arg, dec)[1:]:
                if v.isascii():
                    got = sum(b - a for a, b in V._delta_regions(c0, v))
                    self.assertLess(got, 8192, (name, got))

    def test_d3_i1_delta_equals_full_scan(self):
        """D3-I-1: the delta/clip/chained-base deny_hits equals a full compound scan of every view (no delta at
        all) on long separated, comma and glued texts with scattered comment, tag, fold and entry edits."""
        rnd = random.Random(4631)
        c = self.CAN + self.HND
        pieces = (c, "zzv55-canary-" + self.HND, "zzv55" + CMT + "m*/canary" + self.HND, self.CON,
                  "my" + self.CON + "-x", self.CON + "Q", self.CON + "7", "sub" + self.CON + "ct", "con", "tra",
                  CMT + "m*/", "<i>", "</i>", "'+'", " ", "-", "--", ".", "_", "\\u0061", "&#97;", "\n", "x")
        fills = (lambda n: " ".join("%06x-%06x" % (i, i + 1) for i in range(n // 13 + 1))[:n],
                 lambda n: ",".join("%06x" % i for i in range(n // 7 + 1))[:n],
                 lambda n: "-".join("%05x" % i for i in range(n // 6 + 1))[:n],
                 lambda n: "".join("%06x" % i for i in range(n // 6 + 1))[:n])
        full = lambda base, v, skip=None, regions=None: V._compounds(v)  # noqa: E731
        hits = 0
        for trial in range(120):
            s = rnd.choice(fills)(rnd.choice((3000, 9000, 20000)))
            for _ in range(rnd.randint(1, 20)):
                k = rnd.randrange(len(s) + 1)
                s = s[:k] + "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 3))) + s[k:]
            for web in (False, True):
                got = V.deny_hits(s, web)
                with _patched(V, _delta_compounds=full):
                    want = V.deny_hits(s, web)
                self.assertEqual(got, want, (trial, web))
                hits += got > 0
        self.assertGreater(hits, 60)

    def test_d3_i1_match_len_and_case_views_replica(self):
        """D3-I-1: _match_len (galloping + XOR locator) equals a character loop, on any code points and
        offsets; _case_views (one shared JS scan) returns exactly the v54 case_views."""
        rnd = random.Random(5631)
        for _ in range(4000):
            x = "".join(rnd.choice("ab\u00e9\U0001f600") for _ in range(rnd.choice((3, 70, 300, 2500))))
            y = list(rnd.choice(("", "XY")) + x)
            off = len(y) - len(x)
            for _ in range(rnd.randint(0, 3)):
                y[rnd.randrange(len(y))] = rnd.choice("abc\u00e9")
            y = "".join(y)
            step = rnd.choice((1, -1))
            i = rnd.randrange(len(x)) if step > 0 else rnd.randint(1, len(x))
            n = rnd.randint(0, len(x) - i if step > 0 else i)
            k = 0
            while k < n and (x[i + k] == y[i + off + k] if step > 0 else x[i - k - 1] == y[i + off - k - 1]):
                k += 1
            self.assertEqual(V._match_len(x, i, y, i + off, n, step), k)
        al = ("/", "*", '"', "'", "`", "+", " ", "\n", "\\", "u", "0", "{", "}", "<", "!", "-", ">", "a", "(", ")",
              "&#97;", "\\u0061", "\\u{61}", "\u00e9", SL2, CMT, "*/", "<" + "!--", "--" + ">", "=", "return")
        for _ in range(6000):
            t = "".join(rnd.choice(al) for _ in range(rnd.randint(0, 40)))
            d = P.decoded_view(t)
            self.assertEqual(V._case_views(P, t, d, {}), list(P.case_views(t, d, True)), repr(t))

    def test_d3_i2_literal_comment_and_annex_b(self):
        """D3-I-2 (G3/G5/G6): a string literal holding a comment opener followed by a real comment, a comment
        opener in an earlier literal, Annex-B HTML-like comments and tags after the comment no longer hide a
        token from the 10 web scanners; the 8 English controls stay 0 in the same shapes and a label kept
        inside the string after two slashes still labels the amount."""
        co, at = CMT, "@"
        lit = ('"a ' + SL2 + ' "', '"a ' + co + ' "')
        pocs = []
        for a in lit:
            pocs += ["const s = " + a + ' + "con" ' + co + 'c*/ + "tra" + " " + "foo";',
                     "const s = " + a + ' + "mycon" ' + co + 'c*/ + "tra" + " " + "foo";',
                     "const s = " + a + ' + "' + self.CAN + '" ' + co + 'c*/ + "<b>' + self.HND + '</b>";',
                     "const s = " + a + ' + "' + at + '" ' + co + 'c*/ + "<b>some' + 'one</b>";',
                     "const s = " + a + ' + "evil" ' + co + 'c*/ + "<b>.co' + 'm</b>";']
        pocs += ['const a = "x ' + co + ' ";\nconst s = "con" ' + co + 'c*/ + "tra" + " " + "foo";',
                 'var a = "$' + '500"; <' + '!-- [simulated]\n',
                 'const s = "con" <' + '!-- c\n + "tra" + " " + "foo";',
                 'var s = "con"\n--' + '> c\n+ "tra" + " " + "foo";']
        self.assertEqual(len(pocs), 14)
        for t in pocs:
            self.assertGreaterEqual(_web_total(t), 1, t)
        self.assertEqual(len(self.NEG), 8)
        for n in self.NEG:
            for a in lit:
                for t in ("const s = " + a + ' + "' + n[:3] + '" ' + co + 'c*/ + "' + n[3:] + '" + " " + "foo";',
                          "const s = " + a + ' + "' + n + '" ' + co + 'c*/ + "<b>x</b>";',
                          'const s = "' + n[:3] + '" <' + '!-- c\n + "' + n[3:] + '" + " " + "foo";'):
                    self.assertEqual(_web_total(t), 0, t)
        self.assertEqual(V.money_unlabelled('var a = "$' + '5 ' + SL2 + ' [simulated]";\n', True), 0)
        for rel in sorted(V.WEB):
            self.assertEqual(_web_total(_text(rel)), 0, rel)

    def test_d3_i3_aliased_dot_sinks_and_reflect(self):
        """D3-I-3 (G3/G4): aliased dot-notation sinks (d.write, d.writeln, d.cookie, d.domain), the window
        aliases of open and location, self["document"].write and the Reflect API are found; the clean bundle
        stays 0 for every new token."""
        q = '"'
        wr, wl, ck, dm = "wri" + "te", "writ" + "eln", "coo" + "kie", "dom" + "ain"
        op, lc, doc, win = "op" + "en", "loca" + "tion", "docu" + "ment", "win" + "dow"
        rf = "Ref" + "lect"
        pocs = ["var d = " + doc + "; d." + wr + '("x");', "var d = " + doc + "; d." + wl + '("x");',
                "self[" + q + doc + q + "]." + wr + '("x");', "var d = " + doc + "; var c = d." + ck + ";",
                "var d = " + doc + "; d." + dm + ' = "x";']
        pocs += ["var f = " + w + "." + op + '; f("x");' for w in ("self", "top", "parent", "frames")]
        pocs += ["var l = " + w + "." + lc + '; l.href = "x";' for w in (win, "self", doc, "top")]
        for key in (wr, wl, ck, dm, op, "navi" + "gator", "cach" + "es", "set" + "Timeout", "set" + "Interval"):
            pocs.append(rf + ".get(" + win + ", " + q + key + q + ");")
        pocs.append(rf + ".set(" + doc + ", " + q + dm + q + ', "x");')
        for t in pocs:
            n = P.count_tokens(t, V.NETWORK_TOKENS) + P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE)
            self.assertGreaterEqual(n, 1, t)
        new = (".coo" + "kie", ".dom" + "ain", ".loca" + "tion", "self." + op, "top." + op, "parent." + op,
               "frames." + op, "ref" + "lect", ".wri" + "te", ".writ" + "eln") + V._bracket_keys(
                   "docu" + "ment", "win" + "dow", "ref" + "lect")
        self.assertTrue(set(new) <= set(V.NETWORK_TOKENS) | set(V.SINK_TOKENS))
        for rel in sorted(V.WEB):
            self.assertEqual(P.count_tokens(_text(rel), new), 0, rel)


def _probe5_n(s, ins):
    """s with ins at the 5 probe points of the first delta split (independent of v55_verify._probe5)."""
    n, m, a = len(s), len(s) // 2, 2 * 64
    out, last = [], 0
    for cut in sorted((m - a, n // 4, m, m + a, 3 * n // 4)):
        out += [s[last:cut], ins]
        last = cut
    return "".join(out) + s[last:]


class Delta5Tests(unittest.TestCase):
    """Regression tests for the Delta-5 fixes (D4-I-1..D4-I-3) of the Delta-4 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = Delta4Tests.CAN
    HND = Delta4Tests.HND
    CON = Delta4Tests.CON
    NEG = Delta3Tests.NEG

    def _probes(self):
        k = V.KIB72
        uniq_sep = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))[:k]
        uniq_dbl = "--".join("%06x" % i for i in range(11000))[:k]
        op, cl = CMT + "x*/'\\u0061'+'b'", "'c'+'\\u0064'" + CMT[0] + "*y*/"
        mk, sp = "<i>" + CMT + "m*/</i>", " " + CMT + "m*/ "
        return {
            "Q1_5probe_markup_sep": "<b>" + op + " " + _probe5_n(uniq_sep[:73680], mk) + " " + cl + "</b>",
            "Q2_5probe_dblsep_markup": "<b>" + op + " " + _probe5_n(uniq_dbl[:73680], mk) + " " + cl + "</b>",
            "Q4_mid_dblsep_markup": "<b>" + op + " " + _splice_n(uniq_dbl[:73660], mk, 1) + " " + cl + "</b>",
            "Q5_33edit_dblsep_markup": "<b>" + op + " " + _splice_n(uniq_dbl[:73400], mk, 33) + " " + cl + "</b>",
            "P2_shift1200_mid_sep": op + " " + CMT + "z" * 1200 + "*/ " + _splice_n(uniq_sep[:72480], sp, 1) + " "
            + cl,
        }

    def test_d4_i1_bench_probes_registered(self):
        """D4-I-1 (G8): Q1, Q2, Q4, Q5 and P2 of the review are registered, required, >= 72 KiB and byte-exact,
        read 0 and stay under 25 ms (best of 3, GC on); an entry injected next to an edit is still found."""
        cases = V.bench_cases()
        for name, arg in sorted(self._probes().items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertGreaterEqual(len(arg), V.KIB72 - 16, name)
            self.assertEqual(cases[name][0](arg), 0, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
            mid = len(arg) // 2
            for at in (40, len(arg) // 4, mid - 128, mid, mid + 130, len(arg) - 40):
                for ins in (" " + self.CAN + self.HND + " ", "--" + self.CAN + self.HND + "--",
                            " my" + self.CON + "-x ", "-" + self.CON + "-", CMT + "q*/" + self.CAN + self.HND):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))
        for name in ("deny_js_multiline_cat_web", "money_js_multiline_cat"):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertGreaterEqual(len(cases[name][1]), V.KIB72 - 16, name)

    def test_d4_i1_sub_run_bounds(self):
        """D4-I-1: two adjacent separators end a sub-run (the compounds of a run are those of its sub-runs);
        the delta pieces of the double-separator probes stay small, and a probe lattice that defeats every probe
        of the first split no longer keeps the whole view as one range."""
        w = "ab cd--ef-gh__ij".translate(V._SEP_TBL)
        self.assertEqual(V._run_bounds(w, 8, 9), (7, 12))
        self.assertEqual(V._run_bounds(w, 3, 4), (3, 5))
        self.assertEqual(V._left_bound(w, 0, 16), 14)
        self.assertEqual(V._right_bound(w, 7, 16), 12)
        rnd = random.Random(7631)
        for _ in range(3000):
            s = "".join(rnd.choice("ab1-_. ") for _ in range(rnd.randint(0, 40)))
            parts = s.translate(V._SEP_TBL).replace("--", "- ").split(" ")
            got, pos = set(), 0
            for p in parts:
                got |= set(V._CCOMP_RE.findall(s[pos:pos + len(p)]))
                pos += len(p) + 1
            self.assertEqual(got, set(V._CCOMP_RE.findall(s)), repr(s))
        for name, arg in sorted(self._probes().items()):
            c0 = P._squeeze(arg)
            for v in V._deep_views(arg, P.decoded_view(arg))[1:]:
                if v.isascii():
                    got = sum(b - a for a, b in V._delta_regions(c0, v))
                    self.assertLess(got, 8192, (name, got))

    def test_d4_i1_delta_equals_full_scan(self):
        """D4-I-1: the delta/sub-run/chained-skip deny_hits equals a full compound scan of every view (no delta
        at all) on long double-separator, mixed-separator and separated texts with edits on the probe lattice,
        many scattered edits and long leading comments."""
        rnd = random.Random(5632)
        c = self.CAN + self.HND
        pieces = (c, "--" + c + "--", "zzv55" + CMT + "m*/canary" + self.HND, self.CON, "my" + self.CON + "-x",
                  self.CON + "Q", "sub" + self.CON + "ct", "con", "tra", CMT + "m*/", "<i>", "</i>", "'+'",
                  "' +\n        '", " ", "-", "--", "-.", "__", ".", "\\u0061", "&#97;", "\n", "x")
        fills = (lambda n: "--".join("%06x" % i for i in range(n // 8 + 1))[:n],
                 lambda n: "-.".join("%05x" % i for i in range(n // 7 + 1))[:n],
                 lambda n: " ".join("%06x-%06x" % (i, i + 1) for i in range(n // 13 + 1))[:n],
                 lambda n: "-".join("%05x" % i for i in range(n // 6 + 1))[:n])
        full = lambda base, v, skip=None, regions=None: V._compounds(v)  # noqa: E731
        hits = 0
        for trial in range(90):
            s = rnd.choice(fills)(rnd.choice((3000, 9000, 20000)))
            mode = trial % 3
            if mode == 0:
                s = _probe5_n(s, rnd.choice(pieces))
            for _ in range(rnd.choice((1, 5, 33)) if mode else 2):
                k = rnd.randrange(len(s) + 1)
                s = s[:k] + "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 3))) + s[k:]
            if mode == 2:
                s = CMT + "z" * 1200 + "*/ " + s
            for web in (False, True):
                got = V.deny_hits(s, web)
                with _patched(V, _delta_compounds=full):
                    want = V.deny_hits(s, web)
                self.assertEqual(got, want, (trial, web))
                hits += got > 0
        self.assertGreater(hits, 40)

    def test_d4_i2_indented_multiline_concat(self):
        """D4-I-2 (G5/G6): an indented multiline concatenation (line break and 8 spaces, blank lines, "+" on the
        next line, a comment before the "+") no longer hides a token or an amount from the 10 web scanners; the
        8 English controls stay 0 in the same shapes, a label in the joined literal still labels the amount, and
        the clean bundle stays 0."""
        ind = "\n" + " " * 8
        pocs = ['const s = "con" +' + ind + '"tra" + " " + "foo";',
                'const s = "mycon" +' + ind + '"tra" + " " + "foo";',
                'const s = "con" ' + CMT + 'c*/ +' + ind + '"tra" + " " + "foo";',
                'const s = "con"' + ind + '+ "tra" + " " + "foo";', 'var s = "cost USD " +' + ind + '"500";\n',
                'var s = "$" +' + ind + '"500";\n', 'var s = "$" ' + CMT + 'c*/ +' + ind + '"500";\n',
                'var s = "$"' + "\n" * 9 + '+ "500";\n', 'var s = "$"' + ind + '+ "500";\n']
        pocs += ['const s = "' + self.CAN + '" +' + ind + '"' + self.HND + '";', "var s = '$' +\t\r\n'500';\n",
                 'var s = "$" +' + "\n" * 20 + " " * 40 + '"500";\n']
        for t in pocs:
            self.assertGreaterEqual(_web_total(t), 1, t)
        self.assertEqual(len(self.NEG), 8)
        for n in self.NEG:
            for t in ('const s = "' + n[:3] + '" +' + ind + '"' + n[3:] + '" + " " + "foo";',
                      'const s = "' + n[:3] + '"' + "\n" * 9 + '+ "' + n[3:] + '";'):
                self.assertEqual(_web_total(t), 0, t)
        self.assertEqual(V.money_unlabelled('var a = "$" +' + ind + '"5 [simulated]";\n', True), 0)
        for rel in sorted(V.WEB):
            self.assertEqual(_web_total(_text(rel)), 0, rel)

    def test_d4_i2_money_views_superset_of_parent(self):
        """D4-I-2: money_unlabelled still reads the earlier narrow fold, so a label that the wide fold joins
        from a later line onto an amount line never hides an amount; the wide fold stays linear."""
        t = 'var a = "$" +\n "5"' + "\n" * 9 + '+ "[simulated]";\n'
        self.assertGreaterEqual(V.money_unlabelled(t, True), 1)
        with _patched(V, _JS_CAT8_RE=V._JS_CAT_RE):
            self.assertEqual(V.money_unlabelled(t, True), 0)
        flood = ('"' + " \n" * 4000 + "+" + "\n " * 4000) * 4
        best = min(V.timed(lambda s: V._JS_CAT_RE.sub("", s), flood)[0] for _ in range(3))
        self.assertLessEqual(best, V.LIMIT_S, best)

    def test_d4_i3_receiver_agnostic_write_open_and_timers(self):
        """D4-I-3 (G3/G4): .write/.writeln/.open with or without a call (.call/.apply/.bind, tagged templates,
        optional calls, aliases), any setInterval use and every non-function use of setTimeout are found; the
        clean bundle stays 0 for every new token."""
        q = '"'
        wr, wl, op = "wri" + "te", "writ" + "eln", "op" + "en"
        doc, win = "docu" + "ment", "win" + "dow"
        st, si = "set" + "Timeout", "set" + "Interval"
        d = "var d = " + doc + "; "
        pocs = [d + "d." + wr + ".call(d, " + q + "x" + q + ");", d + "d." + wl + ".call(d, " + q + "x" + q + ");",
                d + "d." + wr + ".apply(d, [" + q + "x" + q + "]);",
                d + "var w = d." + wr + ".bind(d); w(" + q + "x" + q + ");", d + "d." + wr + "`x`;",
                d + "d." + wl + "`x`;", d + "d?." + wr + "?.(" + q + "x" + q + ");",
                d + "d?." + wl + "?.(" + q + "x" + q + ");"]
        pocs += ["var f = " + w + "?." + op + "; f(" + q + "x" + q + ");" for w in (win, "self", "top", "parent",
                                                                                     "frames")]
        pocs += ["self?." + op + "?.(" + q + "x" + q + ");", "var w = " + win + "; var o = w." + op + "; o(1);",
                 "var w = " + win + "; w." + op + "?.(" + q + "x" + q + ");"]
        js = q + "alert(1)" + q
        pocs += [si + ".call(" + win + ", fn, 0);", si + "?.(fn, 0);", "var t = " + si + "; t(fn, 0);",
                 st + ".call(" + win + ", " + js + ", 0);", st + ".apply(" + win + ", [" + js + ", 0]);",
                 "var t = " + st + ".bind(" + win + "); t(" + js + ", 0);", st + "?.(" + js + ", 0);"]
        self.assertEqual(len(pocs), 23)
        pocs += ["var t = " + st + "; t(" + js + ", 0);", st + "(`alert(1)`, 0);", "(0, " + st + ")(" + js + ", 0);",
                 st + "[" + q + "call" + q + "](" + win + ", " + js + ", 0);", "var o = {t: " + st + "};",
                 "f(" + st + ", 1);", "var t = () => " + st + ";", "return " + st + ";",
                 "var w = " + win + ";\nw\n." + op + "(1);", "d." + wr + " . call(d, 1);"]
        for t in pocs:
            n = (P.count_tokens(t, V.NETWORK_TOKENS) + P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE)
                 + P.count_banned(t))
            self.assertGreaterEqual(n, 1, t)
        new = (".op" + "en", ".wri" + "te", ".writ" + "eln", "setinter" + "val", "settime" + "out.",
               "settime" + "out?", "=settime" + "out")
        self.assertTrue(set(new) <= set(V.NETWORK_TOKENS) | set(V.SINK_TOKENS))
        for rel in sorted(V.WEB):
            text = _text(rel)
            self.assertEqual(P.count_tokens(text, V.NETWORK_TOKENS), 0, rel)
            self.assertEqual(P.count_tokens(text, V.SINK_TOKENS, P.BANNED_CASE), 0, rel)
        for t in (st + "(function () { x(); }, 1000);", "x.reopen(1)", "x.rewrite(1)", "opener(1)"):
            n = P.count_tokens(t, V.NETWORK_TOKENS) + P.count_tokens(t, V.SINK_TOKENS, P.BANNED_CASE)
            self.assertEqual(n, 0, t)


class Delta6Tests(unittest.TestCase):
    """Regression tests for the Delta-6 fixes (D5-I-1, D5-I-2) of the Delta-5 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = Delta4Tests.CAN
    HND = Delta4Tests.HND
    CON = Delta4Tests.CON
    OP, CL = CMT + "x*/'\\u0061'+'b'", "'c'+'\\u0064'" + CMT[0] + "*y*/"
    MK = "<i>" + CMT + "m*/</i>"

    def _dense(self, run, n):
        head, tail = "<b>" + self.OP + " ", " " + self.CL + "</b>"
        return head + _splice_n(run[:V.KIB72 - len(head) - len(tail) - n * len(self.MK)], self.MK, n) + tail

    def _probes(self):
        dash = "-".join("%06x" % i for i in range(11000))
        pair = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))
        return {"D2_65edit_single_dash_mk": self._dense(dash, 65), "D2_65edit_spacepair_mk": self._dense(pair, 65),
                "D2_129edit_single_dash_mk": self._dense(dash, 129),
                "D2_129edit_spacepair_mk": self._dense(pair, 129)}

    def test_d5_i1_dense_markup_probes_registered(self):
        """D5-I-1 (G8): the 65- and 129-edit single-separator and space-pair markup probes of the review are
        registered, required, exactly 72 KiB and byte-exact, read 0 and stay under 25 ms (best of 3, GC on);
        an entry injected next to an edit, between two edits or at either end is still found."""
        cases = V.bench_cases()
        self.assertGreaterEqual(len(cases), V.BENCH_MIN_CASES)
        for name, arg in sorted(self._probes().items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertEqual(len(arg), V.KIB72, name)
            self.assertEqual(cases[name][0](arg), 0, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
            at0 = arg.find(self.MK, len(arg) // 2)
            for at in (40, at0, at0 + len(self.MK), at0 + 200, len(arg) - 40):
                for ins in (" " + self.CAN + self.HND + " ", "-" + self.CAN + self.HND + "-",
                            " my" + self.CON + "-x ", "-" + self.CON + "-", CMT + "q*/" + self.CAN + self.HND):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))

    def test_d5_i1_trial_run_diff_and_fine_regions(self):
        """D5-I-1: a dense edit stream runs the trial pass out of anchors (None) while a few edits do not; the
        full pass splits a dense view down to its edit sites (no range longer than _DELTA_FINE, none left
        whole), first in first out; on runs shorter than the clip length the new-run reading holds every compound
        of v that is not one of the base view."""
        for name, arg in sorted(self._probes().items()):
            c0 = P._squeeze(arg)
            dense = 0
            for v in V._deep_views(arg, P.decoded_view(arg))[1:]:
                if not v.isascii():
                    continue
                full = V._delta_regions(c0, v)
                self.assertLessEqual(max([b - a for a, b in full] or [0]), V._DELTA_FINE, name)
                self.assertLess(sum(b - a for a, b in full), 8192, name)
                if V._delta_regions(c0, v, True) is None:
                    dense += 1
            self.assertGreater(dense, 0, name)
        few = _splice_n("-".join("%06x" % i for i in range(3000)), self.MK, 3)
        self.assertIsNotNone(V._delta_regions(P._squeeze(few), V._TAG_RE.sub("", few), True))
        rnd = random.Random(6631)
        pieces = (self.MK, " " + CMT + "m*/ ", "--", "-", " ", "<i>", "</i>", self.CAN, "ab", "'+'", ".", "__")
        for trial in range(120):
            base = rnd.choice((" ".join, ", ".join, " - ".join, "-x ".join))("%05x" % i for i in range(rnd.choice(
                (300, 1500, 4000))))
            v = base
            for _ in range(rnd.choice((1, 9, 40, 70))):
                k = rnd.randrange(len(v) + 1)
                v = v[:k] + rnd.choice(pieces) + v[k:]
            skip = V._runs(base)
            want = V._compounds(v) - V._compounds(base)
            got = V._delta_compounds(base, v, skip)
            self.assertLessEqual(want, got, trial)
            self.assertLessEqual(got, V._compounds(v), trial)

    def test_d5_i1_subsumed_plain_views_equal_full_scan(self):
        """D5-I-1: subsuming every plain view whose compacted form is a deep view, the closest-length delta base,
        the trial / new-run / full delta paths and the byte-level token stage give exactly the result of a full
        compound scan of every view, on dense markup, comment and separator edit streams."""
        rnd = random.Random(6632)
        c = self.CAN + self.HND
        pieces = (c, "-" + c + "-", "zzv55" + CMT + "m*/canary" + self.HND, self.CON, "my" + self.CON + "-x",
                  self.CON + "Q", "sub" + self.CON + "ct", self.MK, " " + CMT + "m*/ ", "<i>", "</i>", "'+'", " ",
                  "-", "--", ".", "\\u0061", "&#97;", "\n")
        fills = (lambda n: "-".join("%06x" % i for i in range(n // 7 + 1))[:n],
                 lambda n: " ".join("%06x-%06x" % (i, i + 1) for i in range(n // 14 + 1))[:n],
                 lambda n: ",".join("%06x" % i for i in range(n // 7 + 1))[:n])
        full = lambda base, v, skip=None, regions=None: V._compounds(v)  # noqa: E731
        hits = 0
        for trial in range(60):
            s = rnd.choice(fills)(rnd.choice((4000, 12000)))
            s = _splice_n(s, rnd.choice((self.MK, " " + CMT + "m*/ ")), rnd.choice((40, 65, 129)))
            for _ in range(rnd.choice((0, 1, 3))):
                k = rnd.randrange(len(s) + 1)
                s = s[:k] + rnd.choice(pieces) + s[k:]
            if trial % 2:
                s = "<b>" + self.OP + " " + s + " " + self.CL + "</b>"
            for web in (False, True):
                got = V.deny_hits(s, web)
                with _patched(V, _delta_compounds=full):
                    want = V.deny_hits(s, web)
                self.assertEqual(got, want, (trial, web))
                hits += got > 0
        self.assertGreater(hits, 10)

    def test_d5_i2_timer_string_eval_sinks(self):
        """D5-I-2 (G3/G4): the 10 Node-executed string-eval setTimeout calls of the review and the earlier
        indirect / optional / aliased ones are sinks; G4 counts them; the clean bundle (setTimeout(function ...))
        stays 0 and a 72 KiB flood reads in <= 1 ms CPU on its views."""
        q, st, win = '"', "set" + "Time" + "out", "win" + "dow"
        a = q + "alert(1)" + q
        pocs = [st + "((" + a + "), 0);", "var c = " + a + "; " + st + "(c, 0);", st + "([" + a + "][0], 0);",
                st + "((0, " + a + "), 0);", st + "(true ? " + a + " : " + q + q + ", 0);",
                st + "(" + CMT + "c*/ (" + a + "), 0);", st + "\n((" + a + "), 0);",
                "var c = " + a + "; " + win + "." + st + "(c, 0);", st + "(String(" + a + "), 0);",
                st + "(String.fromCharCode(97) + " + q + "lert(1)" + q + ", 0);"]
        self.assertEqual(len(pocs), 10)
        pocs += [st + ".call(" + win + ", " + a + ", 0);", st + "?.(" + a + ", 0);", "var t = " + st + "; t(" + a
                 + ", 0);", st + "(`alert(1)`, 0);", "(0, " + st + ")(" + a + ", 0);", "f(" + st + ", 1);",
                 st + "(" + a + ", 0);", "set" + "TIME" + "OUT(c, 0);", st + " (c, 0);", st + "(\\u0063, 0);",
                 "s" + "\\u0065tTimeout(c, 0);", "self['set' + 'Time" + "out'](c, 0);"]
        for t in pocs:
            self.assertGreaterEqual(V.timer_sink_hits(t), 1, t)
            self.assertGreaterEqual(_web_total(t) + V.timer_sink_hits(t), 1, t)
        for t in (st + "(function () { x(); }, 1000);", st + " ( function ( ) { x(); } , 1);",
                  "clearTimeout(t);", "x.timeout = 1;"):
            self.assertEqual(V.timer_sink_hits(t), 0, t)
        for rel in sorted(V.WEB):
            self.assertEqual(V.timer_sink_hits(_text(rel)), 0, rel)
        self.assertEqual(_text("web/v55/app.js").count(st + "("), 1)
        self.assertIn("timer_sink_flood", V.BENCH_REQUIRED)
        flood = V.bench_cases()["timer_sink_flood"][1]
        self.assertGreaterEqual(len(flood), V.KIB72)
        views = P.all_views(flood, True)[1]
        best = float("inf")
        for _ in range(5):
            t0 = time.process_time()
            sum(map(V._timer_view_hits, views))
            best = min(best, time.process_time() - t0)
        self.assertLessEqual(best, 0.010, best)
        self.assertLessEqual(min(V.timed(V.timer_sink_hits, flood)[0] for _ in range(3)), V.LIMIT_S)
        with _patched(V, timer_sink_hits=lambda t: 1):
            ok, out = V.run_check(_train_csv())
        self.assertFalse(ok)
        self.assertFalse(out["gates"]["G4_dom_sinks_zero"])
        self.assertEqual(out["counts"]["dom_sinks"], len(V.WEB))


class Delta7Tests(unittest.TestCase):
    """Regression tests for the Delta-7 fixes (D6-I-1, D6-I-2) of the Delta-6 blind review. Every probe string
    is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = Delta4Tests.CAN
    HND = Delta4Tests.HND
    CON = Delta4Tests.CON
    OP, CL, MK = Delta6Tests.OP, Delta6Tests.CL, Delta6Tests.MK
    ST = "set" + "Time" + "out"

    def _dense(self, run, n):
        head, tail = "<b>" + self.OP + " ", " " + self.CL + "</b>"
        return head + _splice_n(run[:V.KIB72 - len(head) - len(tail) - n * len(self.MK)], self.MK, n) + tail

    def _probes(self):
        dash = "-".join("%06x" % i for i in range(11000))
        pair = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))
        return {"D2_129edit_spacepair_mk": self._dense(pair, 129), "ADV_200_pair": self._dense(pair, 200),
                "ADV_257_pair": self._dense(pair, 257), "ADV_257_dash": self._dense(dash, 257)}

    def _full(self):
        return lambda base, v, skip=None, regions=None: V._compounds(v)

    def test_d6_i1_dense_probes_registered(self):
        """D6-I-1 (G8): the 200- and 257-edit space-pair / single-separator markup probes of the review are
        registered next to D2_129edit_spacepair_mk, required, exactly 72 KiB and byte-exact, read 0 and stay
        under 25 ms (best of 3, GC on); an entry injected next to an edit, between edits or at an end is found."""
        cases = V.bench_cases()
        self.assertGreaterEqual(len(cases), V.BENCH_MIN_CASES)
        for name, arg in sorted(self._probes().items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertEqual(len(arg), V.KIB72, name)
            self.assertEqual(cases[name][0](arg), 0, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
            at0 = arg.find(self.MK, len(arg) // 2)
            for at in (40, at0, at0 + len(self.MK), at0 + 100, len(arg) - 40):
                for ins in (" " + self.CAN + self.HND + " ", "-" + self.CAN + self.HND + "-",
                            " my" + self.CON + "-x ", CMT + "q*/" + self.CAN + self.HND):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))

    def test_d6_i1_dense_streams_equal_full_scan(self):
        """D6-I-1: with coalesced regions, the small-window sub-run bounds, the adaptive margin, the direct
        cuts and the tag / comment deletion points, deny_hits equals a full compound scan of every view on
        dense (up to 257-edit) markup and comment edit streams with entries spliced anywhere."""
        rnd = random.Random(7631)
        c = self.CAN + self.HND
        pieces = (c, "-" + c + "-", " " + c, "zzv55" + self.MK + "canary" + self.HND, self.CON, "my" + self.CON
                  + "-x", self.MK, " " + CMT + "m*/ ", "<i>", "</i>", "-", "--", " ", "'+'", "\n")
        fills = (lambda n: "-".join("%06x" % i for i in range(n // 7 + 1))[:n],
                 lambda n: " ".join("%06x-%06x" % (i, i + 1) for i in range(n // 14 + 1))[:n],
                 lambda n: "-".join("abcdefghij"[i % 10] for i in range(n // 2 + 1))[:n])
        hits = 0
        for trial in range(40):
            s = rnd.choice(fills)(rnd.choice((6000, 16000)))
            s = _splice_n(s, rnd.choice((self.MK, " " + CMT + "m*/ ", "<i>")), rnd.choice((65, 200, 257)))
            for _ in range(rnd.choice((0, 1, 3))):
                k = rnd.randrange(len(s) + 1)
                s = s[:k] + rnd.choice(pieces) + s[k:]
            if trial % 2:
                s = "<b>" + self.OP + " " + s + " " + self.CL + "</b>"
            for web in (False, True):
                got = V.deny_hits(s, web)
                with _patched(V, _delta_compounds=self._full()):
                    want = V.deny_hits(s, web)
                self.assertEqual(got, want, (trial, web))
                hits += got > 0
        self.assertGreater(hits, 10)

    def test_d6_i1_clip_margin_one_char_per_separator(self):
        """D6-I-1: on one-character compounds (one separator per letter, the densest case of the adaptive
        margin, exactly _CLIP_MARGIN characters back) an entry whose last or first letter sits 1..40
        characters from an edit is found, and random dense streams read exactly what a full scan reads."""
        rnd = random.Random(7632)
        self.assertEqual(V._CLIP_MARGIN, 2 * V._DENY_MAX)
        letters = "-".join("bcdfghjklmnpqrstvwxz"[i % 20] for i in range(4000))
        word = self.CAN + self.HND
        for gap in range(1, 41):
            for side in (-1, 1):
                at = 4000 + (gap if side > 0 else -gap)
                at -= at % 2
                for ins in ("-" + word + "-", "-" + "-".join(word) + "-"):
                    base = letters
                    edit = 4000 - 4000 % 2
                    v = base[:edit] + self.MK + base[edit:]
                    k = at if at < edit else at + len(self.MK)
                    v = v[:k] + ins + v[k:]
                    with _patched(V, _delta_compounds=self._full()):
                        want = V.deny_hits(v, True)
                    self.assertEqual(V.deny_hits(v, True), want, (gap, side, ins))
                    self.assertGreaterEqual(want, 1, (gap, side, ins))
        hits = 0
        for trial in range(150):
            v = "-".join(rnd.choice("abcxyz") for _ in range(rnd.choice((500, 2000))))
            for _ in range(rnd.choice((1, 40, 200))):
                k = rnd.randrange(len(v) + 1)
                v = v[:k] + rnd.choice(("-", " ", "--", "q", "<i>", self.MK, "-" + word, word[:9])) + v[k:]
            got = V.deny_hits(v, True)
            with _patched(V, _delta_compounds=self._full()):
                self.assertEqual(got, V.deny_hits(v, True), trial)
            hits += got > 0
        self.assertGreater(hits, 10)

    def test_d6_i1_fast_fold_and_scan_replicas(self):
        """D6-I-1: _cat_sub equals the _JS_CAT_RE substitution, _fold_exact equals v54 _fold and _js_scan
        (label regex only when break / continue occurs) equals v54 js_scan, on random JS-ish strings."""
        rnd = random.Random(7633)
        al = "'\"`+ \t\r\n\\ab/*<>{}()-."
        for _ in range(8000):
            s = "".join(rnd.choice(al) for _ in range(rnd.choice((0, 1, 3, 8, 30, 120))))
            if rnd.random() < 0.3:
                s *= rnd.choice((2, 40))
            self.assertEqual(V._cat_sub(s, V._JS_CAT_RE, V._CAT_WS), V._JS_CAT_RE.sub("", s), repr(s))
            self.assertEqual(V._fold_exact(P, s), P._fold(s), repr(s))
        toks = ("break", "continue", " ", "/", "*", "x", "\n", "'", '"', "`", "${", "}", "(", ")", "if", "lbl",
                "/re/", "+", SL2, CMT, "*/", "\\u{61}", "<" + "!--", "--" + ">", ";", ":")
        for _ in range(4000):
            s = "".join(rnd.choice(toks) for _ in range(rnd.choice((1, 6, 30, 80))))
            self.assertEqual(V._js_scan(P, s), P.js_scan(s), repr(s))
        for s in ("<b>a</b><i>b</i>", "x" + CMT + "c*/y" + CMT + "d*/z"):
            for rx in (V._TAG_RE, P._NAIVE_COMMENT_RE):
                v = rx.sub("", s)
                if v != s:
                    self.assertIs(V._deletion_of(P, s, v), rx)
                    pts = V._deleted_at(s, rx)
                    self.assertTrue(pts and all(0 <= p <= len(v) for p in pts), (s, pts))
        self.assertIsNone(V._deletion_of(P, "<b>a</b>", "<b>a</b>"))

    def test_d6_i2_function_expression_timer_sinks(self):
        """D6-I-2 (G3/G4): the 9 function-expression setTimeout PoCs of the review (IIFE, call / apply / bind,
        operators after the body) and the 22 earlier string-eval ones are sinks; a function argument whose body
        closes before , or ) is not, also with braces and quotes inside its literals; the 4 web files read 0."""
        st, q = self.ST, '"'
        a = q + "alert(1)" + q
        d6 = [st + "(function () { return " + a + "; }(), 0);", st + "(function (s) { return s; }(" + a + "), 0);",
              st + "(function () { return " + q + "al" + q + " + " + q + "ert(1)" + q + "; }(), 0);",
              st + "(function () {} && " + a + ", 0);", st + "(function () {} ? " + a + " : " + q + q + ", 0);",
              st + "(function () { return " + a + "; }.call(null), 0);",
              st + "(function () { return " + a + "; }.apply(null, []), 0);",
              st + "(function () { return " + a + "; }.bind(null)(), 0);", st + "(function () {} + " + q + q
              + ", 0);"]
        self.assertEqual(len(d6), 9)
        for t in d6:
            self.assertGreaterEqual(V.timer_sink_hits(t), 1, t)
            self.assertGreaterEqual(_web_total(t) + V.timer_sink_hits(t), 1, t)
        clean = (st + "(function () { x(); }, 1000);", st + " ( function ( ) { x(); } , 1);",
                 st + "(function (a, b) { var s = '}'; f(" + q + "{" + q + ", `}`); }, 5);",
                 st + "(function () { if (a) { b(); } else { c('\\''); } });", "clearTimeout(t);")
        for t in clean:
            self.assertEqual(V.timer_sink_hits(t), 0, t)
        self.assertEqual(len(V.WEB), 4)
        for rel in sorted(V.WEB):
            self.assertEqual(V.timer_sink_hits(_text(rel)), 0, rel)
        self.assertGreaterEqual(V.timer_sink_hits(st + "(function () { '", ), 1)
        self.assertGreaterEqual(V.timer_sink_hits(st + "(function () {"), 1)
        self.assertGreaterEqual(V.timer_sink_hits(st + "(function () {}.x, 0);"), 1)

    def test_d6_i2_flood_probes_registered(self):
        """D6-I-2 (G8): the 72 KiB unclosed-paren, unclosed-brace and valid-function timer floods are
        registered, required, exactly 72 KiB and read in <= 25 ms (best of 3, GC on); the body scan is
        linear (fail_end cursor), so a deep nest of unclosed bodies stays fast and fails closed."""
        cases = V.bench_cases()
        k = V.KIB72
        want = {"timer_unclosed_paren_flood": ((V._TIMEOUT + "(") * k)[:k],
                "timer_unclosed_brace_flood": ((V._TIMEOUT + "(function () {") * k)[:k],
                "timer_valid_fn_flood": ((V._TIMEOUT + "(function () {}, 1);") * k)[:k]}
        for name, arg in sorted(want.items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertEqual(len(arg), k, name)
            self.assertGreaterEqual(cases[name][0](arg), 1, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
        nest = (self.ST + "(function () {") * 1500 + "}, 1);" * 1500
        self.assertGreaterEqual(V.timer_sink_hits(nest), 1)
        self.assertLessEqual(min(V.timed(V.timer_sink_hits, nest)[0] for _ in range(3)), V.LIMIT_S)


class Delta8Tests(unittest.TestCase):
    """Regression tests for the Delta-8 fixes (D7-I-1, D7-I-2, D7-N-4) of the Delta-7 blind review. Every probe
    string is built by concatenation so that this file stays clean under the gate's own scans."""

    maxDiff = None
    CAN = Delta4Tests.CAN
    HND = Delta4Tests.HND
    CON = Delta4Tests.CON
    MK = Delta6Tests.MK
    CAT = ("'a' + 'b'", "'c' + 'd'")
    ST = "set" + "Time" + "out"

    def _dense(self, run, n, ins, ends):
        head, tail = "<b>" + ends[0] + " ", " " + ends[1] + "</b>"
        return head + _splice_n(run[:V.KIB72 - len(head) - len(tail) - n * len(ins)], ins, n) + tail

    def _runs(self):
        dash = "-".join("%06x" % i for i in range(11000))
        pair = " ".join("%06x-%06x" % (i, i + 1) for i in range(5500))
        return dash, pair

    def _reference(self):
        """deny_hits with every shortcut off: no delta read, no subsumption, no glue-point pruning."""
        return _patched(V, _delta_compounds=lambda base, v, skip=None, regions=None: V._compounds(v),
                        _subsumed=lambda m, v, got, deep: (), _glue_points=lambda s, rx: [])

    def test_d7_i1_dense_probes_registered(self):
        """D7-I-1 (G8): the 1,024-edit space-pair markup probe and the 1,500 / 1,800-edit single-separator tag
        probes (gaps 46 / 38) of the review are registered, required, exactly 72 KiB and byte-exact, read 0 and
        stay under 25 ms (best of 3, GC on); an entry injected next to an edit, between edits or at an end is
        found."""
        dash, pair = self._runs()
        want = {"ADV_1024_pair_mk": self._dense(pair, 1024, self.MK, self.CAT),
                "ADV_1500_tag3_dash": self._dense(dash, 1500, "<b>", self.CAT),
                "ADV_1500_36gap_tag3_dash": self._dense(dash, 1800, "<b>", self.CAT)}
        gaps = {"ADV_1500_tag3_dash": 46, "ADV_1500_36gap_tag3_dash": 38}
        cases = V.bench_cases()
        self.assertGreaterEqual(len(cases), V.BENCH_MIN_CASES)
        c = self.CAN + self.HND
        for name, arg in sorted(want.items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertEqual(len(arg), V.KIB72, name)
            if name in gaps:
                mid = arg.find("<b>", len(arg) // 2)
                self.assertEqual(arg.find("<b>", mid + 3) - mid - 3, gaps[name], name)
            self.assertEqual(cases[name][0](arg), 0, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))
            ins0 = self.MK if name == "ADV_1024_pair_mk" else "<b>"
            at0 = arg.find(ins0, len(arg) // 2)
            for at in (40, at0, at0 + len(ins0), at0 + 20, len(arg) - 40):
                for ins in (" " + c + " ", "-" + c + "-", " my" + self.CON + "-x ", CMT + "q*/" + c):
                    self.assertGreaterEqual(V.deny_hits(arg[:at] + ins + arg[at:], True), 1, (name, at, ins))

    def test_d7_i1_review_variants_under_limit(self):
        """D7-I-1: the other dense variants of the review (768 markup, 1,500 / 1,024 tag and 1,024 comment edits
        of the space-pair run, and the 257-edit probe) read 0 in <= 25 ms (best of 3, GC on)."""
        dash, pair = self._runs()
        for args in ((pair, 768, self.MK), (pair, 1500, "<b>"), (pair, 1024, "<b>"), (pair, 1024, " " + CMT
                     + "m*/ "), (pair, 257, self.MK), (dash, 1024, self.MK)):
            s = self._dense(*args, ends=self.CAT)
            self.assertEqual(len(s), V.KIB72)
            self.assertEqual(V.deny_hits(s, True), 0, args[1:])
            best = min(V.timed(lambda t: V.deny_hits(t, True), s)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (args[1:], best))

    def test_d7_i1_dense_streams_equal_reference(self):
        """D7-I-1: with subsumption, glue points and the full read of densely glued views, deny_hits equals a
        scan with every shortcut off on dense (up to 1,800-edit) tag, markup and comment streams, with entries
        spliced anywhere, also inside a tag or a comment."""
        rnd = random.Random(7641)
        c = self.CAN + self.HND
        pieces = (c, "-" + c + "-", " " + c, "zzv55<b>canary" + self.HND, "my" + self.CON + "-x", "<i " + c + ">",
                  CMT + c + "*/", self.MK, "<b>", "-", " ", "'+'", "\n")
        fills = (lambda n: "-".join("%06x" % i for i in range(n // 7 + 1))[:n],
                 lambda n: " ".join("%06x-%06x" % (i, i + 1) for i in range(n // 14 + 1))[:n],
                 lambda n: "-".join("abcdefghij"[i % 10] for i in range(n // 2 + 1))[:n])
        hits = 0
        for trial in range(36):
            s = rnd.choice(fills)(rnd.choice((8000, 20000)))
            s = _splice_n(s, rnd.choice((self.MK, "<b>", " " + CMT + "m*/ ")), rnd.choice((200, 600, 1800)))
            for _ in range(rnd.choice((0, 1, 3))):
                k = rnd.randrange(len(s) + 1)
                s = s[:k] + rnd.choice(pieces) + s[k:]
            if trial % 2:
                s = "<b>" + self.CAT[0] + " " + s + " " + self.CAT[1] + "</b>"
            for web in (False, True):
                got = V.deny_hits(s, web)
                with self._reference():
                    want = V.deny_hits(s, web)
                self.assertEqual(got, want, (trial, web))
                hits += got > 0
        self.assertGreater(hits, 10)

    def test_d7_i1_glue_points_and_helpers(self):
        """D7-I-1: _glue_points keeps only deletion points where a compound run can be glued or cut (a subset of
        _deleted_at, mapped into the deleted view); _deletion_of needs the text before the first deletion to
        match; _cat_sub equals the regex on long whitespace runs."""
        rnd = random.Random(7642)
        for _ in range(3000):
            s = "".join(rnd.choice(("ab", "-", " ", "<b>", "</i>", "<", ">", "x", "\n", CMT, "*/"))
                        for _ in range(rnd.choice((1, 5, 20, 60))))
            for rx in (V._TAG_RE, P._NAIVE_COMMENT_RE):
                pts = V._glue_points(s, rx)
                self.assertTrue(set(pts) <= set(V._deleted_at(s, rx)), (s, pts))
                t = rx.sub("", s)
                self.assertTrue(all(0 <= p <= len(t) for p in pts), (s, pts))
        self.assertIsNone(V._deletion_of(P, "<b>a</b>x", "y<b>a</b>"))
        self.assertIs(V._deletion_of(P, "q<b>a</b>", "qa"), V._TAG_RE)
        for ws in (" " * 3, " " * (V._CAT_FAST + 5), "\n" * (V._CAT_FAST * 3)):
            s = "'a'" + ws + "+" + ws + "'b' x+y '" + ws + "+'"
            self.assertEqual(V._cat_sub(s, V._JS_CAT_RE, V._CAT_WS), V._JS_CAT_RE.sub("", s), repr(s))

    def test_d7_n4_delta_compounds_superset(self):
        """D7-N-4: _delta_compounds is a superset of the exact difference: on one-character compounds every
        entry 1..40 characters from an edit is kept in a read piece and found (0 false negatives); deny_hits reads
        at least what a scan with every shortcut off reads."""
        letters = "-".join("bcdfghjklmnpqrstvwxz"[i % 20] for i in range(3000))
        word = self.CAN + self.HND
        doc = V._delta_compounds.__doc__
        self.assertIn("superset", doc)
        self.assertIn("0 false negatives", doc)
        for gap in range(1, 41):
            for side in (-1, 1):
                edit = 3000
                v = letters[:edit] + self.MK + letters[edit:]
                k = edit - gap if side < 0 else edit + len(self.MK) + gap
                k -= k % 2
                ins = "-" + word + "-"
                v = v[:k] + ins + v[k:]
                lo, hi = (k, edit + len(ins) + len(self.MK)) if side < 0 else (edit, k + len(ins))
                got = V._delta_compounds(letters, v, None, [(lo, hi)])
                self.assertTrue(any(word in g.replace("-", "") or word in g for g in got), (gap, side))
                with self._reference():
                    want = V.deny_hits(v, True)
                self.assertGreaterEqual(want, 1, (gap, side))
                self.assertGreaterEqual(V.deny_hits(v, True), want, (gap, side))

    def _d7_pocs(self):
        st, q, bt = self.ST, '"', "`"
        a, r1 = q + "alert(1)" + q, "/[{]/"
        head, end = "[function () { x(); " + st + "(function () { ", " }, 1];"
        tpl = bt + "${" + bt + "{" + bt + "}" + bt
        return [head + r1 + "; return " + a + "; }(), 0);" + end,
                "f(function () { x(); " + st + "(function () { " + r1 + "; return " + a + "; }(), 0); });",
                head + "/{/ ; return " + a + "; }(), 0);" + end,
                head + "/'/; return " + a + "; }(), 0); /'/;" + end,
                head + "/" + q + "/; return 'alert(1)'; }(), 0); /" + q + "/;" + end,
                head + "/" + bt + "/; return " + a + "; }(), 0); /" + bt + "/;" + end,
                head + tpl + "; return " + a + "; }(), 0);" + end,
                "f(function () { x(); " + st + "(function () { " + tpl + "; return " + a + "; }(), 0); });",
                head + r1 + "; return " + a + "; }.call(null), 0);" + end,
                head + r1 + "; return " + a + "; }.apply(null, []), 0);" + end,
                head + r1 + "; return " + a + "; }.bind(null)(), 0);" + end,
                head + r1 + "; } && " + a + ", 0);" + end,
                head + r1 + "; } ? " + a + " : " + q + q + ", 0);" + end,
                head + r1 + "; } + " + q + q + ", 0);" + end]

    def test_d7_i2_regex_and_template_timer_sinks(self):
        """D7-I-2 (G3/G4): the 14 regex-literal / template-interpolation setTimeout PoCs of the review are sinks
        (a "/" in a function body fails closed; a template literal ends only at a backtick outside ${...}); the
        4 web files and the 5 clean controls of Delta-7 read 0."""
        pocs = self._d7_pocs()
        self.assertEqual(len(pocs), 14)
        for t in pocs:
            self.assertGreaterEqual(V.timer_sink_hits(t), 1, t)
            self.assertGreaterEqual(_web_total(t) + V.timer_sink_hits(t), 1, t)
        st, q = self.ST, '"'
        clean = (st + "(function () { x(); }, 1000);", st + " ( function ( ) { x(); } , 1);",
                 st + "(function (a, b) { var s = '}'; f(" + q + "{" + q + ", `}`); }, 5);",
                 st + "(function () { if (a) { b(); } else { c('\\''); } });", "clearTimeout(t);")
        for t in clean:
            self.assertEqual(V.timer_sink_hits(t), 0, t)
        self.assertEqual(len(V.WEB), 4)
        for rel in sorted(V.WEB):
            self.assertEqual(V.timer_sink_hits(_text(rel)), 0, rel)
        self.assertEqual(V._TIMER_STR["`"].match("`a${b}c`"), None)
        self.assertIsNotNone(V._TIMER_STR["`"].match("`a$b\\`c`"))

    def test_d7_i2_flood_probes_registered(self):
        """D7-I-2 (G8): the 72 KiB slash and template-interpolation timer floods are registered, required,
        exactly 72 KiB, fail closed and read in <= 25 ms (best of 3, GC on)."""
        cases = V.bench_cases()
        k = V.KIB72
        want = {"slash_flood": ((V._TIMEOUT + "(function () {/") * k)[:k],
                "tpl_interp_flood": ((V._TIMEOUT + "(function () {`${") * k)[:k]}
        for name, arg in sorted(want.items()):
            self.assertIn(name, V.BENCH_REQUIRED)
            self.assertEqual(cases[name][1], arg, name)
            self.assertEqual(len(arg), k, name)
            self.assertGreaterEqual(cases[name][0](arg), 1, name)
            best = min(V.timed(cases[name][0], arg)[0] for _ in range(3))
            self.assertLessEqual(best, V.LIMIT_S, (name, best))


if __name__ == "__main__":
    unittest.main(verbosity=0)
