# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""服のサイズ表と採寸図の数字（core.sizechart、ステップ3-48）。標準ライブラリだけで動く。

表のファイル（CSV）を読んで確かめ、採寸図の形・寸法の線・表の列の位置を決める。
GIMP は使わない。図は「形の見本」で、長さの比は実物と同じにはしない。
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import text as _text

MAX_BYTES = 64 * 1024
MAX_SIZES = 20
MAX_SIZE_NAME = 8
MIN_CM, MAX_CM = 1.0, 300.0
WIDTH = 1200
MARGIN = 60
TITLE_H = 120
ROW_H = 64
PAD = 24
MODES = {"preview": "見るだけ（書き出さない）", "write": "書き出す（別の名前で）"}


class SizeChartError(ValueError):
    """表のファイルや選んだ値がおかしいとき。理由は日本語で入れる。"""


@dataclass(frozen=True)
class Dim:
    name: str
    line: Tuple[int, int, int, int]               # 寸法の線（図の箱の中の px）
    label: Tuple[int, int, str]                   # 文字の位置 (x, 上の y, 寄せ方 left/right/center)


@dataclass(frozen=True)
class Garment:
    label: str
    box: Tuple[int, int]                          # 図の箱の大きさ
    shape: Tuple[Tuple[int, int], ...]            # 服の形（多角形）
    dims: Tuple[Dim, ...]

    @property
    def names(self) -> List[str]:
        return [d.name for d in self.dims]


GARMENTS: Dict[str, Garment] = {
    "tshirt": Garment(
        "Tシャツ", (900, 700),
        ((310, 160), (350, 190), (400, 200), (450, 190), (490, 160), (570, 180), (680, 290), (620, 350),
         (570, 310), (570, 660), (230, 660), (230, 310), (180, 350), (120, 290), (230, 180)),
        (Dim("着丈", (310, 160, 310, 660), (322, 480, "left")),
         Dim("身幅", (230, 400, 570, 400), (400, 410, "center")),
         Dim("肩幅", (230, 120, 570, 120), (400, 72, "center")),
         Dim("袖丈", (595, 155, 705, 265), (720, 190, "left")))),
    "pants": Garment(
        "パンツ", (900, 760),
        ((300, 100), (600, 100), (630, 330), (620, 660), (480, 660), (450, 330), (420, 660), (280, 660),
         (270, 330)),
        (Dim("ウエスト", (300, 70, 600, 70), (450, 22, "center")),
         Dim("ヒップ", (281, 250, 619, 250), (450, 260, "center")),
         Dim("股上", (690, 100, 690, 330), (705, 195, "left")),
         Dim("股下", (220, 330, 220, 660), (205, 475, "right")),
         Dim("裾幅", (480, 695, 620, 695), (550, 705, "center")))),
}

_NUM = re.compile(r"^(\d{1,3})(?:\.(\d))?$")


@dataclass(frozen=True)
class Table:
    garment: str
    columns: List[str]                            # 表に出す寸法の名前（ファイルの順）
    sizes: List[str]
    values: Dict[str, Dict[str, Optional[float]]]  # サイズ → 寸法 → cm（測っていなければ None）


def garment(key: str) -> Garment:
    if key not in GARMENTS:
        raise SizeChartError("服の種類がちがいます")
    return GARMENTS[key]


def value_naive(s: str) -> float:
    """失敗の見本：float() にそのまま渡す。nan や 1e3 も数になってしまう。"""
    return float(s)


def parse_value(s: str, where: str) -> Optional[float]:
    """「70」「70.5」「７０」「70cm」を cm の数にする。「-」は測っていない。それ以外は断る。"""
    t = unicodedata.normalize("NFKC", s).strip()
    if t in ("-", "ー", ""):
        return None
    if t.lower().endswith("cm"):
        t = t[:-2].strip()
    m = _NUM.match(t)
    if not m:
        raise SizeChartError(f"{where}の「{s}」は数ではありません（70 や 70.5 のように書きます）")
    v = float(t)
    if not MIN_CM <= v <= MAX_CM:
        raise SizeChartError(f"{where}の {fmt(v)}cm は、{fmt(MIN_CM)}〜{fmt(MAX_CM)}cm の外です")
    return v


def fmt(v: Optional[float]) -> str:
    if v is None:
        return "－"
    return str(int(v)) if v == int(v) else f"{v:.1f}"


def decode(data: bytes) -> str:
    """UTF-8（Excel の「CSV UTF-8」の BOM つきも）だけを読む。Shift_JIS などは理由をつけて断る。"""
    if len(data) > MAX_BYTES:
        raise SizeChartError(f"表のファイルが大きすぎます（{MAX_BYTES // 1024}KB まで）")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SizeChartError("表のファイルが UTF-8 ではありません。Excel なら「CSV UTF-8（コンマ区切り）」で"
                             "保存し直してください") from None


def parse_table(src: str, key: str) -> Table:
    g = garment(key)
    rows = [r for r in csv.reader(io.StringIO(src)) if any(c.strip() for c in r)]
    if not rows:
        raise SizeChartError("表のファイルが空です")
    head = [c.strip() for c in rows[0]]
    if len(head) == 1 and ("\t" in head[0] or ";" in head[0]):
        raise SizeChartError("1 行目にコンマ（,）がありません。タブや「;」で区切った表は読めないので、コンマで区切って"
                             "保存し直してください")
    if head[0] != "サイズ":
        raise SizeChartError("1 行目の最初の欄は「サイズ」にしてください")
    cols = head[1:]
    for c in cols:
        if c not in g.names:
            raise SizeChartError(f"「{_text.preview(c, 12)}」は{g.label}の寸法ではありません（使える名前：{'・'.join(g.names)}）")
    if len(set(cols)) != len(cols) or not cols:
        raise SizeChartError("寸法の名前が空か、同じ名前が 2 回あります")
    body = rows[1:]
    if not body:
        raise SizeChartError("サイズの行がありません")
    if len(body) > MAX_SIZES:
        raise SizeChartError(f"サイズは {MAX_SIZES} 行までです")
    sizes, values = [], {}
    for no, r in enumerate(body, 2):
        if len(r) != len(head):
            raise SizeChartError(f"{no} 行目の欄の数が 1 行目と合いません（{len(r)} 個と {len(head)} 個）")
        try:
            name = _text.check_user_text(f"{no} 行目のサイズの名前", r[0].strip(), MAX_SIZE_NAME)
        except _text.TextError as e:
            raise SizeChartError(str(e)) from None
        if name in values:
            raise SizeChartError(f"サイズ「{name}」が 2 回あります")
        sizes.append(name)
        values[name] = {c: parse_value(v, f"{no} 行目の{c}") for c, v in zip(cols, r[1:])}
    return Table(key, cols, sizes, values)


def pick_size(table: Table, name: str) -> str:
    name = (name or "").strip()
    if not name:
        return table.sizes[len(table.sizes) // 2]           # 空なら真ん中のサイズ
    if name not in table.values:
        raise SizeChartError(f"サイズ「{_text.preview(name, 8)}」は表にありません（{'・'.join(table.sizes)}）")
    return name


def drawn_dims(table: Table, size: str) -> List[Tuple[Dim, str]]:
    """図に書く寸法と文字（表にない寸法と、測っていない寸法は書かない）。"""
    g = GARMENTS[table.garment]
    out = []
    for d in g.dims:
        v = table.values[size].get(d.name)
        if v is not None:
            out.append((d, f"{d.name} {fmt(v)}"))
    return out


def table_columns(widths: Sequence[int], max_width: int = WIDTH - 2 * MARGIN) -> List[Tuple[int, int]]:
    """測った文字の幅から、列の (左の x, 幅) を決める。入らなければ断る。表は真ん中に寄せる。"""
    ws = [w + 2 * PAD for w in widths]
    total = sum(ws)
    if total > max_width:
        raise SizeChartError(f"表の幅 {total}px が、画像の幅（{max_width}px）に入りません。名前を短くしてください")
    x = (WIDTH - total) // 2
    out = []
    for w in ws:
        out.append((x, w))
        x += w
    return out


def cells(table: Table) -> List[List[str]]:
    return [["サイズ"] + table.columns] + [[s] + [fmt(table.values[s][c]) for c in table.columns] for s in table.sizes]


def canvas_size(table: Table) -> Tuple[int, int, int]:
    """画像の (幅, 高さ, 表の上の y)。"""
    g = GARMENTS[table.garment]
    top = TITLE_H + g.box[1] + 40
    return WIDTH, top + ROW_H * (len(table.sizes) + 1) + 110, top


def label_x(x: int, width: int, anchor: str) -> int:
    return {"left": x, "right": x - width, "center": x - width // 2}[anchor]


def describe(table: Table, size: str) -> List[str]:
    g = GARMENTS[table.garment]
    lines = [f"{g.label}・{len(table.sizes)} サイズ（{'・'.join(table.sizes)}）・寸法 {len(table.columns)} 個（cm）"]
    for s in table.sizes:
        mark = "★" if s == size else "・"
        lines.append(f"{mark}{s}：" + "　".join(f"{c} {fmt(table.values[s][c])}" for c in table.columns))
    lines.append(f"図に書くサイズ：{size}（{'・'.join(t for _, t in drawn_dims(table, size))}）")
    missing = [n for n in g.names if n not in table.columns]
    if missing:
        lines.append(f"表にない寸法（図には書かない）：{'・'.join(missing)}")
    return lines
