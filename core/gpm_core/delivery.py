# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-64：納品の仕様チェック（GIMP がなくても動く部分）。

- 仕様書は JSON だけ。知らない項目・同じ項目の 2 回書き・NaN を断る（T07）
- ファイルの形式は、拡張子ではなく中身の頭（マジックナンバー）で決める
- PNG と JPEG は、頭の部分だけを読んで、大きさ・色の種類・透明・解像度・埋めこまれた ICC プロファイルの名前を見る。
  画像は開かない。読む量・展開する量に上限をつける（T03）
- 名前の決まりは、正規表現そのままでは受けない。# @ * と {a|b} だけの小さな書き方を、決まった形の正規表現に直す
  （入れ子のくり返しを作れないので、時間のかかる正規表現〈ReDoS〉にならない）
- 結果は目安。「合格」とは言わない（T17）。報告の CSV は、式として動く値の頭に ' をつける
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from . import strictjson
from .ledger import cell_safe, report_csv

MODES = {"preview": "見るだけ（書き出さない）", "write": "報告の CSV を書き出す"}
MAX_SPEC = 64 * 1024
MAX_FILES = 2_000
MAX_FILE_BYTES = 50_000_000
MAX_SCAN = 4 * 1024 * 1024          # 頭から読むのは 4MB まで
MAX_ICC = 1_000_000                 # ICC プロファイルは 1MB まで（展開したあと）
MAX_PATTERN = 120
MAX_NAME = 255
REPORT = "delivery-check.csv"
COLORS = ("rgb", "gray", "cmyk", "indexed")
FORMATS = ("jpeg", "png", "webp", "gif", "tiff", "bmp")
EXT = {"jpeg": (".jpg", ".jpeg"), "png": (".png",), "webp": (".webp",), "gif": (".gif",),
       "tiff": (".tif", ".tiff"), "bmp": (".bmp",)}
SPEC_KEYS = ("name", "pattern", "count", "formats", "width", "height", "color", "profile", "alpha", "ppi", "max_kb")
NOTE = "結果は目安です。納品先の確認と、自分の目での確かめも続けてください"


class SpecError(ValueError):
    pass


class Info(NamedTuple):
    format: str                 # 中身から決めた形式（分からなければ "?"）
    width: int
    height: int
    color: str                  # rgb・gray・cmyk・indexed・?
    alpha: bool
    bits: int
    ppi: Optional[float]
    profile: Optional[str]      # 埋めこまれた ICC プロファイルの名前（なければ None）
    size: int


class Row(NamedTuple):
    name: str
    marks: List[str]            # × の理由（空なら目安を満たす）
    info: Optional[Info]


# ---- 仕様書 ----

_TOKEN = re.compile(r"\{[^{}]*\}|.", re.S)


def pattern_regex(pat: str) -> "re.Pattern[str]":
    """# は半角の数字 1 つ、@ は半角の英小文字 1 つ、* は半角の英数字・-・_ の 1 文字以上、{a|b} はどれか 1 つ。
    ほかの文字は、その文字のまま（大文字・小文字も区別する）。"""
    if not isinstance(pat, str) or not 1 <= len(pat) <= MAX_PATTERN:
        raise SpecError(f"名前の決まり（pattern）は 1〜{MAX_PATTERN} 文字の文字で書いてください")
    out, stars = [], 0
    for tok in _TOKEN.findall(pat):
        if tok == "#":
            out.append("[0-9]")
        elif tok == "@":
            out.append("[a-z]")
        elif tok == "*":
            stars += 1
            out.append("[A-Za-z0-9_-]+")
        elif tok.startswith("{"):
            alts = tok[1:-1].split("|")
            if not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,30}", a) for a in alts) or len(alts) > 20:
                raise SpecError("名前の決まりの {a|b} には、半角の英数字と - _ . だけを、| で区切って書いてください")
            out.append("(?:" + "|".join(re.escape(a) for a in alts) + ")")
        elif tok in "\\()[]+?^$|{}":
            raise SpecError(f"名前の決まりに「{tok}」は使えません（正規表現は受け付けません。# @ * と {{a|b}} を使ってください）")
        elif ord(tok) < 0x21 or ord(tok) > 0x7e:
            raise SpecError("名前の決まりには、半角の文字だけを使ってください")
        else:
            out.append(re.escape(tok))
    if stars > 2:
        raise SpecError("名前の決まりの * は 2 つまでです")
    return re.compile("".join(out), re.ASCII)


def naive_name_ok(name: str, regex: str) -> bool:
    """失敗の見本：仕様書の正規表現を、そのまま re.match で使う（\\d が全角の数字にも合い、うしろも確かめない）。"""
    return re.match(regex, name) is not None


def _range(where: str, v: Any, lo: float, hi: float) -> Tuple[float, float]:
    if isinstance(v, bool):
        raise SpecError(f"{where} は数か [下限, 上限] で書いてください")
    if isinstance(v, (int, float)):
        v = [v, v]
    if (not isinstance(v, list) or len(v) != 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
            or not lo <= v[0] <= v[1] <= hi):
        raise SpecError(f"{where} は {lo:g}〜{hi:g} の数か、[下限, 上限] で書いてください")
    return float(v[0]), float(v[1])


def parse_spec(text: str) -> Dict[str, Any]:
    try:
        d = strictjson.load_json_text(text, MAX_SPEC)
        strictjson.keys("仕様書", d, ("pattern", "formats"), [k for k in SPEC_KEYS if k not in ("pattern", "formats")])
    except strictjson.RecipeError as e:
        raise SpecError(str(e).replace("レシピ", "仕様書").replace("仕様書 に", "仕様書に")) from None
    spec: Dict[str, Any] = {"name": str(d.get("name", "仕様書"))[:40]}
    spec["regex"] = pattern_regex(d["pattern"])
    spec["pattern"] = d["pattern"]
    fm = d["formats"]
    if not isinstance(fm, list) or not fm or not all(f in FORMATS for f in fm):
        raise SpecError(f"formats は {'・'.join(FORMATS)} から選んで [ ] で書いてください")
    spec["formats"] = list(dict.fromkeys(fm))
    if "count" in d:
        spec["count"] = _range("count", d["count"], 0, MAX_FILES)
    for k in ("width", "height"):
        if k in d:
            spec[k] = _range(k, d[k], 1, 100_000)
    if "ppi" in d:
        spec["ppi"] = _range("ppi", d["ppi"], 1, 10_000)
    if "max_kb" in d:
        spec["max_kb"] = _range("max_kb", d["max_kb"], 1, MAX_FILE_BYTES // 1000)[1]
    if "color" in d:
        c = d["color"]
        if not isinstance(c, list) or not c or not all(x in COLORS for x in c):
            raise SpecError(f"color は {'・'.join(COLORS)} から選んで [ ] で書いてください")
        spec["color"] = c
    if "alpha" in d:
        try:
            spec["alpha"] = strictjson.boolean("alpha", d["alpha"])
        except strictjson.RecipeError as e:
            raise SpecError(str(e)) from None
    if "profile" in d:
        p = d["profile"]
        if p is not None and (not isinstance(p, str) or not 1 <= len(p) <= 60):
            raise SpecError("profile は、プロファイルの名前に含まれる文字（60 文字まで）か null で書いてください")
        spec["profile"] = p
    return spec


def read_spec(path) -> Dict[str, Any]:
    try:
        return parse_spec(strictjson.read_text_file(path, MAX_SPEC))
    except strictjson.RecipeError as e:
        raise SpecError(str(e).replace("レシピ", "仕様書")) from None
    except UnicodeDecodeError:
        raise SpecError("仕様書が UTF-8 ではありません") from None


# ---- 画像の頭を読む ----

def sniff(head: bytes) -> str:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[:2] == b"BM":
        return "bmp"
    return "?"


def naive_format(name: str) -> str:
    """失敗の見本：拡張子で形式を決める。"""
    ext = Path(name).suffix.lower()
    return next((f for f, exts in EXT.items() if ext in exts), "?")


def icc_name(data: bytes) -> Optional[str]:
    """ICC プロファイルの「desc」（v2 の desc か v4 の mluc）を読む。読めなければ None。"""
    if len(data) < 132:
        return None
    n = struct.unpack(">I", data[128:132])[0]
    if n > 200:
        return None
    for i in range(n):
        o = 132 + 12 * i
        if o + 12 > len(data):
            return None
        sig, off, size = struct.unpack(">4sII", data[o:o + 12])
        if sig != b"desc" or off + size > len(data) or size < 12:
            continue
        body = data[off:off + size]
        if body[:4] == b"desc":
            ln = struct.unpack(">I", body[8:12])[0]
            txt = body[12:12 + min(ln, size - 12)].split(b"\x00")[0]
            return txt.decode("latin-1").strip()[:80] or None
        if body[:4] == b"mluc" and size >= 28:
            cnt, rsz = struct.unpack(">II", body[8:16])
            if cnt >= 1:
                ln, ro = struct.unpack(">II", body[20:28])
                return body[ro:ro + ln].decode("utf-16-be", "replace").strip()[:80] or None
    return None


def _inflate(comp: bytes) -> bytes:
    d = zlib.decompressobj()
    out = d.decompress(comp, MAX_ICC + 1)
    if len(out) > MAX_ICC:
        raise SpecError("PNG の中の ICC プロファイルが大きすぎます（展開すると 1MB をこえる）")
    return out


def _png(data: bytes, size: int) -> Info:
    w, h, bits, ctype = struct.unpack(">IIBB", data[16:26])
    color = {0: "gray", 2: "rgb", 3: "indexed", 4: "gray", 6: "rgb"}.get(ctype, "?")
    alpha, ppi, prof, i = ctype in (4, 6), None, None, 8
    while i + 8 <= len(data):
        n, t = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        if t == b"tRNS":
            alpha = True
        elif t == b"pHYs" and len(body) >= 9 and body[8] == 1:
            ppi = round(struct.unpack(">I", body[:4])[0] * 0.0254, 1)
        elif t == b"iCCP" and b"\x00" in body:
            k = body.index(b"\x00")
            prof = icc_name(_inflate(body[k + 2:])) or body[:k].decode("latin-1")
        elif t == b"sRGB" and prof is None:
            prof = "sRGB"
        elif t in (b"IDAT", b"IEND"):
            break
        i += 12 + n
    return Info("png", w, h, color, alpha, bits, ppi, prof, size)


def _jpeg(data: bytes, size: int) -> Info:
    i, w = 2, None
    h = bits = comps = 0
    ppi, icc, adobe = None, [], None
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            break
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        ln = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 2 + ln]
        if m == 0xE0 and seg[:5] == b"JFIF\x00" and len(seg) >= 12:
            unit, xd = seg[7], struct.unpack(">H", seg[8:10])[0]
            ppi = float(xd) if unit == 1 else round(xd * 2.54, 1) if unit == 2 else None
        elif m == 0xE2 and seg[:12] == b"ICC_PROFILE\x00":
            icc.append((seg[12], seg[14:]))
            if sum(len(c) for _, c in icc) > MAX_ICC:
                raise SpecError("JPEG の中の ICC プロファイルが大きすぎます（1MB をこえる）")
        elif m == 0xEE and seg[:5] == b"Adobe" and len(seg) >= 12:
            adobe = seg[11]
        elif m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            bits, h, w, comps = struct.unpack(">BHHB", seg[:6])
            break
        elif m == 0xDA:
            break
        i += 2 + ln
    if w is None:
        raise SpecError("JPEG の大きさが読めません")
    color = {1: "gray", 3: "rgb", 4: "cmyk"}.get(comps, "?")
    prof = icc_name(b"".join(c for _, c in sorted(icc))) if icc else None
    return Info("jpeg", w, h, color, False, bits, ppi, prof, size)


def read_info(path) -> Info:
    p = Path(path)
    size = p.stat().st_size
    if size > MAX_FILE_BYTES:
        raise SpecError(f"ファイルが大きすぎます（{MAX_FILE_BYTES // 1_000_000}MB まで）")
    with open(p, "rb") as f:
        data = f.read(MAX_SCAN)
    fmt = sniff(data[:16])
    try:
        if fmt == "png":
            return _png(data, size)
        if fmt == "jpeg":
            return _jpeg(data, size)
    except (struct.error, zlib.error, IndexError):
        raise SpecError("ファイルの頭が壊れていて読めません") from None
    return Info(fmt, 0, 0, "?", False, 0, None, None, size)


def list_files(folder) -> List[str]:
    """フォルダの直下のファイル（サブフォルダ・「.」で始まる名前・シンボリックリンクは見ない）。"""
    out = []
    for p in sorted(Path(folder).iterdir()):
        if p.name.startswith(".") or p.is_symlink() or not p.is_file():
            continue
        out.append(p.name)
        if len(out) > MAX_FILES:
            raise SpecError(f"ファイルが多すぎます（{MAX_FILES:,} 個まで）")
    return out


# ---- 照らし合わせ ----

def _in(v: float, r: Tuple[float, float]) -> bool:
    return r[0] <= v <= r[1]


def _r(r: Tuple[float, float]) -> str:
    return f"{r[0]:g}" if r[0] == r[1] else f"{r[0]:g}〜{r[1]:g}"


def check_file(name: str, info: Optional[Info], spec: Dict[str, Any], err: Optional[str] = None) -> Row:
    marks = []
    if len(name) > MAX_NAME or not spec["regex"].fullmatch(name):
        marks.append(f"名前が決まり「{spec['pattern']}」に合わない")
    if info is None:
        return Row(name, marks + [err or "読めない"], None)
    if info.format not in spec["formats"]:
        marks.append(f"形式が {info.format}（{'・'.join(spec['formats'])} のどれか）")
    elif naive_format(name) != info.format:
        marks.append(f"拡張子と中身がちがう（中身は {info.format}）")
    if info.format in ("png", "jpeg"):
        for k, v in (("width", info.width), ("height", info.height)):
            if k in spec and not _in(v, spec[k]):
                marks.append(f"{'幅' if k == 'width' else '高さ'} {v}（{_r(spec[k])}）")
        if "color" in spec and info.color not in spec["color"]:
            marks.append(f"色の種類が {info.color}（{'・'.join(spec['color'])}）")
        if spec.get("alpha") is False and info.alpha:
            marks.append("透明がある")
        if "ppi" in spec and (info.ppi is None or not _in(info.ppi, spec["ppi"])):
            marks.append(f"解像度 {info.ppi if info.ppi is not None else 'なし'}（{_r(spec['ppi'])}）")
        if "profile" in spec:
            want = spec["profile"]
            if want is None and info.profile:
                marks.append(f"プロファイル「{info.profile[:40]}」が入っている（入れない決まり）")
            elif want and (not info.profile or want.lower() not in info.profile.lower()):
                marks.append(f"プロファイルが「{(info.profile or 'なし')[:40]}」（「{want}」を含む名前）")
    elif any(k in spec for k in ("width", "height", "color", "ppi", "profile")):
        marks.append(f"{info.format} は大きさ・色を見ていない（PNG と JPEG だけ）")
    if "max_kb" in spec and info.size > spec["max_kb"] * 1000:
        marks.append(f"{info.size / 1000:,.0f}KB（{spec['max_kb']:g}KB まで）")
    return Row(name, marks, info)


def describe(rows: Sequence[Row], spec: Dict[str, Any]) -> List[str]:
    bad = [r for r in rows if r.marks]
    out = [f"仕様書「{spec['name']}」：ファイル {len(rows)} 個・目安を満たす {len(rows) - len(bad)} 個・× {len(bad)} 個"]
    if "count" in spec and not _in(len(rows), spec["count"]):
        out.append(f"× ファイルの数が {len(rows)} 個（{_r(spec['count'])} 個）")
    for r in rows:
        i = r.info
        what = f"{i.format}・{i.width}×{i.height}・{i.color}{'・透明' if i.alpha else ''}・{i.profile or 'プロファイルなし'}" if i else "－"
        out.append(f"{'×' if r.marks else '○'} {short(r.name)}（{what}）" + (f"：{'・'.join(r.marks)}" if r.marks else ""))
    out.append(NOTE)
    return out


def short(s: str, n: int = 50) -> str:
    s = "".join("?" if ord(c) < 32 or 0x7f <= ord(c) < 0xa0 or c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" else c for c in s)
    return s if len(s) <= n else s[:n - 1] + "…"


def report_rows(rows: Sequence[Row]) -> List[List[str]]:
    out = [["ファイル", "結果", "形式", "幅", "高さ", "色", "透明", "解像度", "プロファイル", "KB", "理由"]]
    for r in rows:
        i = r.info
        out.append([r.name, "×" if r.marks else "○", i.format if i else "", str(i.width) if i else "", str(i.height) if i else "",
                    i.color if i else "", ("あり" if i.alpha else "なし") if i else "", "" if not i or i.ppi is None else f"{i.ppi:g}",
                    (i.profile or "") if i else "", f"{i.size / 1000:.0f}" if i else "", "・".join(r.marks)])
    return out


__all__ = ["MODES", "REPORT", "SpecError", "Info", "Row", "pattern_regex", "naive_name_ok", "parse_spec", "read_spec",
           "sniff", "naive_format", "icc_name", "read_info", "list_files", "check_file", "describe", "report_rows",
           "report_csv", "cell_safe"]
