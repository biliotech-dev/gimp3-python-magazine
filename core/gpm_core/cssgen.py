# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-27：レイヤーの位置・大きさ・色・文字から CSS を作る（GIMP なしで動く部分）。

Photoshop の「CSS をコピー」の代わり。
- レイヤーの名前からクラスの名前を作る。CSS の名前の決まり（CSS Syntax Level 3 の ident）に合わない文字は「_」にし、数字で始まるときは頭に「_」をつける
- グループの中のレイヤーの left・top は、グループからの位置にする（Photoshop と同じ。親の div からの位置）
- レイヤーの名前はコメントに入れるが、「*/」はコメントを閉じないように「* /」にする
- 値はこの部品が作ったものだけを書く（色は #rrggbb、大きさは px、フォントの名前は引用符の中でエスケープ）
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

MAX_LAYERS = 300
MAX_CLASS = 60
MAX_COMMENT = 80
MAX_FONT = 100
JUSTIFY = {"left": "left", "right": "right", "center": "center", "fill": "justify"}

# CSS Syntax Level 3 の「ident-token」の形（エスケープは使わない）。英数字・「_」・「-」と、決まった範囲の U+0080 以上の文字
# （non-ASCII ident code point。ひらがな・カタカナ・漢字は U+3001〜U+D7FF に入る）
NON_ASCII = ("\u00b7\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u037d\u037f-\u1fff\u200c\u200d\u203f\u2040"
             "\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\U00010000-\U0010ffff")
IDENT = re.compile(rf"^(?:--|-?[A-Za-z_{NON_ASCII}])[A-Za-z0-9_\-{NON_ASCII}]*$")
_NAME_CHAR = re.compile(rf"[A-Za-z0-9_\-{NON_ASCII}]")


@dataclass
class Box:
    """1 つのレイヤーの分かること。色は "#rrggbb"（sRGB）か None。"""
    name: str
    kind: str                      # "text"・"fill"（1 色で塗っただけ）・"image"・"group"
    x: int
    y: int
    w: int
    h: int
    opacity: float = 100.0         # 0〜100
    color: Optional[str] = None    # 文字の色か、塗りの色
    font: Optional[str] = None
    size_px: Optional[float] = None
    letter_spacing: float = 0.0
    justify: Optional[str] = None
    children: List["Box"] = field(default_factory=list)


def _visible_chars(s: str) -> str:
    return "".join(c for c in s if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


def class_name(name: str, used: Dict[str, int]) -> str:
    """レイヤーの名前 → CSS のクラスの名前。同じ名前は「_2」「_3」をつける。"""
    s = re.sub(r"\s+", "_", _visible_chars(name).strip())
    s = "".join(c if _NAME_CHAR.fullmatch(c) else "_" for c in s)
    s = re.sub(r"_{2,}", "_", s)[:MAX_CLASS] or "layer"
    if not IDENT.match(s):
        s = "_" + s
    n = used.get(s, 0) + 1
    used[s] = n
    return s if n == 1 else f"{s}_{n}"


def comment(text: str) -> str:
    """コメントに入れる文字。「*/」で閉じないようにし、「</」は「<\\/」にし、見えない文字と改行を消す。"""
    t = _visible_chars(text).replace("\n", " ")[:MAX_COMMENT]
    while "*/" in t:
        t = t.replace("*/", "* /")
    t = t.replace("</", "<\\/")                          # HTML の <style> にはりつけても「</style>」で閉じない
    return f"/* {t} */"


def font_family(name: str) -> str:
    """フォントの名前を、引用符の中に入れた CSS の文字列にする（「"」と「\\」はエスケープ、「<」は \\3c ）。最後に sans-serif。"""
    t = _visible_chars(name).replace("\n", " ").strip()[:MAX_FONT]
    t = t.replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")   # 「<」は CSS のエスケープにする（<style> の中の「</style>」対策）
    return f'"{t}", sans-serif'


def _hex(c: Optional[str]) -> Optional[str]:
    return c.lower() if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else None


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def props(b: Box, parent: Optional[Box], z: int) -> List[Tuple[str, str]]:
    """1 つのレイヤーの CSS の項目。parent があれば、left・top はその中の位置。"""
    ox, oy = (parent.x, parent.y) if parent else (0, 0)
    out = [("position", "absolute"), ("left", f"{b.x - ox}px"), ("top", f"{b.y - oy}px"),
           ("width", f"{b.w}px"), ("height", f"{b.h}px")]
    if b.opacity < 100:
        out.append(("opacity", _num(max(0.0, b.opacity) / 100)))
    col = _hex(b.color)
    if b.kind == "fill" and col:
        out.append(("background-color", col))
    if b.kind == "text":
        if b.font:
            out.append(("font-family", font_family(b.font)))
        if b.size_px:
            out.append(("font-size", f"{_num(b.size_px)}px"))
        if col:
            out.append(("color", col))
        if b.letter_spacing:
            out.append(("letter-spacing", f"{_num(b.letter_spacing)}px"))
        if b.justify in JUSTIFY:
            out.append(("text-align", JUSTIFY[b.justify]))
    out.append(("z-index", str(z)))
    return out


def count(boxes: Sequence[Box]) -> int:
    return sum(1 + count(b.children) for b in boxes)


def stylesheet(boxes: Sequence[Box], source: str) -> Tuple[str, List[str]]:
    """(CSS の文字, [クラスの名前, ...])。boxes は上のレイヤーから順。z-index は上ほど大きい。"""
    n = count(boxes)
    if n == 0:
        raise ValueError("CSS にするレイヤーがありません")
    if n > MAX_LAYERS:
        raise ValueError(f"レイヤーが多すぎます（{n} 個。{MAX_LAYERS} 個まで）")
    used: Dict[str, int] = {}
    names: List[str] = []
    lines = [comment(f"GPM で作った CSS（GIMP の画像「{source}」から）"), ""]

    def emit(items: Sequence[Box], parent: Optional[Box], depth: int):
        for i, b in enumerate(items):
            cls = class_name(b.name, used)
            names.append(cls)
            pad = "  " * depth
            lines.append(f"{pad}{comment(('グループ ' if b.kind == 'group' else '') + 'レイヤー「' + b.name + '」')}")
            lines.append(f"{pad}.{cls} {{")
            for k, v in props(b, parent, len(items) - i):
                lines.append(f"{pad}  {k}: {v};")
            if b.kind == "image":
                lines.append(f"{pad}  {comment('絵のレイヤー：背景の画像は、別に書き出してください')}")
            lines.append(f"{pad}}}")
            lines.append("")
            if b.children:
                emit(b.children, b, depth + 1)

    emit(boxes, None, 0)
    return "\n".join(lines).rstrip("\n") + "\n", names


def strip_comments(css: str) -> str:
    """コメントを除いた CSS（テストと記事で、コメントの外に何が残るかを見るため）。"""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)
