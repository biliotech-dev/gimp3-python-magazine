# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-41：デザイントークン（色・文字の大きさ）を書き出す（GIMP なしで動く部分）。

Figma の変数（Variables）を書き出す代わり。GIMP のパレットの色と、文字レイヤーの大きさから、
CSS の変数・デザイントークンの JSON（Design Tokens Format Module 2025.10）・Tailwind CSS v4 の @theme を作る。

決まり
- トークンの名前は、英小文字・数字・「-」だけ。レイヤーやパレットの名前（人からもらったファイルの中の文字）は、そのまま書かない
  名前の中に [h1] のように角かっこで英数字を書けば、それを使う。英数字がなければ、1・2 のような番号の名前にする（--color-1 など）
- 値は、この部品が作った形だけを書く（色は #rrggbb、大きさは px の数）。JSON は json.dumps で書く
- JavaScript の設定ファイル（tailwind.config.js）は書かない（ビルドのときにプログラムとして動くため）
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

MAX_TOKENS = 200
MAX_NAME = 40
SIZE_MIN = 1.0
SIZE_MAX = 1000.0
FORMATS = {"css": ".tokens.css", "json": ".tokens.json", "tailwind": ".theme.css"}
FORMAT_TEXT = {"css": "CSS の変数（:root）", "json": "デザイントークンの JSON（DTCG 2025.10）", "tailwind": "Tailwind CSS v4 の @theme"}
JSON_GROUP = {"color": "color", "size": "font-size"}     # JSON のグループの名前（見るだけの一覧も同じ名前で出す）
PREFIX = {"css": {"color": "--color-", "size": "--font-size-"}, "tailwind": {"color": "--color-", "size": "--text-"}}
_HEX = re.compile(r"^#[0-9a-f]{6}$")
_BRACKET = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9 _-]{0,39})\]")


class TokenError(ValueError):
    pass


@dataclass
class Token:
    kind: str          # "color" か "size"
    name: str          # 英小文字・数字・「-」
    source: str        # もとの名前（一覧に出すだけ。ファイルには書かない）
    value: object      # 色は "#rrggbb"、大きさは px の数


def slug(text: str) -> str:
    """英小文字・数字・「-」だけの名前にする。できなければ空。"""
    t = unicodedata.normalize("NFKC", text or "")
    m = _BRACKET.search(t)
    if m:
        t = m.group(1)
    t = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    return re.sub(r"-{2,}", "-", t)[:MAX_NAME].strip("-")


def _unique(base: str, used: Dict[str, int]) -> str:
    if base not in used:
        used[base] = 1
        return base
    while True:
        used[base] += 1
        cand = f"{base}-{used[base]}"
        if cand not in used:
            used[cand] = 1
            return cand


def _px(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise TokenError("大きさが数ではありません")
    return round(float(v), 2)


def build(colors: Sequence[Tuple[str, str]], sizes: Sequence[Tuple[str, float]]) -> Tuple[List[Token], List[str]]:
    """色（もとの名前, #rrggbb）と大きさ（もとの名前, px）からトークンを作る。外したものの理由も返す。
    同じ名前で同じ値は 1 つにまとめ、同じ名前で値がちがえば -2 をつける。"""
    if len(colors) + len(sizes) > MAX_TOKENS:
        raise TokenError(f"トークンが多すぎます（{len(colors) + len(sizes)} 個。{MAX_TOKENS} 個まで）")
    tokens: List[Token] = []
    notes: List[str] = []
    used: Dict[str, int] = {}
    seen: Dict[Tuple[str, str, str], bool] = {}
    for kind, items in (("color", colors), ("size", sizes)):
        n = 0
        for src, value in items:
            if kind == "color":
                v = str(value).lower()
                if not _HEX.match(v):
                    notes.append(f"色「{_show(src)}」：#rrggbb の形ではないので外しました")
                    continue
            else:
                try:
                    v = _px(value)
                except TokenError as e:
                    notes.append(f"大きさ「{_show(src)}」：{e}")
                    continue
                if not SIZE_MIN <= v <= SIZE_MAX:
                    notes.append(f"大きさ「{_show(src)}」：{v:g}px は {SIZE_MIN:g}〜{SIZE_MAX:g}px の外なので外しました")
                    continue
            base = slug(src)
            key = (kind, base or "\0" + unicodedata.normalize("NFKC", src or "").strip(), str(v))
            if key in seen:
                continue
            seen[key] = True
            if not base:
                n += 1
                base = str(n)
            tokens.append(Token(kind, _unique(f"{kind}:{base}", used).split(":", 1)[1], src, v))
    return tokens, notes


def _show(s: str) -> str:
    from .safety import clean_text
    return clean_text(s or "")[:40]


def _num(v: float) -> str:
    return f"{v:g}"


def to_css(tokens: Sequence[Token], fmt: str = "css") -> str:
    pre = PREFIX[fmt]
    head = "@theme {" if fmt == "tailwind" else ":root {"
    lines = ["/* GIMP の gpm-tokens で書き出したデザイントークン */", head]
    for t in tokens:
        val = t.value if t.kind == "color" else f"{_num(t.value)}px"
        lines.append(f"  {pre[t.kind]}{t.name}: {val};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_json(tokens: Sequence[Token]) -> str:
    """Design Tokens Format Module 2025.10 の形。色は srgb の components と hex、大きさは dimension（px）。"""
    out: Dict[str, Dict] = {}
    for t in tokens:
        if t.kind == "color":
            h = t.value
            comps = [round(int(h[i:i + 2], 16) / 255, 4) for i in (1, 3, 5)]
            out.setdefault("color", {})[t.name] = {"$type": "color", "$value": {"colorSpace": "srgb", "components": comps, "hex": h}}
        else:
            v = t.value
            out.setdefault(JSON_GROUP["size"], {})[t.name] = {"$type": "dimension", "$value": {"value": int(v) if v == int(v) else v, "unit": "px"}}
    return json.dumps(out, ensure_ascii=True, indent=2) + "\n"


def render(tokens: Sequence[Token], fmt: str) -> str:
    if fmt not in FORMATS:
        raise TokenError(f"書き出す形は {'・'.join(FORMATS)} のどれかです")
    if not tokens:
        raise TokenError("書き出すトークンがありません（パレットの色も、文字レイヤーもありません）")
    return to_json(tokens) if fmt == "json" else to_css(tokens, fmt)


def file_name(stem: str, fmt: str, n: int = 1) -> str:
    """書き出すファイルの名前。2 つ目からは「名前-2」。長い名前は、番号を消さないように、先に名前のほうを縮める（80 文字まで）。"""
    from .safety import safe_filename
    tail = "" if n == 1 else f"-{n}"
    return safe_filename(stem, default="design")[:80 - len(tail)] + tail + FORMATS[fmt]


def _open_new(out_dir, stem: str, fmt: str):
    """上書きせずに新しいファイルを作り、(パス, ファイル記述子) を返す。同じ名前があれば「名前-2.tokens.json」のように番号をつける
    （「.tokens.json」の終わりは変えない）。フォルダの直下だけ。リンクはたどらない。"""
    import os
    from .safety import UnsafePathError, safe_join
    base = Path(out_dir).resolve()
    for n in range(1, 101):
        name = file_name(stem, fmt, n)
        target = base / name                             # 解決しない名前で開く（リンクの先を作らない）
        if "/" in name or "\\" in name or safe_join(base, name).parent != base:
            raise UnsafePathError("書き出す先のフォルダの直下にだけ書きます")
        try:
            fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        except FileExistsError:
            continue
        return target, fd
    raise TokenError("書き出すファイルの名前を決められませんでした（同じ名前が 100 個あります）")


def write_new(out_dir, stem: str, fmt: str, body: str, _between=None) -> Path:
    """新しいファイルを O_CREAT|O_EXCL|O_NOFOLLOW で作り、その記述子にそのまま書く（名前で開き直さない）。
    書き終わったら、その名前がまだ自分の作ったファイルかを確かめる。入れかわっていたら止める（入れかわった先には書いていない）。
    _between はテストのためのもの（作ったあと・書く前に呼ぶ）。"""
    import os
    target, fd = _open_new(out_dir, stem, fmt)
    mine = os.fstat(fd)
    ok = False
    try:
        if _between:
            _between(target)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fd = None
            fh.write(body)
        try:
            now = os.lstat(target)
        except FileNotFoundError:
            now = None
        if now is None or (now.st_dev, now.st_ino) != (mine.st_dev, mine.st_ino):
            raise TokenError(f"書いているあいだに「{target.name}」が別のものに入れかわりました。"
                             "入れかわった先には書いていません。書き出す先は、自分だけが書けるフォルダにしてください")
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


def safe_filename_stem(stem: str) -> str:
    from .safety import safe_filename
    return safe_filename(stem, default="design")[:80]


def listing(tokens: Sequence[Token], fmt: str) -> List[str]:
    """見るだけのときの一覧（もとの名前 → トークンの名前 = 値）。"""
    out = []
    for t in tokens:
        name = f"{JSON_GROUP[t.kind]}.{t.name}" if fmt == "json" else PREFIX[fmt][t.kind] + t.name
        val = t.value if t.kind == "color" else f"{_num(t.value)}px"
        out.append(f"{'色' if t.kind == 'color' else '文字の大きさ'}「{_show(t.source)}」→ {name} = {val}")
    return out

_SIZE_ATTR = re.compile(r"""\b(size|font_size|font|font_desc)\s*=\s*(["'])(.*?)\2""", re.S)
_SIZE_TAG = re.compile(r"<\s*(big|small|sub|sup)\b", re.I)


def markup_sizes(markup) -> List[str]:
    """文字レイヤーのマークアップ（Pango）の中で、一部の大きさを変えている書き方の一覧。
    size・font_size、数のある font・font_desc、<big>・<small>・<sub>・<sup> を見る。空なら、レイヤー全体が同じ大きさ。"""
    if not markup:
        return []
    out = []
    for m in _SIZE_ATTR.finditer(markup):
        name, val = m.group(1), m.group(3)
        if name in ("font", "font_desc") and not re.search(r"\d", val):
            continue
        out.append(f'{name}="{val[:20]}"')
    out += [f"<{t.lower()}>" for t in _SIZE_TAG.findall(markup)]
    return out[:5]
