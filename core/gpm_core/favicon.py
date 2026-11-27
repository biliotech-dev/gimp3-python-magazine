# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-17：ファビコンとアプリのアイコン一式（GIMP なしで動く部分）。

- 正方形にするときの切り方・余白の付け方を決める
- マスカブル（丸などで切り抜かれる）アイコンの「安全な範囲」（中心から半径 40% の円）を数える
- 16px にしたとき、タブの上で見えるかを数字で確かめる（このツールの目安）
- manifest.webmanifest と HTML のタグを、文字を組み立てずに json と html.escape で作る
- 書き出した favicon.ico の中身（入っている大きさ）を読み直して確かめる
"""
from __future__ import annotations

import html
import json
import math
import re
import struct
import unicodedata
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

FOLDER = "favicon"
ICO = "favicon.ico"
APPLE = ("apple-touch-icon.png", 180)
ICONS = (("icon-192.png", 192), ("icon-512.png", 512))
MASKABLE = ("icon-maskable-512.png", 512)
MANIFEST = "manifest.webmanifest"
TAGS = "favicon-tags.html"
ICO_CHOICES = {"32": (32,), "16-32": (16, 32), "16-32-48": (16, 32, 48)}
SAFE_RADIUS = 0.4                     # 安全な範囲：中心から、アイコンの幅の 40%（W3C の仕様・MDN）
SAFE_SCALE = {"circle": 0.8,          # 丸いロゴ：直径 80% の円に収める
              "square": round(0.8 / math.sqrt(2), 4)}   # 四角いロゴ：角まで円に入る大きさ（約 56.6%）
MIN_SIDE = 64                         # これより小さい画像は断る（このツールの決まり）
SMALL_SIDE = 512                      # これより小さいと、512px は引き延ばしになる
FAINT = 64                            # 16px で、タブの色との差がいちばん大きい画素でもこれ未満なら「見えにくい」（このツールの目安）
TABS = (("明るいタブ", 255.0), ("暗いタブ", 32.0))   # 目安の計算に使うタブの明るさ（0〜255。作り物の値）
MAX_NAME = 45
MAX_SHORT = 20
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_PREFIX = re.compile(r"(\./|/)?([A-Za-z0-9._~-]+/)*")


class FaviconError(ValueError):
    pass


@dataclass(frozen=True)
class Square:
    fit: str            # "crop"（はみ出しを切る）か "pad"（余白を足す）
    side: int           # 正方形の一辺（元の画像の px）
    x: int              # crop：切り出す左上。pad：元の画像を置く左上
    y: int
    cut_x: int = 0      # crop で、左右から切れる px（片側）
    cut_y: int = 0


def square_plan(w: int, h: int, fit: str = "crop") -> Square:
    if fit not in ("crop", "pad"):
        raise FaviconError("正方形にするしかたは crop か pad です")
    if min(w, h) < MIN_SIDE:
        raise FaviconError(f"画像が小さすぎます（{w}x{h}）。短い辺が {MIN_SIDE}px 以上の画像を使ってください")
    if fit == "crop":
        side = min(w, h)
        x, y = (w - side) // 2, (h - side) // 2
        return Square("crop", side, x, y, x, y)
    side = max(w, h)
    return Square("pad", side, (side - w) // 2, (side - h) // 2)


def check_ico(choice: str) -> Tuple[int, ...]:
    if choice not in ICO_CHOICES:
        raise FaviconError("favicon.ico に入れる大きさは " + "・".join(ICO_CHOICES) + " から選んでください")
    return ICO_CHOICES[choice]


def check_color(s, label: str) -> str:
    s = (s or "").strip()
    if not _COLOR.fullmatch(s):
        raise FaviconError(f"{label}は #RRGGBB の形（例：#FFFFFF）で書いてください")
    return s.upper()


def check_text(s, label: str, limit: int) -> str:
    """アプリの名前。改行や見えない制御文字は断る（manifest に入れる前に）。"""
    s = unicodedata.normalize("NFC", (s or "").strip())
    if not s:
        raise FaviconError(f"{label}が空です")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in s):
        raise FaviconError(f"{label}に、改行や見えない文字が入っています")
    if len(s) > limit:
        raise FaviconError(f"{label}は {limit} 文字までです（{len(s)} 文字あります）")
    return s


def check_prefix(s) -> str:
    """HTML と manifest に書く場所（例：/ や ./ や /assets/）。

    使える文字は英数字と . _ ~ - / だけ。「//」で始まる（ほかのサイトを指す）もの・「..」・
    「:」（javascript: など）は断る。最後は / で終える。
    """
    s = (s or "").strip()
    if s and not s.endswith("/"):
        s += "/"
    if s.startswith("//") or ".." in s.split("/") or not _PREFIX.fullmatch(s):
        raise FaviconError("置き場所は「/」「./」「/assets/」のような形で書いてください（英数字と . _ ~ - / だけ）")
    return s


def safe_px(size: int, mode: str) -> int:
    if mode not in SAFE_SCALE:
        raise FaviconError("マスカブルの収め方は circle か square です")
    return math.floor(size * SAFE_SCALE[mode])        # 切り捨て：四捨五入で 1px 大きくすると、角が円から出る


def outside_safe(rgba: bytes, size: int, bg: Tuple[int, int, int], tol: int = 24) -> int:
    """マスカブルの画像（size x size、R'G'B'A u8）で、安全な円の外にある「背景でない」画素の数。"""
    if len(rgba) != size * size * 4:
        raise FaviconError("画素の数が合いません")
    c = size / 2.0
    r2 = (SAFE_RADIUS * size) ** 2
    n = 0
    for y in range(size):
        dy = (y + 0.5 - c) ** 2
        row = y * size * 4
        for x in range(size):
            if (x + 0.5 - c) ** 2 + dy <= r2:
                continue
            i = row + x * 4
            if max(abs(rgba[i] - bg[0]), abs(rgba[i + 1] - bg[1]), abs(rgba[i + 2] - bg[2])) > tol:
                n += 1
    return n


def tab_contrast(rgba: bytes) -> List[Tuple[str, int]]:
    """16px の画像（R'G'B'A u8）を、明るいタブと暗いタブに置いたとき、タブの色との差がいちばん大きい画素の差（0〜255）。"""
    out = []
    for label, tab in TABS:
        best = 0.0
        for i in range(0, len(rgba), 4):
            luma = 0.299 * rgba[i] + 0.587 * rgba[i + 1] + 0.114 * rgba[i + 2]
            a = rgba[i + 3] / 255.0
            best = max(best, abs(a * luma + (1 - a) * tab - tab))
        out.append((label, round(best)))
    return out


def faint_notes(contrast: Sequence[Tuple[str, int]]) -> List[str]:
    weak = [f"{label}（差 {d}）" for label, d in contrast if d < FAINT]
    if not weak:
        return []
    return ["16px にすると、" + "・".join(weak) + " でほとんど見えません。"
            f"線を太くした小さい用の絵を用意するか、背景の色をつけてください（差 {FAINT} 未満を「見えにくい」とする、このツールの目安）"]


def notes(sq: Square, src_w: int, src_h: int, outside: int, mode: str) -> List[str]:
    found = []
    if sq.cut_x or sq.cut_y:
        side = "左右" if sq.cut_x else "上下"
        cut = sq.cut_x or sq.cut_y
        pct = round(100 * 2 * cut / max(src_w, src_h))
        found.append(f"正方形にするため、{side}を {cut}px ずつ切りました（{pct}%）。ロゴが切れていないか、見本で確かめてください")
    if sq.side < SMALL_SIDE:
        found.append(f"元の画像が小さい（一辺 {sq.side}px）ので、512px のアイコンは引き延ばしです。ぼやけます")
    if outside:
        hint = "四角いロゴなら、収め方を square にしてください" if mode == "circle" else "ロゴをもう少し小さく描いてください"
        found.append(f"マスカブルのアイコンで、安全な円（半径 40%）の外に、背景の色でない画素が {outside} 個あります。"
                     f"そこにロゴや文字があると、丸く切り抜かれたとき欠けます。{hint}")
    return found


def manifest(name: str, short_name: str, theme: str, background: str, prefix: str = "/",
             maskable: bool = True) -> str:
    icons = [{"src": prefix + n, "type": "image/png", "sizes": f"{s}x{s}"} for n, s in ICONS]
    if maskable:
        icons.append({"src": prefix + MASKABLE[0], "type": "image/png", "sizes": "512x512", "purpose": "maskable"})
    data = {"name": name, "short_name": short_name, "icons": icons,
            "theme_color": theme, "background_color": background, "display": "standalone"}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def tags(prefix: str, theme: str, ico_sizes: Iterable[int]) -> str:
    e = lambda s: html.escape(s, quote=True)
    sizes = " ".join(f"{s}x{s}" for s in ico_sizes)
    lines = [f'<link rel="icon" href="{e(prefix + ICO)}" sizes="{e(sizes)}">',
             f'<link rel="apple-touch-icon" href="{e(prefix + APPLE[0])}">',
             f'<link rel="manifest" href="{e(prefix + MANIFEST)}">',
             f'<meta name="theme-color" content="{e(theme)}">']
    return "\n".join(lines) + "\n"


def file_names(maskable: bool = True) -> List[str]:
    names = [ICO, APPLE[0]] + [n for n, _ in ICONS]
    if maskable:
        names.append(MASKABLE[0])
    return names + [MANIFEST, TAGS]


def folder_candidates(limit: int = 100) -> List[str]:
    return [FOLDER] + [f"{FOLDER} ({k})" for k in range(2, limit + 1)]


def ico_sizes(data: bytes) -> List[Tuple[int, int]]:
    """ICO の目次を読んで、入っている大きさの一覧を返す（0 は 256 のこと）。"""
    if len(data) < 6:
        raise FaviconError("ICO が短すぎます")
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or kind != 1 or not 0 < count <= 64 or len(data) < 6 + 16 * count:
        raise FaviconError("ICO の形ではありません")
    out = []
    for k in range(count):
        w, h = data[6 + 16 * k], data[7 + 16 * k]
        out.append((w or 256, h or 256))
    return out


def describe(sq: Square, ico: Sequence[int], maskable: Optional[str]) -> str:
    text = "ファビコン一式：favicon.ico（" + "・".join(str(s) for s in ico) + "px）、180・192・512px"
    if maskable:
        text += f"、マスカブル 512px（ロゴは {safe_px(512, maskable)}px に収める）"
    how = "切り抜き" if sq.fit == "crop" else "余白"
    return text + f"。正方形にするしかた：{how}（一辺 {sq.side}px）"
