#!/usr/bin/env python3
"""CLI for the v5.3 shelter tools in src/v53_shelter_ops.py (pure CPU, stdlib only, 0 network, default OFF).

Every subcommand refuses to run without --enable (exit 3), so nothing happens by accident and the v5.2 app,
its bundle and its build are never touched (nothing under web/ uses this code).

  plan   weekly volunteer capacity tickets from a risk CSV/JSON (columns: risk[, state][, long_wait])
  dupes  near-duplicate listing candidates from a text CSV/JSON (column: text)
  bench  injected-copy recall/precision benchmark on a text CSV/JSON (column: text)

Inputs and outputs refer to listings only by 1-based data-row number; no IDs, names or text are written.
Output goes to stdout unless --out names a new file (created exclusively, never overwritten or followed).

Usage examples:
  python3 -B -W error scripts/v53_shelter_ops.py plan --enable --input risk.csv --capacity 25 --weeks 4
  python3 -B -W error scripts/v53_shelter_ops.py dupes --enable --input texts.csv --threshold 0.70
Exit codes: 0 ok, 1 input/file/gate error, 2 bad command line, 3 feature not enabled.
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

_SRC = Path(__file__).resolve().parent.parent / "src" / "v53_shelter_ops.py"
_spec = importlib.util.spec_from_file_location("furgood_v53_shelter_ops", _SRC)
ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ops)

_UINT = re.compile(r"\A[0-9]{1,9}\Z")


class _Once(argparse.Action):
    """Store a scalar option, refusing a second occurrence."""

    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_once", None)
        if seen is None:
            seen = set()
            setattr(namespace, "_seen_once", seen)
        if self.dest in seen:
            parser.error(f"{option_string} may be given only once")
        seen.add(self.dest)
        setattr(namespace, self.dest, True if self.nargs == 0 else values)


def _uint(lo, hi):
    def conv(s):
        if not isinstance(s, str) or not _UINT.match(s):
            raise argparse.ArgumentTypeError("must be a whole number")
        n = int(s)
        if not lo <= n <= hi:
            raise argparse.ArgumentTypeError(f"must be in [{lo}, {hi}]")
        return n
    return conv


def _threshold(s):
    if not isinstance(s, str) or len(s) > ops.MAX_NUM_CELL or not ops.NUM_RE.match(s):
        raise argparse.ArgumentTypeError("must be a plain decimal number")
    v = float(s)
    if not 0.5 <= v <= 1.0:
        raise argparse.ArgumentTypeError("must be in [0.5, 1.0]")
    return v


def _path(s):
    try:
        ops.check_path(s)
    except (ops.V53Error, OSError) as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return s


def _common(p):
    p.add_argument("--enable", action=_Once, nargs=0, default=False, help="opt in (the tool is off by default)")
    p.add_argument("--input", action=_Once, type=_path, required=True, help="input CSV or JSON file")
    p.add_argument("--format", action=_Once, choices=("csv", "json"), default="csv")
    p.add_argument("--out", action=_Once, type=_path, default=None, help="write the JSON report to a NEW file")


def build_parser():
    ap = argparse.ArgumentParser(prog="v53_shelter_ops.py", allow_abbrev=False,
                                 description="v5.3 shelter tools (default OFF; pure CPU; 0 network).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", allow_abbrev=False, help="weekly volunteer capacity tickets")
    _common(p)
    p.add_argument("--capacity", action=_Once, type=_uint(1, ops.MAX_CAPACITY), required=True,
                   help="listings the team can act on per week")
    p.add_argument("--weeks", action=_Once, type=_uint(1, ops.MAX_WEEKS), default=4)
    p.add_argument("--rank-only-state", action="append", type=_uint(0, 999_999_999), default=[],
                   help="state code shown rank-only (repeatable)")
    p.add_argument("--bootstrap", action=_Once, type=_uint(0, ops.MAX_BOOTSTRAP), default=1000)
    p.add_argument("--seed", action=_Once, type=_uint(0, 2**31 - 1), default=20261226)
    p.add_argument("--tickets-csv", action=_Once, type=_path, default=None, help="also write tickets to a NEW CSV")
    d = sub.add_parser("dupes", allow_abbrev=False, help="near-duplicate listing candidates")
    _common(d)
    d.add_argument("--threshold", action=_Once, type=_threshold, default=ops.DEFAULT_THRESHOLD)
    b = sub.add_parser("bench", allow_abbrev=False, help="injected-copy benchmark for the duplicate scorer")
    _common(b)
    b.add_argument("--threshold", action=_Once, type=_threshold, default=ops.DEFAULT_THRESHOLD)
    b.add_argument("--copies", action=_Once, type=_uint(1, 50_000), default=2000)
    b.add_argument("--seed", action=_Once, type=_uint(0, 2**31 - 1), default=42)
    b.add_argument("--random-pairs", action=_Once, type=_uint(0, 2_000_000), default=200_000)
    return ap


def run(args):
    if args.cmd == "plan":
        rows = ops.load_rows(args.input, args.format, ops.CAPACITY_COLUMNS)
        report = ops.plan_weekly_tickets(rows, args.capacity, weeks=args.weeks,
                                         rank_only_states=tuple(args.rank_only_state), n_boot=args.bootstrap,
                                         seed=args.seed, enabled=args.enable)
    elif args.cmd == "dupes":
        rows = ops.load_rows(args.input, args.format, ops.DUPES_COLUMNS)
        report = ops.score_duplicates(rows, threshold=args.threshold, enabled=args.enable)
    else:
        rows = ops.load_rows(args.input, args.format, ops.DUPES_COLUMNS)
        texts = [r.get("text", "") for r in rows]
        report = ops.injected_copy_benchmark(texts, n_copies=args.copies, seed=args.seed, threshold=args.threshold,
                                             n_random_pairs=args.random_pairs, enabled=args.enable)
    return report


def _preflight_outputs(args):
    """Item 457 N-1: refuse colliding or pre-existing output paths before anything is computed or written."""
    outs = [p for p in (args.out, getattr(args, "tickets_csv", None)) if p]
    absolute = [ops.check_path(p) for p in outs]
    if len(set(absolute)) != len(absolute):
        raise ops.V53Error("--out and --tickets-csv must be different files")
    for a in absolute:
        if os.path.lexists(a):
            raise ops.V53Error("output file already exists (outputs are never overwritten)")


def _write_outputs(args, report, text):
    """Write the tickets CSV (plan only), then the JSON report; if the report write fails, remove the CSV."""
    tickets = getattr(args, "tickets_csv", None)
    if tickets:
        ops.write_new_file(tickets, ops.tickets_csv(report))
    if args.out:
        try:
            ops.write_new_file(args.out, text)
        except BaseException:
            if tickets:
                try:
                    os.unlink(ops.check_path(tickets))
                except OSError:
                    pass
            raise


def main(argv=None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    if args.enable is not True:
        print(json.dumps({"ok": False, "error": f"v5.3 {args.cmd} is off by default; pass --enable"}), file=sys.stderr)
        return 3
    try:
        _preflight_outputs(args)
        report = run(args)
        text = json.dumps(report, sort_keys=True, ensure_ascii=True) + "\n"
        _write_outputs(args, report, text)
        if args.out:
            print(json.dumps({"ok": True, "out_bytes": len(text.encode("utf-8"))}))
        else:
            sys.stdout.write(text)
    except (ops.V53Error, OSError, UnicodeError) as e:
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, sort_keys=True), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
