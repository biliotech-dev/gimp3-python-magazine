# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-37：シンボル（同じ部品を何か所でも使い、まとめて差し替える。GIMP なしで動く部分）。

部品は、GIMP 3.2 のリンクレイヤーが指している外のファイル。部品のファイルを直せば、GIMP がリンクレイヤーを直す
（GIMP の機能）。ここでは、どの画像のどこで使っているかの一覧と、ほかの部品への「まとめて差し替え」を受け持つ。

決まり
- 新しい部品は、いまの部品と同じフォルダにあるファイルの名前だけで選ぶ（「/」「..」・リンク・見えない文字は断る）
- 読めるのは PNG・JPEG・WebP だけ。ファイルの頭の数バイトで形を確かめ、拡張子だけでは信じない。50 MB まで
- 画像の大きさは、ファイルの頭から読んで safety.check_image_size で確かめる（開く前に断る）
- 内容をロックしたリンクレイヤー（親のグループもふくむ）と、ラスタライズしたリンクレイヤーは差し替えない
- 置きかた：fit（前と同じ枠に、縦横比のまま収める。中心をそろえる）・center（中心をそろえ、新しい部品の大きさのまま）・
  corner（左上をそろえる。GIMP のまま）
- 見るだけの一覧（部品・新しい部品の中身のハッシュ・差し替える先のフルパスと ID）と、差し替えるときの中身がちがえば差し替えない
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import safety
from .syncset import label

MAX_LINKS = 200
MAX_BYTES = 50 * 1024 * 1024
KINDS = ("PNG", "JPEG", "WebP")
PLACES = ("fit", "center", "corner")


class SymbolError(ValueError):
    pass


def sniff(head: bytes) -> Optional[str]:
    """ファイルの頭から形を決める。PNG・JPEG・WebP 以外は None。"""
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if head[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WebP"
    return None


def _jpeg_size(data: bytes) -> Tuple[int, int]:
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            raise SymbolError("JPEG の中身が読めません")
        m = data[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        n = struct.unpack(">H", data[i + 2:i + 4])[0]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        if n < 2:
            raise SymbolError("JPEG の中身が読めません")
        i += 2 + n
    raise SymbolError("JPEG の大きさが読めません")


def image_size(data: bytes) -> Tuple[str, int, int]:
    """（形, 幅, 高さ）。開く前に、ファイルの頭から読む。"""
    kind = sniff(data[:16])
    if kind is None:
        raise SymbolError("PNG・JPEG・WebP のファイルではありません（ファイルの頭で確かめました。拡張子は見ていません）")
    if kind == "PNG":
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise SymbolError("PNG の中身が読めません")
        w, h = struct.unpack(">II", data[16:24])
    elif kind == "JPEG":
        w, h = _jpeg_size(data)
    else:
        c = data[12:16]
        if c == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
        elif c == b"VP8L" and len(data) >= 25:
            b = int.from_bytes(data[21:25], "little")
            w, h = 1 + (b & 0x3FFF), 1 + ((b >> 14) & 0x3FFF)
        elif c == b"VP8 " and len(data) >= 30:
            w = int.from_bytes(data[26:28], "little") & 0x3FFF
            h = int.from_bytes(data[28:30], "little") & 0x3FFF
        else:
            raise SymbolError("WebP の中身が読めません")
    try:
        safety.check_image_size(w, h)
    except safety.ImageTooLargeError as e:
        raise SymbolError(f"部品の画像が大きすぎます（{e}）") from None
    return kind, w, h


def new_part(folder: str, name: str) -> Path:
    """新しい部品のファイル。いまの部品と同じフォルダの中の、名前だけ。"""
    n = (name or "").strip()
    if not n:
        raise SymbolError("新しい部品のファイル名を書いてください（いまの部品と同じフォルダにあるもの）")
    if safety.has_hidden_chars(n):
        raise SymbolError("新しい部品の名前に、見えない文字が入っています")
    try:
        base = safety.chosen_base(folder)
        p = safety.child_no_link(base, n)
    except FileNotFoundError:
        raise SymbolError("いまの部品のフォルダが見つかりません") from None
    except ValueError as e:
        raise SymbolError(f"新しい部品は、いまの部品と同じフォルダにあるファイルの名前だけで選んでください（{e}）") from None
    if not os.path.lexists(p):
        raise SymbolError(f"「{safety.clean_text(n)[:80]}」は、いまの部品のフォルダにありません")
    if not p.is_file():
        raise SymbolError(f"「{safety.clean_text(n)[:80]}」は、ふつうのファイルではありません（フォルダ・FIFO などは使いません）")
    return p


def read_part(path: Path) -> Tuple[bytes, str, int, int]:
    """（中身, 形, 幅, 高さ）。50 MB まで。
    名前で確かめたあとに入れかえられても困らないように、リンクをたどらず（O_NOFOLLOW）、待たずに（O_NONBLOCK）開き、
    開いたものがふつうのファイルかを fstat で確かめて、その開いたものから読む（パスで開き直さない）。"""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as e:
        raise SymbolError(f"部品のファイルを開けません（リンクに入れかえられたかもしれません：{e.strerror}）") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SymbolError("部品がふつうのファイルではありません（FIFO などに入れかえられたかもしれません）")
        if st.st_size > MAX_BYTES:
            raise SymbolError(f"部品のファイルが大きすぎます（{st.st_size:,} バイト。{MAX_BYTES:,} バイトまで）")
        chunks, total = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
            total += len(b)
            if total > MAX_BYTES:
                raise SymbolError("部品のファイルが大きすぎます")
    finally:
        os.close(fd)
    data = b"".join(chunks)
    kind, w, h = image_size(data)
    check_whole(data, kind)
    return data, kind, w, h


def check_whole(data: bytes, kind: str) -> None:
    """ファイルの頭だけでなく、終わりまで形がそろっているかを確かめる。
    PNG：チャンクを全部たどり、CRC を確かめ、IEND で終わり、後ろに何もない。
    JPEG：FFD9 で終わる。WebP：RIFF の長さがファイルの長さと同じ。"""
    if kind == "PNG":
        i = 8
        seen_idat = False
        while True:
            if i + 12 > len(data):
                raise SymbolError("PNG が途中で切れています（IEND まで読めません）")
            n = struct.unpack(">I", data[i:i + 4])[0]
            ctype = data[i + 4:i + 8]
            end = i + 12 + n
            if n > MAX_BYTES or end > len(data):
                raise SymbolError("PNG が途中で切れています")
            crc = struct.unpack(">I", data[end - 4:end])[0]
            if zlib.crc32(data[i + 4:end - 4]) & 0xFFFFFFFF != crc:
                name = ctype.decode("ascii") if ctype.isalpha() and ctype.isascii() else "0x" + ctype.hex()
                raise SymbolError(f"PNG の {name} チャンクがこわれています（CRC がちがう）")
            if ctype == b"IDAT":
                seen_idat = True
            i = end
            if ctype == b"IEND":
                break
        if not seen_idat:
            raise SymbolError("PNG に画素のデータ（IDAT）がありません")
        if i != len(data):
            raise SymbolError(f"PNG の終わり（IEND）の後ろに、{len(data) - i:,} バイトのほかのデータがついています")
    elif kind == "JPEG":
        if not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
            raise SymbolError("JPEG が途中で切れているか、後ろにほかのデータがついています（FFD9 で終わっていません）")
    else:
        n = struct.unpack("<I", data[4:8])[0]
        if n + 8 != len(data):
            raise SymbolError("WebP の長さがファイルの長さと合いません（途中で切れているか、後ろにほかのデータがついています）")


def verify_link(path_now, size_now, want_path: str, want_size) -> List[str]:
    """差し替えたあとのリンクレイヤーが、ねらいどおりか。合わないところの一覧（空なら OK）。
    GIMP の set_file は読めないファイルでも True を返すことがあるので、返り値ではなくこれで確かめる。"""
    bad = []
    if (path_now or "") != want_path:
        bad.append(f"リンク先が「{short_path(path_now or '（なし）')}」になっています（ねらいは「{short_path(want_path)}」）")
    if tuple(size_now) != tuple(want_size):
        bad.append(f"大きさが {size_now[0]}×{size_now[1]} です（ファイルの頭では {want_size[0]}×{want_size[1]}）")
    return bad


SAMPLE_ROWS = 8      # 中身をくらべるときに読む行の数（上から下まで、同じ間をあけて）
SAMPLE_TOL = 2       # 1 バイトあたりのずれの許し（画像の精度のちがいで 1〜2 ずれることがある）


def sample_rows(h: int, n: int = SAMPLE_ROWS) -> List[int]:
    """中身をくらべるために読む行（y）。1 行目と最後の行をふくめ、同じ間をあけて n 行まで。"""
    if h <= 0:
        return []
    if h <= n:
        return list(range(h))
    return sorted({(h - 1) * i // (n - 1) for i in range(n)})


def same_pixels(a: bytes, b: bytes, tol: int = SAMPLE_TOL) -> bool:
    """読んだ行（R'G'B'A u8）が同じか。長さがちがえば別もの。1 バイトのずれが tol までなら同じとみる。"""
    if len(a) != len(b):
        return False
    if a == b:
        return True
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def verify_back(path_now, box_now, want_path: str, want_box, pixels_ok: bool, placed_ok: bool = True) -> List[str]:
    """もどしたあとのレイヤーが、差し替える前と同じか（リンク先・大きさ・位置・中身）。合わないところの一覧（空なら OK）。
    pixels_ok：もとのファイルにもどした直後（縮める前）の数行が、手本と同じか。
    placed_ok：置き直したあとのレイヤーの画素全部が、差し替える前に読んでおいた画素（SHA-256）と同じか。"""
    bad = []
    if (path_now or "") != (want_path or ""):
        bad.append(f"リンク先が「{short_path(path_now or '（なし）')}」です（前は「{short_path(want_path or '（なし）')}」）")
    if tuple(box_now[2:]) != tuple(want_box[2:]):
        bad.append(f"大きさが {box_now[2]}×{box_now[3]} です（前は {want_box[2]}×{want_box[3]}）")
    if tuple(box_now[:2]) != tuple(want_box[:2]):
        bad.append(f"位置が {box_now[0]},{box_now[1]} です（前は {want_box[0]},{want_box[1]}）")
    if not pixels_ok:
        bad.append("中身が前とちがいます（もとの部品のファイルが変わったのかもしれません）")
    elif not placed_ok:
        bad.append("置き直したあとの画素が、差し替える前とちがいます（前の縮めかたと同じにはもどせませんでした。"
                   "大きさと位置は合っていても、1 画素ずれた絵になっていることがあります）")
    return bad


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def group_parts(links: Sequence[Dict]) -> List[Dict]:
    """links は {"file", "image_id", "image_path", "layer_id", "layer", "locked", "rasterized"}。
    部品（フルパス）ごとにまとめ、パスの順に並べる。"""
    if len(links) > MAX_LINKS:
        raise SymbolError(f"リンクレイヤーが多すぎます（{len(links)} 個。{MAX_LINKS} 個まで）")
    parts: Dict[str, List[Dict]] = {}
    for x in links:
        parts.setdefault(x["file"] or "", []).append(x)
    return [{"file": f, "uses": sorted(u, key=lambda x: (x["image_id"], x["layer_id"]))} for f, u in sorted(parts.items())]


def parse_part(text: str, n: int) -> int:
    """「2」→ 1（0 から数える）。"""
    t = (text or "").strip().translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if n <= 0:
        raise SymbolError("開いている画像に、リンクレイヤーがありません（「ファイル」→「リンクレイヤーとして開く」で置けます）")
    if not t.isdigit() or not (1 <= int(t) <= n):
        raise SymbolError(f"差し替える部品の番号は 1〜{n} で書いてください")
    return int(t) - 1


def split_uses(uses: Sequence[Dict]) -> Tuple[List[Dict], List[str]]:
    """差し替える先と、差し替えない理由。"""
    ok, skipped = [], []
    for u in uses:
        where = f"{label(u['image_path'], u['image_id'])}の「{u['layer']}」"
        if u.get("locked"):
            skipped.append(f"{where}：内容をロックしている（親のグループのロックをふくむ）ので、差し替えませんでした")
        elif u.get("rasterized"):
            skipped.append(f"{where}：ラスタライズしてあるので、差し替えませんでした（描きこんだ分が消えないように）")
        else:
            ok.append(u)
    return ok, skipped


def check_place(how: str) -> str:
    if how not in PLACES:
        raise SymbolError("置きかたは fit（同じ枠に収める）・center（中心をそろえる）・corner（左上をそろえる）です")
    return how


def place(box: Tuple[int, int, int, int], new: Tuple[int, int], how: str) -> Tuple[int, int, int, int]:
    """前の枠 (x, y, 幅, 高さ) と新しい部品の大きさから、置く位置と大きさ (x, y, 幅, 高さ)。"""
    x, y, w, h = box
    nw, nh = new
    check_place(how)
    if how == "corner":
        return x, y, nw, nh
    if how == "fit":
        r = min(w / nw, h / nh)
        nw, nh = max(1, round(nw * r)), max(1, round(nh * r))
    return x + (w - nw) // 2, y + (h - nh) // 2, nw, nh


def record(part: str, new_path: str, new_digest: str, how: str, targets: Sequence[Dict]) -> str:
    return json.dumps({"part": part, "new": new_path, "digest": new_digest, "place": how,
                       "targets": [[t["image_id"], t["image_path"] or "", t["layer_id"]] for t in targets]},
                      ensure_ascii=False, sort_keys=True)


def mismatch(saved: Optional[str], now: str) -> List[str]:
    if not saved:
        return ["見るだけの記録がありません（差し替えたあとは、記録を消します）"]
    try:
        a = json.loads(saved)
    except ValueError:
        return ["見るだけの記録が読めません"]
    b = json.loads(now)
    out = []
    for key, what in (("part", "差し替える部品"), ("new", "新しい部品のファイル"),
                      ("digest", "新しい部品のファイルの中身"), ("place", "置きかた")):
        if a.get(key) != b.get(key):
            out.append(f"{what}が、見るだけのときと変わりました")
    ta = {tuple(t) for t in a.get("targets", [])}
    tb = {tuple(t) for t in b.get("targets", [])}
    for t in sorted(tb - ta):
        out.append(f"見るだけの一覧になかった差し替える先：{label(t[1], t[0])}（レイヤー ID {t[2]}）")
    for t in sorted(ta - tb):
        out.append(f"見るだけの一覧にあったのに、いまはない差し替える先：{label(t[1], t[0])}（レイヤー ID {t[2]}）")
    return out


def short_path(path: str) -> str:
    """一覧に出す部品のパス（見えない文字を消し、長いものは頭を「…」で縮める）。"""
    if not path:
        return "（リンク先が読めない）"
    p = safety.clean_text(str(path))
    return p if len(p) <= 160 else "…" + p[-159:]


def folder_of(path: str) -> str:
    return os.path.dirname(path)
