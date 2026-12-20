#!/usr/bin/env python3
"""v3 stdlib feature engine: multi-photo album features, gated multilingual text
families, cover-photo recommender and multilingual rewrite coach.

Pure Python stdlib, mirrored line-for-line by `web/fur_good_v3.js` (parity is
enforced by tests at `max |diff| <= 1e-12`). Builds on `src/v2_features.py`:

* `score_components` scores BOTH v2 (`schema_version` 2.x) and v3 (3.x)
  artifacts. For a v2 artifact it reproduces `v2_features.score_components`
  exactly; a v3 artifact may add text-family features and album features.
* Album features follow the v2 photo gate: `PhotoAmt <= 0` (or missing) gives
  all-zero photo AND album features, whatever was uploaded.
* No identifiers (`PetID`, `RescuerID`, `Name`) or target columns are read.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import image_quality as iq  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402

SCHEMA_VERSION = "3.0"
MODEL_TYPE = "v3_multiphoto_text_gbdt_blend"
ALBUM_FEATURE_NAMES: Tuple[str, ...] = iq.ALBUM_FEATURE_NAMES

# --------------------------------------------------------------------------
# Text feature families (each is screened separately by the nested
# RescuerID-grouped gate in src/v3_train.py; only promoted families are used)
# --------------------------------------------------------------------------

# Readiness cues: EN / MS / ZH substrings, matched on " " + normalized + " ".
READINESS_CUES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("rd_child_friendly", ("kid", "child", "kanak", "budak", "小孩", "孩子", "儿童")),
    (
        "rd_pet_friendly",
        ("other dog", "other cat", "other pet", "good with", "get along", "gets along", "mesra", "其他猫", "其他狗", "和其他"),
    ),
    ("rd_trained_skills", ("leash", "cage train", "crate", "obedien", "command", "tali", "听话")),
    (
        "rd_medical_need",
        ("special need", "blind", "deaf", "paraly", "amput", "three leg", " fiv ", " fiv+", "felv", "kurap", "buta", "lumpuh", "残", "瞎"),
    ),
    (
        "rd_rescue_story",
        ("rescued", "found", "stray", "abandon", "dumped", "jumpa", "terbiar", "dibuang", "jalanan", "流浪", "遗弃", "捡"),
    ),
    ("rd_owner_surrender", ("moving", "migrat", "relocat", "no time", "allerg", "pindah", "搬家", "过敏")),
    (
        "rd_adoption_terms",
        ("fee", "deposit", "interview", "home visit", "agreement", "serious adopter", "syarat", "temuduga", "条件", "领养费"),
    ),
    ("rd_shy_or_fierce", ("aggressive", "bite", "biting", "shy", "timid", "fierce", "garang", "gigit", "takut", "凶", "胆小", "怕生")),
    ("rd_age_detail", ("month", "week", "year", "bulan", "minggu", "tahun", "个月", "岁")),
    ("rd_food_routine", ("food", "kibble", "feed", "makan", "猫粮", "狗粮")),
)
READINESS_FEATURE_NAMES: Tuple[str, ...] = tuple(n for n, _ in READINESS_CUES) + ("rd_cue_share",)

STYLE_FEATURE_NAMES: Tuple[str, ...] = (
    "st_type_token_ratio",
    "st_digit_word_frac",
    "st_long_word_frac",
    "st_exclaim_density",
    "st_has_question",
    "st_len_bucket",
    "st_line_break_share",
    "st_char_run",
)
STYLE_LEN_EDGES: Tuple[int, ...] = (0, 10, 30, 80, 200)

MALAY_FUNCTION_WORDS = frozenset(
    ("dan", "yang", "sudah", "untuk", "sangat", "ini", "ada", "dia", "boleh", "saya", "nak", "tak", "dengan",
     "kucing", "anjing", "comel", "sihat", "manja", "sila", "kami")
)
ENGLISH_FUNCTION_WORDS = frozenset(
    ("the", "and", "is", "to", "with", "very", "he", "she", "her", "his", "for", "of", "in", "are", "will", "has",
     "this", "she's", "he's", "loves")
)
LANG_FEATURE_NAMES: Tuple[str, ...] = (
    "lg_latin_share",
    "lg_cjk_present",
    "lg_mixed_script",
    "lg_malay_density",
    "lg_english_density",
)

TEXT_FAMILIES: Dict[str, Tuple[str, ...]] = {
    "readiness": READINESS_FEATURE_NAMES,
    "style": STYLE_FEATURE_NAMES,
    "lang": LANG_FEATURE_NAMES,
}
TEXT_FAMILY_ORDER: Tuple[str, ...] = ("readiness", "style", "lang")
ALL_TEXT_FAMILY_NAMES: Tuple[str, ...] = READINESS_FEATURE_NAMES + STYLE_FEATURE_NAMES + LANG_FEATURE_NAMES


def _ascii_words(norm_text: str) -> List[str]:
    """[a-z0-9']+ runs of an already normalized (ASCII-lowercased) text."""
    words: List[str] = []
    cur: List[str] = []
    for ch in norm_text:
        if ("a" <= ch <= "z") or ("0" <= ch <= "9") or ch == "'" or ("A" <= ch <= "Z"):
            cur.append(ch)
        elif cur:
            words.append("".join(cur))
            cur = []
    if cur:
        words.append("".join(cur))
    return words


def text_family_features(description: Any) -> Dict[str, float]:
    """All v3 text-family features for one description (strict stdlib math)."""
    norm = vf.normalize_text(description)
    padded = " " + norm + " "
    feats: Dict[str, float] = {}
    hits = 0.0
    for name, terms in READINESS_CUES:
        hit = 0.0
        for term in terms:
            if term in padded:
                hit = 1.0
                break
        feats[name] = hit
        hits += hit
    feats["rd_cue_share"] = hits / len(READINESS_CUES)

    words = _ascii_words(norm)
    n_words = len(words)
    unique: Dict[str, int] = {}
    digit_words = 0
    long_words = 0
    malay = 0
    english = 0
    for w in words:
        unique[w] = 1
        has_digit = False
        for ch in w:
            if "0" <= ch <= "9":
                has_digit = True
                break
        if has_digit:
            digit_words += 1
        if len(w) >= 7:
            long_words += 1
        if w in MALAY_FUNCTION_WORDS:
            malay += 1
        if w in ENGLISH_FUNCTION_WORDS:
            english += 1
    n_exclaim = 0
    n_question = 0
    n_newline = 0
    n_cjk = 0
    n_latin = 0
    run = 1
    max_run = 0
    prev = ""
    for ch in norm:
        cp = ord(ch)
        if ch == "!":
            n_exclaim += 1
        elif ch == "?":
            n_question += 1
        elif ch == "\n":
            n_newline += 1
        if vf._is_cjk_cp(cp):
            n_cjk += 1
        elif vf._is_word_cp(cp):
            n_latin += 1
        if ch == prev:
            run += 1
        else:
            run = 1
        prev = ch
        if ch != " " and run > max_run:
            max_run = run
    bucket = 0
    for idx, edge in enumerate(STYLE_LEN_EDGES):
        if n_words > edge:
            bucket = idx + 1
    feats["st_type_token_ratio"] = (len(unique) / n_words) if n_words > 0 else 0.0
    feats["st_digit_word_frac"] = (digit_words / n_words) if n_words > 0 else 0.0
    feats["st_long_word_frac"] = (long_words / n_words) if n_words > 0 else 0.0
    feats["st_exclaim_density"] = n_exclaim / (n_words + 1.0)
    feats["st_has_question"] = 1.0 if n_question > 0 else 0.0
    feats["st_len_bucket"] = float(bucket)
    feats["st_line_break_share"] = (n_newline if n_newline < 10 else 10) / 10.0
    feats["st_char_run"] = 1.0 if max_run >= 4 else 0.0

    total_script = n_cjk + n_latin
    feats["lg_latin_share"] = (n_latin / total_script) if total_script > 0 else 0.0
    feats["lg_cjk_present"] = 1.0 if n_cjk > 0 else 0.0
    feats["lg_mixed_script"] = 1.0 if (n_cjk > 0 and n_latin > 0) else 0.0
    feats["lg_malay_density"] = (malay / n_words) if n_words > 0 else 0.0
    feats["lg_english_density"] = (english / n_words) if n_words > 0 else 0.0
    return feats


# --------------------------------------------------------------------------
# Multi-photo album features (gated exactly like the v2 cover-photo features)
# --------------------------------------------------------------------------


def sanitize_photo_metrics(metrics: Any) -> Optional[Dict[str, float]]:
    """Strictly parsed copy of one photo's metric dict, or None if any key is invalid."""
    if not isinstance(metrics, Mapping):
        return None
    out: Dict[str, float] = {}
    for key in iq.METRIC_KEYS:
        v = vf.strict_number(metrics.get(key))
        if v is None:
            return None
        out[key] = v
    return out


def valid_photo_list(items: Optional[Sequence[Any]]) -> List[Dict[str, float]]:
    """Valid photo metrics among the first 5 slots, in slot order (None/corrupt dropped).

    Shared by training (`PreparedDataV3`) and inference (`valid_album`), so the
    cover is the FIRST VALID photo on both sides: a broken/missing `-1.jpg`
    with a valid `-2.jpg` makes `-2.jpg` the cover in train, Python infer and JS.
    """
    if not isinstance(items, (list, tuple)):
        return []
    out: List[Dict[str, float]] = []
    for item in list(items)[: iq.MAX_PHOTOS_PER_PET]:
        m = sanitize_photo_metrics(item)
        if m is not None:
            out.append(m)
    return out


def valid_album(record: Mapping[str, Any]) -> List[Dict[str, float]]:
    """Decodable photos of `record["photo_album"]` in order, capped at 5."""
    raw = record.get("photo_album") if isinstance(record, Mapping) else None
    if not isinstance(raw, list):
        return []
    return valid_photo_list(raw)


def normalize_photo_inputs(record: Mapping[str, Any]) -> Dict[str, Any]:
    """Copy where a valid first album photo becomes the cover (`image_quality`)."""
    rec = dict(record)
    album = valid_album(rec)
    if album:
        rec["image_quality"] = dict(album[0])
    return rec


def album_feature_values(record: Mapping[str, Any], album_medians: Optional[Mapping[str, float]] = None) -> Dict[str, float]:
    """Album features for one listing.

    * PhotoAmt missing or <= 0 -> zeros (even with uploads), as in training
    * valid `photo_album` -> aggregate it (first photo = cover)
    * else a valid cover `image_quality` -> single-photo album
    * else training medians when known, otherwise zeros
    """
    photo = vf.strict_number(record.get("PhotoAmt")) if isinstance(record, Mapping) else None
    zeros = {k: 0.0 for k in ALBUM_FEATURE_NAMES}
    if photo is None or photo <= 0.0:
        return zeros
    album = valid_album(record)
    if not album:
        cover = sanitize_photo_metrics(record.get("image_quality"))
        if cover is not None:
            album = [cover]
    agg = iq.album_aggregate(album)
    if agg is not None:
        return agg
    if album_medians:
        return {k: float(album_medians[k]) for k in ALBUM_FEATURE_NAMES}
    return zeros


def dense_features_v3(
    record: Mapping[str, Any],
    text_logit: float = 0.0,
    include_image: bool = False,
    image_medians: Optional[Mapping[str, float]] = None,
    include_album: bool = False,
    album_medians: Optional[Mapping[str, float]] = None,
) -> Dict[str, float]:
    """v2 dense features + all v3 text families (+ album features when trained)."""
    rec = vf.sanitize_record(normalize_photo_inputs(record))
    feats = vf.dense_features(rec, text_logit=text_logit, include_image=include_image, image_medians=image_medians)
    feats.update(text_family_features(mp.AntiLeakageGuard.strip_leaky_columns(rec).get("Description")))
    if include_album:
        feats.update(album_feature_values(rec, album_medians))
    return feats


def is_v3_artifact(artifact: Mapping[str, Any]) -> bool:
    return str(artifact.get("schema_version", "")).startswith("3")


# --------------------------------------------------------------------------
# Scoring (v2 and v3 artifacts)
# --------------------------------------------------------------------------


def score_components(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> Dict[str, Any]:
    image_trained = bool(artifact.get("image_features_trained", False))
    album_trained = bool(artifact.get("album_features_trained", False)) and is_v3_artifact(artifact)
    rec = vf.sanitize_record(normalize_photo_inputs(record))
    norm = vf.normalize_text(rec.get("Description"))
    t_logit = vf.text_logit_from_artifact(norm, artifact["text_model"])
    feats = dense_features_v3(
        rec,
        text_logit=t_logit,
        include_image=image_trained,
        image_medians=artifact.get("image_medians"),
        include_album=album_trained,
        album_medians=artifact.get("album_medians"),
    )
    names = artifact["feature_names"]
    x = [feats[n] for n in names]
    z_lr, contribs = vf._linear_logit(x, artifact["linear"])
    gb = artifact["gbdt"]
    z_gb = float(gb["base"])
    for tree in gb["trees"]:
        z_gb += vf.tree_predict(tree, x)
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
        "probability": vf._sigmoid(z_cal),
        "linear_contributions": contribs,
    }


def probability(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> float:
    return score_components(record, artifact)["probability"]


def counterfactual_tips(
    record: Mapping[str, Any], artifact: Mapping[str, Any], base_prob: Optional[float] = None
) -> List[Dict[str, Any]]:
    if base_prob is None:
        base_prob = probability(record, artifact)
    out: List[Dict[str, Any]] = []
    for key, edited in vf.counterfactual_edits(record, artifact):
        p = probability(edited, artifact)
        delta = p - base_prob
        if delta < -0.001:
            out.append({"key": key, "delta": delta, "new_probability": p})
    out.sort(key=lambda item: (item["delta"], item["key"]))
    return out


# --------------------------------------------------------------------------
# Multilingual Shelter Listing Coach (rewrite suggestions with exact deltas)
# --------------------------------------------------------------------------

REWRITE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "care_clauses": {
        "en": {"prefix": "Status: ", "sep": ", ", "end": ".", "vaccinated": "vaccinated", "dewormed": "dewormed",
               "sterilized": "spayed/neutered", "healthy": "healthy"},
        "ms": {"prefix": "Status: ", "sep": ", ", "end": ".", "vaccinated": "sudah divaksin",
               "dewormed": "sudah diberi ubat cacing", "sterilized": "sudah dimandulkan", "healthy": "sihat"},
        "zh": {"prefix": "状态：", "sep": "、", "end": "。", "vaccinated": "已接种疫苗", "dewormed": "已驱虫",
               "sterilized": "已绝育", "healthy": "健康"},
    },
    "adoption_steps": {
        "en": "To adopt, contact us through this PetFinder.my listing to arrange a meet-and-greet.",
        "ms": "Untuk mengambil sebagai anak angkat, sila hubungi kami melalui iklan PetFinder.my ini untuk mengatur lawatan.",
        "zh": "有意领养请通过本 PetFinder.my 页面联系我们，预约见面。",
    },
    "rich_details": {
        "en": (
            "More about this pet: personality, daily routine, how they get along with people and other animals, "
            "and how to arrange a visit."
        ),
        "ms": "Lebih lanjut tentang haiwan ini: personaliti, rutin harian, cara ia bergaul dengan orang dan haiwan lain, dan cara mengatur lawatan.",
        "zh": "关于它的更多介绍：性格、日常作息、与人和其他动物的相处方式，以及如何预约探访。",
    },
}
REWRITE_LABELS: Dict[str, str] = {
    "rw_care_status": "State the vaccination / deworming / spay-neuter status already marked Yes in the form",
    "rw_adoption_steps": "Say how to adopt and how to arrange a visit",
    "rw_rich_details": "Add specifics (personality, routine, how the pet gets along); write only what is true",
    "rw_bilingual_en": "Add a one-line English status summary for non-Malay/Chinese readers",
}
CARE_FIELDS: Tuple[Tuple[str, str, str], ...] = vf.CARE_STATUS_FIELDS


def detect_language(norm_text: str) -> str:
    """'zh' if CJK characters dominate, 'ms' on a Malay hint, else 'en'."""
    n_cjk = 0
    for ch in norm_text:
        if vf._is_cjk_cp(ord(ch)):
            n_cjk += 1
    n_words = len(_ascii_words(norm_text))
    if n_cjk > 0 and n_cjk >= n_words:
        return "zh"
    padded = " " + norm_text + " "
    for hint in vf.MALAY_HINTS:
        if hint in padded:
            return "ms"
    return "en"


def _rewrite_templates(artifact: Mapping[str, Any]) -> Mapping[str, Any]:
    tpl = (artifact.get("counterfactual_templates") or {}).get("rewrites")
    return tpl if isinstance(tpl, Mapping) else REWRITE_TEMPLATES


def localized_care_sentence(record: Mapping[str, Any], lang: str, artifact: Mapping[str, Any]) -> str:
    """Care sentence built ONLY from structured fields marked Yes whose cue is missing."""
    rec = vf.sanitize_record(record)
    cfg = _rewrite_templates(artifact)["care_clauses"][lang]
    cues = vf.care_cue_features(vf.normalize_text(rec.get("Description")))
    clauses: List[str] = []
    for field, cue, key in CARE_FIELDS:
        v = rec.get(field)
        if v is not None and int(v) == 1 and cues[cue] < 1.0:
            clauses.append(str(cfg[key]))
    if not clauses:
        return ""
    health = rec.get("Health")
    if health is not None and int(health) == 1:
        clauses.append(str(cfg["healthy"]))
    return str(cfg["prefix"]) + str(cfg["sep"]).join(clauses) + str(cfg["end"])


def rewrite_candidates(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> List[Tuple[str, str, str]]:
    """(key, language, appended text) candidates in the listing's own language."""
    rec = vf.sanitize_record(record)
    norm = vf.normalize_text(rec.get("Description"))
    lang = detect_language(norm)
    tpl = _rewrite_templates(artifact)
    cues = vf.care_cue_features(norm)
    out: List[Tuple[str, str, str]] = []
    care = localized_care_sentence(rec, lang, artifact)
    if care:
        out.append(("rw_care_status", lang, care))
    if cues["cue_contact"] < 1.0:
        out.append(("rw_adoption_steps", lang, str(tpl["adoption_steps"][lang])))
    base = mp.extract_raw_features(rec)
    if base["desc_word_count_log"] < math.log1p(60.0):
        out.append(("rw_rich_details", lang, str(tpl["rich_details"][lang])))
    if lang != "en":
        care_en = localized_care_sentence(rec, "en", artifact)
        if care_en:
            out.append(("rw_bilingual_en", "en", care_en))
    return out


def rewrite_suggestions(
    record: Mapping[str, Any], artifact: Mapping[str, Any], base_prob: Optional[float] = None
) -> List[Dict[str, Any]]:
    """Rewrite suggestions that lower the estimate, scored exactly by the exported model."""
    if base_prob is None:
        base_prob = probability(record, artifact)
    rec = vf.sanitize_record(record)
    desc = mp._trim_text(rec.get("Description"))
    out: List[Dict[str, Any]] = []
    for key, lang, text in rewrite_candidates(rec, artifact):
        edited = dict(rec)
        edited["Description"] = vf._append_text(desc, text)
        p = probability(edited, artifact)
        delta = p - base_prob
        if delta < -0.001:
            out.append({"key": key, "lang": lang, "text": text, "delta": delta, "new_probability": p})
    out.sort(key=lambda item: (item["delta"], item["key"]))
    return out


# --------------------------------------------------------------------------
# Cover Photo Recommender
# --------------------------------------------------------------------------


def cover_photo_recommendation(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Ranks each uploaded photo (1-5) as the cover (Photo #1).

    Model scoring is active only for a photo-trained artifact AND Photo Count >= 1;
    otherwise photos are ranked by the heuristic composite quality alone and the
    estimate is not touched (Photo Count 0 gate).
    """
    album = valid_album(record)
    n = len(album)
    if n == 0:
        return None
    rec = vf.sanitize_record(record)
    photo = vf.strict_number(rec.get("PhotoAmt"))
    scoring = bool(artifact.get("image_features_trained", False)) and photo is not None and photo > 0.0
    quality = [iq.quality_composite(m) for m in album]
    candidates: List[Dict[str, Any]] = []
    for k in range(n):
        order = [k] + [j for j in range(n) if j != k]
        p: Optional[float] = None
        if scoring:
            edited = dict(rec)
            edited["photo_album"] = [album[j] for j in order]
            edited["image_quality"] = dict(album[k])
            p = probability(edited, artifact)
        candidates.append({"index": k, "quality": quality[k], "probability": p})
    best = 0
    for k in range(1, n):
        a = candidates[k]
        b = candidates[best]
        if scoring:
            if a["probability"] < b["probability"] or (a["probability"] == b["probability"] and a["quality"] > b["quality"]):
                best = k
        elif a["quality"] > b["quality"]:
            best = k
    return {
        "scoring_active": scoring,
        "current_index": 0,
        "best_index": best,
        "quality_lift": quality[best] - quality[0],
        "probability_delta": (candidates[best]["probability"] - candidates[0]["probability"]) if scoring else None,
        "candidates": candidates,
    }


def score_v3(record: Mapping[str, Any], artifact: Mapping[str, Any], with_tips: bool = True) -> Dict[str, Any]:
    comp = score_components(record, artifact)
    prob = comp["probability"]
    contribs = sorted(
        ({"feature": n, "contribution": c} for n, c in zip(comp["names"], comp["linear_contributions"])),
        key=lambda item: (-abs(item["contribution"]), item["feature"]),
    )
    result = {
        "urgency_probability": prob,
        "urgency_tier": vf._tier(prob, artifact),
        "text_logit": comp["text_logit"],
        "z_linear": comp["z_linear"],
        "z_gbdt": comp["z_gbdt"],
        "z_calibrated": comp["z_calibrated"],
        "is_synthetic": artifact.get("is_synthetic") is not False or artifact.get("data_source") != "kaggle_historical_csv",
        "image_features_trained": bool(artifact.get("image_features_trained", False)),
        "album_features_trained": bool(artifact.get("album_features_trained", False)) and is_v3_artifact(artifact),
        "feature_contributions": contribs[:8],
    }
    if with_tips:
        result["counterfactual_tips"] = counterfactual_tips(record, artifact, prob)
        result["rewrite_suggestions"] = rewrite_suggestions(record, artifact, prob)
        result["cover_recommendation"] = cover_photo_recommendation(record, artifact)
    return result


def feature_names_v3(
    text_families: Sequence[str], image_trained: bool = False, album_trained: bool = False, vision_teacher: bool = False
) -> Tuple[str, ...]:
    """Ordered dense feature names: v2 `full` (+photo) + promoted text families (+album)."""
    names: Tuple[str, ...] = vf.feature_names_for("full", image_trained=image_trained)
    for fam in TEXT_FAMILY_ORDER:
        if fam in text_families:
            names = names + TEXT_FAMILIES[fam]
    if album_trained:
        names = names + ALBUM_FEATURE_NAMES
    if vision_teacher:
        names = names + ("vision_teacher_logit",)
    mp.AntiLeakageGuard.assert_no_leakage(names)
    return names
