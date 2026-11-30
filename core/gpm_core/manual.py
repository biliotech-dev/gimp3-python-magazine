# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-47：スクリーンショットから手順書（PDF と Markdown）を作る計算（core.platform）。標準ライブラリだけで動く。

- 手順は「手順のファイル」（UTF-8 のテキスト）に、1 行 1 手順で「画像の名前 | 説明」と書く。並び順はこのファイルの順
  （画像の名前の順にすると、10.png が 2.png より先に来ることがある）
- 番号の丸の位置は「画像の名前@x,y | 説明」で書ける（x,y は元の画像の px。書かなければ左上）
- 番号の丸の大きさは、画像の短い辺に合わせる（決まった px にすると、大きな画面のスクリーンショットでは小さく見える）
- Markdown に書く説明は、HTML やリンクとして動かないように、記号を文字として書く
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from . import text as _text

MAX_STEPS = 50
MAX_STEPS_BYTES = 64 * 1024
MAX_DESC = 200
MAX_TITLE = 60
IMAGE_EXTS = (".png", ".jpg", ".jpeg")
LONG_EDGE = (400, 2400, 1200)           # 手順の画像の長い辺（px）
PAGE = (1240, 1754)                     # PDF の 1 ページ（A4 を 150dpi で）
PAGE_DPI = 150
MARGIN = 80
HEAD_H = 140                            # 見出し「手順 N」の場所
GAP = 40                                # 画像と説明のあいだ
DESC_H = 360                            # 説明の枠の高さ
DESC_SIZES = (32, 28, 24)               # 説明の字の大きさ（入らなければ小さくする）
BADGE_RATIO = 0.08                      # 番号の丸の直径 ＝ 短い辺 × 0.08
BADGE_MIN = 28
MODES = {"preview": "見るだけ（書き出さない）", "write": "書き出す"}

_LINE = re.compile(r"^(?P<name>[^|@]+?)(?:@(?P<x>\d{1,5}),(?P<y>\d{1,5}))?\s*\|\s*(?P<desc>.+)$")


class ManualError(ValueError):
    pass


@dataclass
class Step:
    name: str
    desc: str
    pos: Optional[Tuple[int, int]] = None


def check_title(s) -> str:
    try:
        s = _text.check_user_text("題名", s, MAX_TITLE)
    except _text.TextError as e:
        raise ManualError(str(e)) from None
    if s.strip() != s or not s.strip():
        raise ManualError("題名の前後に空白があるか、空です")
    return s


def parse_steps(text: str) -> List[Step]:
    """手順のファイルを読む。空の行と「#」で始まる行は飛ばす。形がちがう行は、行の番号つきで断る。"""
    if not isinstance(text, str):
        raise ManualError("手順のファイルは文字で書いてください")
    if len(text.encode("utf-8")) > MAX_STEPS_BYTES:
        raise ManualError(f"手順のファイルは {MAX_STEPS_BYTES // 1024}KB までです")
    steps: List[Step] = []
    for no, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            raise ManualError(f"{no} 行目の形がちがいます（「画像の名前 | 説明」と書きます）")
        name, desc = m.group("name").strip(), m.group("desc").strip()
        if name in (".", "..") or "/" in name or "\\" in name or name.startswith("."):
            raise ManualError(f"{no} 行目の画像の名前は、フォルダの中のファイルの名前だけにしてください")
        if not name.lower().endswith(IMAGE_EXTS):
            raise ManualError(f"{no} 行目：PNG か JPEG の名前を書いてください（{name[:30]}）")
        try:
            _text.check_user_text(f"{no} 行目の画像の名前", name, 120)
            _text.check_user_text(f"{no} 行目の説明", desc, MAX_DESC)
        except _text.TextError as e:
            raise ManualError(str(e)) from None
        pos = (int(m.group("x")), int(m.group("y"))) if m.group("x") else None
        steps.append(Step(name, desc, pos))
        if len(steps) > MAX_STEPS:
            raise ManualError(f"手順は {MAX_STEPS} 個までです")
    if not steps:
        raise ManualError("手順が 1 つもありません")
    return steps


def fit(w: int, h: int, long_edge: int) -> Tuple[int, int]:
    """長い辺を long_edge 以下にした大きさ（大きくはしない）。"""
    s = min(1.0, long_edge / max(w, h))
    return max(1, round(w * s)), max(1, round(h * s))


def badge_size(w: int, h: int) -> int:
    """番号の丸の直径（px）。短い辺の 8%、28px 以上。"""
    return max(BADGE_MIN, round(min(w, h) * BADGE_RATIO))


def badge_center(step: Step, src_w: int, src_h: int, w: int, h: int, d: int) -> Tuple[int, int]:
    """番号の丸の真ん中（縮めたあとの px）。指定がなければ左上。はみ出さないように内側へ寄せる。"""
    if step.pos is None:
        cx, cy = d // 2 + d // 4, d // 2 + d // 4
    else:
        if step.pos[0] >= src_w or step.pos[1] >= src_h:
            raise ManualError(f"{step.name} の番号の位置 {step.pos[0]},{step.pos[1]} が、画像（{src_w}×{src_h}）の外です")
        cx, cy = round(step.pos[0] * w / src_w), round(step.pos[1] * h / src_h)
    r = d // 2
    return min(max(cx, r), w - r), min(max(cy, r), h - r)


def page_layout(w: int, h: int) -> Tuple[int, int, int, int]:
    """PDF の 1 ページに置く画像の (x, y, 幅, 高さ)。上に見出し、下に説明の枠（DESC_H）が、ページの余白の中に入るようにする。"""
    box_w = PAGE[0] - 2 * MARGIN
    box_h = PAGE[1] - 2 * MARGIN - HEAD_H - GAP - DESC_H
    s = min(box_w / w, box_h / h, 1.0)
    pw, ph = max(1, round(w * s)), max(1, round(h * s))
    return (PAGE[0] - pw) // 2, MARGIN + HEAD_H, pw, ph


def desc_box(w: int, h: int) -> Tuple[int, int, int, int]:
    """説明の枠の (x, y, 幅, 高さ)。下の端は、いつもページの下の余白より上。"""
    _, y, _, ph = page_layout(w, h)
    return MARGIN, y + ph + GAP, PAGE[0] - 2 * MARGIN, DESC_H


_MD_ESC = re.compile(r"([\\`*_{}\[\]()#+\-.!|~])")


def md_escape(s: str) -> str:
    """Markdown に書く文字を、HTML やリンクとして動かないようにする（& < > は文字の参照に、記号は \\ をつける）。"""
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MD_ESC.sub(r"\\\1", s)


def md_naive(title: str, steps: List[Step], images: List[str]) -> str:
    """失敗の見本：説明をそのまま書く。"""
    out = [f"# {title}", ""]
    for i, (st, img) in enumerate(zip(steps, images), 1):
        out += [f"## 手順 {i}", "", f"![手順 {i}]({img})", "", st.desc, ""]
    return "\n".join(out)


def render_markdown(title: str, steps: List[Step], images: List[str]) -> str:
    out = [f"# {md_escape(title)}", ""]
    for i, (st, img) in enumerate(zip(steps, images), 1):
        if not re.fullmatch(r"step-\d{2}\.png", img):
            raise ManualError("画像の名前は、このツールが決めたものだけを書きます")
        out += [f"## 手順 {i}", "", f"![手順 {i}]({img})", "", md_escape(st.desc), ""]
    return "\n".join(out)


def image_names(n: int) -> List[str]:
    return [f"step-{i:02d}.png" for i in range(1, n + 1)]


def describe(i: int, step: Step, src: Tuple[int, int], out: Tuple[int, int]) -> str:
    where = f"・丸 {step.pos[0]},{step.pos[1]}" if step.pos else ""
    return f"{i}. {step.name}（{src[0]}×{src[1]} → {out[0]}×{out[1]}{where}）：{step.desc}"
