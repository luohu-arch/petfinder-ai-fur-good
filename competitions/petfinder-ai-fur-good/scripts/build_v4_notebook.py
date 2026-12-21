#!/usr/bin/env python3
"""Builds (and with --check, audits) the self-contained v4 Kaggle T4 x2 notebook.

The notebook trains the v4 int8 Micro-CNN student on the official
`train_images/` (all `<PetID>-1..5.jpg`, 46,503 photos in the historical data),
distilled from a frozen MobileNetV3-Small attached as a LOCAL weights file,
evaluates it with strict RescuerID GroupCV next to a paired v3_cover re-fit, and
applies the fail-closed promotion gate from `src/v4_distill.py`. A deployable
`web_data_v4/model_weights.json` is written ONLY when every gate check passes
(GroupCV ROC-AUC strictly > 0.6895 on real data, among others). It never writes
into the repo's `web/data/`.

Usage:
    python3 scripts/build_v4_notebook.py            # (re)write notebooks/petfinder_v4_micro_cnn_student_t4.ipynb
    python3 scripts/build_v4_notebook.py --check    # rebuild in memory and audit; rc=0 only if clean
    python3 scripts/build_v4_notebook.py --out X    # write elsewhere (e.g. a staging folder)

--check verifies: the committed notebook equals a fresh build, every code cell
parses and compiles, 0 undefined names across cells (symtable analysis,
builtins excluded), every embedded `src/` payload decodes to the current file,
and no forbidden strings (absolute home paths, emails, network/pretrained calls).
"""

from __future__ import annotations

import argparse
import ast
import base64
import builtins
import json
import re
import symtable
import sys
import textwrap
import zlib
from pathlib import Path
from typing import Dict, List, Sequence, Set, Tuple

COMPETITION_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = COMPETITION_DIR / "src"
DEFAULT_NOTEBOOK_PATH = COMPETITION_DIR / "notebooks" / "petfinder_v4_micro_cnn_student_t4.ipynb"

EMBEDDED_FILES = (
    "__init__.py",
    "model_pipeline.py",
    "cost_model.py",
    "export_weights.py",
    "v2_features.py",
    "image_quality.py",
    "v2_train.py",
    "v3_features.py",
    "vision_distill.py",
    "v3_train.py",
    "micro_cnn.py",
    "v4_distill.py",
)

# (pattern, label, also scan the embedded src/ modules?)
FORBIDDEN_PATTERNS = (
    (re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+/|C:\\\\Users\\\\[A-Za-z]"), "absolute home path", True),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "email address", True),
    (re.compile(r"pretrained\s*=\s*True|load_state_dict_from_url|hub\.load|urlopen|requests\.get|https?://"), "network / pretrained download", False),
    (re.compile(r"\bpip install\b"), "package install", False),
)


def encode_src_payloads(src_dir: Path = SRC_DIR) -> Dict[str, str]:
    payloads: Dict[str, str] = {}
    for filename in EMBEDDED_FILES:
        raw = (src_dir / filename).read_text(encoding="utf-8").encode("utf-8")
        payloads[filename] = base64.b64encode(zlib.compress(raw, level=9)).decode("ascii")
    return payloads


def _payload_literal(payloads: Dict[str, str]) -> str:
    lines: List[str] = ["EMBEDDED_SRC_B64 = {"]
    for name, b64 in payloads.items():
        lines.append(f'    "{name}": (')
        lines.extend(f'        "{chunk}"' for chunk in textwrap.wrap(b64, width=96))
        lines.append("    ),")
    lines.append("}")
    return "\n".join(lines)


def _lines(text: str) -> List[str]:
    out = [line + "\n" for line in text.strip("\n").splitlines()]
    if out:
        out[-1] = out[-1].rstrip("\n")
    return out


def _md(cell_id: str, text: str) -> Dict[str, object]:
    return {"cell_type": "markdown", "id": cell_id, "metadata": {}, "source": _lines(text)}


def _code(cell_id: str, code: str) -> Dict[str, object]:
    return {"cell_type": "code", "id": cell_id, "execution_count": None, "metadata": {}, "outputs": [], "source": _lines(code)}


HEADER = """# PetFinder.my - AI Fur Good v4: int8 Micro-CNN Student Distillation (Kaggle GPU T4 x2)

- **Licenses**: code MIT; writeup and documentation CC BY 4.0.
- **Data**: official historical `petfinder-adoption-prediction` `train.csv` + `train_images/` only. No scraping, no requests to `petfinder.my`, **Internet off**.
- **Teacher**: a frozen torchvision `MobileNetV3-Small` built with `weights=None` and filled ONLY from a LOCAL `mobilenet_v3_small*.pth` attached as a Kaggle input (nothing is downloaded).
- **Student**: a depthwise-separable Micro-CNN on 64x64 cover photos (12,673 parameters with the logit head; int8 per-channel weights, about 27 KB JSON) whose single logit joins the v3_cover features.
- **Validation**: strict RescuerID-grouped 5-fold CV (0 shared rescuers, asserted on every outer and inner split). Teacher-PCA targets, student weights and stack models are all fit inside each training fold; training-row student logits are out-of-fold; every logit comes from the exported int8 model. A paired `v3_cover` stack is re-fit on the same folds.
- **Fail-closed promotion gate**: `web_data_v4/model_weights.json` is written only if ALL checks pass, including real data and a v4 GroupCV ROC-AUC **strictly above 0.6895** (the deployed `v3_cover`) and above the same-run paired `v3_cover`. Otherwise the notebook writes only `v4_candidate/v4_promotion_gate.json` + `v4_cv_report.md` and the deployed `v3_cover` bundle stays in place.

**How to run (human owner):** Settings -> Accelerator **GPU T4 x2**, Internet **off**; Add Input -> competition data `petfinder-adoption-prediction`; Add Input -> a dataset/model holding a local `mobilenet_v3_small*.pth` (+ its license); Save & Run All. Without Kaggle data the notebook runs a clearly tagged `SYNTHETIC_VERIFICATION_ONLY` CPU smoke test, which the gate always rejects."""


def build_cells() -> List[Dict[str, object]]:
    payload = _payload_literal(encode_src_payloads())
    setup = f"""import base64
import csv
import json
import os
import sys
import tempfile
import time
import zlib
from pathlib import Path

KAGGLE_INPUT_ROOT = Path(os.environ.get("KAGGLE_INPUT_ROOT", "/kaggle/input"))
KAGGLE_WORKING_ROOT = Path(os.environ.get("KAGGLE_WORKING_ROOT", "/kaggle/working"))
COMPETITION_INPUT_NAME = "petfinder-adoption-prediction"

{payload}


def materialize_src():
    # Always run the embedded, audited copies of src/ (identical to the repo at build time).
    if KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK):
        root = KAGGLE_WORKING_ROOT / "petfinder_v4_src"
    else:
        root = Path(tempfile.mkdtemp(prefix="petfinder_v4_src_"))
    (root / "src").mkdir(parents=True, exist_ok=True)
    for fname, blob in EMBEDDED_SRC_B64.items():
        (root / "src" / fname).write_bytes(zlib.decompress(base64.b64decode(blob)))
    return root


SRC_ROOT = materialize_src()
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from src import micro_cnn as mc
from src import model_pipeline as mp
from src import v4_distill as v4
from src import vision_distill as vd

print("v4 modules loaded from embedded sources (paths omitted).")
print(f"Micro-CNN: {{mc.count_params(include_proj=False):,}} exported parameters, {{mc.macs_per_image():,}} MACs per 64x64 image")"""

    data = """def csv_has_schema(path):
    required = set(mp.CORE_REQUIRED_COLUMNS) | {mp.TARGET_COLUMN}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            header = next(csv.reader(handle), None)
        return bool(header) and required.issubset(set(header))
    except OSError:
        return False


def locate_train_csv():
    if not KAGGLE_INPUT_ROOT.exists():
        return None
    for cand in sorted(KAGGLE_INPUT_ROOT.rglob("train.csv")):
        if csv_has_schema(cand):
            return cand
    return None


def locate_train_images(train_csv):
    for cand in (train_csv.parent / "train_images", train_csv.parent.parent / "train_images"):
        if cand.is_dir():
            return cand
    return None


TRAIN_CSV = locate_train_csv()
if TRAIN_CSV is not None:
    records = mp.load_csv_dataset(TRAIN_CSV)
    IS_SYNTHETIC = False
    TRAIN_IMAGES = locate_train_images(TRAIN_CSV)
    print(f"[REAL DATA MODE] {len(records):,} schema-verified rows; train_images present: {TRAIN_IMAGES is not None}")
else:
    records = mp.generate_synthetic_dataset(n_samples=240, seed=42)
    IS_SYNTHETIC = True
    TRAIN_IMAGES = Path(tempfile.mkdtemp(prefix="v4_synthetic_images_"))
    n_written = v4.write_synthetic_images(records, TRAIN_IMAGES)
    print(f"[WARNING] {mp.SYNTHETIC_DISCLAIMER}")
    print(f"[SYNTHETIC_VERIFICATION_ONLY] {len(records)} synthetic rows, {n_written} synthetic JPEGs (never a competition result)")
mp.validate_schema(records, require_target=True)"""

    teacher = """def teacher_search_roots():
    return vd.vision_search_roots(KAGGLE_INPUT_ROOT, COMPETITION_INPUT_NAME)


EMBED_FN = None
TEACHER_STATUS = {"teacher": "none"}
DEVICES = []
if IS_SYNTHETIC:
    EMBED_FN = v4.mock_teacher_embed()
    TEACHER_STATUS = {"teacher": "mock_random_projection (synthetic smoke test only)"}
elif TRAIN_IMAGES is not None:
    status = vd.probe_vision_stack(
        os.environ.get("FUR_GOOD_VISION_BACKBONE", vd.DEFAULT_BACKBONE),
        Path(os.environ["FUR_GOOD_VISION_WEIGHTS"]) if os.environ.get("FUR_GOOD_VISION_WEIGHTS") else None,
        TRAIN_IMAGES,
        teacher_search_roots(),
        require_gpu=os.environ.get("FUR_GOOD_VISION_REQUIRE_GPU", "1") == "1",
    )
    TEACHER_STATUS = vd.public_status(status)
    if status["vision_distill_enabled"]:
        try:
            import torch

            DEVICES = [f"cuda:{i}" for i in range(torch.cuda.device_count())]
            EMBED_FN = vd.build_frozen_backbone(status["backbone"], status["_weights_path"], device=DEVICES[0] if DEVICES else "cpu")
        except Exception as exc:
            TEACHER_STATUS["reasons"] = list(TEACHER_STATUS.get("reasons", [])) + [f"backbone failed: {type(exc).__name__}"]
            EMBED_FN = None
print("Teacher:", json.dumps(TEACHER_STATUS))
print("GPU devices:", DEVICES or "none (numpy reference trainer)")

t0 = time.time()
if TRAIN_IMAGES is not None:
    PHOTOS = v4.extract_photo_set(records, TRAIN_IMAGES, embed_fn=EMBED_FN, log=print)
else:
    PHOTOS = v4.PhotoSet(len(records), [], [], [], None, None, {"reason": "train_images not attached"})
print(f"Photo set: {PHOTOS.public_stats()} in {time.time() - t0:.1f}s")
if not IS_SYNTHETIC:
    print(f"Expected on the official data: {v4.EXPECTED_REAL_PHOTOS:,} photos across {v4.EXPECTED_REAL_ROWS:,} listings.")"""

    train = """def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


CFG = v4.make_config(
    epochs=env_int("FUR_GOOD_V4_EPOCHS", 2 if IS_SYNTHETIC else v4.DEFAULT_CONFIG["epochs"]),
    batch_size=env_int("FUR_GOOD_V4_BATCH", 32 if IS_SYNTHETIC else 256),
    trainer=os.environ.get("FUR_GOOD_V4_TRAINER", "auto"),
)
SCHEMES = ("plain", "group") if os.environ.get("FUR_GOOD_V4_PLAIN", "0") == "1" else ("group",)
print("Student config:", json.dumps(CFG), "| schemes:", SCHEMES)
t0 = time.time()
RESULT = v4.run_v4(records, PHOTOS, is_synthetic=IS_SYNTHETIC, cfg=CFG, schemes=SCHEMES, devices=DEVICES, log=print)
print(f"v4 pipeline finished in {time.time() - t0:.1f}s; trainer runs: {RESULT['trainer_runs']}")"""

    gate = """def output_root():
    if KAGGLE_WORKING_ROOT.exists() and os.access(KAGGLE_WORKING_ROOT, os.W_OK):
        return KAGGLE_WORKING_ROOT
    return Path(tempfile.mkdtemp(prefix="v4_outputs_"))  # a scratch folder, never the repo web app


OUT_ROOT = output_root()
WRITTEN = v4.write_outputs(OUT_ROOT, RESULT)
print(RESULT["report"])
print("Gate decision:", RESULT["gate"]["decision"])
for item in RESULT["gate"]["checks"]:
    print(f"  [{'PASS' if item['passed'] else 'FAIL'}] {item['check']}: {item['detail']}")
print("Files written under the output root:", WRITTEN["written"])
if f"v4_candidate/{v4.OOF_CSV_NAME}" in WRITTEN["written"]:
    print(f"Per-PetID OOF predictions (PetID,y_true,y_prob; no RescuerID): v4_candidate/{v4.OOF_CSV_NAME}. "
          "Offline subgroup audit: python3 -m src.fairness_audit --csv data/raw/train.csv "
          f"--oof-csv v4_candidate/{v4.OOF_CSV_NAME}")
if not WRITTEN["promoted"]:
    print("KEEP_V3_COVER: no deployable bundle was written; the deployed v3_cover bundle stays in place.")
else:
    print("PROMOTE_V4_STUDENT: review web_data_v4/model_weights.json + v4_cv_report.md before a human promotes it in the repo.")"""

    return [
        _md("v4-01-header", HEADER),
        _code("v4-02-setup", setup),
        _md("v4-03-data-md", "## 1. Schema-verified data discovery (official Kaggle data, or a tagged synthetic smoke test)"),
        _code("v4-04-data", data),
        _md("v4-05-teacher-md", "## 2. One decode per photo: 64x64 student input, cover quality metrics, frozen-teacher embedding\n\nPhoto Count <= 0 rows are never read (a stray `-1.jpg` is ignored). PetID is used only as a file key."),
        _code("v4-06-teacher", teacher),
        _md("v4-07-train-md", "## 3. RescuerID GroupCV distillation: paired v3_cover vs v4_student (T4 x2: one student training per GPU)"),
        _code("v4-08-train", train),
        _md("v4-09-gate-md", "## 4. Fail-closed promotion gate (GroupCV ROC-AUC must strictly exceed 0.6895)"),
        _code("v4-10-gate", gate),
    ]


def build_notebook_dict() -> Dict[str, object]:
    return {
        "cells": build_cells(),
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.10"},
            "kaggle": {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": False, "isGpuEnabled": True},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def render(nb: Dict[str, object]) -> str:
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"


def build_notebook(output_path: Path = DEFAULT_NOTEBOOK_PATH) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render(build_notebook_dict()), encoding="utf-8")
    return output_path


# --------------------------------------------------------------------------
# Audit
# --------------------------------------------------------------------------


def _defined_and_used(table: symtable.SymbolTable, module_defs: Set[str], missing: Set[str]) -> None:
    for child in table.get_children():
        for sym in child.get_symbols():
            if sym.is_referenced() and sym.is_global() and not sym.is_declared_global():
                if sym.get_name() not in module_defs and not hasattr(builtins, sym.get_name()):
                    missing.add(sym.get_name())
        _defined_and_used(child, module_defs, missing)


def undefined_names(code_cells: Sequence[str]) -> List[str]:
    """Names read anywhere (cells run in order as one module) but never bound at module level."""
    source = "\n\n".join(code_cells)
    table = symtable.symtable(source, "<notebook>", "exec")
    module_defs = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported()}
    module_defs |= {s.get_name() for s in table.get_symbols() if s.is_namespace()}
    missing: Set[str] = set()
    for sym in table.get_symbols():
        name = sym.get_name()
        if sym.is_referenced() and name not in module_defs and not hasattr(builtins, name):
            missing.add(name)
    _defined_and_used(table, module_defs, missing)
    return sorted(missing)


def audit(nb: Dict[str, object], src_dir: Path = SRC_DIR) -> Tuple[List[str], Dict[str, object]]:
    problems: List[str] = []
    cells = nb.get("cells", [])
    code = ["".join(c["source"]) for c in cells if c.get("cell_type") == "code"]
    if nb.get("nbformat") != 4 or not code:
        problems.append("not an nbformat-4 notebook with code cells")
    ids = [c.get("id") for c in cells]
    if len(set(ids)) != len(ids):
        problems.append("duplicate cell ids")
    for k, src in enumerate(code):
        try:
            compile(ast.parse(src), f"<cell {k}>", "exec")
        except SyntaxError as exc:
            problems.append(f"code cell {k} does not parse: {exc}")
    undefined = undefined_names(code) if not problems else ["<parse failed>"]
    if undefined:
        problems.append(f"undefined names: {undefined}")
    for c in cells:
        if c.get("cell_type") == "code" and (c.get("outputs") or c.get("execution_count") is not None):
            problems.append(f"cell {c.get('id')} has stored outputs")
    # Embedded payloads must equal the current src/ files.
    tree = ast.parse(code[0]) if code else None
    payloads: Dict[str, str] = {}
    for node in ast.walk(tree) if tree else []:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "EMBEDDED_SRC_B64" for t in node.targets):
            payloads = ast.literal_eval(node.value)
    if set(payloads) != set(EMBEDDED_FILES):
        problems.append("embedded src/ file list mismatch")
    for name, blob in payloads.items():
        if zlib.decompress(base64.b64decode(blob)) != (src_dir / name).read_bytes():
            problems.append(f"embedded {name} is stale")
    text = render(nb)
    decoded = "\n".join(zlib.decompress(base64.b64decode(b)).decode("utf-8") for b in payloads.values())
    cells_text = "\n".join(code[1:] + ["".join(c["source"]) for c in cells if c.get("cell_type") != "code"])
    setup_text = re.sub(r"EMBEDDED_SRC_B64 = \{.*?\n\}", "", code[0], flags=re.S) if code else ""
    for pattern, label, scan_src in FORBIDDEN_PATTERNS:
        targets = [("notebook", cells_text + "\n" + setup_text)] + ([("embedded src", decoded)] if scan_src else [])
        for where, body in targets:
            if pattern.search(body):
                problems.append(f"forbidden {label} in {where}")
    info = {"code_cells": len(code), "undefined_names": len(undefined), "embedded_files": len(payloads), "bytes": len(text.encode("utf-8"))}
    return problems, info


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="audit a fresh build (and the committed notebook) without writing")
    parser.add_argument("--out", type=Path, default=None, help="write the notebook to this path instead of notebooks/")
    args = parser.parse_args(list(argv))
    nb = build_notebook_dict()
    if args.check:
        problems, info = audit(nb)
        target = args.out or DEFAULT_NOTEBOOK_PATH
        if not target.exists():
            problems.append(f"{target.name} has not been built")
        elif target.read_text(encoding="utf-8") != render(nb):
            problems.append(f"{target.name} is stale; rebuild it")
        print(json.dumps(dict(info, problems=problems, notebook=target.name), indent=1))
        return 1 if problems else 0
    out = build_notebook(args.out or DEFAULT_NOTEBOOK_PATH)
    problems, info = audit(json.loads(out.read_text(encoding="utf-8")))
    print(f"Built {out.name} ({info['bytes']:,} bytes, {info['code_cells']} code cells, undefined names: {info['undefined_names']})")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
