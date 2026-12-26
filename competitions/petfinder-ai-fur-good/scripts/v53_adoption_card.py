#!/usr/bin/env python3
"""CLI for the v5.3 adoption card and photo enhancement preview (src/v53_adoption_card.py). Default OFF.

Pure CPU, stdlib only, 0 network. Every subcommand except parity-fixture refuses to run without --enable (exit 3).

  card            card layout JSON from a listing JSON file (species, age_months, gender, vaccinated,
                  sterilised, state, risk_band[, nickname]) for --lang en|ms|zh and --format
  enhance         exposure / composition preview and cost ledger for a binary PPM (P6, maxval 255) photo;
                  optionally writes the enhanced photo as a NEW PPM
  parity-fixture  writes the Python/JS parity fixture (tests/fixtures/v53_card_parity.json) to a NEW file

Outputs go to stdout unless --out names a new file (created atomically, never overwritten or followed).
Exit codes: 0 ok; 1 input or gate error; 2 bad command line, unsafe path or unreadable file; 3 not enabled.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

_HERE = Path(__file__).resolve().parent.parent / "src"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, _HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


card = _load("furgood_v53_adoption_card", "v53_adoption_card.py")
gio = _load("furgood_launch_guard_io", "launch_guard_io.py")

#: Strict binary PPM header without comments; bounded and linear.
PPM_RE = re.compile(rb"\AP6[ \t\r\n]{1,8}([0-9]{1,5})[ \t\r\n]{1,8}([0-9]{1,5})[ \t\r\n]{1,8}255[ \t\r\n]")
MAX_PPM_BYTES = card.MAX_PIXELS * 3 + 64


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise SystemExit(2)


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_once", None)
        if seen is None:
            seen = set()
            setattr(namespace, "_seen_once", seen)
        if self.dest in seen:
            parser.error("%s may be given only once" % option_string)
        seen.add(self.dest)
        setattr(namespace, self.dest, True if self.nargs == 0 else values)


def _path_arg(s):
    try:
        gio.check_path(s)
    except gio.Unsafe as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return s


def build_parser():
    ap = _Parser(prog="v53_adoption_card.py", allow_abbrev=False,
                 description="v5.3 adoption card and photo preview (default OFF; pure CPU; 0 network).")
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=_Parser)
    c = sub.add_parser("card", allow_abbrev=False, help="card layout from a listing JSON file")
    c.add_argument("--enable", action=_Once, nargs=0, default=False)
    c.add_argument("--listing", action=_Once, type=_path_arg, required=True)
    c.add_argument("--lang", action=_Once, choices=card.LANGS, default="en")
    c.add_argument("--format", action=_Once, choices=sorted(card.FORMATS), default="wa_status")
    c.add_argument("--out", action=_Once, type=_path_arg, default=None)
    e = sub.add_parser("enhance", allow_abbrev=False, help="photo exposure/composition preview from a P6 PPM")
    e.add_argument("--enable", action=_Once, nargs=0, default=False)
    e.add_argument("--ppm", action=_Once, type=_path_arg, required=True)
    e.add_argument("--target", action=_Once, choices=sorted(card.FORMATS), default="ig_portrait")
    e.add_argument("--out", action=_Once, type=_path_arg, default=None)
    e.add_argument("--out-ppm", action=_Once, type=_path_arg, default=None)
    p = sub.add_parser("parity-fixture", allow_abbrev=False, help="write the Python/JS parity fixture")
    p.add_argument("--out", action=_Once, type=_path_arg, required=True)
    return ap


def read_ppm(path):
    data = gio.read_bytes(path, MAX_PPM_BYTES, "--ppm")
    m = PPM_RE.match(data)
    if m is None:
        raise card.CardError("not a binary PPM (P6, maxval 255, no comments)")
    w, h = int(m.group(1)), int(m.group(2))
    if not (1 <= w <= card.MAX_SIDE and 1 <= h <= card.MAX_SIDE) or w * h > card.MAX_PIXELS:
        raise card.CardError("PPM size out of range")
    body = data[m.end():]
    if len(body) != w * h * 3:
        raise card.CardError("PPM pixel data has %d bytes, expected %d" % (len(body), w * h * 3))
    rgba = bytearray(w * h * 4)
    rgba[0::4], rgba[1::4], rgba[2::4] = body[0::3], body[1::3], body[2::3]
    rgba[3::4] = b"\xff" * (w * h)
    return w, h, rgba


def to_ppm(w, h, rgba):
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = rgba[0::4], rgba[1::4], rgba[2::4]
    return b"P6\n%d %d\n255\n" % (w, h) + bytes(rgb)


def _dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, indent=1) + "\n"


def main(argv=None):
    try:
        a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as ex:
        return 2 if ex.code not in (0, None) else 0
    if a.cmd != "parity-fixture" and a.enable is not True:
        sys.stderr.write("v5.3 %s is off by default; pass --enable\n" % a.cmd)
        return 3
    written = []
    try:
        # Item 464 I-4: canonical destinations (/tmp == /private/tmp) are compared before anything is written.
        outs = [x for x in (a.out, getattr(a, "out_ppm", None)) if x]
        canon = [gio.canonical_output(x, "output") for x in outs]
        if len(set(canon)) != len(canon):
            raise gio.Unsafe("--out and --out-ppm must differ")
        for x in canon:
            if os.path.lexists(x):
                raise gio.Unsafe("output already exists (outputs are never overwritten)")
        if a.cmd == "card":
            listing = gio.loads_strict(gio.read_text(a.listing, 1 << 16, "--listing"))
            report = card.build_card_spec(listing, a.lang, a.format, enabled=True)
        elif a.cmd == "enhance":
            w, h, rgba = read_ppm(a.ppm)
            report = card.enhance_preview(w, h, rgba, a.target, enabled=True)
            if a.out_ppm:
                gio.write_new_file(a.out_ppm, to_ppm(w, h, card.apply_lut(rgba, report["lut"])))
                written.append(gio.canonical_output(a.out_ppm))
        else:
            report = card.parity_fixture()
        text = _dump(report)
        if a.out:
            gio.write_new_file(a.out, text)
            sys.stdout.write(json.dumps({"out": os.path.basename(a.out), "bytes": len(text.encode("utf-8"))}) + "\n")
        else:
            sys.stdout.write(text)
        return 0
    except card.CardError as ex:
        sys.stderr.write("ERROR: %s\n" % ex)
        return 1
    except (gio.Unsafe, OSError, UnicodeError, RecursionError) as ex:
        for p in written:  # no orphan output on exit 2
            try:
                os.unlink(p)
            except OSError:
                pass
        sys.stderr.write("FAIL_CLOSED: %s: %s\n" % (type(ex).__name__, ex))
        return 2


if __name__ == "__main__":
    sys.exit(main())
