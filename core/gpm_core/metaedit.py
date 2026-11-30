# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-46：写真のメタデータ（作者・著作権・説明・キーワード）の一括編集の計算（core.recipe・core.io）。

標準ライブラリだけで動く。GIMP を呼ぶ前に、書く文字を確かめ、どのタグに何を書くかを決める。

- キーワードは「、」「,」「;」改行で区切る。同じ言葉（大文字・小文字・全角半角のちがいだけ）は 1 つにする
- 同じ中身を XMP と IPTC の両方に書く（読むソフトによって、見る場所がちがうため）
- IPTC（IIM）には、欄ごとにバイト数の上限がある。日本語は UTF-8 で 1 文字 3 バイトなので、キーワードは 21 文字まで
- IPTC には「UTF-8 で書いた」という印（Iptc.Envelope.CharacterSet = ESC % G）も書く
- Exif の作者・著作権・説明は ASCII の欄なので、ASCII だけの文字のときだけ書く
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Sequence

from . import location as _location
from . import text as _text

EXTS = (".jpg", ".jpeg")
MAX_FILES = 500
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_KEYWORDS = 50
MAX_TEXT = 500                      # 作者・著作権・説明の、それぞれの文字数
MODES = {"preview": "見るだけ（書き出さない）", "write": "別のフォルダに書き出す"}
KEYWORD_MODES = {"add": "いまのキーワードに足す", "replace": "入れかえる", "clear": "キーワードを全部消す"}
GPS_MODES = {"remove": "位置情報を消す", "keep": "残す"}

# IPTC（IIM）の上限（バイト）。IPTC Photo Metadata Standard の「IIM Specs」による
IIM_MAX = {"Iptc.Application2.Keywords": 64, "Iptc.Application2.Byline": 32,
           "Iptc.Application2.Copyright": 128, "Iptc.Application2.Caption": 2000}
IPTC_UTF8 = "\x1b%G"

FIELDS = {   # 欄 → (XMP, IPTC, Exif)
    "creator": ("Xmp.dc.creator", "Iptc.Application2.Byline", "Exif.Image.Artist"),
    "rights": ("Xmp.dc.rights", "Iptc.Application2.Copyright", "Exif.Image.Copyright"),
    "description": ("Xmp.dc.description", "Iptc.Application2.Caption", "Exif.Image.ImageDescription"),
}
FIELD_NAMES = {"creator": "作者", "rights": "著作権", "description": "説明"}
KW_XMP, KW_IPTC = "Xmp.dc.subject", "Iptc.Application2.Keywords"
XP_KEYWORDS, XP_AUTHOR, LR_HIER = "Exif.Image.XPKeywords", "Exif.Image.XPAuthor", "Xmp.lr.hierarchicalSubject"
LABELS = {   # 一覧に出す名前
    "Exif.Image.Artist": "Exif の作者", "Exif.Image.Copyright": "Exif の著作権",
    "Exif.Image.ImageDescription": "Exif の説明",
    XP_KEYWORDS: "Windows のキーワード（XPKeywords）", XP_AUTHOR: "Windows の作者（XPAuthor）",
    LR_HIER: "Lightroom の階層のキーワード（lr:hierarchicalSubject）",
}

_SPLIT = re.compile(r"[,、，;；\n]")


class MetaEditError(ValueError):
    pass


def _check(where, s, max_len, allow_newline=False) -> str:
    try:
        return _text.check_user_text(where, s, max_len, allow_empty=True, allow_newline=allow_newline)
    except _text.TextError as e:
        raise MetaEditError(str(e)) from None


def _iim_fits(tag: str, value: str, where: str) -> None:
    n = len(value.encode("utf-8"))
    if n > IIM_MAX[tag]:
        raise MetaEditError(f"{where}「{value[:12]}…」は IPTC の上限 {IIM_MAX[tag]} バイトを超えます"
                            f"（いまは {n} バイト。日本語は 1 文字 3 バイト）")


def same_word(w: str) -> str:
    return unicodedata.normalize("NFKC", w).casefold()


def parse_keywords(s) -> List[str]:
    """キーワードの欄を、言葉のリストにする。空なら []。"""
    s = _check("キーワード", s, MAX_KEYWORDS * 70, allow_newline=True)
    out: List[str] = []
    seen = set()
    for w in _SPLIT.split(s.replace("\r\n", "\n")):
        w = w.strip()
        if not w:
            continue
        _iim_fits(KW_IPTC, w, "キーワード")
        if same_word(w) not in seen:
            seen.add(same_word(w))
            out.append(w)
    if len(out) > MAX_KEYWORDS:
        raise MetaEditError(f"キーワードは {MAX_KEYWORDS} 個までです（いまは {len(out)} 個）")
    return out


def check_keyword_mode(mode: str, new: Sequence[str]) -> None:
    """「入れかえる」で空、「全部消す」で言葉あり、は断る（思わず全部消さないため）。"""
    if mode not in KEYWORD_MODES:
        raise MetaEditError(f"キーワードの書き方がちがいます: {mode}")
    if mode == "replace" and not new:
        raise MetaEditError("「入れかえる」のに、キーワードが空です。全部消すときは、"
                            "「キーワードの書き方」で「キーワードを全部消す」を選んでください")
    if mode == "clear" and new:
        raise MetaEditError("「キーワードを全部消す」のときは、キーワードの欄を空にしてください")


def merge_keywords(old: Sequence[str], new: Sequence[str], mode: str) -> List[str]:
    """add なら old のあとに new のうち新しい言葉だけを足す。replace なら new だけ。clear なら空。"""
    check_keyword_mode(mode, new)
    if mode == "clear":
        return []
    base = [] if mode == "replace" else list(old)
    seen = {same_word(w) for w in base}
    out = list(base)
    for w in new:
        if same_word(w) not in seen:
            seen.add(same_word(w))
            out.append(w)
    if len(out) > MAX_KEYWORDS:
        raise MetaEditError(f"足すと、キーワードが {len(out)} 個になります（{MAX_KEYWORDS} 個まで）")
    return out


def check_fields(creator, rights, description) -> Dict[str, str]:
    """作者・著作権・説明を確かめる。空の欄は書かない（いまの値のまま）。"""
    vals = {"creator": creator, "rights": rights, "description": description}
    out = {}
    for k, v in vals.items():
        v = _check(FIELD_NAMES[k], v, MAX_TEXT)
        if v.strip() != v:
            raise MetaEditError(f"{FIELD_NAMES[k]} の前後に空白があります")
        if v:
            _iim_fits(FIELDS[k][1], v, FIELD_NAMES[k])
            out[k] = v
    return out


def is_ascii(s: str) -> bool:
    return all(32 <= ord(c) < 127 for c in s)


@dataclass
class Plan:
    strings: Dict[str, str] = field(default_factory=dict)       # タグ → 1 つの値
    lists: Dict[str, List[str]] = field(default_factory=dict)   # タグ → 複数の値（消してから書く）
    clear: List[str] = field(default_factory=list)              # 書かずに消すタグ
    skipped_exif: List[str] = field(default_factory=list)       # ASCII でないので Exif に書かない欄


def plan_tags(fields: Dict[str, str], keywords: List[str], kw_mode: str = "add") -> Plan:
    """どのタグに何を書くか。

    - キーワードと作者（IPTC の By-line も）は、何個でも持てる欄なので「複数の値」として、消してから書く
    - Exif の作者・著作権・説明は ASCII の欄。ASCII でない値のときは、前の Exif の値を消す（XMP・IPTC とずれないように）
    - 作者を書くときは、Windows の作者（XPAuthor）も消す
    - 「入れかえる」「全部消す」では、Windows のキーワードと Lightroom の階層のキーワードも消す
    """
    p = Plan()
    for k, v in fields.items():
        xmp, iptc, exif = FIELDS[k]
        if k == "creator":
            p.lists[xmp] = [v]          # dc:creator は並び（Seq）
            p.lists[iptc] = [v]         # By-line は何個でも持てる（0..unbounded）
            p.clear.append(XP_AUTHOR)
        else:
            p.strings[xmp] = v          # dc:rights・dc:description は言語つき（Lang Alt）
            p.strings[iptc] = v
        if is_ascii(v):
            p.strings[exif] = v
        else:
            p.clear.append(exif)
            p.skipped_exif.append(FIELD_NAMES[k])
    p.lists[KW_XMP] = list(keywords)
    p.lists[KW_IPTC] = list(keywords)
    if kw_mode in ("replace", "clear"):
        p.clear += [t for t in (XP_AUTHOR, XP_KEYWORDS, LR_HIER) if t not in p.clear]
    if fields or keywords:
        p.strings["Iptc.Envelope.CharacterSet"] = IPTC_UTF8
    return p


def removed_and_left(plan: Plan, present, kw_mode: str):
    """一覧に出す「消す項目」と「残る項目」（ファイルにあるものだけ）。"""
    present = set(present)
    removed = [LABELS[t] for t in plan.clear if t in present]
    left = [LABELS[t] for t in (XP_KEYWORDS, LR_HIER) if kw_mode == "add" and t in present]
    return removed, left


def is_target(name: str) -> bool:
    return name.lower().endswith(EXTS)


def short_list(words: Sequence[str], n: int = 5) -> str:
    s = "・".join(words[:n])
    return s + (f" ほか {len(words) - n} 個" if len(words) > n else "")


def describe(name: str, old_kw: Sequence[str], new_kw: Sequence[str], fields: Dict[str, str],
             gps: bool, gps_mode: str, location_text: bool, kw_mode: str = "add",
             removed: Sequence[str] = (), left: Sequence[str] = (), notes: Sequence[str] = ()) -> str:
    """1 枚分の予定を 1 行で書く。"""
    added = [w for w in new_kw if same_word(w) not in {same_word(o) for o in old_kw}]
    if kw_mode == "clear":
        tail = "（全部消す）"
    elif kw_mode == "replace":
        tail = f"（入れかえる：{short_list(new_kw)}）"
    else:
        tail = f"（足す：{short_list(added)}）" if added else ""
    parts = [f"キーワード {len(old_kw)} → {len(new_kw)} 個" + tail]
    if fields:
        parts.append("・".join(FIELD_NAMES[k] for k in fields) + "を書く")
    if gps:
        parts.append("位置情報：あり → " + ("消す" if gps_mode == "remove" else "残す"))
    if location_text:
        parts.append("地名の欄（市・国など）は残ります")
    if removed:
        parts.append("消す項目：" + "・".join(removed))
    if left:
        parts.append("残る項目：" + "・".join(left))
    parts += list(notes)
    return f"{name}：" + "、".join(parts)


def image_part(data: bytes) -> bytes:
    """JPEG の画素のデータ（最初の SOS から最後まで）。書く前と後で同じなら、画素は変わっていない。"""
    try:
        _, i = _location._jpeg_scan(data)
    except _location.LocationError as e:
        raise MetaEditError(str(e)) from None
    if data[:2] != b"\xff\xd8" or data[i:i + 2] != b"\xff\xda":
        raise MetaEditError("JPEG の形が読めません")
    return data[i:]


def keywords_of(xmp: Sequence[str], iptc: Sequence[str]) -> List[str]:
    """いまのキーワード（XMP と IPTC を合わせて、同じ言葉は 1 つ）。"""
    out, seen = [], set()
    for w in list(xmp) + list(iptc):
        w = w.strip()
        if w and same_word(w) not in seen:
            seen.add(same_word(w))
            out.append(w)
    return out


# ---- IPTC（IIM）と Photoshop の区切り（APP13）を、バイト列のまま読む -------------------

PS_HEADER = b"Photoshop 3.0\x00"
IRB_IPTC = 0x0404
IRB_PREVIEWS = {0x0409: "Photoshop の見本の画像（古い形）", 0x040C: "Photoshop の見本の画像"}
IIM_NAMES = {5: "ObjectName", 15: "Category", 20: "SuppCategory", 25: "Keywords", 40: "SpecialInstructions",
             80: "Byline", 85: "BylineTitle", 90: "City", 92: "SubLocation", 95: "ProvinceState",
             100: "CountryCode", 101: "CountryName", 103: "TransmissionReference", 105: "Headline",
             110: "Credit", 115: "Source", 116: "Copyright", 118: "Contact", 120: "Caption", 122: "Writer"}


def _segments(data: bytes):
    try:
        segs, _ = _location._jpeg_scan(data)
    except _location.LocationError as e:
        raise MetaEditError(str(e)) from None
    return segs


def irb_blocks(body: bytes) -> List[tuple]:
    """APP13 の中身（"Photoshop 3.0\\0" のあと）を [(番号, 始まり, 終わり, 中身)] に分ける。形が崩れていれば止める。"""
    out, i = [], 0
    while i < len(body):
        if body[i:i + 4] != b"8BIM" or i + 7 > len(body):
            raise MetaEditError("Photoshop の区切り（APP13）の形が読めません")
        rid = int.from_bytes(body[i + 4:i + 6], "big")
        n = body[i + 6]
        j = i + 7 + n + ((n + 1) % 2)        # 名前（長さ 1 バイト＋文字）は偶数の長さにそろえる
        if j + 4 > len(body):
            raise MetaEditError("Photoshop の区切り（APP13）の形が読めません")
        size = int.from_bytes(body[j:j + 4], "big")
        start = j + 4
        end = start + size + (size % 2)
        if start + size > len(body):
            raise MetaEditError("Photoshop の区切り（APP13）の形が読めません")
        out.append((rid, i, min(end, len(body)), body[start:start + size]))
        i = min(end, len(body))
    return out


def irb_ids(data: bytes) -> set:
    ids = set()
    for m, s, n in _segments(data):
        body = data[s:s + n]
        if m == 0xED and body.startswith(PS_HEADER):
            ids |= {b[0] for b in irb_blocks(body[len(PS_HEADER):])}
    return ids


def iim_records(data: bytes) -> List[tuple]:
    """JPEG の IPTC（IIM）の [(レコード, 番号, 値のバイト列)]。"""
    out = []
    for m, s, n in _segments(data):
        body = data[s:s + n]
        if not (m == 0xED and body.startswith(PS_HEADER)):
            continue
        for rid, _, _, d in irb_blocks(body[len(PS_HEADER):]):
            if rid != IRB_IPTC:
                continue
            i = 0
            while i + 5 <= len(d):
                if d[i] != 0x1C:
                    break
                rec, ds, size = d[i + 1], d[i + 2], int.from_bytes(d[i + 3:i + 5], "big")
                if size & 0x8000:
                    raise MetaEditError("IPTC に長い欄（拡張の長さ）があります。このツールでは読めません")
                out.append((rec, ds, d[i + 5:i + 5 + size]))
                i += 5 + size
    return out


@dataclass
class IptcState:
    utf8: bool
    values: Dict[str, List[str]]        # Iptc.Application2.* → 読んだ値
    legacy: List[str]                   # Latin-1 として読んだので、UTF-8 で書き直す欄
    guessed: List[str] = field(default_factory=list)   # 印はないが、UTF-8 として読めた欄


def read_iptc(data: bytes) -> IptcState:
    """IPTC の値を読む。黙って捨てず、読めないものはファイルごと止める。

    UTF-8 の印（1:90 = ESC % G）がないとき：UTF-8 として読める値は UTF-8（exiv2 や GIMP は、印なしで UTF-8 を書く
    ことがある）。読めない値は Windows-1252（Latin-1）として読む（ExifTool の FAQ 10 の、印がないときの読み方）。
    Latin-1 の「café」（63 61 66 E9）は UTF-8 としては読めないので、取りちがえない。
    """
    recs = iim_records(data)
    marks = [v for r, d, v in recs if (r, d) == (1, 90)]
    utf8 = bool(marks) and marks[0] == IPTC_UTF8.encode()
    if marks and not utf8 and any(r == 2 and not v.isascii() for r, d, v in recs):
        raise MetaEditError("IPTC の文字の決まりが UTF-8 ではありません（1:90 がちがう）。このツールでは書きかえません")
    values: Dict[str, List[str]] = {}
    legacy: List[str] = []
    guessed: List[str] = []
    for r, d, v in recs:
        if r != 2 or d in (0, 55, 60) or (d not in IIM_NAMES and v.isascii()):
            continue
        if d not in IIM_NAMES:
            raise MetaEditError(f"IPTC の欄 2:{d} に英数字以外の文字があります。このツールでは書きかえません")
        tag = "Iptc.Application2." + IIM_NAMES[d]
        if v.isascii():
            text = v.decode("ascii")
        elif utf8:
            try:
                text = v.decode("utf-8")
            except UnicodeDecodeError:
                raise MetaEditError(f"IPTC の欄 {IIM_NAMES[d]} が、UTF-8 の印があるのに UTF-8 として読めません") from None
        else:
            try:
                text = v.decode("utf-8")
                if tag not in guessed:
                    guessed.append(tag)
            except UnicodeDecodeError:
                text = v.decode("cp1252") if _cp1252_ok(v) else v.decode("latin-1")
                if tag not in legacy:
                    legacy.append(tag)
        values.setdefault(tag, []).append(text)
    return IptcState(utf8, values, legacy, guessed)


def _cp1252_ok(v: bytes) -> bool:
    try:
        v.decode("cp1252")
        return True
    except UnicodeDecodeError:
        return False


def strip_irb(data: bytes, ids=tuple(IRB_PREVIEWS)) -> tuple:
    """APP13 から、ids の区切り（Photoshop の見本の画像など）を外したバイト列と、外した番号を返す。"""
    out = bytearray()
    pos = 0
    removed = set()
    for m, s, n in _segments(data):
        body = data[s:s + n]
        if not (m == 0xED and body.startswith(PS_HEADER)):
            continue
        blocks = irb_blocks(body[len(PS_HEADER):])
        if not any(b[0] in ids for b in blocks):
            continue
        rest = b"".join(body[len(PS_HEADER) + b[1]:len(PS_HEADER) + b[2]] for b in blocks if b[0] not in ids)
        removed |= {b[0] for b in blocks if b[0] in ids}
        out += data[pos:s - 4]                       # 印（FF ED）と長さの 4 バイトの手前まで
        if rest:
            seg = PS_HEADER + rest
            out += b"\xff\xed" + (len(seg) + 2).to_bytes(2, "big") + seg
        pos = s + n
    out += data[pos:]
    return bytes(out), sorted(removed)


IRB_DIGEST = 0x0425                     # Photoshop の IPTC の印（IPTC の中身の MD5、16 バイト）


def irb_block(rid: int, payload: bytes) -> bytes:
    """名前が空の 8BIM の区切りを 1 つ作る（中身は偶数の長さにそろえる）。"""
    return b"8BIM" + rid.to_bytes(2, "big") + b"\x00\x00" + len(payload).to_bytes(4, "big") + payload + \
        (b"\x00" if len(payload) % 2 else b"")


def _app13_list(data: bytes):
    out = []
    for m, s, n in _segments(data):
        body = data[s:s + n]
        if m == 0xED and body.startswith(PS_HEADER):
            out.append((s, n, irb_blocks(body[len(PS_HEADER):])))
    return out


def iptc_digest(data: bytes) -> tuple:
    """(入っている 0x0425 の印, いまの IPTC（0x0404 の中身）の MD5)。ないものは None。"""
    import hashlib
    stored = current = None
    iptc = [b[3] for _, _, bl in _app13_list(data) for b in bl if b[0] == IRB_IPTC]
    for _, _, bl in _app13_list(data):
        for b in bl:
            if b[0] == IRB_DIGEST and stored is None:
                stored = b[3]
    if len(iptc) == 1:
        current = hashlib.md5(iptc[0]).digest()
    return stored, current


def fix_iptc_digest(data: bytes) -> tuple:
    """IPTC を書き換えたあと、0x0425 の印を新しい IPTC の MD5 に書き直す。

    印がなければ何もしない（"none"）。IPTC が 1 つだけなら書き直す（"rewritten"、もとから合っていれば "ok"）。
    IPTC がない・2 つ以上あるなど、書き直すと危ないときは印を外す（"removed"）。
    """
    stored, current = iptc_digest(data)
    if stored is None:
        return data, "none"
    if current is None:
        out, _ = strip_irb(data, (IRB_DIGEST,))
        return out, "removed"
    if stored == current:
        return data, "ok"
    out = bytearray()
    pos = 0
    for s, n, blocks in _app13_list(data):
        if not any(b[0] == IRB_DIGEST for b in blocks):
            continue
        body = data[s:s + n]
        parts = []
        for rid, a, b, payload in blocks:
            raw = body[len(PS_HEADER) + a:len(PS_HEADER) + b]
            parts.append(irb_block(IRB_DIGEST, current) if rid == IRB_DIGEST else raw)
        seg = PS_HEADER + b"".join(parts)
        if len(seg) + 2 > 0xFFFF:
            out2, _ = strip_irb(data, (IRB_DIGEST,))
            return out2, "removed"
        out += data[pos:s - 4] + b"\xff\xed" + (len(seg) + 2).to_bytes(2, "big") + seg
        pos = s + n
    out += data[pos:]
    return bytes(out), "rewritten"


def write_new_bytes(out_dir, name: str, data: bytes, _between=None):
    """保存先の直下に、新しいファイルを O_CREAT|O_EXCL|O_NOFOLLOW で作り、その記述子にそのまま書く（名前で開き直さない）。

    同じ名前があれば「名前 (2).jpg」。書き終わったら、その名前がまだ自分の作ったファイルかを確かめ、
    入れかわっていたら止める（入れかわった先には書いていない）。_between はテストのためのもの（作ったあと・書く前に呼ぶ）。
    """
    import os
    from pathlib import Path
    from .safety import safe_filename
    base = Path(out_dir).resolve()
    leaf = safe_filename(name)                  # / や \ や .. のない名前に直す
    if leaf in ("", ".", "..") or "/" in leaf or "\\" in leaf:
        raise MetaEditError("保存先のフォルダの直下にだけ保存します")
    first = base / leaf                         # 名前の先のリンクはたどらない（resolve しない）
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    for i in range(1, 1000):
        target = first if i == 1 else first.with_name(f"{first.stem} ({i}){first.suffix}")
        try:
            fd = os.open(target, flags, 0o644)
            break
        except FileExistsError:
            continue
    else:
        raise MetaEditError(f"保存先の名前を決められませんでした: {first.name}")
    mine = os.fstat(fd)
    ok = False
    try:
        if _between:
            _between(target)
        view = memoryview(data)
        while view:
            k = os.write(fd, view)
            view = view[k:]
        os.close(fd)
        fd = None
        try:
            now = os.lstat(target)
        except FileNotFoundError:
            now = None
        if now is None or (now.st_dev, now.st_ino) != (mine.st_dev, mine.st_ino):
            raise MetaEditError(f"書いているあいだに「{target.name}」が別のものに入れかわりました。"
                                "入れかわった先には書いていません。保存先は、自分だけが書けるフォルダにしてください")
        ok = True
        return target
    finally:
        if fd is not None:
            os.close(fd)
        if not ok:
            try:
                now = os.lstat(target)
                if (now.st_dev, now.st_ino) == (mine.st_dev, mine.st_ino):
                    os.unlink(target)                    # 自分が作ったものだけを消す
            except OSError:
                pass
