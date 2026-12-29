"""Unit tests for scripts/v56_offline_zip.py (PetFinder v5.6 K3 offline shelter ZIP). Stdlib unittest only; no
assert statements.

Train IDs are synthetic ('qz' prefix, never hex), so no real ID appears here. Temporary files go under
/private/tmp/i697.* (or the real system temporary directory when that does not exist) and are removed by the
tests. Every CLI refusal must exit 2 with 0 B on stdout and exactly one REFUSED line on stderr.
"""

import ast
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

COMP = Path(__file__).resolve().parent.parent
SCRIPTS = str(COMP / "scripts")
sys.dont_write_bytecode = True
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import v56_offline_zip as Z  # noqa: E402

TMP_ROOT = "/private/tmp" if os.path.isdir("/private/tmp") else os.path.realpath(tempfile.gettempdir())
SYN = {"qz%07d" % i for i in range(1, 400)} | {"qzR%029d" % i for i in range(1, 400)}
WEB = Z.frozen_web()
FILES = Z.kit_files(WEB)
P = Z.PREFIX


def tmpdir():
    return tempfile.TemporaryDirectory(prefix="i697.", dir=TMP_ROOT)


def write_csv(d, ids=SYN):
    p = os.path.join(d, "train.csv")
    with open(p, "w", encoding="ascii", newline="") as fh:
        fh.write("PetID,RescuerID,Name\n")
        for i, x in enumerate(sorted(ids)):
            fh.write("%s,%s,n\n" % (x, "qzR%029d" % (i % 399 + 1)))
    return p


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = Z.main(argv)
    return rc, out.getvalue(), err.getvalue()


def kit_zip(change=None, drop=None, add=None, mode=Z.MODE):
    f = dict(FILES)
    if change:
        f.update(change)
    if drop:
        f.pop(drop)
    entries = [(P + n, f[n]) for n in sorted(f)]
    if add:
        entries += add
    return Z._raw_zip(entries, mode=mode)


def resealed(change):
    """Kit files with change applied and SHA256SUMS recomputed (so only the targeted check can fire)."""
    f = dict(FILES)
    f.update(change)
    f.pop(Z.SUMS_NAME)
    f[Z.SUMS_NAME] = Z.sums_bytes(f)
    return f


class Shared:
    pass


def setUpModule():
    d = tempfile.mkdtemp(prefix="i697.", dir=TMP_ROOT)
    Shared.dir = d
    Shared.csv = write_csv(d)
    a, b = os.path.join(d, "a.zip"), os.path.join(d, "b.zip")
    Shared.runs = [run_main(["build", "--train-csv", Shared.csv, "--out", a]),
                   run_main(["build", "--out", b, "--train-csv", Shared.csv])]
    Shared.a, Shared.b = a, b


def tearDownModule():
    shutil.rmtree(Shared.dir, ignore_errors=True)


class BuildTests(unittest.TestCase):
    def test_build_rc0_and_summary(self):
        for rc, out, err in Shared.runs:
            self.assertEqual((rc, err), (0, ""))
            doc = json.loads(out)
            self.assertEqual(doc["status"], "V56_ZIP_BUILT")
            self.assertEqual(doc["v56_gate"]["status"], "V56_GO")
            self.assertEqual((doc["v56_gate"]["gates_green"], doc["v56_gate"]["gates_total"]), (14, 14))
            self.assertEqual(doc["entries"], 9)
            self.assertLessEqual(doc["raw_bytes"], Z.BUILD_CAP)
            self.assertEqual(doc["train_id_hits_case_insensitive"], 0)
            self.assertEqual(doc["train_id_hits_case_sensitive"], 0)
            self.assertIn("64kbit_s", doc["transfer_seconds"])

    def test_two_builds_byte_identical(self):
        a, b = Path(Shared.a).read_bytes(), Path(Shared.b).read_bytes()
        self.assertEqual(a, b)
        self.assertEqual(a, Z.make_zip(FILES))
        self.assertEqual(stat.S_IMODE(os.stat(Shared.a).st_mode) & 0o022, 0)

    def test_verify_go(self):
        rc, out, err = run_main(["verify", "--zip", Shared.a, "--train-csv", Shared.csv])
        self.assertEqual((rc, err), (0, ""))
        doc = json.loads(out)
        self.assertEqual(doc["status"], "V56_ZIP_GO")
        self.assertEqual(doc["sha256"], hashlib.sha256(Path(Shared.a).read_bytes()).hexdigest())

    def test_zip_metadata_fixed(self):
        with zipfile.ZipFile(io.BytesIO(Path(Shared.a).read_bytes())) as zf:
            infos = zf.infolist()
            names = [i.filename for i in infos]
            self.assertEqual(names, sorted(names))
            self.assertEqual(names, [P + n for n in Z.ENTRY_NAMES])
            for i in infos:
                self.assertEqual(i.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(i.compress_type, zipfile.ZIP_DEFLATED)
                self.assertEqual(i.external_attr, 0o644 << 16)
            for n in Z.WEB_NAMES:
                self.assertEqual(zf.read(P + n), WEB[n])

    def test_seven_frozen_web_files(self):
        self.assertEqual(len(Z.WEB_NAMES), 7)
        for n in Z.WEB_NAMES:
            self.assertEqual(WEB[n], (COMP / "web" / "v56" / n).read_bytes())

    def test_sums_seal_every_other_entry(self):
        sums = Z.parse_sums(FILES[Z.SUMS_NAME])
        self.assertEqual(sorted(sums), list(Z.SEALED_NAMES))
        for n, h in sums.items():
            self.assertEqual(hashlib.sha256(FILES[n]).hexdigest(), h)

    def test_readme_ascii_labels(self):
        text = FILES[Z.README_NAME].decode("ascii")
        for label in ("NEEDS_NATIVE_REVIEW", "UNMEASURED_PENDING_PILOT", "NOT_YET_RUN", "[simulated]", "20,588",
                      "index.html", "Android", "connect-src 'none'"):
            self.assertIn(label, text)
        self.assertNotIn("\r", text)
        self.assertNotIn("\t", text)
        self.assertLessEqual(max(len(x) for x in text.split("\n")), 120)

    def test_pins(self):
        bad = dict(WEB)
        bad["MANIFEST.json"] = WEB["MANIFEST.json"] + b" "
        with self.assertRaises(Z.Refuse):
            Z.check_pins(bad)
        bad = dict(WEB)
        m = bytearray(WEB["model_v51.js"])
        m[1000] ^= 1
        bad["model_v51.js"] = bytes(m)
        with self.assertRaises(Z.Refuse):
            Z.check_pins(bad)


class InspectTests(unittest.TestCase):
    def refused(self, data, needle):
        with self.assertRaises(Z.Refuse) as cm:
            Z.inspect_zip(data, WEB, SYN)
        self.assertIn(needle, str(cm.exception))

    def test_valid(self):
        self.assertEqual(Z.inspect_zip(Z.make_zip(FILES), WEB, SYN)["entries"], 9)

    def test_zip_slip(self):
        self.refused(kit_zip(add=[(P + "../evil.txt", b"x")]), ".. segment")

    def test_duplicate(self):
        self.refused(kit_zip(add=[(P + "index.html", WEB["index.html"])]), "duplicate")

    def test_duplicate_case_variant(self):
        self.refused(kit_zip(add=[(P + "INDEX.html", WEB["index.html"])]), "duplicate")

    def test_symlink_entry(self):
        self.refused(kit_zip(mode=stat.S_IFLNK | 0o777), "symlink entry")

    def test_executable_mode(self):
        self.refused(kit_zip(mode=0o755), "plain 0644")

    def test_backslash_and_absolute(self):
        self.refused(kit_zip(add=[(P + "a\\b.txt", b"x")]), "backslash")
        self.refused(kit_zip(add=[("/abs.txt", b"x")]), "absolute")

    def test_tampered_byte(self):
        m = bytearray(FILES["model_v51.js"])
        m[5000] ^= 1
        self.refused(kit_zip(change={"model_v51.js": bytes(m)}), "hash mismatch")

    def test_resealed_web_change_refused(self):
        self.refused(Z.make_zip(resealed({"app.css": WEB["app.css"] + b"\n"})), "frozen web")

    def test_extra_and_missing(self):
        self.refused(kit_zip(add=[(P + "extra.txt", b"x")]), "extra entry")
        self.refused(kit_zip(drop="triage.js"), "missing entry")

    def test_zip_bomb(self):
        self.refused(kit_zip(change={"model_v51.js": b"\x00" * (2 << 20)}), "zip bomb")

    def test_train_id_injected(self):
        for tok in ("qz0000007", "QZ0000007"):
            readme = FILES[Z.README_NAME] + ("pet %s\n" % tok).encode("ascii")
            self.refused(Z.make_zip(resealed({Z.README_NAME: readme})), "training ID leak")

    def test_readme_change_refused(self):
        self.refused(Z.make_zip(resealed({Z.README_NAME: FILES[Z.README_NAME] + b"x\n"})), "README")

    def test_comment_and_trailing_bytes(self):
        self.refused(Z.make_zip(FILES) + b"x", "end record")
        with self.assertRaises(Z.Refuse):
            Z.inspect_zip(b"garbage" * 10, WEB, SYN)

    def test_raw_and_entry_caps(self):
        self.refused(b"\x00" * (Z.RAW_CAP + 1), "larger than")
        many = Z._raw_zip([(P + "f%02d" % i, b"x") for i in range(17)])
        self.refused(many, "more than 16")

    def test_sums_parser(self):
        for body in (b"", b"x\n", b"0" * 64 + b"  a", (b"0" * 64 + b"  b\n") + (b"0" * 64 + b"  a\n"),
                     b"0" * 5000, (b"0" * 64 + b"  a\n") * 2, b"\xff\n"):
            with self.assertRaises(Z.Refuse):
                Z.parse_sums(body)


class LoaderTests(unittest.TestCase):
    def test_same_ids_as_frozen_loader(self):
        with tmpdir() as d:
            p = write_csv(d)
            Path(p).write_bytes(b"\xef\xbb\xbf" + Path(p).read_bytes() + b"\n" + b' qz0000001 ,,x\n')
            self.assertEqual(Z.load_train_ids(p), Z.W.V.load_train_ids_cased(p))

    def test_refusals(self):
        bodies = (b"", b"PetID,RescuerID\n", b"PetID,Name\nqz1,n\n", b"PetID,PetID,RescuerID\nqz1,qz1,qzR1\n",
                  b"PetID,RescuerID\nqz\x001,qzR1\n", b"PetID,RescuerID\n\xff\xfe,qzR1\n", b"PetID,RescuerID\n,\n")
        with tmpdir() as d:
            for i, body in enumerate(bodies):
                p = os.path.join(d, "t%d.csv" % i)
                Path(p).write_bytes(body)
                with self.assertRaises(Z.Refuse):
                    Z.load_train_ids(p)
            os.symlink(write_csv(d), os.path.join(d, "l.csv"))
            with self.assertRaises(Z.Refuse):
                Z.load_train_ids(os.path.join(d, "l.csv"))


class CliRefusalTests(unittest.TestCase):
    def check_refused(self, argv):
        rc, out, err = run_main(argv)
        self.assertEqual(rc, 2, argv)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("REFUSED: "), err)
        self.assertEqual(err.count("\n"), 1)
        self.assertTrue(err.endswith("\n"))

    def build(self, out):
        self.check_refused(["build", "--train-csv", Shared.csv, "--out", out])

    def verify_bytes(self, data):
        with tmpdir() as d:
            p = os.path.join(d, "k.zip")
            Path(p).write_bytes(data)
            self.check_refused(["verify", "--zip", p, "--train-csv", Shared.csv])

    def test_usage(self):
        for argv in ([], ["build"], ["verify"], ["redos-bench", "x"], ["build", "--out", "a", "--out", "b"],
                     ["build", "--train-csv", Shared.csv], ["verify", "--zip", "a", "--csv", "b"], ["nope"]):
            self.check_refused(argv)

    def test_bad_paths(self):
        with tmpdir() as d:
            for out in (d + "/\ud800.zip", d + "/a\x00.zip", "/" + "a" * (1 << 20), "rel.zip", d + "/../x.zip",
                        d + "/./x.zip", d + "//x.zip", d + "/x.txt", d + "/missing/x.zip", d + "/"):
                self.build(out)

    def test_output_exists(self):
        self.build(Shared.a)

    def test_output_in_repo_and_case_variant(self):
        self.build(str(Z.W.COMP / "x.zip"))
        root = str(Z.W.COMP)
        variant = root.replace("petfinder-ai-fur-good", "PETFINDER-AI-FUR-GOOD")
        self.build(variant + "/x.zip")
        self.assertFalse(os.path.exists(str(Z.W.COMP / "x.zip")))

    def test_symlink_segment(self):
        with tmpdir() as d:
            os.mkdir(os.path.join(d, "real"))
            os.symlink(os.path.join(d, "real"), os.path.join(d, "link"))
            self.build(os.path.join(d, "link", "x.zip"))
            self.assertEqual(os.listdir(os.path.join(d, "real")), [])
            self.check_refused(["verify", "--zip", os.path.join(d, "link"), "--train-csv", Shared.csv])

    def test_bad_train_csv(self):
        with tmpdir() as d:
            p = os.path.join(d, "t.csv")
            Path(p).write_text("PetID,RescuerID\n", encoding="ascii")
            self.check_refused(["build", "--train-csv", p, "--out", os.path.join(d, "x.zip")])
            self.assertFalse(os.path.exists(os.path.join(d, "x.zip")))
            self.check_refused(["verify", "--zip", Shared.a, "--train-csv", p])

    def test_verify_refusals(self):
        m = bytearray(FILES["model_v51.js"])
        m[7] ^= 1
        for data in (kit_zip(add=[(P + "../evil.txt", b"x")]), kit_zip(add=[(P + "index.html", b"x")]),
                     kit_zip(mode=stat.S_IFLNK | 0o777), kit_zip(change={"model_v51.js": bytes(m)}),
                     kit_zip(add=[(P + "extra.txt", b"x")]), kit_zip(drop="core.js"),
                     kit_zip(change={"model_v51.js": b"\x00" * (2 << 20)}),
                     Z.make_zip(resealed({Z.README_NAME: FILES[Z.README_NAME] + b"qz0000009\n"})),
                     b"\x00" * (Z.RAW_CAP + 1)):
            self.verify_bytes(data)

    def test_write_error_removes_partial_file(self):
        with tmpdir() as d:
            p = os.path.join(d, "w.zip")
            with mock.patch("os.write", side_effect=OSError("disk full")):
                with self.assertRaises(Z.Refuse):
                    Z._write_new(p, b"abc")
            self.assertFalse(os.path.exists(p))


MARK = b"qz0000007"  # synthetic ID in SYN (never a real training ID)


def ents(**over):
    """Kit entries for Z._craft_zip; over maps an entry name to a dict of field overrides."""
    out = Z.kit_entries(FILES)
    for e in out:
        e.update(over.get(e["name"][len(P):], {}))
    return out


def tagged_extra(payload):
    return b"\xfe\xca" + len(payload).to_bytes(2, "little") + payload


class Delta1Tests(unittest.TestCase):
    """Item 697 R0 findings B-1, I-1 (B1..B5), I-2 and N-1."""

    def refused(self, data, needle):
        with self.assertRaises(Z.Refuse) as cm:
            Z.inspect_zip(data, WEB, SYN)
        self.assertIn(needle, str(cm.exception))

    def test_craft_fixture_matches_build(self):
        self.assertEqual(Z._craft_zip(ents()), Z.make_zip(FILES))
        self.assertEqual(Z.inspect_zip(Z._craft_zip(ents()), WEB, SYN)["entries"], 9)

    def test_b1_trailing_deflate_bomb_forged_headers(self):
        data = Z.trailing_deflate_zip(FILES, MARK)
        self.assertLessEqual(len(data), Z.BUILD_CAP)
        self.refused(data, "deflate stream not exact")

    def test_b1_trailing_deflate_small_marker(self):
        self.refused(Z.trailing_deflate_zip(FILES, MARK, bomb=0), "deflate stream not exact")

    def test_b1_unused_data_after_stream(self):
        comp = Z._deflate(FILES["index.html"]) + b"SMUGGLED " + MARK
        self.refused(Z._craft_zip(ents(**{"index.html": {"comp": comp}})), "deflate stream not exact")

    def test_b1_truncated_stream(self):
        comp = Z._deflate(FILES["index.html"])[:-4]
        self.refused(Z._craft_zip(ents(**{"index.html": {"comp": comp}})), "deflate stream not exact")

    def test_b1_crc_mismatch(self):
        crc = (zlib.crc32(FILES["app.css"]) ^ 1) & 0xFFFFFFFF
        self.refused(Z._craft_zip(ents(**{"app.css": {"crc": crc}})), "CRC mismatch")

    def test_i1_b1_cd_comment(self):
        self.refused(Z._craft_zip(ents(**{"index.html": {"comment": b"SMUGGLED " + MARK}})), "comment or extra")

    def test_i1_b2_entry_comments_over_cap(self):
        over = {n: {"comment": b"c" * 60000} for n in Z.ENTRY_NAMES[:5]}
        data = Z._craft_zip(ents(**over))
        self.assertGreater(len(data), Z.BUILD_CAP)
        self.refused(data, "K3 cap")

    def test_i1_b3_cd_and_lfh_extra(self):
        x = tagged_extra(b"SMUGGLED " + MARK)
        self.refused(Z._craft_zip(ents(**{"index.html": {"cd_extra": x, "lfh_extra": x}})), "comment or extra")

    def test_i1_b3b_lfh_only_extra(self):
        x = tagged_extra(b"SMUGGLED " + MARK)
        self.refused(Z._craft_zip(ents(**{"index.html": {"lfh_extra": x}})), "comment or extra field (local")

    def test_i1_b4_prepended_polyglot(self):
        head = b"#!/bin/sh\n# SMUGGLED " + MARK + b"\nexit 0\n"
        big = Z._craft_zip(ents(), prepend=head + b"#" * 300000)
        self.assertGreater(len(big), Z.BUILD_CAP)
        self.refused(big, "K3 cap")
        self.refused(Z._craft_zip(ents(), prepend=head), "not contiguous")

    def test_i1_b5_inter_entry_gap(self):
        second = Z.ENTRY_NAMES[1]
        self.refused(Z._craft_zip(ents(**{second: {"gap": b"SMUGGLED " + MARK}})), "not contiguous")

    def test_i1_cd_span_and_trailing(self):
        data = Z._craft_zip(ents())
        self.refused(data + b"\x00", "end record")
        eocd = bytearray(data[-22:])
        size = int.from_bytes(eocd[12:16], "little")
        eocd[12:16] = (size + 4).to_bytes(4, "little")
        eocd[16:20] = (int.from_bytes(eocd[16:20], "little") - 4).to_bytes(4, "little")
        self.refused(data[:-22] + bytes(eocd), "central directory")

    def test_i2_flags(self):
        for flags in (0x8, 0x2000, 0x2, 0x4):
            self.refused(Z._craft_zip(ents(**{"app.css": {"flags": flags}})), "flags not 0")
        self.refused(Z._craft_zip(ents(**{"app.css": {"lfh_flags": 0x8}})), "flags not 0 (local header)")

    def test_i2_stored(self):
        self.refused(Z._craft_zip(ents(**{"app.css": {"method": zipfile.ZIP_STORED}})), "compression method")

    def test_i2_date_time(self):
        late = ((2026 - 1980) << 9) | (12 << 5) | 29
        self.refused(Z._craft_zip(ents(**{"app.css": {"dos_date": late}})), "1980-01-01")
        self.refused(Z._craft_zip(ents(**{"app.css": {"dos_time": (12 << 11) | (34 << 5) | 28}})), "1980-01-01")

    def test_i2_unsorted_central_directory(self):
        n = len(Z.ENTRY_NAMES)
        self.refused(Z._craft_zip(ents(), order=list(range(n))[::-1]), "sorted entry order")
        self.refused(Z._craft_zip(ents(), order=[1, 0] + list(range(2, n))), "sorted entry order")

    def test_n1_zero_width_split_id(self):
        lower, lengths = Z.id_sets(SYN)
        text = "pet qz000\u200b0007 here"
        ci, cs = Z.id_hits(text, SYN, lower, lengths)
        self.assertGreater(ci, 0)
        self.assertGreater(cs, 0)
        self.assertEqual(Z.id_hits("pet \u00e9 only", SYN, lower, lengths), (0, 0))
        readme = FILES[Z.README_NAME] + "pet qz000\u200b0007\n".encode("utf-8")
        self.refused(Z.make_zip(resealed({Z.README_NAME: readme})), "training ID leak")

    def test_cli_refuses_delta1_vectors(self):
        cli = CliRefusalTests("check_refused")
        for data in (Z.trailing_deflate_zip(FILES, MARK),
                     Z._craft_zip(ents(**{"index.html": {"lfh_extra": tagged_extra(MARK)}})),
                     Z._craft_zip(ents(), prepend=b"#!/bin/sh\n"),
                     Z._craft_zip(ents(**{"app.css": {"flags": 0x8}}))):
            cli.verify_bytes(data)


def patched(data, name, cd=None, lfh=None, eattr=None):
    """data with entry name's central record bytes 4..7 (version made by, host system, version needed, reserved)
    set to cd, its external attributes set to eattr and its local header bytes 4..5 (version needed, reserved)
    set to lfh, in place: sizes, offsets, CRC-32 and deflate streams stay valid."""
    b = bytearray(data)
    n_total, cd_size, cd_off = Z._check_eocd(data)
    pos, hit = cd_off, 0
    for _ in range(n_total):
        r = Z.CD_REC.unpack_from(data, pos)
        if data[pos + Z.CD_REC.size:pos + Z.CD_REC.size + r[12]] == (P + name).encode("ascii"):
            hit += 1
            if cd is not None:
                b[pos + 4:pos + 8] = bytes(cd)
            if eattr is not None:
                b[pos + 38:pos + 42] = eattr.to_bytes(4, "little")
            if lfh is not None:
                b[r[18] + 4:r[18] + 6] = bytes(lfh)
        pos += Z.CD_REC.size + r[12]
    if hit != 1:
        raise ValueError(name)
    return bytes(b)


def smuggled_36():
    """D1-I-1 PoC 3: 36 bytes (a synthetic ID plus filler) spread over (cd.create_version, cd.reserved,
    lfh.extract_version, lfh.reserved) of the 9 entries, cd.extract_version kept at 20."""
    payload = (b"SMUGGLED " + MARK + b" header bytes").ljust(36, b".")
    data = Z.make_zip(FILES)
    for i, n in enumerate(Z.ENTRY_NAMES):
        p = payload[4 * i:4 * i + 4]
        data = patched(data, n, cd=(p[0], 3, 20, p[1]), lfh=(p[2], p[3]))
    return payload, data


class Delta2Tests(unittest.TestCase):
    """Item 697 Delta-1 findings D1-I-1 (version made by / version needed / reserved in the central record and
    the local header) and D1-N-1 (exact external attributes)."""

    def refused(self, data, needle):
        with self.assertRaises(Z.Refuse) as cm:
            Z.inspect_zip(data, WEB, SYN)
        self.assertIn(needle, str(cm.exception))

    def test_patch_fixture_identity(self):
        data = Z.make_zip(FILES)
        for n in Z.ENTRY_NAMES:
            self.assertEqual(patched(data, n, cd=(20, 3, 20, 0), lfh=(20, 0), eattr=0o644 << 16), data)
        self.assertEqual(Z.inspect_zip(data, WEB, SYN)["entries"], 9)

    def test_extract_version_63(self):
        # PoC 1: CPython zipfile reads version needed 6.3, but Info-ZIP unzip -t exits 81 on such an entry
        # ("need PK compat. v6.3 (can do v4.5)") and skips it, so a shelter could not unpack index.html.
        data = Z.make_zip(FILES)
        for n in ("index.html", "MANIFEST.json"):
            self.refused(patched(data, n, cd=(20, 3, 63, 0), lfh=(63, 0)), "(20, 3, 20, 0)")
            self.refused(patched(data, n, cd=(20, 3, 63, 0)), "(20, 3, 20, 0)")

    def test_extract_version_45_and_0(self):
        data = Z.make_zip(FILES)
        for ev in (45, 0, 10, 21):
            self.refused(patched(data, "index.html", cd=(20, 3, ev, 0), lfh=(ev, 0)), "(central directory)")

    def test_create_version_not_20(self):
        data = Z.make_zip(FILES)
        for cv in (0, 10, 45, 63, 255):
            self.refused(patched(data, "core.js", cd=(cv, 3, 20, 0)), "version made by")

    def test_create_system_not_unix(self):
        data = Z.make_zip(FILES)
        for cs in (0, 11, 19, 255):
            self.refused(patched(data, "core.js", cd=(20, cs, 20, 0)), "version made by")

    def test_cd_reserved_not_0(self):
        data = Z.make_zip(FILES)
        for rv in (1, 0x80, 255):
            self.refused(patched(data, "app.css", cd=(20, 3, 20, rv)), "reserved")

    def test_lfh_only_mismatch(self):
        # PoC 2: local header (255, 255) against central (20, 0) broke "local header == central record".
        data = Z.make_zip(FILES)
        for lv in ((255, 255), (63, 0), (45, 0), (0, 0), (20, 1), (20, 255)):
            self.refused(patched(data, "index.html", lfh=lv), "(local header)")

    def test_36_byte_header_smuggle(self):
        payload, data = smuggled_36()
        self.assertEqual(len(payload), 36)
        self.assertEqual(len(data), len(Z.make_zip(FILES)))
        self.refused(data, "(20, 3, 20, 0)")

    def test_external_attr_exact(self):
        data = Z.make_zip(FILES)
        for ea in ((stat.S_IFREG | 0o644) << 16, (0o644 << 16) | 0x20, (0o644 << 16) | 0x01, 0o600 << 16, 0):
            self.refused(patched(data, "triage.js", eattr=ea), "plain 0644")
        self.refused(kit_zip(mode=stat.S_IFREG | 0o644), "plain 0644")
        self.refused(kit_zip(mode=stat.S_IFLNK | 0o777), "symlink entry")

    def test_cli_refuses_delta2_vectors(self):
        cli = CliRefusalTests("check_refused")
        data = Z.make_zip(FILES)
        for bad in (patched(data, "index.html", cd=(20, 3, 63, 0), lfh=(63, 0)),
                    patched(data, "index.html", lfh=(255, 255)),
                    smuggled_36()[1],
                    patched(data, "README_SHELTER.txt", cd=(45, 3, 45, 0), lfh=(45, 0)),
                    patched(data, "app.css", cd=(20, 3, 20, 7)),
                    patched(data, "triage.js", eattr=(stat.S_IFREG | 0o644) << 16)):
            cli.verify_bytes(bad)


class BenchAndHygieneTests(unittest.TestCase):
    def test_bench_go(self):
        ok, doc = Z.run_bench(WEB)
        self.assertTrue(ok, doc)
        self.assertGreaterEqual(doc["probes"], 21)
        self.assertEqual(doc["cases"]["sums_parser_64k"]["result"], "accepted")
        self.assertIn("deflate stream not exact", doc["cases"]["trailing_deflate_16mib_forged"]["result"])
        for row in doc["cases"].values():
            self.assertTrue(64 * 1024 <= row["input_bytes"] <= 256 * 1024)
            self.assertLessEqual(row["cpu_ms"], 25.0)
            self.assertLessEqual(row["wall_ms"], 25.0)

    def test_source_hygiene(self):
        for rel in ("scripts/v56_offline_zip.py", "tests/test_v56_offline_zip.py", "docs/v56_shelter_handoff_guide.md"):
            raw = (COMP / rel).read_bytes()
            text = raw.decode("ascii")
            self.assertNotIn("\r", text)
            self.assertNotIn("\t", text)
            self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))
            self.assertLessEqual(max(len(x) for x in text.split("\n")), 120)
            if rel.endswith(".py"):
                tree = ast.parse(text)
                for node in ast.walk(tree):
                    self.assertNotIsInstance(node, ast.Assert)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                        self.assertNotIn(node.func.id, ("eval", "exec", "compile", "__import__"))

    def test_no_train_ids_in_outputs(self):
        lower, lengths = Z.id_sets(SYN)
        for b in list(FILES.values()):
            self.assertEqual(Z.id_hits(b.decode("utf-8"), SYN, lower, lengths), (0, 0))


if __name__ == "__main__":
    unittest.main()
