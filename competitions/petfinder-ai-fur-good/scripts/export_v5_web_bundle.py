#!/usr/bin/env python3
"""Export the sealed v5 dual-student web bundle + a Fold 1 JS-parity reference.

Writes (deterministic, 0 GPU, 0 network):
  * web/data/model_weights_v5.json  -- byte-exact `fur_good_v5_edge_dual_student`
    bundle from `src/v5_cpu_model.final_student_artifact` (sealed SHA-256
    6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa, 202,500 B).
  * tests/fixtures/v5_fold1_parity_ref.json -- Fold 1 validation row ordinals
    (0-based data-row positions in the official train.csv; never IDs) and the
    Python end-to-end exported logits of BOTH students on those rows, computed
    by `score_exported_artifact` from the bundle above. `tests/test_web_v5.mjs`
    re-scores the same raw CSV rows in JavaScript and asserts max|dz| <= 1e-4.

The bundle and fixture are privacy-scanned: 0 RescuerID and 0 PetID strings.

Usage:
  python -B -W error scripts/export_v5_web_bundle.py --data <train.csv>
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

from src import v5_cpu_model as v5  # noqa: E402  (pins BLAS/OpenMP threads before numpy import)
from src import model_pipeline as mp  # noqa: E402
from src import v2_train as v2  # noqa: E402

SEALED_SHA256 = "6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa"
SEALED_BYTES = 202_500
DEFAULT_WEIGHTS = _COMP_DIR / "web" / "data" / "model_weights_v5.json"
DEFAULT_FIXTURE = _COMP_DIR / "tests" / "fixtures" / "v5_fold1_parity_ref.json"
STUDENTS = (("v5_student_listing_only", "single_listing"), ("v5_student", "batch_csv_triage"))


def privacy_scan(text: str, records: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    rescuers = {mp._trim_text(r.get("RescuerID")) for r in records} - {""}
    pets = {mp._trim_text(r.get("PetID")) for r in records} - {""}
    return {
        "rescuer_ids_total": len(rescuers),
        "rescuer_id_hits": sum(1 for x in rescuers if x in text),
        "pet_ids_total": len(pets),
        "pet_id_hits": sum(1 for x in pets if x in text),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out-weights", type=Path, default=DEFAULT_WEIGHTS)
    ap.add_argument("--out-fixture", type=Path, default=DEFAULT_FIXTURE)
    args = ap.parse_args(argv)

    csv_bytes = args.data.read_bytes()
    records = mp.load_csv_dataset(args.data)
    mp.validate_schema(records, require_target=True)
    data = v5.V5Data(records, strict_privacy=True)
    fin = v5.final_student_artifact(data, log=lambda m: print(m, flush=True))
    combined_js = fin["combined_artifact_json"]
    blob = combined_js.encode("utf-8")
    sha = hashlib.sha256(blob).hexdigest()
    if sha != SEALED_SHA256 or len(blob) != SEALED_BYTES:
        raise SystemExit(f"bundle drift: sha256={sha} bytes={len(blob)}")
    scan = privacy_scan(combined_js, records)
    if scan["rescuer_id_hits"] or scan["pet_id_hits"]:
        raise SystemExit(f"privacy scan failed: {scan}")

    bundle = json.loads(combined_js)
    splits = v2.outer_splits(data.labels, data.groups, "group")
    va = list(splits[0][1])
    val_records = [data.records[i] for i in va]
    val_groups = [data.groups[i] for i in va]
    z_ref: Dict[str, Any] = {}
    for name, mode in STUDENTS:
        art = {"model": bundle["models"][name], "te_tables": bundle["te_tables"], "text_model": bundle["text_model"]}
        z = v5.score_exported_artifact(art, val_records, groups=val_groups if mode == "batch_csv_triage" else None)
        z_ref[name] = [round(float(v), 12) for v in z]
    fixture = {
        "schema": "fur_good_v5_fold1_js_parity_ref",
        "note": "Fold 1 (RescuerID-disjoint, seed 42) validation data-row ordinals of the official train.csv "
                "and Python end-to-end exported logits from web/data/model_weights_v5.json. No IDs, no text.",
        "bundle_sha256": sha,
        "train_csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "train_csv_rows": len(records),
        "fold": 1,
        "n_rows": len(va),
        "row_ordinals": va,
        "shelter_scope": "per-rescuer aggregates over these Fold 1 validation rows only (batch CSV triage)",
        "z": z_ref,
    }
    fx_text = json.dumps(fixture, separators=(",", ":"), sort_keys=True)
    fx_scan = privacy_scan(fx_text, records)
    if fx_scan["rescuer_id_hits"] or fx_scan["pet_id_hits"]:
        raise SystemExit(f"fixture privacy scan failed: {fx_scan}")

    args.out_weights.parent.mkdir(parents=True, exist_ok=True)
    args.out_weights.write_bytes(blob)
    args.out_fixture.parent.mkdir(parents=True, exist_ok=True)
    args.out_fixture.write_text(fx_text + "\n", encoding="utf-8")
    summary = {
        "weights_sha256": sha,
        "weights_bytes": len(blob),
        "privacy_scan": scan,
        "fixture_sha256": hashlib.sha256((fx_text + "\n").encode("utf-8")).hexdigest(),
        "fixture_rows": len(va),
        "final_students": {k: {"sha256": v["sha256"], "bytes": v["sizes"]["total_bytes"],
                               "e2e_parity": v["e2e_parity"]} for k, v in fin["students"].items()},
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
