"""Offline tests for the PetFinder v5.5 shelter outreach addendum (stdlib only, ticket
PETFINDER-V55-SHELTER-OUTREACH).

Run: V55_TRAIN_CSV=<read-only train.csv> python3 -I -B -W error tests/test_v55_bundle.py
Without V55_TRAIN_CSV the main checkout's gitignored data/raw/train.csv is used; if neither exists the leak
tests fail (they never skip). Sockets are blocked for the whole module, no subprocess is started and no test
writes into the repository (sandboxes live in private temp dirs that are removed afterwards).
"""

import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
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
        """T-REDOS (G8): every scanner <= 25 ms best-of-5 (CPU and wall), GC off and on, >= 72 KiB inputs."""
        ok, out = _full()
        self.assertTrue(out["gates"]["G8_scanners_72kib_le_25ms"], out["checks"]["bench_over_budget"])
        cased = V.load_train_ids_cased(_train_csv())
        lengths = sorted({len(i) for i in cased})
        cases = V.bench_cases(cased, lengths, cased)
        self.assertGreaterEqual(len(cases), 25)
        for name, (fn, arg) in sorted(cases.items()):
            self.assertGreaterEqual(len(arg), V.KIB72 - 16, name)
        for name, (cpu, wall) in sorted(V.run_bench(cased, lengths, cased).items()):
            self.assertLessEqual(cpu, V.LIMIT_S, "%s cpu %.4f" % (name, cpu))
            self.assertLessEqual(wall, V.LIMIT_S, "%s wall %.4f" % (name, wall))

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


if __name__ == "__main__":
    unittest.main(verbosity=0)
