"""Item 949 (PR3 of the PACK944 v6.0 blueprint): photo coach + GroupCV/Mondrian action bridge generator.

Pure Python 3.9+ standard library, offline, CPU only. Emits two static routes into a fresh --out-dir:
  /v60_photo_coach/    guided 3-step client-side coach (light, focus, framing) with pinned thresholds,
                       printable trilingual A4 photo guide card, zero-upload CSP, canvas-PNG export only.
  /v60_action_bridge/  zero-script page whose every figure is read from the pinned v5.9 eval snapshot
                       (SHA-256 4dd9b9043f62, read with lstat + O_NOFOLLOW|O_NONBLOCK) and re-verified.
It also carries a real EXIF-strip verification helper: it builds a synthetic baseline JPEG with an APP1
Exif segment (TIFF header, IFD0, GPS IFD, sentinel ASCII bytes), decodes it with a minimal pure-stdlib
baseline JPEG decoder, re-encodes the pixels as a PNG that holds only IHDR/IDAT/IEND (the same contract as
the browser canvas export) and proves no Exif/APP1/GPS/sentinel/text-chunk bytes survive.

Shared helpers (pinned no-follow reads, out-dir refusal, hygiene, ASCII HTML) are loaded from the sibling
v60_fundraising_poster_gen.py source with a no-follow read and exec (no import, no bytecode written).

Modes: --emit-manifest | --verify-pins | --selftest | --build --out-dir DIR  (refusals: rc=2, 0 B stdout)

C-DEM-1 stays unchanged: video MP4_HOLD_PENDING_KOKORO, TTS weights HOLD_KOKORO_WEIGHTS_MISSING, baseline
75/5. Nothing here claims a video exists, that a shelter pilot happened, or that a photo lifts coverage to the 0.90
target: even healthy_photo listings sit at 0.8974.
"""
import argparse
import json
import math
import os
import struct
import sys
import types
import zlib


def _load_shared():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "v60_fundraising_poster_gen.py")
    st = os.lstat(path)
    if not (st.st_mode & 0o170000) == 0o100000:
        raise SystemExit(2)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        chunks = []
        while True:
            b = os.read(fd, 1048576)
            if not b:
                break
            chunks.append(b)
    finally:
        os.close(fd)
    mod = types.ModuleType("v60_fundraising_poster_gen")
    mod.__file__ = path
    exec(compile(b"".join(chunks).decode("ascii"), path, "exec"), mod.__dict__)
    return mod


S = _load_shared()

GEN_NAME = "v60_photo_coach_and_bridge_gen"
GEN_VERSION = "6.0.0-pr3"
COACH = "v60_photo_coach"
BRIDGE = "v60_action_bridge"
SNAPSHOT_REL = "web/v59_mondrian_triage/mondrian_eval_snapshot.json"
SNAPSHOT_SHA256 = "4dd9b9043f62055b1dadc55ddfc8346b72ad2e1dd4e7053edbf3b1f154725cbe"
C_DEM_1 = dict(S.C_DEM_1)

# ------------------------------------------------------------------ pinned coach thresholds (blueprint 4.2)
THRESHOLDS = (
    ("ANALYSIS_MAX_SIDE", 512),
    ("LIGHT_MIN", 70),
    ("LIGHT_MAX", 190),
    ("CLIP_LO", 5),
    ("CLIP_HI", 250),
    ("CLIP_MAX", 0.05),
    ("FOCUS_MIN", 60.0),
    ("ASPECT_TOL", 0.02),
    ("MAX_FILE_BYTES", 26214400),
)
TH = dict(THRESHOLDS)
ALLOWED_TYPES = ("image/png", "image/jpeg", "image/webp")
EXPORT_NAME = "v60-photo-coach.png"
HONEST_EN = "Camera data such as location is removed on export."

CARD_KEYS = ("honest", "tip_1", "tip_2", "tip_3", "tip_4", "tip_5", "tip_6", "title")
CARD = {
    "en": {
        "title": "Shelter photo guide",
        "tip_1": "Use natural light near a window",
        "tip_2": "Shoot at the pet's eye level",
        "tip_3": "Use a plain background",
        "tip_4": "One pet per photo",
        "tip_5": "No people's faces",
        "tip_6": "No house numbers or car plates",
        "honest": HONEST_EN,
    },
    "bm": {
        "title": "Panduan foto rumah perlindungan haiwan",
        "tip_1": "Guna cahaya semula jadi berhampiran tingkap",
        "tip_2": "Ambil gambar pada paras mata haiwan",
        "tip_3": "Guna latar belakang yang ringkas",
        "tip_4": "Seekor haiwan sahaja bagi setiap gambar",
        "tip_5": "Jangan rakam wajah orang",
        "tip_6": "Jangan rakam nombor rumah atau plat kereta",
        "honest": "Data kamera seperti lokasi dibuang semasa eksport.",
    },
    "zh": {
        "title": "\u6536\u5bb9\u6240\u62cd\u7167\u6307\u5357",
        "tip_1": "\u5728\u7a97\u8fb9\u5229\u7528\u81ea\u7136\u5149\u62cd\u6444",
        "tip_2": "\u955c\u5934\u4e0e\u5ba0\u7269\u773c\u775b\u9f50\u5e73",
        "tip_3": "\u4f7f\u7528\u7b80\u6d01\u7684\u7eaf\u8272\u80cc\u666f",
        "tip_4": "\u6bcf\u5f20\u7167\u7247\u53ea\u62cd\u4e00\u53ea\u5ba0\u7269",
        "tip_5": "\u4e0d\u8981\u62cd\u5230\u4eba\u8138",
        "tip_6": "\u4e0d\u8981\u62cd\u5230\u95e8\u724c\u53f7\u6216\u8f66\u724c",
        "honest": "\u5bfc\u51fa\u65f6\u4f1a\u79fb\u9664\u4f4d\u7f6e\u7b49\u76f8\u673a\u6570\u636e",
    },
}
HONEST = dict((lang, CARD[lang]["honest"]) for lang in S.LANGS)


# ------------------------------------------------------------------ coach reference metrics (mirrored in JS)
def luma(r, g, b):
    return (299 * r + 587 * g + 114 * b) / 1000.0


def coach_metrics(gray, w, h):
    """gray: flat list of w*h luma values (0..255). Returns mean, clipped share and Laplacian variance."""
    n = w * h
    mean = sum(gray) / float(n)
    clip = sum(1 for v in gray if v <= TH["CLIP_LO"] or v >= TH["CLIP_HI"]) / float(n)
    laps = []
    for y in range(1, h - 1):
        row = y * w
        for x in range(1, w - 1):
            i = row + x
            laps.append(gray[i - 1] + gray[i + 1] + gray[i - w] + gray[i + w] - 4 * gray[i])
    if laps:
        lm = sum(laps) / float(len(laps))
        lapvar = sum((v - lm) * (v - lm) for v in laps) / float(len(laps))
    else:
        lapvar = 0.0
    return {"mean": mean, "clip": clip, "lapvar": lapvar}


def aspect_ok(w, h):
    r = w / float(h)
    return any(abs(r - t) <= TH["ASPECT_TOL"] * t for t in (1.0, 4.0 / 3.0, 3.0 / 4.0))


def crop_rect(w, h, ratio):
    """Centred crop (x, y, cw, ch) for ratio 1.0 or 4/3 (landscape) / 3/4 (portrait)."""
    if w / float(h) > ratio:
        cw, ch = int(math.floor(h * ratio + 0.5)), h
    else:
        cw, ch = w, int(math.floor(w / ratio + 0.5))
    return ((w - cw) // 2, (h - ch) // 2, cw, ch)


def coach_verdict(m, w, h):
    light = TH["LIGHT_MIN"] <= m["mean"] <= TH["LIGHT_MAX"] and m["clip"] <= TH["CLIP_MAX"]
    focus = m["lapvar"] >= TH["FOCUS_MIN"]
    return {"light": light, "focus": focus, "framing": aspect_ok(w, h)}


# ------------------------------------------------------------------ synthetic JPEG with APP1 Exif + GPS IFD
EXIF_SENTINEL = b"ZQ949-EXIF-DESC-SENTINEL"
GPS_SENTINEL = b"ZQ949-GPS-SENTINEL-KLANG-VALLEY"
COM_SENTINEL = b"ZQ949-COM-SENTINEL"
XMP_SENTINEL = b"ZQ949-XMP-SENTINEL"
SENTINELS = (EXIF_SENTINEL, GPS_SENTINEL, COM_SENTINEL, XMP_SENTINEL)
FIXTURE_W, FIXTURE_H = 16, 16
FIXTURE_BLOCKS = (64, 128, 192, 96)
GPS_LAT = ((3, 1), (8, 1), (2040, 100))
GPS_LON = ((101, 1), (41, 1), (1284, 100))
META_CHUNKS = (b"eXIf", b"tEXt", b"iTXt", b"zTXt")
DC_BITS = (0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0)
DC_VALS = tuple(range(12))
AC_BITS = (1,) + (0,) * 15
AC_VALS = (0,)


class FixtureError(Exception):
    pass


def _zigzag():
    order = []
    for s in range(15):
        rng = range(s + 1) if s % 2 else range(s, -1, -1)
        for i in rng:
            j = s - i
            if i < 8 and j < 8:
                order.append(i * 8 + j)
    return tuple(order)


ZZ = _zigzag()


def _ifd(entries, base, next_off=0):
    """entries: list of (tag, type, count, payload bytes). Returns (ifd bytes, data bytes) for big-endian
    TIFF with the IFD starting at offset `base`; payloads over 4 bytes go to the data area after it."""
    size = 2 + 12 * len(entries) + 4
    data = b""
    out = struct.pack(">H", len(entries))
    for tag, typ, count, payload in entries:
        if len(payload) <= 4:
            out += struct.pack(">HHI", tag, typ, count) + payload.ljust(4, b"\0")
        else:
            off = base + size + len(data)
            out += struct.pack(">HHII", tag, typ, count, off)
            data += payload + (b"\0" if len(payload) % 2 else b"")
    return out + struct.pack(">I", next_off), data


def build_tiff():
    rational = lambda vals: b"".join(struct.pack(">II", a, b) for a, b in vals)
    desc = EXIF_SENTINEL + b"\0"
    ifd0_size = 2 + 12 * 2 + 4
    ifd0_data_len = len(desc) + (len(desc) % 2)
    gps_off = 8 + ifd0_size + ifd0_data_len
    ifd0, data0 = _ifd([(0x010E, 2, len(desc), desc), (0x8825, 4, 1, struct.pack(">I", gps_off))], 8)
    method = b"ASCII\0\0\0" + GPS_SENTINEL
    gps, gdata = _ifd([(0x0000, 1, 4, bytes((2, 3, 0, 0))), (0x0001, 2, 2, b"N\0"),
                       (0x0002, 5, 3, rational(GPS_LAT)), (0x0003, 2, 2, b"E\0"),
                       (0x0004, 5, 3, rational(GPS_LON)), (0x001B, 7, len(method), method)], gps_off)
    tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + ifd0 + data0
    if len(tiff) != gps_off:
        raise FixtureError("TIFF layout")
    return tiff + gps + gdata


def parse_tiff(tiff):
    """Minimal TIFF reader: returns {'ifd0': {tag: (type, count, raw)}, 'gps': {...}}."""
    if tiff[:4] not in (b"MM\x00\x2a", b"II\x2a\x00"):
        raise FixtureError("no TIFF header")
    e = ">" if tiff[:2] == b"MM" else "<"
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1}

    def read_ifd(off):
        n = struct.unpack(e + "H", tiff[off:off + 2])[0]
        out = {}
        for k in range(n):
            p = off + 2 + 12 * k
            tag, typ, count = struct.unpack(e + "HHI", tiff[p:p + 8])
            ln = sizes.get(typ, 1) * count
            if ln <= 4:
                raw = tiff[p + 8:p + 8 + ln]
            else:
                vo = struct.unpack(e + "I", tiff[p + 8:p + 12])[0]
                raw = tiff[vo:vo + ln]
            out[tag] = (typ, count, raw)
        return out
    ifd0 = read_ifd(struct.unpack(e + "I", tiff[4:8])[0])
    gps = {}
    if 0x8825 in ifd0:
        gps = read_ifd(struct.unpack(e + "I", ifd0[0x8825][2])[0])
    return {"ifd0": ifd0, "gps": gps}


def _huff_codes(bits, vals):
    codes, code, k = {}, 0, 0
    for length in range(1, 17):
        for _ in range(bits[length - 1]):
            codes[vals[k]] = (code, length)
            k += 1
            code += 1
        code *= 2
    return codes


def _seg(marker, payload):
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


class _BitWriter(object):
    def __init__(self):
        self.out, self.acc, self.n = bytearray(), 0, 0

    def put(self, code, length):
        for i in range(length - 1, -1, -1):
            self.acc = self.acc * 2 + ((code // (2 ** i)) % 2)
            self.n += 1
            if self.n == 8:
                self.out.append(self.acc)
                if self.acc == 0xFF:
                    self.out.append(0)
                self.acc, self.n = 0, 0

    def flush(self):
        while self.n:
            self.put(1, 1)
        return bytes(self.out)


def encode_gray_jpeg(w, h, block_values, app_segments=()):
    """Real baseline JPEG (SOF0, 8-bit, 1 component) whose 8x8 blocks are flat grey levels (DC only)."""
    if w % 8 or h % 8 or len(block_values) != (w // 8) * (h // 8):
        raise FixtureError("fixture size")
    dc_codes, ac_codes = _huff_codes(DC_BITS, DC_VALS), _huff_codes(AC_BITS, AC_VALS)
    bw, prev = _BitWriter(), 0
    for v in block_values:
        dc = 8 * (v - 128)
        diff, prev = dc - prev, dc
        cat = 0 if diff == 0 else abs(diff).bit_length()
        bw.put(*dc_codes[cat])
        if cat:
            bw.put(diff if diff > 0 else diff + 2 ** cat - 1, cat)
        bw.put(*ac_codes[0])
    entropy = bw.flush()
    out = b"\xff\xd8"
    for marker, payload in app_segments:
        out += _seg(marker, payload)
    out += _seg(0xDB, b"\x00" + b"\x01" * 64)
    out += _seg(0xC0, struct.pack(">BHHB", 8, h, w, 1) + b"\x01\x11\x00")
    out += _seg(0xC4, b"\x00" + bytes(DC_BITS) + bytes(DC_VALS) + b"\x10" + bytes(AC_BITS) + bytes(AC_VALS))
    out += _seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + entropy + b"\xff\xd9"
    return out


def build_exif_fixture_jpeg():
    app0 = (0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    app1 = (0xE1, b"Exif\x00\x00" + build_tiff())
    com = (0xFE, COM_SENTINEL)
    return encode_gray_jpeg(FIXTURE_W, FIXTURE_H, FIXTURE_BLOCKS, (app0, app1, com))


def fixture_pixels():
    px = []
    bpr = FIXTURE_W // 8
    for y in range(FIXTURE_H):
        for x in range(FIXTURE_W):
            px.append(FIXTURE_BLOCKS[(y // 8) * bpr + x // 8])
    return px


def jpeg_segments(data):
    """[(marker, payload)] up to and including SOS; the entropy-coded scan is returned as marker 0x00."""
    if data[:2] != b"\xff\xd8":
        raise FixtureError("not a JPEG")
    pos, segs = 2, []
    while pos + 2 <= len(data):
        if data[pos] != 0xFF:
            raise FixtureError("marker expected")
        marker = data[pos + 1]
        if marker == 0xD9:
            return segs
        if pos + 4 > len(data):
            break
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        segs.append((marker, data[pos + 4:pos + 2 + length]))
        pos += 2 + length
        if marker == 0xDA:
            end = pos
            while end + 1 < len(data) and not (data[end] == 0xFF and data[end + 1] not in (0x00,)
                                               and not 0xD0 <= data[end + 1] <= 0xD7):
                end += 1
            segs.append((0x00, data[pos:end]))
            pos = end
    raise FixtureError("no EOI")


def decode_gray_jpeg(data):
    """Minimal baseline JPEG decoder (SOF0, 8-bit precision, one component, Huffman, no restarts)."""
    qt, huff, frame, scan = {}, {}, None, None
    for marker, p in jpeg_segments(data):
        if marker == 0xDB:
            if p[0] // 16:
                raise FixtureError("16-bit quant table")
            qt[p[0] % 16] = p[1:65]
        elif marker == 0xC4:
            i = 0
            while i < len(p):
                tc_th, bits = p[i], p[i + 1:i + 17]
                n = sum(bits)
                codes = _huff_codes(bits, p[i + 17:i + 17 + n])
                huff[tc_th] = dict(((c, ln), sym) for sym, (c, ln) in codes.items())
                i += 17 + n
        elif marker == 0xC0:
            prec, h, w, nc = struct.unpack(">BHHB", p[:6])
            if prec != 8 or nc != 1:
                raise FixtureError("only 8-bit greyscale baseline is supported")
            frame = (w, h, p[8])
        elif 0xC1 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            raise FixtureError("non-baseline JPEG")
        elif marker == 0xDA:
            td_ta = p[2]
        elif marker == 0x00:
            scan = p
    if frame is None or scan is None:
        raise FixtureError("missing frame or scan")
    w, h, tq = frame
    q = qt[tq]
    dc_t, ac_t = huff[td_ta // 16], huff[16 + td_ta % 16]
    raw = bytearray()
    i = 0
    while i < len(scan):
        raw.append(scan[i])
        i += 2 if scan[i] == 0xFF else 1
    state = {"pos": 0}

    def bit():
        p = state["pos"]
        state["pos"] = p + 1
        if p // 8 >= len(raw):
            return 1
        return (raw[p // 8] // (2 ** (7 - p % 8))) % 2

    def decode(table):
        code, ln = 0, 0
        while ln < 16:
            code, ln = code * 2 + bit(), ln + 1
            if (code, ln) in table:
                return table[(code, ln)]
        raise FixtureError("bad Huffman code")

    def receive(s):
        v = 0
        for _ in range(s):
            v = v * 2 + bit()
        return v - 2 ** s + 1 if s and v < 2 ** (s - 1) else v

    cos = [[math.cos((2 * x + 1) * u * math.pi / 16.0) for u in range(8)] for x in range(8)]
    cu = [1.0 / math.sqrt(2.0)] + [1.0] * 7
    bw_, bh_ = (w + 7) // 8, (h + 7) // 8
    pixels = [0] * (w * h)
    prev = 0
    for by in range(bh_):
        for bx in range(bw_):
            coef = [0] * 64
            prev += receive(decode(dc_t))
            coef[0] = prev * q[0]
            k = 1
            while k < 64:
                rs = decode(ac_t)
                r, s = rs // 16, rs % 16
                if s == 0:
                    if r != 15:
                        break
                    k += 16
                    continue
                k += r
                coef[ZZ[k]] = receive(s) * q[k]
                k += 1
            for y in range(8):
                for x in range(8):
                    acc = 0.0
                    for v in range(8):
                        for u in range(8):
                            c = coef[v * 8 + u]
                            if c:
                                acc += cu[u] * cu[v] * c * cos[x][u] * cos[y][v]
                    px, py = bx * 8 + x, by * 8 + y
                    if px < w and py < h:
                        pixels[py * w + px] = max(0, min(255, int(math.floor(acc / 4.0 + 128 + 0.5))))
    return w, h, pixels


def _chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


PNG_SIG = b"\x89PNG\r\n\x1a\n"


def encode_gray_png(w, h, pixels, extra_chunks=()):
    raw = b"".join(b"\x00" + bytes(pixels[y * w:(y + 1) * w]) for y in range(h))
    out = PNG_SIG + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
    for kind, payload in extra_chunks:
        out += _chunk(kind, payload)
    return out + _chunk(b"IDAT", zlib.compress(raw, 0)) + _chunk(b"IEND", b"")


def png_chunks(data):
    if data[:8] != PNG_SIG:
        raise FixtureError("not a PNG")
    pos, out = 8, []
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, payload = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0] != zlib.crc32(kind + payload):
            raise FixtureError("PNG CRC")
        out.append((kind, payload))
        pos += 12 + n
    return out


def decode_gray_png(data):
    chunks = png_chunks(data)
    w, h, depth, ctype = struct.unpack(">IIBB", chunks[0][1][:10])
    if chunks[0][0] != b"IHDR" or depth != 8 or ctype != 0:
        raise FixtureError("only 8-bit greyscale PNG is supported")
    raw = zlib.decompress(b"".join(p for k, p in chunks if k == b"IDAT"))
    px, prev = [], [0] * w
    for y in range(h):
        f, line = raw[y * (w + 1)], list(raw[y * (w + 1) + 1:(y + 1) * (w + 1)])
        for x in range(w):
            a = line[x - 1] if x else 0
            b, c = prev[x], (prev[x - 1] if x else 0)
            if f == 1:
                line[x] = (line[x] + a) % 256
            elif f == 2:
                line[x] = (line[x] + b) % 256
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) % 256
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) % 256
        px.extend(line)
        prev = line
    return w, h, px


def build_meta_fixture_png():
    xmp = b"XML:com.adobe.xmp\x00\x00\x00\x00\x00" + XMP_SENTINEL
    return encode_gray_png(FIXTURE_W, FIXTURE_H, fixture_pixels(), (
        (b"eXIf", build_tiff()), (b"tEXt", b"Comment\x00" + COM_SENTINEL), (b"iTXt", xmp),
        (b"zTXt", b"Description\x00\x00" + zlib.compress(EXIF_SENTINEL, 0))))


def export_png(image_bytes):
    """The export contract: decode to pixels, then write a fresh PNG with IHDR/IDAT/IEND only."""
    if image_bytes[:2] == b"\xff\xd8":
        w, h, px = decode_gray_jpeg(image_bytes)
    elif image_bytes[:8] == PNG_SIG:
        w, h, px = decode_gray_png(image_bytes)
    else:
        raise FixtureError("only JPEG and PNG fixtures")
    return encode_gray_png(w, h, px)


def strip_jpeg(image_bytes):
    """Segment sanitizer: drop every APPn (E0..EF) and COM segment, keep tables, frame and scan."""
    out = b"\xff\xd8"
    for marker, payload in jpeg_segments(image_bytes):
        if 0xE0 <= marker <= 0xEF or marker == 0xFE:
            continue
        out += payload if marker == 0x00 else _seg(marker, payload)
    return out + b"\xff\xd9"


def metadata_findings(data):
    found = []
    if b"Exif\x00\x00" in data:
        found.append("Exif header bytes")
    if b"\xff\xe1" in data:
        found.append("APP1 marker bytes")
    for s in SENTINELS:
        if s in data:
            found.append("sentinel " + s.decode("ascii"))
    for kind in META_CHUNKS:
        if kind in data:
            found.append("chunk name " + kind.decode("ascii"))
    if data[:8] == PNG_SIG:
        found.extend("PNG chunk " + k.decode("ascii") for k, _ in png_chunks(data)
                     if k not in (b"IHDR", b"PLTE", b"IDAT", b"IEND"))
    if data[:2] == b"\xff\xd8":
        found.extend("JPEG segment %02X" % m for m, _ in jpeg_segments(data) if 0xE1 <= m <= 0xEF or m == 0xFE)
    return found


def exif_fixture_report():
    """Every G7 assertion as (name, ok). Positive controls prove the fixture is real."""
    jpg = build_exif_fixture_jpeg()
    r = []
    segs = jpeg_segments(jpg)
    app1 = [p for m, p in segs if m == 0xE1]
    r.append(("fixture_has_app1_exif", len(app1) == 1 and app1[0][:6] == b"Exif\x00\x00"))
    tiff = parse_tiff(app1[0][6:])
    gps = tiff["gps"]
    lat = struct.unpack(">6I", gps[0x0002][2]) if 0x0002 in gps else ()
    r.append(("fixture_tiff_gps_ifd", gps.get(0x0001, (0, 0, b""))[2][:1] == b"N" and
              lat == (3, 1, 8, 1, 2040, 100)))
    r.append(("fixture_gps_sentinel", GPS_SENTINEL in gps.get(0x001B, (0, 0, b""))[2]))
    r.append(("fixture_ifd0_sentinel", tiff["ifd0"][0x010E][2].rstrip(b"\0") == EXIF_SENTINEL))
    r.append(("fixture_findings_positive", len(metadata_findings(jpg)) >= 4))
    r.append(("fixture_decodes", decode_gray_jpeg(jpg)[2] == fixture_pixels()))
    out = export_png(jpg)
    kinds = [k for k, _ in png_chunks(out)]
    r.append(("export_png_chunks_ihdr_idat_iend", kinds == [b"IHDR", b"IDAT", b"IEND"]))
    r.append(("export_png_zero_metadata", metadata_findings(out) == []))
    r.append(("export_png_pixels_equal", decode_gray_png(out)[2] == fixture_pixels()))
    sj = strip_jpeg(jpg)
    r.append(("strip_jpeg_zero_metadata", metadata_findings(sj) == []))
    r.append(("strip_jpeg_still_decodes", decode_gray_jpeg(sj)[2] == fixture_pixels()))
    mp = build_meta_fixture_png()
    r.append(("png_fixture_has_4_meta_chunks", sorted(k for k, _ in png_chunks(mp) if k in META_CHUNKS)
              == sorted(META_CHUNKS)))
    pout = export_png(mp)
    r.append(("png_export_zero_metadata", metadata_findings(pout) == []))
    r.append(("png_export_pixels_equal", decode_gray_png(pout)[2] == fixture_pixels()))
    r.append(("broken_sanitizer_caught", bool(metadata_findings(jpg + b""))))
    return r


# ------------------------------------------------------------------ action bridge figures (blueprint 4.3)
EXPECTED_FIGURES = (
    ("pooled_worst_tier", "0.8713"),
    ("mondrian_worst_tier", "0.8929"),
    ("spread_before_pp", "7.02"),
    ("spread_after_pp", "0.88"),
    ("no_photo", "0.8731"),
    ("no_photo_n", "323"),
    ("healthy_photo", "0.8974"),
    ("target", "0.90"),
    ("folds", "5"),
)
FIGURE_SOURCES = (
    ("pooled_worst_tier", "arms.baseline_abs.worst_shelter_tier_coverage (singleton)"),
    ("mondrian_worst_tier", "arms.mondrian_tier.worst_shelter_tier_coverage"),
    ("spread_before_pp", "arms.baseline_abs.per_shelter_tier_coverage max - min"),
    ("spread_after_pp", "arms.mondrian_tier.per_shelter_tier_coverage max - min"),
    ("no_photo", "arms.mondrian_tier_photo_health.per_photo_health_coverage.no_photo"),
    ("no_photo_n", "dataset.photo_health_row_counts.no_photo"),
    ("healthy_photo", "arms.mondrian_tier_photo_health.per_photo_health_coverage.healthy_photo"),
    ("target", "protocol.target_coverage"),
    ("folds", "protocol.folds"),
)


def derive_figures(snap):
    """Recompute every bridge figure from the snapshot dict; any drift from EXPECTED_FIGURES is a PinError."""
    try:
        arms = snap["arms"]
        base, tier = arms["baseline_abs"], arms["mondrian_tier"]
        tph = arms["mondrian_tier_photo_health"]
        bt, mt = base["per_shelter_tier_coverage"], tier["per_shelter_tier_coverage"]
        target = snap["protocol"]["target_coverage"]
        got = {
            "pooled_worst_tier": "%.4f" % base["worst_shelter_tier_coverage"],
            "mondrian_worst_tier": "%.4f" % tier["worst_shelter_tier_coverage"],
            "spread_before_pp": "%.2f" % round((max(bt.values()) - min(bt.values())) * 100, 2),
            "spread_after_pp": "%.2f" % round((max(mt.values()) - min(mt.values())) * 100, 2),
            "no_photo": "%.4f" % tph["per_photo_health_coverage"]["no_photo"],
            "no_photo_n": "%d" % snap["dataset"]["photo_health_row_counts"]["no_photo"],
            "healthy_photo": "%.4f" % tph["per_photo_health_coverage"]["healthy_photo"],
            "target": "%.2f" % target,
            "folds": "%d" % snap["protocol"]["folds"],
        }
        if base["worst_shelter_tier"] != "singleton" or bt["singleton"] != base["worst_shelter_tier_coverage"]:
            raise S.PinError("pooled worst tier is not the one-listing tier")
        if not (tph["per_photo_health_coverage"]["healthy_photo"] < target
                and tph["per_photo_health_coverage"]["no_photo"] < target):
            raise S.PinError("honesty invariant: photo cohorts must stay below the target")
    except (KeyError, TypeError, ValueError, AttributeError):
        raise S.PinError("snapshot schema drift")
    want = dict(EXPECTED_FIGURES)
    if got != want:
        raise S.PinError("snapshot figures differ from the pinned values")
    return got


def read_snapshot(repo):
    path = os.path.join(repo, *S.COMP_REL.split("/")) + "/" + SNAPSHOT_REL
    data = S.safe_read_pinned(path, SNAPSHOT_SHA256, 1048576)
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        raise S.PinError("snapshot is not JSON")


# ------------------------------------------------------------------ shared page bits
def page_head(title, css, lang="en", extra=()):
    lines = ["<!DOCTYPE html>", '<html lang="%s">' % lang, "<head>", '<meta charset="utf-8">',
             '<meta http-equiv="Content-Security-Policy"', 'content="%s">' % S.CSP,
             '<meta name="referrer" content="no-referrer">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             "<title>%s</title>" % title, '<link rel="stylesheet" href="%s">' % css]
    lines.extend(extra)
    lines.append("</head>")
    return lines


def para(markup, tag="p", attrs=""):
    open_tag = "<%s%s>" % (tag, attrs)
    return open_tag + S.wrap_markup(markup, 112, len(open_tag)) + "</%s>" % tag


def fig(key, figs):
    return '<span class="fig" data-fig="%s">%s</span>' % (key, figs[key])


PAGE_CSS = """body { margin: 0; font-family: sans-serif; background: #fffaf2; color: #222222; line-height: 1.5; }
.top { background: #2e6b3f; color: #ffffff; padding: 16px 24px; }
.top h1 { margin: 0 0 8px; font-size: 26px; }
.top a { color: #ffffff; }
.banner, .status { margin: 4px 0; font-size: 16px; }
main { max-width: 60em; padding: 8px 24px 24px; }
.panel { background: #ffffff; border: 1px solid #d8cfc0; border-radius: 8px; padding: 16px; margin: 16px 0; }
.note { color: #555555; font-size: 16px; }
.fig { font-weight: 700; }
.badge { background: #fff3cd; color: #222222; border: 1px solid #8a6d00; padding: 2px 8px; font-size: 16px; }
.ok { color: #1d5e2f; font-weight: 700; }
.retake { color: #8a1c14; font-weight: 700; }
canvas { max-width: 100%; height: auto; border: 1px solid #d8cfc0; }
table { border-collapse: collapse; }
th, td { border: 1px solid #d8cfc0; padding: 4px 8px; text-align: left; }
footer { padding: 16px 24px; color: #555555; }
"""

CARD_CSS = """body { margin: 0; font-family: sans-serif; background: #fffaf2; color: #222222; }
.card { max-width: 190mm; margin: 0 auto; padding: 12mm; }
h1 { font-size: 28px; margin: 0 0 4px; }
h2 { font-size: 22px; margin: 18px 0 6px; border-top: 4px solid #2e6b3f; padding-top: 8px; }
li { font-size: 20px; margin: 4px 0; }
.honest { font-size: 18px; color: #222222; font-weight: 700; }
.badge { font-size: 16px; color: #555555; }
.note { font-size: 16px; color: #555555; }
"""

PRINT_CSS = """.no-print { display: none; }
.card { padding: 0; }
""" + S.AT + """page { size: A4; margin: 12mm; }
"""

COACH_JS = r"""// AI Fur Good v6.0 photo coach (generated by v60_photo_coach_and_bridge_gen.py).
// Vanilla ES2020, offline. Pixels never leave this tab: no network APIs, no browser storage.
// Export is a canvas PNG only, so camera data such as location is removed on export.
"use strict";
__THRESHOLDS__
const ALLOWED_TYPES = __ALLOWED__;
const EXPORT_NAME = "__EXPORT__";
const state = { bitmap: null, crop: "none" };

function el(id) { return document.getElementById(id); }
function luma(r, g, b) { return (299 * r + 587 * g + 114 * b) / 1000.0; }
function metrics(gray, w, h) {
  const n = w * h;
  let sum = 0;
  let clip = 0;
  for (let i = 0; i < n; i += 1) {
    sum += gray[i];
    if (gray[i] <= CLIP_LO || gray[i] >= CLIP_HI) { clip += 1; }
  }
  const laps = [];
  for (let y = 1; y < h - 1; y += 1) {
    for (let x = 1; x < w - 1; x += 1) {
      const i = y * w + x;
      laps.push(gray[i - 1] + gray[i + 1] + gray[i - w] + gray[i + w] - 4 * gray[i]);
    }
  }
  let lapvar = 0.0;
  if (laps.length) {
    let lm = 0;
    for (const v of laps) { lm += v; }
    lm /= laps.length;
    for (const v of laps) { lapvar += (v - lm) * (v - lm); }
    lapvar /= laps.length;
  }
  return { mean: sum / n, clip: clip / n, lapvar };
}
function aspectOk(w, h) {
  const r = w / h;
  return [1.0, 4.0 / 3.0, 3.0 / 4.0].some((t) => Math.abs(r - t) <= ASPECT_TOL * t);
}
function cropRect(w, h, ratio) {
  let cw = w;
  let ch = h;
  if (w / h > ratio) { cw = Math.floor(h * ratio + 0.5); } else { ch = Math.floor(w / ratio + 0.5); }
  return [Math.floor((w - cw) / 2), Math.floor((h - ch) / 2), cw, ch];
}
function currentRect() {
  const b = state.bitmap;
  if (state.crop === "1:1") { return cropRect(b.width, b.height, 1.0); }
  if (state.crop === "4:3") { return cropRect(b.width, b.height, b.width >= b.height ? 4.0 / 3.0 : 3.0 / 4.0); }
  return [0, 0, b.width, b.height];
}
function setStep(id, ok, okText, retakeText) {
  const node = el(id);
  node.textContent = ok ? okText : retakeText;
  node.className = ok ? "ok" : "retake";
}
function analyse() {
  const [x, y, w, h] = currentRect();
  const scale = Math.min(1, ANALYSIS_MAX_SIDE / Math.max(w, h));
  const aw = Math.max(1, Math.round(w * scale));
  const ah = Math.max(1, Math.round(h * scale));
  const c = document.createElement("canvas");
  c.width = aw;
  c.height = ah;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(state.bitmap, x, y, w, h, 0, 0, aw, ah);
  const data = ctx.getImageData(0, 0, aw, ah).data;
  const gray = new Float64Array(aw * ah);
  for (let i = 0; i < aw * ah; i += 1) { gray[i] = luma(data[4 * i], data[4 * i + 1], data[4 * i + 2]); }
  const m = metrics(gray, aw, ah);
  setStep("s-light", m.mean >= LIGHT_MIN && m.mean <= LIGHT_MAX && m.clip <= CLIP_MAX,
    "Light: pass. Brightness looks even.",
    "Light: retake. Too dark or too bright: move near a window, avoid direct sun, and retake.");
  setStep("s-focus", m.lapvar >= FOCUS_MIN, "Focus: pass. Edges look sharp.",
    "Focus: retake. Hold still, tap to focus, retake.");
  setStep("s-frame", aspectOk(w, h), "Framing: pass. The shape is 1:1 or 4:3.",
    "Framing: try the 1:1 or 4:3 centred crop below.");
  el("m-out").textContent = "Mean light " + m.mean.toFixed(1) + ", clipped share " + m.clip.toFixed(3) +
    ", focus score " + m.lapvar.toFixed(1) + " (pass at " + FOCUS_MIN + " or more).";
  const view = el("c-view");
  view.width = w;
  view.height = h;
  view.getContext("2d").drawImage(state.bitmap, x, y, w, h, 0, 0, w, h);
  el("b-save").disabled = false;
}
async function onFile() {
  const f = el("f-file").files[0];
  el("b-save").disabled = true;
  if (!f) { return; }
  if (!ALLOWED_TYPES.includes(f.type)) { el("src-note").textContent = "Only PNG, JPEG or WebP photos."; return; }
  if (f.size > MAX_FILE_BYTES) { el("src-note").textContent = "Photo is larger than 25 MB."; return; }
  try {
    if (state.bitmap) { state.bitmap.close(); }
    state.bitmap = await createImageBitmap(f, { imageOrientation: "from-image" });
    el("src-note").textContent = "Photo read on this device only (" + state.bitmap.width + " x " +
      state.bitmap.height + ").";
    analyse();
  } catch (err) {
    state.bitmap = null;
    el("src-note").textContent = "This file could not be read as an image.";
  }
}
function save() {
  if (!state.bitmap) { return; }
  el("c-view").toBlob((blob) => {
    if (!blob) { return; }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = EXPORT_NAME;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }, "image/png");
}
document.addEventListener("DOMContentLoaded", () => {
  el("f-file").addEventListener("change", onFile);
  el("f-crop").addEventListener("change", () => { state.crop = el("f-crop").value; if (state.bitmap) { analyse(); } });
  el("b-save").addEventListener("click", save);
});
"""


def coach_js():
    th = "\n".join("const %s = %s;" % (k, json.dumps(v)) for k, v in THRESHOLDS)
    return (COACH_JS.replace("__THRESHOLDS__", th).replace("__ALLOWED__", json.dumps(list(ALLOWED_TYPES)))
            .replace("__EXPORT__", EXPORT_NAME))


def coach_index():
    lines = page_head("AI Fur Good v6.0 photo coach [simulated]", "coach.css",
                      extra=('<script src="coach.js" defer></script>',))
    lines += ["<body>", '<header class="top">', "<h1>AI Fur Good v6.0 shelter photo coach</h1>",
              para("Zero upload: every pixel stays in this browser tab. Nothing is sent, posted or stored. Three "
                   "quick checks help a shelter make a usable first photo for a listing that has none.",
                   "p", ' class="banner"'),
              para(S.esc(HONEST_EN), "p", ' class="banner"'),
              para("Real-phone checks: NOT_YET_RUN. Shelter outcomes: UNMEASURED_PENDING_PILOT. The checks are a "
                   "pixel heuristic; they never promise that a pet will find a home.", "p", ' class="status"'),
              '<noscript><p class="banner">The coach needs scripts turned on. The printable card works without '
              "them.</p></noscript>", "</header>", "<main>",
              '<section class="panel" aria-labelledby="s1-h">', '<h2 id="s1-h">Pick a photo</h2>',
              '<label for="f-file">Photo (PNG, JPEG or WebP; read on this device only, max 25 MB)</label>',
              '<input id="f-file" type="file" accept="image/png,image/jpeg,image/webp">',
              '<p class="note" id="src-note">No photo loaded yet.</p>', "</section>",
              '<section class="panel" aria-labelledby="s2-h">', '<h2 id="s2-h">Three checks</h2>', "<ol>",
              '<li>Light (exposure and clipping): <span id="s-light">waiting for a photo</span></li>',
              '<li>Focus (Laplacian variance): <span id="s-focus">waiting for a photo</span></li>',
              '<li>Framing (1:1 or 4:3): <span id="s-frame">waiting for a photo</span></li>', "</ol>",
              '<p class="note" id="m-out"></p>',
              '<label for="f-crop">Centred crop</label>', '<select id="f-crop">',
              '<option value="none">No crop</option>', '<option value="1:1">1:1 square</option>',
              '<option value="4:3">4:3 (3:4 for tall photos)</option>', "</select>", "</section>",
              '<section class="panel" aria-labelledby="s3-h">', '<h2 id="s3-h">Preview and save</h2>',
              '<canvas id="c-view" width="320" height="240"></canvas>',
              '<p><button id="b-save" type="button" disabled>Save PNG (%s)</button></p>' % EXPORT_NAME,
              para("The saved file is a fresh PNG drawn from the canvas: no original file name, and "
                   + S.esc(HONEST_EN[0].lower() + HONEST_EN[1:]), "p", ' class="note"'),
              "</section>",
              '<section class="panel" aria-labelledby="s4-h">', '<h2 id="s4-h">Printable guide</h2>',
              para('<a href="card.html">Open the printable A4 photo guide card</a> (English, Bahasa Melayu and '
                   "Chinese; BM and ZH: NEEDS_NATIVE_REVIEW)."), "</section>", "</main>",
              '<footer>See also <a href="../v60_action_bridge/">the v6.0 action bridge</a> and',
              '<a href="../v60_fundraising_poster/">the v6.0 fundraising poster</a>.</footer>',
              "</body>", "</html>"]
    return "\n".join(lines) + "\n"


def coach_card():
    lines = page_head("AI Fur Good v6.0 photo guide card (A4)", "card.css",
                      extra=('<link rel="stylesheet" href="print.css" media="print">',))
    lines += ["<body>", '<main class="card">', "<h1>" + S.esc(CARD["en"]["title"]) + " (A4)</h1>",
              para("Print on one A4 page and keep it near the photo spot. Tips only; no tip promises an "
                   "adoption.", "p", ' class="note"')]
    names = {"en": "English", "bm": "Bahasa Melayu", "zh": "Chinese"}
    for lang in S.LANGS:
        t = CARD[lang]
        badge = "" if lang == "en" else ' <span class="badge">NEEDS_NATIVE_REVIEW</span>'
        lines.append('<section lang="%s">' % S.HTML_LANG[lang])
        lines.append("<h2>" + S.wrap_markup(S.esc(t["title"]), 100, 4) + badge + "</h2>")
        lines.append('<p class="note" lang="en">%s</p>' % names[lang])
        lines.append("<ul>")
        for i in range(1, 7):
            lines.append(para(S.esc(t["tip_%d" % i]), "li"))
        lines.append("</ul>")
        lines.append(para(S.esc(t["honest"]), "p", ' class="honest"'))
        lines.append("</section>")
    lines += ['<p class="no-print"><a href="index.html">Back to the photo coach</a></p>', "</main>", "</body>",
              "</html>"]
    return "\n".join(lines) + "\n"


def card_entries(lang):
    status = S.EN_STATUS if lang == "en" else S.NNR
    return [{"key": k, "review_status": status, "reviewer_initials": "", "text": CARD[lang][k]}
            for k in CARD_KEYS]


def card_table_errors(blobs):
    return S.table_file_errors(blobs, CARD_KEYS, "honest", HONEST)


ZH_SUMMARY = (
    ("t", "\u6309\u520a\u767b\u6570\u91cf\u5206\u5c42\u6821\u51c6\u540e\uff0c"
          "\u6700\u5dee\u5c42\u7684\u8986\u76d6\u7387\u7531 "), ("f", "pooled_worst_tier"),
    ("t", " \u5347\u81f3 "), ("f", "mondrian_worst_tier"), ("t", "\uff1b\u5c42\u95f4\u5dee\u8ddd\u7531 "),
    ("f", "spread_before_pp"), ("t", " pp \u964d\u81f3 "), ("f", "spread_after_pp"),
    ("t", " pp\u3002\u65e0\u7167\u7247\u7684\u520a\u767b\u4ecd\u53ea\u6709 "), ("f", "no_photo"),
    ("t", "\uff08n="), ("f", "no_photo_n"),
    ("t", "\uff09\uff1b\u6709\u5065\u5eb7\u7167\u7247\u7684\u520a\u767b\u4e5f\u53ea\u6709 "), ("f", "healthy_photo"),
    ("t", "\uff0c\u4ecd\u4f4e\u4e8e "), ("f", "target"),
    ("t", " \u76ee\u6807\u3002\u7167\u7247\u4e0d\u80fd\u4fee\u597d\u6a21\u578b\u3002"
          "\u6536\u5bb9\u6240\u7684\u5b9e\u9645\u7ed3\u679c\uff1aUNMEASURED_PENDING_PILOT\u3002"),
)
BM_SUMMARY = (
    ("t", "Selepas kalibrasi dalam setiap peringkat bilangan senarai, liputan peringkat terburuk naik dari "),
    ("f", "pooled_worst_tier"), ("t", " ke "), ("f", "mondrian_worst_tier"),
    ("t", ", dan jurang antara peringkat turun dari "), ("f", "spread_before_pp"), ("t", " pp ke "),
    ("f", "spread_after_pp"), ("t", " pp. Senarai tanpa foto kekal pada "), ("f", "no_photo"),
    ("t", " (n="), ("f", "no_photo_n"), ("t", "). Senarai dengan foto yang baik pun hanya "),
    ("f", "healthy_photo"), ("t", ", masih di bawah sasaran "), ("f", "target"),
    ("t", ". Foto tidak membetulkan model. Hasil sebenar di pusat perlindungan: UNMEASURED_PENDING_PILOT."),
)


def segments_markup(segs, figs):
    return "".join(S.esc(v) if k == "t" else fig(v, figs) for k, v in segs)


def bridge_index(figs):
    f = lambda k: fig(k, figs)
    lines = page_head("AI Fur Good v6.0 action bridge", "bridge.css")
    lines += ["<body>", '<header class="top">',
              "<h1>AI Fur Good v6.0 action bridge: from fair uncertainty to a next step</h1>",
              para("Every figure below is copied from the pinned v5.9 eval snapshot (SHA-256 prefix "
                   "4dd9b9043f62) and re-verified by the generator. They are out-of-fold results on historical "
                   "listings in " + f("folds") + "-fold GroupKFold by rescuer, not observed adoptions. Shelter "
                   "outcomes: UNMEASURED_PENDING_PILOT.", "p", ' class="banner"'),
              para("Video status: MP4_HOLD_PENDING_KOKORO (no narrated video exists); TTS weights: "
                   "HOLD_KOKORO_WEIGHTS_MISSING. No shelter pilot has run. This page has no scripts.", "p",
                   ' class="status"'),
              "</header>", "<main>",
              '<section class="panel" aria-labelledby="w-h">', '<h2 id="w-h">Who a single band lets down</h2>',
              para("Small rescuers are the ones a single pooled uncertainty band lets down. In " + f("folds") +
                   "-fold GroupKFold by rescuer, the pooled band covered only " + f("pooled_worst_tier") +
                   " of pets from one-listing rescuers. Calibrating inside each listing-count tier lifts the "
                   "worst tier to " + f("mondrian_worst_tier") + " and cuts tier spread from " +
                   f("spread_before_pp") + " pp to " + f("spread_after_pp") + " pp."),
              "</section>",
              '<section class="panel" aria-labelledby="g-h">', '<h2 id="g-h">The gap that stays open</h2>',
              para("Listings with no photo are covered only " + f("no_photo") + " (n=" + f("no_photo_n") +
                   "), because each tier-by-photo cell is small. Even pets with a healthy photo sit at " +
                   f("healthy_photo") + ", also below the " + f("target") + " target, so a photo does not fix "
                   "the model: it moves a listing out of the smallest, least certain group and gives adopters "
                   "something to see."),
              para('Next step for a listing with no photo: <a href="../v60_photo_coach/">open the v6.0 photo '
                   "coach</a> (zero upload; camera data such as location is removed on export)."),
              "</section>",
              '<section class="panel" aria-labelledby="q-h">', '<h2 id="q-h">What the queue is for</h2>',
              para("The queue orders human effort; it never decides which pets matter. CRITICAL means act "
                   "first, never least adoptable. That is why the next step for a CRITICAL listing is a photo, "
                   "then a poster. Queue labels stay shelter-only and never appear on public posters."),
              para('Then make a poster: <a href="../v60_fundraising_poster/">open the v6.0 trilingual '
                   "fundraising poster</a> (no queue labels, no waiting-time estimates, no payment details)."),
              "<ul>",
              para("[simulated] Listing A: no photo. Next step: photo coach, then a poster.", "li"),
              para("[simulated] Listing B: one blurry photo. Next step: retake with the focus check.", "li"),
              para("[simulated] Listing C: photo and poster ready. Next step: share through the shelter's "
                   "official channel.", "li"),
              "</ul>", "</section>",
              '<section class="panel" aria-labelledby="bm-h" lang="ms">',
              '<h2 id="bm-h">Ringkasan (Bahasa Melayu) <span class="badge">NEEDS_NATIVE_REVIEW</span></h2>',
              para(segments_markup(BM_SUMMARY, figs)), "</section>",
              '<section class="panel" aria-labelledby="zh-h" lang="zh-Hans">',
              '<h2 id="zh-h">' + S.esc("\u6458\u8981") + ' (Chinese) <span class="badge">NEEDS_NATIVE_REVIEW'
              "</span></h2>",
              para(segments_markup(ZH_SUMMARY, figs)), "</section>",
              '<section class="panel" aria-labelledby="s-h">', '<h2 id="s-h">Sources in the pinned snapshot</h2>',
              "<table>", "<tr><th>Figure</th><th>Value</th><th>Snapshot field</th></tr>"]
    for key, src in FIGURE_SOURCES:
        lines.append("<tr><td>%s</td>\n<td>%s</td>\n<td>%s</td></tr>" % (key, f(key), S.esc(src)))
    lines += ["</table>", "</section>", "</main>",
              "<footer>Static page, no scripts. Wording: listing-count tier. BM and ZH: NEEDS_NATIVE_REVIEW."
              "</footer>", "</body>", "</html>"]
    return "\n".join(lines) + "\n"


def route_meta(route, extra):
    meta = {"generator": GEN_NAME, "version": GEN_VERSION, "route": "/" + route + "/", "c_dem_1": C_DEM_1,
            "csp": S.CSP, "status": "UNMEASURED_PENDING_PILOT", "real_phone_checks": "NOT_YET_RUN"}
    meta.update(extra)
    return meta


def finish_route(files, prefix, meta):
    meta["files"] = [{"path": rel[len(prefix):], "sha256": S.sha256_bytes(files[rel])}
                     for rel in sorted(files) if rel.startswith(prefix)]
    files[prefix + "MANIFEST.json"] = (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("ascii")


def build_files(snap):
    figs = derive_figures(snap)
    blobs = dict((lang, S.table_bytes(card_entries(lang))) for lang in S.LANGS)
    errs = card_table_errors(blobs)
    if errs:
        raise S.RuleError(errs[0])
    c, b = COACH + "/", BRIDGE + "/"
    files = {c + "index.html": coach_index().encode("ascii"), c + "coach.js": coach_js().encode("ascii"),
             c + "coach.css": PAGE_CSS.encode("ascii"), c + "card.html": coach_card().encode("ascii"),
             c + "card.css": CARD_CSS.encode("ascii"), c + "print.css": PRINT_CSS.encode("ascii")}
    for lang in S.LANGS:
        files[c + "strings/%s.json" % lang] = blobs[lang]
    finish_route(files, c, route_meta(COACH, {
        "thresholds": dict(THRESHOLDS), "allowed_types": list(ALLOWED_TYPES), "export_name": EXPORT_NAME,
        "review": {"en": S.EN_STATUS, "bm": S.NNR, "zh": S.NNR},
        "exif_gate": "synthetic JPEG APP1 Exif + GPS IFD fixture stripped by PNG re-encode (pure stdlib)"}))
    files[b + "index.html"] = bridge_index(figs).encode("ascii")
    files[b + "bridge.css"] = PAGE_CSS.encode("ascii")
    finish_route(files, b, route_meta(BRIDGE, {
        "figures": figs, "figure_sources": dict(FIGURE_SOURCES), "snapshot_sha256": SNAPSHOT_SHA256,
        "snapshot_path": S.COMP_REL + "/" + SNAPSHOT_REL, "pack873_sums": S.FROZEN_PACKS[3][2],
        "wording": "listing-count tier", "scripts": 0}))
    herrs = []
    for rel in sorted(files):
        herrs.extend(S.hygiene_errors(rel, files[rel], generated=True))
    if herrs:
        raise S.RuleError(herrs[0])
    return files


# ------------------------------------------------------------------ selftest
def synthetic_snapshot():
    return {"arms": {"baseline_abs": {"worst_shelter_tier": "singleton", "worst_shelter_tier_coverage": 0.8713,
                                      "per_shelter_tier_coverage": {"large": 0.9415, "medium": 0.9008,
                                                                    "singleton": 0.8713, "small": 0.877}},
                     "mondrian_tier": {"worst_shelter_tier_coverage": 0.8929,
                                       "per_shelter_tier_coverage": {"large": 0.8929, "medium": 0.8988,
                                                                     "singleton": 0.9017, "small": 0.8973}},
                     "mondrian_tier_photo_health": {"per_photo_health_coverage": {
                         "health_issue": 0.9243, "healthy_photo": 0.8974, "no_photo": 0.8731}}},
            "dataset": {"photo_health_row_counts": {"no_photo": 323}},
            "protocol": {"target_coverage": 0.9, "folds": 5}}


def _pin_error(fn):
    try:
        fn()
    except S.PinError:
        return True
    return False


def selftest_cases():
    c = list(("exif." + n, ok) for n, ok in exif_fixture_report())
    flat = coach_metrics([128] * 64, 8, 8)
    c.append(("coach_flat_light_pass", coach_verdict(flat, 8, 8)["light"]))
    c.append(("coach_flat_focus_retake", not coach_verdict(flat, 8, 8)["focus"]))
    checker = [(0 if (x + y) % 2 else 200) for y in range(8) for x in range(8)]
    c.append(("coach_checker_focus_pass", coach_verdict(coach_metrics(checker, 8, 8), 8, 8)["focus"]))
    c.append(("coach_dark_retake", not coach_verdict(coach_metrics([20] * 64, 8, 8), 8, 8)["light"]))
    c.append(("coach_clipped_retake", not coach_verdict(coach_metrics([128] * 60 + [255] * 4, 8, 8), 8, 8)
                                                                       ["light"]))
    c.append(("coach_framing", aspect_ok(1200, 900) and aspect_ok(900, 900) and not aspect_ok(1600, 900)))
    c.append(("coach_crop_43", crop_rect(1600, 900, 4.0 / 3.0) == (200, 0, 1200, 900)))
    c.append(("coach_crop_11", crop_rect(900, 1600, 1.0) == (0, 350, 900, 900)))
    c.append(("coach_thresholds_pinned", THRESHOLDS == (
        ("ANALYSIS_MAX_SIDE", 512), ("LIGHT_MIN", 70), ("LIGHT_MAX", 190), ("CLIP_LO", 5), ("CLIP_HI", 250),
        ("CLIP_MAX", 0.05), ("FOCUS_MIN", 60.0), ("ASPECT_TOL", 0.02), ("MAX_FILE_BYTES", 26214400))))
    snap = synthetic_snapshot()
    c.append(("bridge_figures_ok", derive_figures(snap) == dict(EXPECTED_FIGURES)))
    bad = json.loads(json.dumps(snap))
    bad["arms"]["mondrian_tier_photo_health"]["per_photo_health_coverage"]["no_photo"] = 0.9001
    c.append(("bridge_no_photo_tamper", _pin_error(lambda: derive_figures(bad))))
    bad = json.loads(json.dumps(snap))
    bad["arms"]["mondrian_tier_photo_health"]["per_photo_health_coverage"]["healthy_photo"] = 0.9012
    c.append(("bridge_healthy_photo_above_target_refused", _pin_error(lambda: derive_figures(bad))))
    bad = json.loads(json.dumps(snap))
    bad["dataset"]["photo_health_row_counts"]["no_photo"] = 324
    c.append(("bridge_n_tamper", _pin_error(lambda: derive_figures(bad))))
    bad = json.loads(json.dumps(snap))
    del bad["protocol"]
    c.append(("bridge_schema_drift", _pin_error(lambda: derive_figures(bad))))
    page = bridge_index(dict(EXPECTED_FIGURES))
    c.append(("bridge_zero_script", "<script" not in page.lower()))
    c.append(("bridge_links", 'href="../v60_photo_coach/"' in page and 'href="../v60_fundraising_poster/"' in page))
    c.append(("bridge_wording", "listing-count tier" in page and "intake-volume" not in page))
    blobs = dict((lang, S.table_bytes(card_entries(lang))) for lang in S.LANGS)
    c.append(("card_tables_clean", not card_table_errors(blobs)))
    t = json.loads(blobs["zh"].decode("ascii"))
    t[0]["text"] = CARD["en"][t[0]["key"]]
    blobs2 = dict(blobs)
    blobs2["zh"] = S.table_bytes(t)
    c.append(("card_en_fallback_zh", bool(card_table_errors(blobs2))))
    return c


def run_selftest():
    cases = selftest_cases()
    lines = ["%s selftest.%s" % ("PASS" if ok else "FAIL", n) for n, ok in cases]
    fails = sum(1 for _, ok in cases if not ok)
    digest = S.sha256_bytes("\n".join("%s=%s" % (n, ok) for n, ok in cases).encode("ascii"))[:12]
    lines.append("SELFTEST %s %d/%d digest=%s" % ("GO" if not fails else "NO_GO", len(cases) - fails,
                                                   len(cases), digest))
    return lines, fails


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Item 949 v6.0 photo coach + action bridge generator (offline)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--emit-manifest", action="store_true")
    mode.add_argument("--verify-pins", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    mode.add_argument("--build", action="store_true")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--repo", default=None)
    ap.add_argument("--scratch", default=None)
    args = ap.parse_args(argv)
    _, scratch, repo = S.default_paths(args)
    pack_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        if args.selftest:
            lines, fails = run_selftest()
            sys.stdout.write("MODE selftest\n" + "\n".join(lines) + "\n")
            return 0 if not fails else 1
        if args.emit_manifest:
            S.verify_head(repo)
            files = build_files(read_snapshot(repo))
            meta = route_meta(COACH + " + " + BRIDGE, {"figures": dict(EXPECTED_FIGURES)})
            lines, tree = S.manifest_lines(files)
            meta["files"] = [{"path": ln.split("  ", 1)[1], "sha256": ln.split("  ", 1)[0],
                              "size": len(files[ln.split("  ", 1)[1]])} for ln in lines]
            meta["tree_sha256"] = tree
            meta["snapshot_sha256"] = SNAPSHOT_SHA256[:12]
            out = json.dumps(meta, indent=1, sort_keys=True) + "\n"
        elif args.verify_pins:
            lines = [S.verify_head(repo)]
            snap = read_snapshot(repo)
            lines.append("PIN snapshot %s %s" % (SNAPSHOT_REL, SNAPSHOT_SHA256[:12]))
            figs = derive_figures(snap)
            lines.extend("PIN figure %s=%s" % (k, figs[k]) for k, _ in EXPECTED_FIGURES)
            lines += S.verify_frozen_packs(scratch)
            out = ("MODE verify-pins\n" + "\n".join(lines) + "\nVERDICT V60_COACH_BRIDGE_PINS_GO checks=%d\n"
                   % len(lines))
        else:
            if args.out_dir is None:
                raise S.Refusal("--build needs --out-dir")
            S.verify_head(repo)
            snap = read_snapshot(repo)
            S.verify_frozen_packs(scratch)
            real = S.check_out_dir(args.out_dir, S.protected_roots(repo, scratch, pack_dir))
            files = build_files(snap)
            S.write_tree(real, files)
            lines, tree = S.manifest_lines(files)
            out = ("MODE build\n" + "\n".join(lines) + "\nBUILD V60_COACH_BRIDGE_GO files=%d tree=%s\n"
                   % (len(files), tree))
    except (S.PinError, S.Refusal, S.RuleError, FixtureError) as exc:
        sys.stderr.write("REFUSED %s: %s\n" % (type(exc).__name__, exc))
        return 2
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
