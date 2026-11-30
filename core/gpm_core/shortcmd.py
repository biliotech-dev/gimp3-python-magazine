# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-22：決まった短い命令だけを実行する（文章のモデルは使わない。GIMP なしで動く）。

- 受け付けるのは、あらかじめ決めた命令の全文だけ（左右反転・上下反転・灰色にする）
- 文章のモデルも、API も使わない。命令をコードとして実行しない
- 元の画素は変えない（新しい画像を返す）
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_CHARS = 40
CMDS = {
    "左右反転": "flip-h",
    "上下反転": "flip-v",
    "灰色にする": "gray",
}

NOTE = ("結果は目安です。このツールは文章のモデルを動かしていません。"
        "決まった短い命令だけを、手元で処理しただけです。"
        "最後は、自分の目で確かめてください")


class ShortCmdError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise ShortCmdError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise ShortCmdError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    """文章のモデルや、外の API は使わない。"""
    S.refuse_real_model(path)


def refuse_api() -> None:
    raise ShortCmdError("このツールは、文章のモデルにも、外の API にも、指示を送りません。決まった短い命令だけを手元で処理します")


def naive_eval(text: str, executed: List[str]) -> None:
    """失敗の見本：入力を、確認せずにコードとして実行しようとする。"""
    executed.append("eval")


def naive_would_send(text: str, queued: List[str]) -> None:
    """失敗の見本：文章を API へ送ろうとする（実際には送らない）。"""
    queued.append(text)


def parse_cmd(text: str) -> str:
    s = (text or "").strip()
    if not s:
        raise ShortCmdError("命令を入れてください")
    if len(s) > MAX_CHARS:
        raise ShortCmdError(f"命令が長すぎます（{MAX_CHARS} 文字まで）")
    if s not in CMDS:
        names = "、".join(CMDS)
        raise ShortCmdError(f"受け付ける命令は、「{names}」だけです。文章のモデルでは解釈しません")
    return CMDS[s]


def apply_cmd(data: bytes, w: int, h: int, cmd: str) -> bytes:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise ShortCmdError("画素の数が合いません")
    if cmd == "flip-h":
        rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
        out = bytearray()
        for row in rows:
            pix = [row[i:i + 4] for i in range(0, w * 4, 4)]
            out.extend(b"".join(reversed(pix)))
        return bytes(out)
    if cmd == "flip-v":
        rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
        return b"".join(reversed(rows))
    if cmd == "gray":
        out = bytearray(data)
        for i in range(0, len(out), 4):
            y = int(0.299 * out[i] + 0.587 * out[i + 1] + 0.114 * out[i + 2])
            out[i:i + 3] = bytes((y, y, y))
        return bytes(out)
    raise ShortCmdError("受け付けない命令です")


def describe(text: str, cmd: str) -> str:
    names = {v: k for k, v in CMDS.items()}
    return f"命令「{text.strip()}」を、{names.get(cmd, cmd)}として処理します（文章のモデルは使わない）"
