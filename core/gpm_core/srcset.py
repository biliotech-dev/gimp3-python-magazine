# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-18：srcset・picture の HTML を出す（GIMP なしで動く部分）。

- 書き出す幅を決める。元の画像より大きい幅は作らない（引き延ばしになるだけ）
- ファイル名は、どれか 1 つでも同じ名前があれば、全部に「-2」をつける（組がばらばらにならない）
- srcset に書く場所は、空白や「,」をパーセントの形にする（HTML の仕様では、空白は区切り）
- alt・sizes は html.escape してから HTML に入れる。sizes に使える文字を決める
- 作った srcset を、仕様の手順を簡単にした読み方で読み直して確かめられる
"""
from __future__ import annotations

import html
import re
import urllib.parse
from typing import Iterable, List, Sequence, Tuple

from .favicon import FaviconError, check_prefix as _check_prefix
from .safety import safe_filename

DEFAULT_WIDTHS = "480,800,1200,1600,2400"
MAX_WIDTHS = 10
MIN_W, MAX_W = 16, 8000
FORMATS = {"jpeg": (".jpg", "image/jpeg"), "webp": (".webp", "image/webp")}
CHOICES = {"both": ("webp", "jpeg"), "jpeg": ("jpeg",), "webp": ("webp",)}
MAX_SIZES = 300
MAX_ALT = 300
_SIZES = re.compile(r"[A-Za-z0-9 ().,:<>=%+\-*/]+")
_WS = " \t\n\r\f"


class SrcsetError(ValueError):
    pass


def parse_widths(s) -> List[int]:
    parts = [p.strip() for p in str(s or "").replace("、", ",").split(",") if p.strip()]
    if not parts:
        raise SrcsetError("幅を「480,800,1200」のように書いてください")
    try:
        ws = sorted({int(p) for p in parts})
    except ValueError:
        raise SrcsetError("幅は数字を「,」で区切って書いてください（例：480,800,1200）") from None
    if len(ws) > MAX_WIDTHS:
        raise SrcsetError(f"幅は {MAX_WIDTHS} 個までです（{len(ws)} 個あります）")
    if ws[0] < MIN_W or ws[-1] > MAX_W:
        raise SrcsetError(f"幅は {MIN_W}〜{MAX_W}px です")
    return ws


def plan(widths: Sequence[int], src_w: int, src_h: int) -> Tuple[List[Tuple[int, int]], List[int]]:
    """書き出す（幅, 高さ）の一覧と、作らない幅（元より大きい）。

    元より大きい幅を頼まれていたら、代わりに元の幅を 1 つ足す。
    """
    use = [w for w in widths if w <= src_w]
    skipped = [w for w in widths if w > src_w]
    if skipped and src_w not in use:
        use.append(src_w)
    return [(w, max(1, round(src_h * w / src_w))) for w in use], skipped


def check_choice(choice: str) -> Tuple[str, ...]:
    if choice not in CHOICES:
        raise SrcsetError("形式は both・jpeg・webp から選んでください")
    return CHOICES[choice]


def check_sizes(s) -> str:
    s = (s or "").strip()
    if not s:
        raise SrcsetError("sizes が空です（例：100vw）")
    if len(s) > MAX_SIZES or not _SIZES.fullmatch(s):
        raise SrcsetError("sizes に使えない文字があります（使えるのは英数字と空白と ( ) . , : < > = % + - * / だけ）")
    return s


def check_alt(s) -> str:
    s = (s or "").strip()
    if any(c in s for c in "\r\n\t") or len(s) > MAX_ALT:
        raise SrcsetError(f"alt は 1 行で、{MAX_ALT} 文字までにしてください")
    return s


def check_prefix(s) -> str:
    try:
        return _check_prefix(s)
    except FaviconError as e:
        raise SrcsetError(str(e)) from None


def file_names(stem: str, sizes: Sequence[Tuple[int, int]], fmts: Sequence[str],
               existing: Iterable[str] = ()) -> Tuple[List[Tuple[str, str, int]], str]:
    """（形式, 名前, 幅）の一覧と、HTML の名前。1 つでも existing にあれば、全部に「-2」「-3」…をつける。"""
    stem = safe_filename(stem, default="image")[:60]
    taken = {e.casefold() for e in existing}
    for k in range(1, 100):
        base = stem if k == 1 else f"{stem}-{k}"
        files = [(f, f"{base}-{w}w{FORMATS[f][0]}", w) for f in fmts for w, _ in sizes]
        page = f"{base}-srcset.html"
        if not any(n.casefold() in taken for _, n, _ in files) and page.casefold() not in taken:
            return files, page
    raise SrcsetError("書き出す名前を決められませんでした")


def url(prefix: str, name: str) -> str:
    """空白は %20、「,」は %2C に。日本語も %XX の形にする。"""
    return prefix + urllib.parse.quote(name, safe="-._~")


def srcset(prefix: str, items: Sequence[Tuple[str, int]]) -> str:
    return ", ".join(f"{url(prefix, n)} {w}w" for n, w in items)


def parse_srcset(s: str) -> List[Tuple[str, List[str]]]:
    """srcset を読む（HTML の仕様の手順を簡単にしたもの。確かめるためだけに使う）。

    場所は「空白でない文字の並び」。そのあとに続くのが、幅などの説明。
    """
    out, pos, n = [], 0, len(s)
    while True:
        while pos < n and (s[pos] in _WS or s[pos] == ","):
            pos += 1
        if pos >= n:
            return out
        start = pos
        while pos < n and s[pos] not in _WS:
            pos += 1
        u = s[start:pos]
        if u.endswith(","):
            out.append((u.rstrip(","), []))
            continue
        depth, start = 0, pos
        while pos < n and not (s[pos] == "," and depth == 0):
            depth += {"(": 1, ")": -1}.get(s[pos], 0)
            pos += 1
        out.append((u, s[start:pos].split()))
        pos += 1


def snippet(prefix: str, files: Sequence[Tuple[str, str, int]], fmts: Sequence[str], size: Tuple[int, int],
            sizes: str, alt: str, lazy: bool = False) -> str:
    """HTML の断片。picture（webp と jpeg）か、img だけ。

    loading="lazy" は、選んだときだけつける。開いてすぐ見える大きな写真に lazy をつけると、表示が遅れるため。
    """
    e = lambda s: html.escape(s, quote=True)
    by = {f: [(n, w) for ff, n, w in files if ff == f] for f in fmts}
    last = fmts[-1]                                        # img に入れる形式（both なら jpeg）
    img = (f'<img src="{e(url(prefix, by[last][-1][0]))}" srcset="{e(srcset(prefix, by[last]))}" '
           f'sizes="{e(sizes)}" width="{size[0]}" height="{size[1]}" alt="{e(alt)}"'
           + (' loading="lazy"' if lazy else "") + ">")
    if len(fmts) == 1:
        return img + "\n"
    first = fmts[0]
    src = (f'  <source type="{FORMATS[first][1]}" srcset="{e(srcset(prefix, by[first]))}" sizes="{e(sizes)}">')
    return "<picture>\n" + src + "\n  " + img + "\n</picture>\n"


def notes(skipped: Sequence[int], src_w: int, alt: str) -> List[str]:
    found = []
    if skipped:
        found.append(f"元の幅 {src_w}px より大きい " + "・".join(f"{w}px" for w in skipped)
                     + f" は作りません（引き延ばしても、くっきりしないうえ重くなるだけ）。代わりに元の幅 {src_w}px を入れました")
    if not alt:
        found.append("alt が空です。中身のある写真なら、何が写っているかを書いてください（飾りの画像なら空のままでよい）")
    return found


def describe(sizes: Sequence[Tuple[int, int]], fmts: Sequence[str]) -> str:
    kinds = "WebP と JPEG（picture）" if len(fmts) == 2 else ("JPEG" if fmts[0] == "jpeg" else "WebP")
    return "srcset：幅 " + "・".join(str(w) for w, _ in sizes) + f"px を {kinds} で"
