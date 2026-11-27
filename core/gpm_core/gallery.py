# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""写真のフォルダから、Web ギャラリー（一覧のページ）を作る（core.export の続き、ステップ3-56）。標準ライブラリだけで動く。

- 写真の名前は、ページにもファイル名にも、そのままは使わない（photo-01.jpg のように番号にする）
- ページに入れる文字は、すべて html.escape してから入れる
- 外のスクリプト・フォント・解析のタグは入れない。Content-Security-Policy の meta で、同じ場所の画像と CSS だけを許す
- 書く前に、できたページに危ないタグ・属性がないかを、もう一度調べる
GIMP は使わない。AI も使わない。
"""
from __future__ import annotations

import html
import os
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Sequence, Tuple

from .layout import fit_within
from .safety import no_overwrite_path, safe_filename, safe_join

MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
CAPTIONS = {"number": "写真 1、写真 2…（ファイル名は出さない）", "filename": "ファイル名（拡張子なし）"}
LONG = (320, 4000, 1600)          # 大きい写真の長い辺（px）
THUMB = (120, 800, 400)           # 一覧の小さい写真の長い辺（px）
QUALITY = (50, 95, 85)            # JPEG の品質（GIMP の目盛り）
MAX_TITLE = 60
MAX_CAPTION = 80
CSP = "default-src 'none'; img-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'"
CSS = """body { margin: 0 auto; max-width: 1200px; padding: 16px; font-family: sans-serif; background: #fafafa; color: #222; }
h1 { font-size: 1.5rem; }
.gallery { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 16px; }
.gallery img { width: 100%; height: auto; display: block; background: #ddd; }
.gallery p { margin: 4px 0 0; font-size: 0.9rem; overflow-wrap: anywhere; }
"""


class GalleryError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    photo: str       # photos/ の中の名前
    thumb: str       # thumbs/ の中の名前
    tw: int
    th: int
    caption: str


def check_range(label: str, v, rng: Tuple[int, int, int]) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not rng[0] <= v <= rng[1]:
        raise GalleryError(f"{label}は {rng[0]}〜{rng[1]} です（いまは {v!r}）")
    return v


def sizes(w: int, h: int, long_side: int, thumb_side: int) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    """大きい写真と小さい写真の大きさ。どちらも大きくはしない。"""
    if thumb_side > long_side:
        raise GalleryError("小さい写真の大きさは、大きい写真より小さくしてください")
    return fit_within(w, h, long_side, long_side), fit_within(w, h, thumb_side, thumb_side)


def names(i: int, total: int) -> Tuple[str, str]:
    d = max(2, len(str(total)))
    return f"photo-{i:0{d}d}.jpg", f"thumb-{i:0{d}d}.jpg"


def caption(src_name: str, i: int, kind: str) -> str:
    if kind not in CAPTIONS:
        raise GalleryError("説明の文の選び方がちがいます")
    if kind == "number":
        return f"写真 {i}"
    stem = "".join(c for c in Path(src_name).stem if c.isprintable()).strip()
    return (stem or f"写真 {i}")[:MAX_CAPTION]


def page(title: str, items: Sequence[Item]) -> str:
    """一覧のページ。文字は html.escape してから入れる。"""
    t = html.escape(title[:MAX_TITLE], quote=True)
    rows = []
    for it in items:
        c = html.escape(it.caption, quote=True)
        rows.append(f'<li><a href="photos/{it.photo}"><img src="thumbs/{it.thumb}" width="{it.tw}" height="{it.th}" '
                    f'alt="{c}" loading="lazy"></a><p>{c}</p></li>')
    body = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<h1>{t}</h1>
<ul class="gallery">
{body}
</ul>
</body>
</html>
"""


def naive_page(title: str, items: Sequence[Item]) -> str:
    """失敗の見本：文字をそのまま入れた。"""
    rows = "\n".join(f'<li><img src="thumbs/{it.thumb}"><p>{it.caption}</p></li>' for it in items)
    return f"<!DOCTYPE html>\n<html><head><title>{title}</title></head><body><ul>\n{rows}\n</ul></body></html>\n"


class _Scan(HTMLParser):
    BAD_TAGS = {"script", "iframe", "object", "embed", "form", "base"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BAD_TAGS:
            self.found.append(f"<{tag}>")
        for k, v in attrs:
            v = (v or "").strip().lower()
            if k.startswith("on"):
                self.found.append(f"<{tag} {k}>")
            elif k in ("href", "src") and (v.startswith(("javascript:", "data:", "//")) or "://" in v):
                self.found.append(f"<{tag} {k}={v[:30]}>")


def risky(doc: str) -> List[str]:
    """危ないタグ（script など）・on で始まる属性・外や javascript: を指す href/src を探す。"""
    s = _Scan()
    s.feed(doc)
    s.close()
    return s.found


def tags(doc: str) -> List[str]:
    """ページに出てくるタグの名前（重ならないように）。"""
    out: List[str] = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in out:
                out.append(tag)
    P().feed(doc)
    return out


def reserve_dir(base, name: str) -> Path:
    """保存先のフォルダの直下に、新しいフォルダを作る。同じ名前があれば「名前 (2)」。"""
    target = safe_join(base, safe_filename(name, "gallery"))
    if target.parent != Path(base).resolve():
        raise GalleryError("保存先のフォルダの直下にだけ作ります")
    for _ in range(100):
        cand = no_overwrite_path(target)
        try:
            os.mkdir(cand)
            return cand
        except FileExistsError:
            continue
    raise GalleryError("フォルダの名前を決められませんでした")


def write_new(path: Path, text: str) -> None:
    with open(path, "x", encoding="utf-8", newline="\n") as f:
        f.write(text)


def describe(n_ok: int, skipped: Sequence[Tuple[str, str]], long_side: int, thumb_side: int, kind: str) -> List[str]:
    out = [f"写真 {n_ok} 枚・大きい写真は長い辺 {long_side}px・小さい写真は {thumb_side}px・説明の文：{CAPTIONS[kind]}"]
    out += [f"飛ばした：{''.join(c for c in n if c.isprintable())[:60]}（{r}）" for n, r in skipped]
    return out
