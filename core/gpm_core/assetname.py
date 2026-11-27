# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-25：レイヤーの名前に書いた指示を読んで、書き出すファイル（画像アセット）の一覧を作る（GIMP なしで動く部分）。

Photoshop の画像アセット（ジェネレーター）の書き方に合わせる。
- 「logo.png」：そのまま PNG に。「logo.png8」「logo.png24」「logo.png32」でビット数
- 「hero.jpg」：JPEG（品質 90%）。「hero.jpg5」（1〜10）、「hero.jpg80%」（1〜100%）で品質
- 「200% logo.png」「100x80 logo.png」「100x? logo.png」「4in x 3in card.jpg」：大きさ（px・in・cm・mm）
- 「icons/logo.png」：書き出すフォルダの中の、下のフォルダへ
- 「,」か「+」で区切ると、1 つのレイヤーから何個でも。拡張子のない部分は読みとばす
- 拡張子はあるのに読みきれない書き方（「Layer.jpg-90%」「1080 x icon.png」など）は、ファイルの名前にせず、理由を返す
レイヤーの名前は信用しない入力として扱う。フォルダの外に出る名前・使えない文字・同じ名前は、書き出さずに理由を返す。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .safety import UnsafePathError, safe_filename, safe_join

FORMATS = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg"}
NOT_SUPPORTED = {"gif", "svg", "webp", "tif", "tiff", "bmp", "psd"}
PNG_BITS = (8, 24, 32)
JPEG_DEFAULT = 90
UNITS = {"px": None, "in": 1.0, "cm": 2.54, "mm": 25.4}
MAX_ASSETS = 200
MAX_DEPTH = 3                     # 下のフォルダは 3 段まで
MAX_STEM = 100
MAX_SIDE = 10000
MAX_PIXELS = 100_000_000
MAX_NAME = 1000                   # 読むレイヤーの名前の長さ

_NUM = r"\d{1,6}(?:\.\d{1,3})?"
_DIM = rf"(?:{_NUM}|\?)\s*(?:px|in|cm|mm)?"
_SIZE = re.compile(rf"^(?P<pct>{_NUM})%$|^(?P<w>{_NUM}|\?)\s*(?P<wu>px|in|cm|mm)?\s*x\s*(?P<h>{_NUM}|\?)\s*(?P<hu>px|in|cm|mm)?$", re.I)
_TOKEN = re.compile(rf"^(?:(?P<size>{_NUM}%|{_DIM}\s*x\s*{_DIM})\s+)?(?P<path>\S.*?)\.(?P<ext>[A-Za-z]{{3,4}})(?P<q>\d{{1,3}}%?)?$", re.I)
_LOOKS_SIZE = re.compile(r"^[\d.?]+\s*(?:%|[a-z]*(?:\s+[a-z]+)?\s*x\s*[\d?])", re.I)
_LOOKS_ASSET = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|tiff?|bmp|psd)(?![a-z])", re.I)   # 書き出しのつもりらしい部分
_HYPHEN_Q = re.compile(r"\.(?:png|jpe?g)-\d", re.I)
_WIDTH_ONLY = re.compile(r"^[\d.?]+\s*(?:px|in|cm|mm)?\s*x\s+", re.I)          # 「1080 x icon.png」
_SIZE_HEAD = re.compile(rf"^(?P<size>{_NUM}%|{_DIM}\s*x\s*{_DIM})\s+(?P<rest>\S.*)$", re.I)


@dataclass(frozen=True)
class Asset:
    folder: Tuple[str, ...]
    stem: str
    ext: str               # 名前に書いた拡張子（小文字）
    fmt: str               # "png" か "jpeg"
    bits: int              # PNG のビット数（JPEG は 24）
    quality: int           # JPEG の品質（%）。PNG は 0
    scale: Optional[float]                       # 200% なら 2.0
    width: Optional[Tuple[float, str]]           # (数, 単位)。? は None
    height: Optional[Tuple[float, str]]
    source: str            # 名前のうち、この 1 つ分の書き方

    @property
    def relpath(self) -> str:
        return "/".join(self.folder + (f"{self.stem}.{self.ext}",))


def split_tokens(name: str) -> List[str]:
    return [t.strip() for t in re.split(r"[,+]", name) if t.strip()]


def _check_parts(path: str):
    parts = path.split("/")
    folder, stem = parts[:-1], parts[-1]
    if path.startswith("/"):
        return None, "「/」で始まる名前は使えません（書き出すフォルダの外には出しません）"
    for p in parts:
        if p in ("", ".", ".."):
            return None, "「..」や空のフォルダの名前は使えません（書き出すフォルダの外には出しません）"
        if ":" in p or "*" in p or "\\" in p:
            return None, "「:」「*」「\\」は名前に使えません"
        if safe_filename(p, default="") != p:
            return None, "ファイルの名前に使えない文字があります"
    if len(folder) > MAX_DEPTH:
        return None, f"下のフォルダは {MAX_DEPTH} 段までです"
    if len(stem) > MAX_STEM:
        return None, f"名前が長すぎます（{MAX_STEM} 文字まで）"
    return (tuple(folder), stem), None


def parse_token(tok: str):
    """1 つ分の書き方を読む。(Asset か None, 問題の文か None)。拡張子がなければ (None, None)（読みとばす）。"""
    m = _TOKEN.match(tok)
    if not m:
        if _HYPHEN_Q.search(tok):
            return None, f"「{tok}」：拡張子のすぐあとの「-」は読みません（品質は「jpg90%」のように「-」をつけずに書いてください）"
        if _LOOKS_ASSET.search(tok):
            return None, f"「{tok}」：書き方が分かりません（拡張子のあとに書けるのは、品質かビット数の数だけです）"
        return None, None
    ext, q, path, size = m.group("ext").lower(), m.group("q"), m.group("path").strip(), m.group("size")
    if ext not in FORMATS:
        if ext in NOT_SUPPORTED:
            return None, f"「{tok}」：{ext.upper()} には書き出しません（PNG か JPEG にしてください）"
        if _LOOKS_ASSET.search(tok):
            return None, f"「{tok}」：書き方が分かりません（拡張子のあとに書けるのは、品質かビット数の数だけです）"
        return None, None
    if size is None and "/" in path:                 # 「thumbnails/50% Photo.png」：フォルダのあとの大きさ
        head, last = path.rsplit("/", 1)
        sh = _SIZE_HEAD.match(last)
        if sh:
            size, path = sh.group("size"), f"{head}/{sh.group('rest')}"
    last = path.rsplit("/", 1)[-1]
    if _WIDTH_ONLY.match(last):
        return None, f"「{tok}」：大きさは幅と高さの両方を書きます（幅だけなら「1080x? 名前」のように、高さを「?」にしてください）"
    if _LOOKS_SIZE.match(last):
        if " " not in last:
            return None, f"「{tok}」：大きさと名前のあいだに空白が要ります"
        if size is not None:
            return None, f"「{tok}」：大きさは 1 つだけ書けます（% と縦横を混ぜられません）"
        return None, f"「{tok}」：大きさの書き方が分かりません（単位は px・in・cm・mm）"
    parts, why = _check_parts(path)
    if why:
        return None, f"「{tok}」：{why}"
    fmt = FORMATS[ext]
    bits, quality = 32, 0
    if fmt == "png":
        if q:
            if q.endswith("%") or int(q) not in PNG_BITS:
                return None, f"「{tok}」：PNG のあとに書けるのは 8・24・32 だけです"
            bits = int(q)
    else:
        bits, quality = 24, JPEG_DEFAULT
        if q:
            v = int(q.rstrip("%"))
            if q.endswith("%"):
                ok = 1 <= v <= 100
                quality = v
            else:
                ok = 1 <= v <= 10
                quality = v * 10
            if not ok:
                return None, f"「{tok}」：JPEG の品質は 1〜10 か 1%〜100% です"
    scale = width = height = None
    if size:
        s = _SIZE.match(size.strip())
        if s is None:
            return None, f"「{tok}」：大きさの書き方が分かりません"
        if s.group("pct"):
            scale = float(s.group("pct")) / 100
            if not 0.01 <= scale <= 10:
                return None, f"「{tok}」：倍率は 1%〜1000% です"
        else:
            if s.group("w") == "?" and s.group("h") == "?":
                return None, f"「{tok}」：幅と高さの両方を「?」にはできません"
            width = None if s.group("w") == "?" else (float(s.group("w")), (s.group("wu") or "px").lower())
            height = None if s.group("h") == "?" else (float(s.group("h")), (s.group("hu") or "px").lower())
            for d in (width, height):
                if d is not None and d[0] <= 0:
                    return None, f"「{tok}」：大きさは 0 より大きくしてください"
    return Asset(parts[0], parts[1], ext, fmt, bits, quality, scale, width, height, tok), None


def to_px(d: Tuple[float, str], dpi: float) -> float:
    v, unit = d
    return v if UNITS[unit] is None else v * dpi / UNITS[unit]


def target_size(a: Asset, w: int, h: int, dpi: float = 72.0):
    """書き出す (幅, 高さ, 知らせる文か None)。大きすぎるときは ValueError。"""
    if a.scale is not None:
        tw, th = w * a.scale, h * a.scale
    elif a.width is None and a.height is None:
        tw, th = w, h
    elif a.width is None:
        th = to_px(a.height, dpi)
        tw = w * th / h
    elif a.height is None:
        tw = to_px(a.width, dpi)
        th = h * tw / w
    else:
        tw, th = to_px(a.width, dpi), to_px(a.height, dpi)
    tw, th = max(1, round(tw)), max(1, round(th))
    if tw > MAX_SIDE or th > MAX_SIDE or tw * th > MAX_PIXELS:
        raise ValueError(f"「{a.source}」：書き出す画像が大きすぎます（{tw}×{th}。1 辺 {MAX_SIDE} 画素まで）")
    note = None
    if a.width is not None and a.height is not None and abs((tw / th) / (w / h) - 1) > 0.01:
        note = f"縦横の比が変わります（元 {w / h:.2f}、書き出し {tw / th:.2f}）"
    return tw, th, note


def plan(layers: Sequence[Tuple[str, str]]):
    """[(レイヤーの表示名, レイヤーの名前), ...] から、([(表示名, Asset), ...], [問題の文, ...]) を返す。

    同じ名前（大文字と小文字の違いだけも同じとみなす）は、上のレイヤーだけを書き出す。
    """
    out: List[Tuple[str, Asset]] = []
    problems: List[str] = []
    seen: Dict[str, str] = {}
    for label, name in layers:
        if len(name) > MAX_NAME:
            problems.append(f"レイヤー「{label[:40]}」：名前が長すぎるので、読みませんでした")
            continue
        for tok in split_tokens(name):
            a, why = parse_token(tok)
            if why:
                problems.append(f"レイヤー「{label}」" + (why[len(tok) + 2:] if tok == label else f"の{why}"))
                continue
            if a is None:
                continue
            key = a.relpath.casefold()
            if key in seen:
                where = "" if tok == label else f"の「{a.relpath}」"
                problems.append(f"レイヤー「{label}」{where}：レイヤー「{seen[key]}」と同じ名前なので、書き出しません")
                continue
            if len(out) >= MAX_ASSETS:
                problems.append(f"書き出すのは {MAX_ASSETS} 個までです（残りは書き出しません）")
                return out, problems
            seen[key] = label
            out.append((label, a))
    return out, problems


def describe(a: Asset, tw: int, th: int) -> str:
    kind = f"PNG {a.bits} ビット" if a.fmt == "png" else f"JPEG 品質 {a.quality}%"
    return f"{a.relpath}（{kind}、{tw}×{th}）"


def assets_folder_path(image_file) -> Path:
    """「名前-assets」の場所（まだ作らない）。"""
    if image_file is None:
        raise ValueError("まだ保存していない画像です。先に XCF で保存してください（書き出すフォルダは、その横に作ります）")
    p = Path(image_file)
    if not p.parent.is_dir():
        raise ValueError("保存した画像のフォルダが見つかりません")
    return p.parent / (safe_filename(p.stem, default="image")[:MAX_STEM] + "-assets")


def assets_folder(image_file) -> Path:
    """保存した画像（XCF など）の横に「名前-assets」フォルダを用意して返す（Photoshop と同じ置き場所）。"""
    target = assets_folder_path(image_file)
    if target.is_symlink():
        raise UnsafePathError(f"{target.name} がリンクになっているので、使いません")
    if target.exists() and not target.is_dir():
        raise UnsafePathError(f"{target.name} という名前のファイルがあるので、使いません")
    target.mkdir(exist_ok=True)
    return target.resolve()


def subfolder(base: Path, folder: Sequence[str]) -> Path:
    """書き出すフォルダの中に、下のフォルダを 1 段ずつ作る。途中がリンク・ファイルなら断る。外には出さない。"""
    base = Path(base)
    cur = base
    for part in folder:
        cur = cur / part
        if cur.is_symlink():
            raise UnsafePathError(f"「{part}」がリンクになっているので、使いません")
        if cur.exists() and not cur.is_dir():
            raise UnsafePathError(f"「{part}」という名前のファイルがあるので、使いません")
        cur.mkdir(exist_ok=True)
    return safe_join(base, *folder)


def remove_empty_tree(base: Path) -> bool:
    """この回で作った「名前-assets」に何も書けなかったとき、空のフォルダだけを消す。
    先に全部を調べ、ファイルかリンクが 1 つでもあれば、何も消さずに False（K5）。
    全部が空のフォルダのときだけ、下から順に消す（os.rmdir は空のフォルダしか消せない）。"""
    base = Path(base)
    if base.is_symlink() or not base.is_dir():
        return False
    order = []
    for root, dirs, files in os.walk(base, topdown=False, followlinks=False):
        if files or any((Path(root) / d).is_symlink() for d in dirs):
            return False                                  # 調べるだけ。まだ何も消していない
        order.append(Path(root))
    try:
        for q in order:                                   # 下から（base は最後）
            os.rmdir(q)
    except OSError:
        return False
    return True
