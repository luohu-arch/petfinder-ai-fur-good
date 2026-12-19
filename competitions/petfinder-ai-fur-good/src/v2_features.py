#!/usr/bin/env python3
"""v2 stdlib feature engine and exported-ensemble inference for AI Fur Good.

Everything in this module is pure Python stdlib so it runs on any Python 3.9+
and is mirrored line-for-line by `web/fur_good_v2.js` (browser + Node). The
parity contract is enforced by tests (`max_abs_diff < 1e-6`):

* `normalize_text` / `tokenize`: ASCII-only lowercasing, ASCII/Latin word
  tokens + padded char 4-grams, CJK unigrams/bigrams, emoji tokens.
* `care_cue_features`: EN / MS / ZH substring cues for vaccination, deworming,
  spay-neuter, house training, personality, contact readiness, medical notes.
* `dense_features`: v1 leak-guarded features + domain interactions.
* `score_v2`: TF-IDF text logit -> standardized logistic + compact GBDT trees
  -> blended, Platt-calibrated probability, plus counterfactual listing tips.

No identifiers (`PetID`, `RescuerID`, `Name`) or target columns are ever read:
rows are stripped by `AntiLeakageGuard` before any feature is computed.
"""

from __future__ import annotations

import math
import sys
from array import array
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import model_pipeline as mp  # noqa: E402

SCHEMA_VERSION = "2.0"
MODEL_TYPE = "v2_text_logistic_gbdt_calibrated_blend"

# --------------------------------------------------------------------------
# Text normalization & tokenization (mirrored in web/fur_good_v2.js)
# --------------------------------------------------------------------------

MIN_WORD_LEN = 2
MAX_WORD_LEN = 30
CHAR_NGRAM = 4


# --------------------------------------------------------------------------
# Strict input sanitization (identical rule in web/fur_good_v2.js)
# --------------------------------------------------------------------------

import re as _re  # noqa: E402

STRICT_NUMBER = _re.compile(r"[+-]?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")
NUMERIC_FIELDS: Tuple[str, ...] = (
    "Type", "Age", "Breed1", "Breed2", "Gender", "Color1", "Color2", "Color3",
    "MaturitySize", "FurLength", "Vaccinated", "Dewormed", "Sterilized", "Health",
    "Quantity", "Fee", "VideoAmt", "PhotoAmt",
)


def strict_number(value: Any) -> Optional[float]:
    """Finite number from an int/float or a strictly formatted decimal string, else None.

    Rejects booleans, whitespace, hex, underscores, 'nan'/'inf' and overflow so
    Python float() and JS Number() can never disagree.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            v = float(value)
        except OverflowError:
            return None
        return v if math.isfinite(v) else None
    if isinstance(value, str) and STRICT_NUMBER.fullmatch(value):
        v = float(value)
        return v if math.isfinite(v) else None
    return None


def sanitize_record(record: Mapping[str, Any]) -> Dict[str, Any]:
    """Copy with numeric fields strictly parsed (invalid -> removed -> default) and a
    string-only Description, so downstream v1/v2 feature code sees identical inputs
    in Python and JS."""
    out: Dict[str, Any] = dict(record)
    for key in NUMERIC_FIELDS:
        if key in out:
            v = strict_number(out[key])
            if v is None:
                del out[key]
            else:
                out[key] = v
    if not isinstance(out.get("Description"), str):
        out["Description"] = ""
    return out


def _is_word_cp(cp: int) -> bool:
    return (
        (97 <= cp <= 122)
        or (48 <= cp <= 57)
        or (0xC0 <= cp <= 0x24F and cp != 0xD7 and cp != 0xF7)
    )


def _is_cjk_cp(cp: int) -> bool:
    return (
        (0x3400 <= cp <= 0x4DBF)
        or (0x4E00 <= cp <= 0x9FFF)
        or (0xF900 <= cp <= 0xFAFF)
    )


def _is_emoji_cp(cp: int) -> bool:
    return (0x1F000 <= cp <= 0x1FAFF) or (0x2600 <= cp <= 0x27BF)


def normalize_text(value: Any) -> str:
    """Trims (v1 rules) and lowercases ASCII A-Z only (no locale/Unicode folding)."""
    text = mp._trim_text(value)
    out: List[str] = []
    for ch in text:
        if "A" <= ch <= "Z":
            out.append(chr(ord(ch) + 32))
        else:
            out.append(ch)
    return "".join(out)


def tokenize(norm_text: str) -> List[str]:
    """Deterministic multilingual tokenizer (input must come from normalize_text)."""
    tokens: List[str] = []
    word: List[str] = []
    cjk: List[str] = []

    def flush_word() -> None:
        if not word:
            return
        w = "".join(word)
        word.clear()
        if MIN_WORD_LEN <= len(w) <= MAX_WORD_LEN:
            tokens.append(w)
            padded = "_" + w + "_"
            for i in range(len(padded) - CHAR_NGRAM + 1):
                tokens.append("#" + padded[i : i + CHAR_NGRAM])

    def flush_cjk() -> None:
        if not cjk:
            return
        for c in cjk:
            tokens.append(c)
        for i in range(len(cjk) - 1):
            tokens.append(cjk[i] + cjk[i + 1])
        cjk.clear()

    for ch in norm_text:
        cp = ord(ch)
        if _is_word_cp(cp):
            flush_cjk()
            word.append(ch)
        elif _is_cjk_cp(cp):
            flush_word()
            cjk.append(ch)
        else:
            flush_word()
            flush_cjk()
            if _is_emoji_cp(cp):
                tokens.append(ch)
    flush_word()
    flush_cjk()
    return tokens


def count_tokens(tokens: Sequence[str]) -> Dict[str, int]:
    """Insertion-ordered term counts (same order as a JS Map)."""
    counts: Dict[str, int] = {}
    for t in tokens:
        counts[t] = counts.get(t, 0) + 1
    return counts


# --------------------------------------------------------------------------
# Multilingual care-completeness cues (EN / MS / ZH), substring matching
# --------------------------------------------------------------------------

CARE_CUES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("cue_vaccinated", ("vaccin", "vaksin", "疫苗")),
    ("cue_dewormed", ("deworm", "de-worm", "cacing", "驱虫")),
    ("cue_sterilized", ("steril", "spay", "neuter", "mandul", "绝育", "结扎")),
    (
        "cue_house_trained",
        ("toilet", "potty", "litter", "house train", "housetrain", "house-train", "berak", "kencing", "猫砂", "定点"),
    ),
    (
        "cue_personality",
        ("friendly", "playful", "gentle", "loving", "affection", "active", "calm", "manja", "jinak", "aktif", "comel", "亲人", "温顺", "活泼", "可爱"),
    ),
    ("cue_contact", ("call", "whatsapp", "sms", "contact", "hubungi", "telefon", "联系")),
    ("cue_medical", ("vet", "clinic", "klinik", "medic", "treatment", "rawatan", "sakit", "sick", "injur", "兽医")),
    ("cue_urgent", ("urgent", "segera", "asap", "紧急")),
    ("cue_adopt", ("adopt", "angkat", "forever home", "领养")),
)

MALAY_HINTS: Tuple[str, ...] = (" dan ", " yang ", " sudah ", " untuk ", " sangat ", "kucing", "anjing", "comel")

CARE_COMPLETENESS_CUES: Tuple[str, ...] = (
    "cue_vaccinated",
    "cue_dewormed",
    "cue_sterilized",
    "cue_house_trained",
    "cue_personality",
    "cue_contact",
    "cue_medical",
)


def care_cue_features(norm_text: str) -> Dict[str, float]:
    feats: Dict[str, float] = {}
    for name, terms in CARE_CUES:
        hit = 0.0
        for term in terms:
            if term in norm_text:
                hit = 1.0
                break
        feats[name] = hit
    completeness = 0.0
    for name in CARE_COMPLETENESS_CUES:
        completeness += feats[name]
    feats["care_completeness"] = completeness / len(CARE_COMPLETENESS_CUES)

    n_cjk = 0
    n_emoji = 0
    for ch in norm_text:
        cp = ord(ch)
        if _is_cjk_cp(cp):
            n_cjk += 1
        elif _is_emoji_cp(cp):
            n_emoji += 1
    padded = " " + norm_text + " "
    malay = 0.0
    for hint in MALAY_HINTS:
        if hint in padded:
            malay = 1.0
            break
    feats["text_cjk_log"] = math.log1p(n_cjk)
    feats["text_emoji_count"] = float(min(n_emoji, 10))
    feats["text_has_malay"] = malay
    return feats


CUE_FEATURE_NAMES: Tuple[str, ...] = tuple(name for name, _ in CARE_CUES) + (
    "care_completeness",
    "text_cjk_log",
    "text_emoji_count",
    "text_has_malay",
)

# --------------------------------------------------------------------------
# Tabular domain interactions
# --------------------------------------------------------------------------

V1_BASE_FEATURE_NAMES: Tuple[str, ...] = mp.TABULAR_AND_TEXT_FEATURE_NAMES

AGE_BUCKET_EDGES: Tuple[float, ...] = (3.0, 6.0, 12.0, 36.0, 72.0)

TABULAR_V2_EXTRA_NAMES: Tuple[str, ...] = (
    "age_months_capped",
    "age_bucket",
    "is_pure_breed",
    "fee_tier",
    "fee_per_pet_log",
    "photo_saturation",
    "photos_per_pet_log",
    "health_unsure_frac",
    "health_no_frac",
    "health_level",
    "color_count",
    "fur_length",
    "maturity_size",
    "gender_code",
    "dog_x_age_log",
    "dog_x_size",
    "desc_words_per_pet_log",
    "desc_len_x_photo",
) + tuple(f"sa_{sp}_{b}" for sp in ("dog", "cat") for b in range(6))


def _age_bucket(age: float) -> int:
    for idx, edge in enumerate(AGE_BUCKET_EDGES):
        if age <= edge:
            return idx
    return len(AGE_BUCKET_EDGES)


def _fee_tier(fee: float) -> float:
    if fee <= 0.0:
        return 0.0
    if fee <= 50.0:
        return 1.0
    if fee <= 150.0:
        return 2.0
    if fee <= 300.0:
        return 3.0
    return 4.0


def tabular_v2_extras(row: Mapping[str, Any], base: Mapping[str, float]) -> Dict[str, float]:
    safe = mp.AntiLeakageGuard.strip_leaky_columns(row)
    pf = mp._parse_float
    pet_type = pf(safe.get("Type"), default=1.0)
    age = max(0.0, pf(safe.get("Age"), default=12.0))
    breed1 = pf(safe.get("Breed1"), default=0.0)
    breed2 = pf(safe.get("Breed2"), default=0.0)
    gender = pf(safe.get("Gender"), default=1.0)
    maturity = pf(safe.get("MaturitySize"), default=2.0)
    fur = pf(safe.get("FurLength"), default=2.0)
    vacc = pf(safe.get("Vaccinated"), default=3.0)
    dew = pf(safe.get("Dewormed"), default=3.0)
    ster = pf(safe.get("Sterilized"), default=3.0)
    health = pf(safe.get("Health"), default=1.0)
    quantity = max(1.0, pf(safe.get("Quantity"), default=1.0))
    fee = max(0.0, pf(safe.get("Fee"), default=0.0))
    photo = max(0.0, pf(safe.get("PhotoAmt"), default=0.0))
    colors = 0.0
    for col in ("Color1", "Color2", "Color3"):
        if pf(safe.get(col), default=0.0) > 0.0:
            colors += 1.0

    is_dog = 1.0 if int(pet_type) == 1 else 0.0
    b1 = int(breed1)
    b2 = int(breed2)
    is_pure = 1.0 if (b1 > 0 and b1 != 307 and (b2 == 0 or b2 == b1)) else 0.0
    unsure = (
        (1.0 if int(vacc) == 3 else 0.0)
        + (1.0 if int(dew) == 3 else 0.0)
        + (1.0 if int(ster) == 3 else 0.0)
    ) / 3.0
    no_frac = (
        (1.0 if int(vacc) == 2 else 0.0)
        + (1.0 if int(dew) == 2 else 0.0)
        + (1.0 if int(ster) == 2 else 0.0)
    ) / 3.0
    bucket = _age_bucket(age)
    photo_sat = 1.0 - math.exp(-photo / 4.0)
    word_log = base["desc_word_count_log"]
    words = float(len(mp.WORD_PATTERN.findall(mp._trim_text(safe.get("Description")))))

    feats: Dict[str, float] = {
        "age_months_capped": min(age, 255.0),
        "age_bucket": float(bucket),
        "is_pure_breed": is_pure,
        "fee_tier": _fee_tier(fee),
        "fee_per_pet_log": math.log1p(fee / quantity),
        "photo_saturation": photo_sat,
        "photos_per_pet_log": math.log1p(photo / quantity),
        "health_unsure_frac": unsure,
        "health_no_frac": no_frac,
        "health_level": float(min(max(int(health), 1), 3)),
        "color_count": colors,
        "fur_length": float(min(max(int(fur), 0), 3)),
        "maturity_size": float(min(max(int(maturity), 0), 4)),
        "gender_code": float(min(max(int(gender), 1), 3)),
        "dog_x_age_log": is_dog * base["age_months_log"],
        "dog_x_size": is_dog * base["size_large"],
        "desc_words_per_pet_log": math.log1p(words / quantity),
        "desc_len_x_photo": word_log * photo_sat,
    }
    for sp_idx, sp in enumerate(("dog", "cat")):
        sp_flag = is_dog if sp_idx == 0 else 1.0 - is_dog
        for b in range(6):
            feats[f"sa_{sp}_{b}"] = sp_flag * (1.0 if bucket == b else 0.0)
    return feats


# --------------------------------------------------------------------------
# Image-quality feature names (values come from src/image_quality.py or the
# browser Canvas extractor; only fused when the artifact was trained on real
# historical photos)
# --------------------------------------------------------------------------

IMAGE_V2_FEATURE_NAMES: Tuple[str, ...] = (
    "img_present",
    "img_res_adequacy",
    "img_aspect_balance",
    "img_luminance",
    "img_exposure",
    "img_contrast",
    "img_dynamic_range",
    "img_sharpness",
    "img_edge_density",
    "img_center_vibrancy",
)

IMAGE_METRIC_KEYS: Tuple[str, ...] = IMAGE_V2_FEATURE_NAMES[1:]

TEXT_LOGIT_FEATURE = "text_logit"


def image_feature_values(
    record: Mapping[str, Any], image_medians: Optional[Mapping[str, float]] = None
) -> Dict[str, float]:
    """Photo-quality features for one listing.

    * PhotoAmt missing or <= 0 -> zeros (img_present = 0), even if metrics were
      uploaded: every PhotoAmt == 0 training listing had no photo, so
      img_present = 1 with PhotoAmt == 0 is outside the training data
    * uploaded / extracted metrics present -> use them (img_present = 1)
    * no metrics and training medians known -> impute the training-median
      photo (img_present = 1), exactly as in training
    * otherwise -> zeros (img_present = 0)
    """
    feats: Dict[str, float] = {}
    photo = strict_number(record.get("PhotoAmt")) if isinstance(record, Mapping) else None
    if photo is None or photo <= 0.0:
        feats["img_present"] = 0.0
        for key in IMAGE_METRIC_KEYS:
            feats[key] = 0.0
        return feats
    metrics = record.get("image_quality") if isinstance(record, Mapping) else None
    values: Dict[str, float] = {}
    present = isinstance(metrics, Mapping)
    if present:
        for key in IMAGE_METRIC_KEYS:
            v = strict_number(metrics.get(key))  # type: ignore[union-attr]
            if v is None:
                present = False
                break
            values[key] = v
    if present:
        feats["img_present"] = 1.0
        for key in IMAGE_METRIC_KEYS:
            feats[key] = values[key]
        return feats
    if image_medians:
        feats["img_present"] = 1.0
        for key in IMAGE_METRIC_KEYS:
            feats[key] = float(image_medians[key])
        return feats
    feats["img_present"] = 0.0
    for key in IMAGE_METRIC_KEYS:
        feats[key] = 0.0
    return feats


def feature_names_for(stage: str, image_trained: bool = False) -> Tuple[str, ...]:
    """Ordered dense feature names for an ablation stage."""
    names: Tuple[str, ...] = V1_BASE_FEATURE_NAMES
    if stage in ("interactions", "text", "full"):
        names = names + TABULAR_V2_EXTRA_NAMES
    if stage in ("text", "full"):
        names = names + CUE_FEATURE_NAMES + (TEXT_LOGIT_FEATURE,)
    if stage == "full" and image_trained:
        names = names + IMAGE_V2_FEATURE_NAMES
    mp.AntiLeakageGuard.assert_no_leakage(names)
    return names


def dense_features(
    record: Mapping[str, Any],
    text_logit: float = 0.0,
    include_image: bool = False,
    image_medians: Optional[Mapping[str, float]] = None,
) -> Dict[str, float]:
    """All dense v2 features for one row (text_logit supplied by caller)."""
    record = sanitize_record(record)
    base = mp.extract_raw_features(record)
    feats: Dict[str, float] = {name: base[name] for name in V1_BASE_FEATURE_NAMES}
    feats.update(tabular_v2_extras(record, base))
    norm = normalize_text(mp.AntiLeakageGuard.strip_leaky_columns(record).get("Description"))
    feats.update(care_cue_features(norm))
    feats[TEXT_LOGIT_FEATURE] = text_logit
    if include_image:
        feats.update(image_feature_values(record, image_medians))
    return feats


# --------------------------------------------------------------------------
# Exported-artifact inference (identical math in web/fur_good_v2.js)
# --------------------------------------------------------------------------

_F32 = array("f", [0.0])


def fround(x: float) -> float:
    """Rounds to float32 exactly like JS Math.fround (sklearn trees compare in float32)."""
    _F32[0] = x
    return _F32[0]


def text_logit_from_artifact(norm_text: str, text_art: Mapping[str, Any]) -> float:
    counts = count_tokens(tokenize(norm_text))
    vocab = text_art["vocab"]
    sq = 0.0
    dot = 0.0
    for term, tf in counts.items():
        entry = vocab.get(term)
        if entry is None:
            continue
        w = (1.0 + math.log(tf)) * entry[0]
        sq += w * w
        dot += w * entry[1]
    z = float(text_art["intercept"])
    if sq > 0.0:
        z += dot / math.sqrt(sq)
    return z


def tree_predict(tree: Sequence[Any], x: Sequence[float]) -> float:
    node = 0
    while True:
        item = tree[node]
        if not isinstance(item, list):
            return float(item)
        if fround(x[item[0]]) <= item[1]:
            node = item[2]
        else:
            node = item[3]


def _linear_logit(x: Sequence[float], lin: Mapping[str, Any]) -> Tuple[float, List[float]]:
    z = float(lin["intercept"])
    contribs: List[float] = []
    for xi, m, s, w in zip(x, lin["means"], lin["stds"], lin["coef"]):
        std = max(-8.0, min(8.0, (xi - m) / s))
        c = w * std
        contribs.append(c)
        z += c
    return z, contribs


def _sigmoid(z: float) -> float:
    return mp._sigmoid(z)


def score_components(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> Dict[str, Any]:
    image_trained = bool(artifact.get("image_features_trained", False))
    record = sanitize_record(record)
    norm = normalize_text(record.get("Description"))
    t_logit = text_logit_from_artifact(norm, artifact["text_model"])
    feats = dense_features(
        record, text_logit=t_logit, include_image=image_trained, image_medians=artifact.get("image_medians")
    )
    names = artifact["feature_names"]
    x = [feats[n] for n in names]
    z_lr, contribs = _linear_logit(x, artifact["linear"])
    gb = artifact["gbdt"]
    z_gb = float(gb["base"])
    for tree in gb["trees"]:
        z_gb += tree_predict(tree, x)
    blend = artifact["blend"]
    w = float(blend["w_linear"])
    z_blend = w * z_lr + (1.0 - w) * z_gb
    z_cal = float(blend["platt_a"]) + float(blend["platt_b"]) * z_blend
    return {
        "x": x,
        "names": names,
        "text_logit": t_logit,
        "z_linear": z_lr,
        "z_gbdt": z_gb,
        "z_blend": z_blend,
        "z_calibrated": z_cal,
        "probability": _sigmoid(z_cal),
        "linear_contributions": contribs,
    }


def _tier(prob: float, artifact: Mapping[str, Any]) -> str:
    thr = artifact.get("thresholds") or {}
    if prob >= float(thr.get("high", 0.65)):
        return "high"
    if prob >= float(thr.get("medium", 0.40)):
        return "medium"
    return "low"


def _append_text(desc: str, extra: str) -> str:
    return desc + " " + extra if desc else extra


CARE_STATUS_FIELDS: Tuple[Tuple[str, str, str], ...] = (
    ("Vaccinated", "cue_vaccinated", "vaccinated"),
    ("Dewormed", "cue_dewormed", "dewormed"),
    ("Sterilized", "cue_sterilized", "sterilized"),
)


def care_status_sentence(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> str:
    """Sentence built ONLY from structured fields marked Yes (=1) whose cue is missing.

    Returns "" when no such field exists (the tip is then not offered). The
    "healthy" clause is added only when Health == 1 (Health records health, not
    a vet check, so any "vet-checked and " wording in an older template is
    dropped at runtime; the JS mirror does the same).
    """
    rec = sanitize_record(record)
    clauses_cfg = (artifact.get("counterfactual_templates") or {}).get("care_clauses") or {}
    cues = care_cue_features(normalize_text(rec.get("Description")))
    clauses: List[str] = []
    for field, cue, key in CARE_STATUS_FIELDS:
        v = rec.get(field)
        if v is not None and int(v) == 1 and cues[cue] < 1.0:
            clauses.append(str(clauses_cfg.get(key, key)))
    if not clauses:
        return ""
    health = rec.get("Health")
    if health is not None and int(health) == 1 and "healthy" in clauses_cfg:
        clauses.append(str(clauses_cfg["healthy"]).replace("vet-checked and ", ""))
    return str(clauses_cfg.get("prefix", "Status: ")) + ", ".join(clauses) + "."


def counterfactual_edits(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    """Candidate listing edits (identical rules in JS). Returns (key, edited_record)."""
    templates = artifact.get("counterfactual_templates") or {}
    edits: List[Tuple[str, Dict[str, Any]]] = []
    rec = sanitize_record(record)
    desc = mp._trim_text(rec.get("Description"))
    base = mp.extract_raw_features(rec)

    care = care_status_sentence(rec, artifact)
    if care:
        edited = dict(rec)
        edited["Description"] = _append_text(desc, care)
        edits.append(("care_status", edited))
    if base["desc_word_count_log"] < math.log1p(60.0):
        edited = dict(rec)
        edited["Description"] = _append_text(desc, str(templates.get("rich_description", "")))
        edits.append(("rich_description", edited))
    photo = rec.get("PhotoAmt")
    if photo is None or max(0.0, photo) < 5.0:
        edited = dict(rec)
        edited["PhotoAmt"] = 5.0
        edits.append(("more_photos", edited))
    video = rec.get("VideoAmt")
    if video is None or max(0.0, video) <= 0.0:
        edited = dict(rec)
        edited["VideoAmt"] = 1.0
        edits.append(("add_video", edited))
    fee = rec.get("Fee")
    if fee is not None and fee > 0.0:
        edited = dict(rec)
        edited["Fee"] = 0.0
        edits.append(("waive_fee", edited))
    return edits


def counterfactual_tips(record: Mapping[str, Any], artifact: Mapping[str, Any], base_prob: Optional[float] = None) -> List[Dict[str, Any]]:
    if base_prob is None:
        base_prob = score_components(record, artifact)["probability"]
    out: List[Dict[str, Any]] = []
    for key, edited in counterfactual_edits(record, artifact):
        p = score_components(edited, artifact)["probability"]
        delta = p - base_prob
        if delta < -0.001:
            out.append({"key": key, "delta": delta, "new_probability": p})
    out.sort(key=lambda item: (item["delta"], item["key"]))
    return out


def score_v2(record: Mapping[str, Any], artifact: Mapping[str, Any], with_tips: bool = True) -> Dict[str, Any]:
    comp = score_components(record, artifact)
    prob = comp["probability"]
    contribs = sorted(
        (
            {"feature": n, "contribution": c}
            for n, c in zip(comp["names"], comp["linear_contributions"])
        ),
        key=lambda item: (-abs(item["contribution"]), item["feature"]),
    )
    result = {
        "urgency_probability": prob,
        "urgency_tier": _tier(prob, artifact),
        "text_logit": comp["text_logit"],
        "z_linear": comp["z_linear"],
        "z_gbdt": comp["z_gbdt"],
        "z_calibrated": comp["z_calibrated"],
        # Same fail-closed rule as JS: real only if explicitly non-synthetic AND
        # sourced from the official historical CSV.
        "is_synthetic": artifact.get("is_synthetic") is not False
        or artifact.get("data_source") != "kaggle_historical_csv",
        "image_features_trained": bool(artifact.get("image_features_trained", False)),
        "feature_contributions": contribs[:8],
    }
    if with_tips:
        result["counterfactual_tips"] = counterfactual_tips(record, artifact, prob)
    return result
