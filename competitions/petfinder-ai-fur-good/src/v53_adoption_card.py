"""AI Fur Good v5.3 adoption fundraising card and photo enhancement preview: pure CPU, stdlib only, default OFF.

This is the Python twin of ``src/web_v53/adoption_card_v53.js``. Both sides compute the same card layout, cost
breakdown, share text, exposure lookup table and composition crop from the same integer rules, and
``tests/fixtures/v53_card_parity.json`` (written by this module) is checked by the Node test, so the browser
module and this twin cannot drift apart. Nothing under web/v52, web/v51, web/v5 or the site root loads the
browser module; it is a standalone default-off module for a later v5.3 release.

1. Trilingual card (``build_card_spec``): English, Bahasa Melayu and Simplified Chinese, for the formats people
   share in Malaysia (WhatsApp status 1080x1920, Instagram story 1080x1920, square 1080x1080, portrait
   1080x1350). The card is a digital image only. It shows coarse listing facts (species, age, gender, vaccinated,
   sterilised, state), an optional short nickname, and for risk bands R1-R3 the illustrative campaign cost lines
   in integer sen (the same tier rules and amounts as the v5.1 ``urgent_rescue_tier.js``). Every card carries a
   "simulated demo" watermark and a disclaimer that no payment is collected and the shelter confirms amounts
   with a vet quote. There are no payment fields, links, phone numbers or IDs; any input that looks like an ID
   (a run of 9 or more hex characters) is refused.
   Text is measured with a fixed integer width model (CJK 1.0 em, others 0.28-0.90 em), not with the device's
   fonts, so line breaks are identical on every device and in both languages of the code.

2. Photo enhancement preview (``enhance_preview``): luminance histogram (integer BT.601 weights), a 2% / 98%
   percentile stretch with gain capped at 2.5x, a gamma that moves the mean toward mid-grey (clamped to
   [0.67, 1.5], rounded to 3 decimals), one 256-entry lookup table applied to R, G and B, and a composition crop
   for the target format that puts the gradient-energy centroid on the nearest third (or centre) line. It also
   returns a cost ledger: pixel operations, 0 GPU hours, 0 network requests, 0 uploads, $0.

Both tools refuse to run unless the caller passes ``enabled=True`` (CLI: ``--enable``).
"""

from __future__ import annotations

import math
import re
import unicodedata

SCHEMA_CARD = "furgood-v53-adoption-card/1"
SCHEMA_ENHANCE = "furgood-v53-photo-enhance/1"

#: Both v5.3 tools are OFF unless a caller opts in explicitly.
DEFAULT_FLAGS = {"adoption_card": False, "photo_enhance": False}

LANGS = ("en", "ms", "zh")
FORMATS = {
    "wa_status": (1080, 1920, (9, 16)),
    "ig_story": (1080, 1920, (9, 16)),
    "ig_square": (1080, 1080, (1, 1)),
    "ig_portrait": (1080, 1350, (4, 5)),
}
#: Photo box height as a fraction (per mille) of the card height, before any shrink-to-fit.
PHOTO_PERMILLE = {"wa_status": 480, "ig_story": 480, "ig_square": 340, "ig_portrait": 400}
MARGIN = 72
BLOCK_GAP = 16
PHOTO_GAP = 40
PHOTO_MIN = 200
PHOTO_STEP = 40
#: Text size scales (percent) tried in order when the text does not fit beside a PHOTO_MIN photo.
TEXT_SCALES = (100, 85, 72)
MAX_NICKNAME = 24
MAX_AGE_MONTHS = 300
MAX_PIXELS = 4_000_000
MAX_SIDE = 8192
ELLIPSIS = "\u2026"

#: PetFinder.my state codes (public state_labels.csv) -> display name per language.
STATES = {
    41336: ("Johor", "Johor", "柔佛"), 41325: ("Kedah", "Kedah", "吉打"), 41367: ("Kelantan", "Kelantan", "吉兰丹"),
    41401: ("Kuala Lumpur", "Kuala Lumpur", "吉隆坡"), 41415: ("Labuan", "Labuan", "纳闽"),
    41324: ("Melaka", "Melaka", "马六甲"), 41332: ("Negeri Sembilan", "Negeri Sembilan", "森美兰"),
    41335: ("Pahang", "Pahang", "彭亨"), 41330: ("Perak", "Perak", "霹雳"), 41380: ("Perlis", "Perlis", "玻璃市"),
    41327: ("Pulau Pinang", "Pulau Pinang", "槟城"), 41345: ("Sabah", "Sabah", "沙巴"),
    41342: ("Sarawak", "Sarawak", "砂拉越"), 41326: ("Selangor", "Selangor", "雪兰莪"),
    41361: ("Terengganu", "Terengganu", "登嘉楼"),
}

#: Campaign tier rules and integer-sen amounts, identical to web/v51/urgent_rescue_tier.js (R0: no campaign).
TIER_RULES = (
    ("R1", "any", "food", (("dry_food_month", 15000),)),
    ("R2", "not_sterilised", "spay_neuter", (("spay_neuter", 25000),)),
    ("R2", "not_vaccinated", "medical", (("vaccination", 12000), ("deworming", 3000))),
    ("R2", "else", "food", (("dry_food_month", 15000), ("foster_supplies", 10000))),
    ("R3", "any", "foster", (("foster_board_month", 20000), ("foster_board_month", 20000), ("foster_supplies", 10000))),
)

STR = {
    "en": {
        "kicker": "Looking for a home \u00b7 {state}", "title_named": "Adopt {name}",
        "title_unnamed": "Adopt this {species}", "species_dog": "dog", "species_cat": "cat",
        "age_month": "1 month", "age_months": "{n} months", "age_year": "1 year", "age_years": "{n} years",
        "gender_male": "Male", "gender_female": "Female", "gender_mixed": "Mixed group",
        "vacc_yes": "Vaccinated", "vacc_no": "Not yet vaccinated",
        "steril_yes": "Sterilised", "steril_no": "Not sterilised",
        "facts": "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
        "heading": "Illustrative care costs", "no_campaign": "No campaign suggested for this listing.",
        "item_dry_food_month": "Dry food, 1 month", "item_spay_neuter": "Spay / neuter",
        "item_vaccination": "Vaccination", "item_deworming": "Deworming", "item_foster_supplies": "Foster supplies",
        "item_foster_board_month": "Foster boarding, 1 month", "item_line": "{label} \u2014 {amount}",
        "total": "Total (estimate): {amount}",
        "disclaimer": "Simulated demo card. Amounts are illustrative; the shelter confirms them with a vet quote. "
                      "No payment is collected here.",
        "cta": "Ask the shelter about adoption through its PetFinder.my listing.",
        "watermark": "SIMULATED \u00b7 DEMO",
    },
    "ms": {
        "kicker": "Mencari rumah \u00b7 {state}", "title_named": "Jom adopsi {name}",
        "title_unnamed": "Jom adopsi {species} ini", "species_dog": "anjing", "species_cat": "kucing",
        "age_month": "1 bulan", "age_months": "{n} bulan", "age_year": "1 tahun", "age_years": "{n} tahun",
        "gender_male": "Jantan", "gender_female": "Betina", "gender_mixed": "Kumpulan campuran",
        "vacc_yes": "Sudah divaksin", "vacc_no": "Belum divaksin",
        "steril_yes": "Sudah dimandulkan", "steril_no": "Belum dimandulkan",
        "facts": "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
        "heading": "Anggaran kos penjagaan (ilustrasi)", "no_campaign": "Tiada kempen dicadangkan untuk senarai ini.",
        "item_dry_food_month": "Makanan kering, 1 bulan", "item_spay_neuter": "Pemandulan",
        "item_vaccination": "Vaksinasi", "item_deworming": "Ubat cacing",
        "item_foster_supplies": "Bekalan jagaan sementara", "item_foster_board_month": "Jagaan sementara, 1 bulan",
        "item_line": "{label} \u2014 {amount}", "total": "Jumlah (anggaran): {amount}",
        "disclaimer": "Kad demo simulasi. Jumlah adalah ilustrasi; pihak shelter mengesahkannya dengan sebut harga "
                      "doktor haiwan. Tiada bayaran dikutip di sini.",
        "cta": "Tanya pihak shelter tentang adopsi melalui senarai PetFinder.my.",
        "watermark": "SIMULASI \u00b7 DEMO",
    },
    "zh": {
        "kicker": "正在寻找家 \u00b7 {state}", "title_named": "领养{name}", "title_unnamed": "领养这只{species}",
        "species_dog": "狗狗", "species_cat": "猫咪",
        "age_month": "1个月", "age_months": "{n}个月", "age_year": "1岁", "age_years": "{n}岁",
        "gender_male": "公", "gender_female": "母", "gender_mixed": "混合组",
        "vacc_yes": "已接种疫苗", "vacc_no": "未接种疫苗", "steril_yes": "已绝育", "steril_no": "未绝育",
        "facts": "{age} \u00b7 {gender} \u00b7 {vacc} \u00b7 {steril}",
        "heading": "护理费用示例（估算）", "no_campaign": "此刊登暂无建议的筹款活动。",
        "item_dry_food_month": "干粮（1个月）", "item_spay_neuter": "绝育手术", "item_vaccination": "疫苗接种",
        "item_deworming": "驱虫", "item_foster_supplies": "寄养用品", "item_foster_board_month": "寄养（1个月）",
        "item_line": "{label} \u2014 {amount}", "total": "合计（估算）：{amount}",
        "disclaimer": "模拟演示卡片。金额仅为示例，由收容所根据兽医报价确认。此处不收取任何款项。",
        "cta": "请通过 PetFinder.my 上的刊登信息向收容所咨询领养。",
        "watermark": "模拟 \u00b7 演示",
    },
}

LISTING_KEYS = ("species", "age_months", "gender", "vaccinated", "sterilised", "state", "risk_band", "nickname")
REQUIRED_KEYS = ("species", "age_months", "gender", "vaccinated", "sterilised", "state", "risk_band")
#: Bounded, linear: any run of 9+ hex characters looks like a PetID/RescuerID fragment and is refused.
HEX_RUN_RE = re.compile(r"[0-9A-Fa-f]{9}")
NICK_CHAR_OK = frozenset(" -'")


class CardError(ValueError):
    """Input or gate failure in a v5.3 card tool."""


class FeatureDisabled(CardError):
    """A v5.3 tool was called without its explicit opt-in."""


def _require(enabled, name):
    if enabled is not True:
        raise FeatureDisabled("v5.3 %s is off by default; pass enabled=True (CLI: --enable)" % name)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# ---------------------------------------------------------------------------------------------- text model

def is_cjk(ch):
    o = ord(ch)
    return 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF


def char_em(ch):
    """Width of one character in thousandths of an em (deliberately generous so real fonts fit)."""
    if is_cjk(ch):
        return 1000
    if ch == " ":
        return 280
    if ch in "mwMW\u2014":
        return 900
    if "A" <= ch <= "Z" or "0" <= ch <= "9":
        return 640
    return 560


def text_width(text, size):
    return sum(char_em(c) for c in text) * size // 1000


def _tokens(text):
    """Split into (token, space_before) pairs: each CJK character is a token, other runs split on spaces."""
    out, cur, space = [], "", False
    for ch in text:
        if ch == " ":
            if cur:
                out.append((cur, space))
                cur = ""
            space = True
        elif is_cjk(ch):
            if cur:
                out.append((cur, space))
                cur, space = "", False
            out.append((ch, space))
            space = False
        else:
            cur += ch
    if cur:
        out.append((cur, space))
    return out


def _em(text):
    return sum(char_em(c) for c in text)


def _hard_break(token, size, max_w):
    """Split an over-long token; widths are kept as running em sums (same result as text_width, O(n))."""
    parts, cur, cur_em = [], "", 0
    for ch in token:
        e = char_em(ch)
        if cur and (cur_em + e) * size // 1000 > max_w:
            parts.append(cur)
            cur, cur_em = ch, e
        else:
            cur += ch
            cur_em += e
    if cur:
        parts.append(cur)
    return parts


def wrap_text(text, size, max_w, max_lines):
    """Greedy wrap with the integer width model; the last allowed line ends in an ellipsis if text remains."""
    lines, line, line_em = [], "", 0
    for tok, space in _tokens(text):
        tok_em = _em(tok)
        cand_em = tok_em if not line else line_em + (char_em(" ") if space else 0) + tok_em
        if cand_em * size // 1000 <= max_w:
            line = tok if not line else line + (" " if space else "") + tok
            line_em = cand_em
            continue
        if line:
            lines.append(line)
        pieces = _hard_break(tok, size, max_w) if tok_em * size // 1000 > max_w else [tok]
        lines.extend(pieces[:-1])
        line = pieces[-1]
        line_em = _em(line)
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        last = lines[max_lines - 1]
        while last and text_width(last + ELLIPSIS, size) > max_w:
            last = last[:-1]
        lines = lines[:max_lines - 1] + [last.rstrip(" ") + ELLIPSIS]
    return lines


def rm_label(sen):
    if not _is_int(sen) or sen < 0:
        raise CardError("amount must be a non-negative integer number of sen")
    return "RM %d.%02d" % (sen // 100, sen % 100)


def _fmt(template, values):
    out = template
    for k in sorted(values):
        out = out.replace("{" + k + "}", values[k])
    return out


# ------------------------------------------------------------------------------------------------ listing

def validate_listing(listing):
    if not isinstance(listing, dict):
        raise CardError("listing must be an object")
    extra = sorted(set(listing) - set(LISTING_KEYS))
    if extra:
        raise CardError("unknown listing fields refused: %s" % ", ".join(extra))
    missing = [k for k in REQUIRED_KEYS if k not in listing]
    if missing:
        raise CardError("missing listing fields: %s" % ", ".join(missing))
    if listing["species"] not in ("dog", "cat"):
        raise CardError("species must be 'dog' or 'cat'")
    age = listing["age_months"]
    if not _is_int(age) or not 0 <= age <= MAX_AGE_MONTHS:
        raise CardError("age_months must be an integer in [0, %d]" % MAX_AGE_MONTHS)
    if listing["gender"] not in ("male", "female", "mixed"):
        raise CardError("gender must be 'male', 'female' or 'mixed'")
    for k in ("vaccinated", "sterilised"):
        if not isinstance(listing[k], bool):
            raise CardError("%s must be true or false" % k)
    if not _is_int(listing["state"]) or listing["state"] not in STATES:
        raise CardError("state must be a PetFinder.my state code")
    if listing["risk_band"] not in ("R0", "R1", "R2", "R3"):
        raise CardError("risk_band must be R0, R1, R2 or R3")
    nick = listing.get("nickname")
    if nick is not None:
        if not isinstance(nick, str) or not 1 <= len(nick) <= MAX_NICKNAME:
            raise CardError("nickname must be 1-%d characters" % MAX_NICKNAME)
        for ch in nick:
            if ch not in NICK_CHAR_OK and not unicodedata.category(ch).startswith("L"):
                raise CardError("nickname may hold letters, spaces, hyphens and apostrophes only")
        if HEX_RUN_RE.search(unicodedata.normalize("NFKC", nick)):  # Item 464 I-5: fullwidth hex too
            raise CardError("nickname looks like an ID (9+ hex characters) and is refused")
        if nick != nick.strip() or "  " in nick:
            raise CardError("nickname has leading, trailing or double spaces")
    return listing


def campaign_items(listing):
    band = listing["risk_band"]
    for rband, cond, tier, items in TIER_RULES:
        if rband != band:
            continue
        if cond == "any" or (cond == "not_sterilised" and not listing["sterilised"]) or (
                cond == "not_vaccinated" and not listing["vaccinated"]) or cond == "else":
            return tier, [{"key": k, "amount_sen": a} for k, a in items]
    return None, []


def _age_text(s, months):
    if months < 12:
        return s["age_month"] if months == 1 else _fmt(s["age_months"], {"n": str(months)})
    years = months // 12
    return s["age_year"] if years == 1 else _fmt(s["age_years"], {"n": str(years)})


# ----------------------------------------------------------------------------------------------- card spec

def _layout(blocks, w, h, photo_h):
    content_w = w - 2 * MARGIN
    y = MARGIN + photo_h + PHOTO_GAP
    out = []
    for role, text, size, bold, max_lines in blocks:
        lh = (size * 5 + 2) // 4
        lines = []
        for ln in wrap_text(text, size, content_w, max_lines):
            lines.append({"text": ln, "x": MARGIN, "y": y, "w": text_width(ln, size)})
            y += lh
        out.append({"role": role, "size": size, "bold": bold, "text": text, "lines": lines})
        y += BLOCK_GAP
    return out, y - BLOCK_GAP


def build_card_spec(listing, lang="en", fmt="wa_status", enabled=False):
    """Return the deterministic card layout (positions in canvas pixels, textBaseline 'top')."""
    _require(enabled, "adoption card")
    if lang not in LANGS:
        raise CardError("lang must be one of %s" % ", ".join(LANGS))
    if fmt not in FORMATS:
        raise CardError("format must be one of %s" % ", ".join(sorted(FORMATS)))
    listing = validate_listing(listing)
    s = STR[lang]
    li = LANGS.index(lang)
    w, h, _aspect = FORMATS[fmt]
    species = s["species_" + listing["species"]]
    nick = listing.get("nickname")
    title = _fmt(s["title_named"], {"name": nick}) if nick else _fmt(s["title_unnamed"], {"species": species})
    facts = _fmt(s["facts"], {"age": _age_text(s, listing["age_months"]), "gender": s["gender_" + listing["gender"]],
                              "vacc": s["vacc_yes" if listing["vaccinated"] else "vacc_no"],
                              "steril": s["steril_yes" if listing["sterilised"] else "steril_no"]})
    tier, items = campaign_items(listing)
    total = sum(i["amount_sen"] for i in items)
    for i in items:
        i["label"] = s["item_" + i["key"]]
        i["amount"] = rm_label(i["amount_sen"])
    blocks = [("kicker", _fmt(s["kicker"], {"state": STATES[listing["state"]][li]}), 32, False, 1),
              ("title", title, 60, True, 2), ("facts", facts, 34, False, 2)]
    if items:
        blocks.append(("heading", s["heading"], 30, True, 1))
        for i in items:
            blocks.append(("item", _fmt(s["item_line"], {"label": i["label"], "amount": i["amount"]}), 30, False, 1))
        blocks.append(("total", _fmt(s["total"], {"amount": rm_label(total)}), 34, True, 1))
    else:
        blocks.append(("no_campaign", s["no_campaign"], 30, False, 2))
    blocks += [("disclaimer", s["disclaimer"], 24, False, 4), ("cta", s["cta"], 28, False, 2)]
    laid = None
    for scale in TEXT_SCALES:
        scaled = [(r, t, sz * scale // 100, b, n) for r, t, sz, b, n in blocks]
        photo_h = h * PHOTO_PERMILLE[fmt] // 1000
        while photo_h >= PHOTO_MIN:
            laid, bottom = _layout(scaled, w, h, photo_h)
            if bottom <= h - MARGIN:
                break
            laid = None
            photo_h -= PHOTO_STEP
        if laid is not None:
            break
    if laid is None:
        raise CardError("card text does not fit the %s format" % fmt)
    share = "\n".join([b["text"] for b in laid] + [s["watermark"]])
    return {
        "schema": SCHEMA_CARD, "lang": lang, "format": fmt, "width": w, "height": h,
        "photo": {"x": MARGIN, "y": MARGIN, "w": w - 2 * MARGIN, "h": photo_h},
        "blocks": laid, "bottom": bottom,
        "campaign": {"tier": tier, "items": [{"key": i["key"], "amount_sen": i["amount_sen"]} for i in items],
                     "total_sen": total, "illustrative": True, "simulated": True, "payment_fields": 0},
        "watermark": s["watermark"], "share_text": share,
    }


# ------------------------------------------------------------------------------------------ photo enhance

def _check_image(width, height, rgba):
    if not (_is_int(width) and _is_int(height)) or not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise CardError("image sides must be integers in [1, %d]" % MAX_SIDE)
    if width * height > MAX_PIXELS:
        raise CardError("image larger than %d pixels" % MAX_PIXELS)
    if not isinstance(rgba, (bytes, bytearray)) or len(rgba) != width * height * 4:
        raise CardError("rgba must be width*height*4 bytes")


def luminance_histogram(rgba):
    hist = [0] * 256
    for i in range(0, len(rgba), 4):
        hist[(77 * rgba[i] + 150 * rgba[i + 1] + 29 * rgba[i + 2] + 128) >> 8] += 1
    return hist


def exposure_params(hist):
    """2%/98% stretch (gain <= 2.5x) and a gamma toward mid-grey; all rounding is explicit."""
    n = sum(hist)
    if n <= 0:
        raise CardError("empty histogram")
    skip = n * 2 // 100
    cum, lo, hi = 0, 0, 255
    for v in range(256):
        cum += hist[v]
        if cum > skip:
            lo = v
            break
    cum = 0
    for v in range(256):
        cum += hist[v]
        if cum >= n - skip:
            hi = v
            break
    if hi - lo < 102:
        mid2 = lo + hi
        lo = max(0, (mid2 - 102) // 2)
        hi = lo + 102
        if hi > 255:
            hi, lo = 255, 153
    span = hi - lo
    acc = 0.0
    for v in range(256):
        if hist[v]:
            t = (v - lo) / span
            acc += hist[v] * (0.0 if t < 0 else 1.0 if t > 1 else t)
    mean = acc / n
    gamma = 1.0
    if 0.0 < mean < 1.0:
        gamma = math.log(0.5) / math.log(mean)
        gamma = min(1.5, max(0.67, gamma))
    gamma = math.floor(gamma * 1000 + 0.5) / 1000
    return {"lo": lo, "hi": hi, "gain": math.floor(255 / span * 1000 + 0.5) / 1000, "gamma": gamma,
            "mean_before": math.floor(sum(v * c for v, c in enumerate(hist)) / n * 1000 + 0.5) / 1000}


def build_lut(lo, hi, gamma):
    span = hi - lo
    lut = []
    for v in range(256):
        t = (v - lo) / span
        t = 0.0 if t < 0 else 1.0 if t > 1 else t
        lut.append(int(math.floor(255 * (t ** gamma) + 0.5)))
    return lut


def apply_lut(rgba, lut):
    out = bytearray(rgba)
    for i in range(0, len(out), 4):
        out[i] = lut[out[i]]
        out[i + 1] = lut[out[i + 1]]
        out[i + 2] = lut[out[i + 2]]
    return out


def _grid_step(width, height):
    return max(1, -(-max(width, height) // 96))


def energy_centroid(width, height, rgba):
    step = _grid_step(width, height)
    gw, gh = -(-width // step), -(-height // step)
    lum = []
    for gy in range(gh):
        row = []
        y = gy * step
        for gx in range(gw):
            i = (y * width + gx * step) * 4
            row.append((77 * rgba[i] + 150 * rgba[i + 1] + 29 * rgba[i + 2] + 128) >> 8)
        lum.append(row)
    tot = sx = sy = 0
    for gy in range(gh):
        for gx in range(gw):
            e = 0
            if gx + 1 < gw:
                e += abs(lum[gy][gx + 1] - lum[gy][gx])
            if gy + 1 < gh:
                e += abs(lum[gy + 1][gx] - lum[gy][gx])
            tot += e
            sx += e * gx * step
            sy += e * gy * step
    if tot == 0:
        return width // 2, height // 2, gw * gh
    return sx // tot, sy // tot, gw * gh


def _place(center, extent, size):
    """Offset of a crop of ``extent`` within ``size`` that puts ``center`` on a third (k=2,4) or the middle (3)."""
    best = None
    for k in (2, 4, 3):
        x0 = min(max(center - extent * k // 6, 0), size - extent)
        d = abs(center - (x0 + extent * k // 6))
        if best is None or d < best[0]:
            best = (d, x0, k)
    return best[1], best[2]


def composition_crop(width, height, cx, cy, aspect):
    aw, ah = aspect
    if width * ah >= height * aw:
        ch, cw = height, height * aw // ah
    else:
        cw, ch = width, width * ah // aw
    x0, kx = _place(cx, cw, width)
    y0, ky = _place(cy, ch, height)
    return {"x": x0, "y": y0, "w": cw, "h": ch, "aspect": "%d:%d" % (aw, ah), "anchor_x": kx, "anchor_y": ky}


def enhance_preview(width, height, rgba, target="ig_portrait", enabled=False):
    _require(enabled, "photo enhance")
    if target not in FORMATS:
        raise CardError("target must be one of %s" % ", ".join(sorted(FORMATS)))
    _check_image(width, height, rgba)
    hist = luminance_histogram(rgba)
    params = exposure_params(hist)
    lut = build_lut(params["lo"], params["hi"], params["gamma"])
    n = width * height
    after = sum(lut[v] * c for v, c in enumerate(hist)) / n
    clipped = sum(c for v, c in enumerate(hist) if lut[v] in (0, 255)) / n
    cx, cy, cells = energy_centroid(width, height, rgba)
    crop = composition_crop(width, height, cx, cy, FORMATS[target][2])
    return {
        "schema": SCHEMA_ENHANCE, "width": width, "height": height, "target": target, "params": params,
        "lut": lut, "mean_after_approx": math.floor(after * 1000 + 0.5) / 1000,
        "clipped_fraction": math.floor(clipped * 10000 + 0.5) / 10000,
        "centroid": {"x": cx, "y": cy}, "crop": crop,
        "ledger": {"pixels": n, "histogram_ops": n, "lut_ops": 3 * n, "grid_cells": cells, "gpu_hours": 0,
                   "network_requests": 0, "server_uploads": 0, "usd": 0, "runs_on": "the volunteer's own device"},
    }


#: Listings and images used for the Python/JS parity fixture (synthetic, no real listing data).
PARITY_LISTINGS = (
    {"species": "cat", "age_months": 30, "gender": "female", "vaccinated": False, "sterilised": True,
     "state": 41326, "risk_band": "R2", "nickname": "Comel"},
    {"species": "dog", "age_months": 1, "gender": "male", "vaccinated": True, "sterilised": False,
     "state": 41401, "risk_band": "R2"},
    {"species": "dog", "age_months": 14, "gender": "mixed", "vaccinated": True, "sterilised": True,
     "state": 41342, "risk_band": "R3", "nickname": "Si Belang"},
    {"species": "cat", "age_months": 7, "gender": "female", "vaccinated": True, "sterilised": True,
     "state": 41327, "risk_band": "R0"},
    {"species": "cat", "age_months": 120, "gender": "male", "vaccinated": True, "sterilised": True,
     "state": 41332, "risk_band": "R1", "nickname": "小白"},
)
PARITY_IMAGES = ((64, 48, 1), (97, 131, 4), (200, 120, 9), (33, 33, 0))
PARITY_WRAP = (("Supercalifragilisticexpialidocious and more words here", 60, 400, 2),
               ("请通过 PetFinder.my 上的刊登信息向收容所咨询领养。", 40, 300, 3),
               ("a b c d e f g h i j k l m n o p", 50, 120, 2))


def parity_fixture():
    """The Python side of the parity fixture checked by tests/test_web_v53.mjs."""
    cards = []
    for i, listing in enumerate(PARITY_LISTINGS):
        for lang in LANGS:
            for fmt in sorted(FORMATS):
                cards.append({"listing": i, "lang": lang, "format": fmt,
                              "spec": build_card_spec(dict(listing), lang, fmt, enabled=True)})
    images = []
    for w, h, seed in PARITY_IMAGES:
        for target in sorted(FORMATS):
            images.append({"w": w, "h": h, "seed": seed, "target": target,
                           "result": enhance_preview(w, h, synthetic_image(w, h, seed), target, enabled=True)})
    wraps = [{"text": t, "size": s, "max_w": m, "max_lines": n, "lines": wrap_text(t, s, m, n)}
             for t, s, m, n in PARITY_WRAP]
    return {"schema": "furgood-v53-card-parity/1", "listings": [dict(x) for x in PARITY_LISTINGS],
            "cards": cards, "images": images, "wraps": wraps}


def synthetic_image(width, height, seed):
    """Deterministic test image (also generated by the Node test): a dim gradient with one bright square."""
    out = bytearray(width * height * 4)
    bx, by = (seed * 7) % max(1, width - width // 4), (seed * 5) % max(1, height - height // 4)
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 4
            v = 30 + (x * 60) // max(1, width - 1) + (y * 20) // max(1, height - 1)
            if bx <= x < bx + width // 4 and by <= y < by + height // 4:
                v = 200 - ((x + y + seed) % 17)
            out[i] = min(255, v + (seed % 11))
            out[i + 1] = v
            out[i + 2] = max(0, v - (seed % 13))
            out[i + 3] = 255
    return out
