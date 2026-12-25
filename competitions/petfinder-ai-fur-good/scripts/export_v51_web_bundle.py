#!/usr/bin/env python3
"""Export the v5.1 four-head (dual-target x {batch, listing-only}) web bundle + Fold 1 JS-parity reference.

Writes NEW files only (the sealed v5 bundle `model_weights_v5.json` and the
v4.1 weights stay byte-identical for rollback):
  * web/data/model_weights_v51.json -- `fur_good_v51_edge_dual_target_student`
    (`>= 3` heads keep the v5 trees verbatim with the nested outer-safe
    calibration; `== 4` heads are new 72-tree depth-3 distilled students).
  * tests/fixtures/v51_fold1_parity_ref.json -- Fold 1 validation row
    ordinals (never IDs) and Python end-to-end exported logits of all 4 heads;
    `tests/test_web_v51.mjs` re-scores them with `web/v5/v5_engine.js`.

Checks (fail closed): v5 `>= 3` trees and shared tables are byte-identical
to the sealed v5 bundle, bundle <= 320 KB, 0 RescuerID / 0 PetID strings,
native-vs-export parity <= 1e-4, optional `--expect-sha256` determinism.

Usage:
  python -B -W error scripts/export_v51_web_bundle.py --data <train.csv> [--workers 6] [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import v51_cpu_model as v51  # noqa: E402  (pins BLAS/OpenMP threads before numpy import)
from src import v5_cpu_model as v5  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_train as v2  # noqa: E402

V5_SHA256 = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa"
V5_BUNDLE = _COMP_DIR / "web" / "data" / "model_weights_v5.json"
DEFAULT_WEIGHTS = _COMP_DIR / "web" / "data" / "model_weights_v51.json"
DEFAULT_FIXTURE = _COMP_DIR / "tests" / "fixtures" / "v51_fold1_parity_ref.json"


def privacy_scan(text: str, records: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    rescuers = {mp._trim_text(r.get("RescuerID")) for r in records} - {""}
    pets = {mp._trim_text(r.get("PetID")) for r in records} - {""}
    return {
        "rescuer_ids_total": len(rescuers),
        "rescuer_id_hits": sum(1 for x in rescuers if x in text),
        "pet_ids_total": len(pets),
        "pet_id_hits": sum(1 for x in pets if x in text),
    }


def _canon(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out-weights", type=Path, default=DEFAULT_WEIGHTS)
    ap.add_argument("--out-fixture", type=Path, default=DEFAULT_FIXTURE)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--expect-sha256", default=None)
    ap.add_argument("--dry-run", action="store_true", help="compute + check, write nothing")
    args = ap.parse_args(argv)

    v5_blob = V5_BUNDLE.read_bytes()
    if hashlib.sha256(v5_blob).hexdigest() != V5_SHA256:
        raise SystemExit("sealed v5 bundle drifted; refusing to export")
    v5_bundle = json.loads(v5_blob)

    csv_bytes = args.data.read_bytes()
    records = mp.load_csv_dataset(args.data)
    mp.validate_schema(records, require_target=True)
    data = v5.V5Data(records, strict_privacy=True)
    out = v51.final_bundle(data, records, strict_privacy=True, workers=args.workers,
                           log=lambda m: print(m, flush=True))
    js = out["bundle_json"]
    blob = js.encode("utf-8")
    sha = hashlib.sha256(blob).hexdigest()
    bundle = json.loads(js)

    # v5 lineage: >= 3 trees + shared tables byte-identical (only the calibration differs).
    lineage = {
        "te_tables_identical": _canon(bundle["te_tables"]) == _canon(v5_bundle["te_tables"]),
        "text_model_identical": _canon(bundle["text_model"]) == _canon(v5_bundle["text_model"]),
    }
    for new, old in v51.V5_EQUIV.items():
        a = {k: v for k, v in bundle["models"][new].items() if k != "platt"}
        b = {k: v for k, v in v5_bundle["models"][old].items() if k != "platt"}
        lineage[f"{new}_trees_identical_to_{old}"] = _canon(a) == _canon(b)
    if not all(lineage.values()):
        raise SystemExit(f"v5 lineage broken: {lineage}")
    if len(blob) > v51.BUNDLE_BUDGET_BYTES:
        raise SystemExit(f"bundle over budget: {len(blob)} B")
    scan = privacy_scan(js, records)
    if scan["rescuer_id_hits"] or scan["pet_id_hits"]:
        raise SystemExit(f"privacy scan failed: {scan}")
    checks = v51.bundle_checks(js, out["final"], data)
    for name, c in checks.items():
        if c["native_vs_export_max_abs_dz"] > 1e-6 or not c["e2e_parity"]["pass_le_1e4"]:
            raise SystemExit(f"export parity failed for {name}: {c}")
    if args.expect_sha256 and sha != args.expect_sha256:
        raise SystemExit(f"bundle drift: sha256={sha} expected={args.expect_sha256}")

    splits = v2.outer_splits(data.labels, data.groups, "group")
    va = list(splits[0][1])
    val_records = [data.records[i] for i in va]
    val_groups = [data.groups[i] for i in va]
    z_ref: Dict[str, Any] = {}
    for name, _t, _k, _f, _p, mode in v51.HEADS:
        art = {"model": bundle["models"][name], "te_tables": bundle["te_tables"], "text_model": bundle["text_model"]}
        z = v5.score_exported_artifact(art, val_records, groups=val_groups if mode == "batch_csv_triage" else None)
        z_ref[name] = [round(float(v), 12) for v in z]
    fixture = {
        "schema": "fur_good_v51_fold1_js_parity_ref",
        "note": "Fold 1 (RescuerID-disjoint, seed 42) validation data-row ordinals of the official train.csv "
                "and Python end-to-end exported logits from web/data/model_weights_v51.json. No IDs, no text.",
        "bundle_sha256": sha,
        "train_csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "train_csv_rows": len(records),
        "fold": 1,
        "n_rows": len(va),
        "row_ordinals": va,
        "modes": {name: mode for name, _t, _k, _f, _p, mode in v51.HEADS},
        "shelter_scope": "per-rescuer aggregates over these Fold 1 validation rows only (batch CSV triage)",
        "z": z_ref,
    }
    fx_text = _canon(fixture)
    fx_scan = privacy_scan(fx_text, records)
    if fx_scan["rescuer_id_hits"] or fx_scan["pet_id_hits"]:
        raise SystemExit(f"fixture privacy scan failed: {fx_scan}")

    if not args.dry_run:
        args.out_weights.parent.mkdir(parents=True, exist_ok=True)
        args.out_weights.write_bytes(blob)
        args.out_fixture.parent.mkdir(parents=True, exist_ok=True)
        args.out_fixture.write_text(fx_text + "\n", encoding="utf-8")
    summary = {
        "weights_sha256": sha,
        "weights_bytes": len(blob),
        "under_320kb": len(blob) <= v51.BUNDLE_BUDGET_BYTES,
        "under_250kb": len(blob) < v51.BUNDLE_TARGET_BYTES,
        "privacy_scan": scan,
        "fixture_privacy_scan": fx_scan,
        "lineage": lineage,
        "fixture_sha256": hashlib.sha256((fx_text + "\n").encode("utf-8")).hexdigest(),
        "fixture_rows": len(va),
        "calibration": {k: {kk: v for kk, v in c.items()} for k, c in out["calibration"].items()},
        "heads": checks,
        "thread_config": v5.thread_config(),
        "dry_run": bool(args.dry_run),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
