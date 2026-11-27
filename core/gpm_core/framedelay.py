# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-28：フレームアニメのフレームの時間を、レイヤーの名前にまとめて書く（GIMP なしで動く部分）。

GIMP は、いちばん下のレイヤーを 1 枚目のフレームにし、レイヤーの名前の「(100ms)」で表示の時間、
「(replace)」「(combine)」で前のフレームを消すか重ねるかを決める（GIF と WebP の書き出し）。
- 前からある「(…ms)」「(replace)」「(combine)」は消してから、決まった形「名前 (100ms)(replace)」で書き直す
- 時間のリストは、下のレイヤー（1 枚目）から順に当てる
- GIF は 1/100 秒ごとにしか持てないので、10ms の倍数でないときは知らせる
書き出したファイルのフレームの時間を読む関数（read_gif_frames・read_webp_frames）は、テストと記事の確かめに使う。
"""
from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

MAX_FRAMES = 500
MIN_MS, MAX_MS = 10, 60000
DISPOSALS = ("keep", "replace", "combine")      # keep：前の指定をそのまま残す

_MS = re.compile(r"\(\s*(\d{1,7})\s*ms\s*\)", re.I)
_DISPOSE = re.compile(r"\(\s*(combine|replace)\s*\)", re.I)
_DIGIT_PAREN = re.compile(r"\((?=\s*\d)")       # 「(2)」のように数字で始まるかっこ（GIMP が時間と取りちがえる）


class DelayError(ValueError):
    pass


def split_name(name: str) -> Tuple[str, Optional[int], Optional[str]]:
    """レイヤーの名前 → (タグを除いた名前, ms か None, "replace"・"combine" か None)。最初に見つかった値を返す。"""
    m = _MS.search(name)
    d = _DISPOSE.search(name)
    base = _DISPOSE.sub("", _MS.sub("", name))
    return re.sub(r"\s{2,}", " ", base).strip(), (int(m.group(1)) if m else None), (d.group(1).lower() if d else None)


def compose(base: str, ms: int, dispose: Optional[str]) -> str:
    """決まった形の名前。数字で始まるかっこは「［」にして、時間と取りちがえないようにする。"""
    base = re.sub(r"\((\s*\d[^()]*)\)", r"［\1］", base)
    base = _DIGIT_PAREN.sub("［", base)
    tail = f" ({ms}ms)" + (f"({dispose})" if dispose else "")
    return (base or "フレーム") + tail


def parse_delays(text: str, frames: int) -> List[int]:
    """「100」か「100,100,500」（「、」や空白で区切ってもよい）→ フレームの数だけの ms のリスト（1 枚目から）。"""
    if frames < 1:
        raise DelayError("フレーム（いちばん上の段のレイヤー）がありません")
    if frames > MAX_FRAMES:
        raise DelayError(f"フレームが多すぎます（{frames} 枚。{MAX_FRAMES} 枚まで）")
    parts = [p for p in re.split(r"[,、\s]+", text.strip()) if p]
    if not parts:
        raise DelayError("時間（ms）を書いてください。例：100 か 500,100,100")
    vals = []
    for p in parts:
        if not re.fullmatch(r"\d{1,6}", p):
            raise DelayError(f"「{p[:20]}」は時間として読めません（ms の整数で書いてください）")
        v = int(p)
        if not MIN_MS <= v <= MAX_MS:
            raise DelayError(f"時間は {MIN_MS}〜{MAX_MS}ms です（「{p}」）")
        vals.append(v)
    if len(vals) == 1:
        return vals * frames
    if len(vals) != frames:
        raise DelayError(f"時間の数（{len(vals)} 個）とフレームの数（{frames} 枚）が合いません。1 つだけ書くと、全部に同じ時間をつけます")
    return vals


def gif_ms(ms: int) -> int:
    """GIF に入る時間（GIMP 3.2 の書き出しで確かめた：15→20、25→30、1004→1000。5 は切り上げ）。"""
    return (ms + 5) // 10 * 10


def gif_note(ms: int) -> Optional[str]:
    if ms % 10:
        return f"GIF では {gif_ms(ms)}ms になります（1/100 秒ごと）"
    return None


def plan(names_bottom_up: Sequence[str], delays: Sequence[int], dispose: str = "keep"):
    """[(前の名前, 新しい名前, ms, 知らせる文か None), ...]（1 枚目から）。"""
    if dispose not in DISPOSALS:
        raise DelayError(f"重ね方は {'・'.join(DISPOSALS)} のどれかです")
    out = []
    for name, ms in zip(names_bottom_up, delays):
        base, _old_ms, old_d = split_name(name)
        d = old_d if dispose == "keep" else dispose
        out.append((name, compose(base, ms, d), ms, gif_note(ms)))
    return out


# ---- 書き出したファイルを読む（確かめ用）

def read_gif_frames(path) -> List[Tuple[int, int]]:
    """GIF の各フレームの (時間 ms, 消し方の番号)。Graphic Control Extension を読む。
    消し方：0 指定なし、1 そのまま残す、2 背景に戻す、3 前の絵に戻す。"""
    data = Path(path).read_bytes()
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        raise DelayError("GIF ではありません")
    i = 13
    flags = data[10]
    if flags & 0x80:
        i += 3 * (2 << (flags & 7))
    out, pending = [], (0, 0)
    while i < len(data):
        b = data[i]
        if b == 0x3B:
            break
        if b == 0x21:
            label = data[i + 1]
            i += 2
            if label == 0xF9 and data[i] == 4:
                packed, delay = data[i + 1], struct.unpack("<H", data[i + 2:i + 4])[0]
                pending = (delay * 10, (packed >> 2) & 7)
            while data[i]:
                i += data[i] + 1
            i += 1
        elif b == 0x2C:
            out.append(pending)
            pending = (0, 0)
            f = data[i + 9]
            i += 10
            if f & 0x80:
                i += 3 * (2 << (f & 7))
            i += 1
            while data[i]:
                i += data[i] + 1
            i += 1
        else:
            raise DelayError("GIF の中がおかしいです")
        if len(out) > MAX_FRAMES:
            break
    return out


def read_webp_frames(path) -> List[Tuple[int, int, int]]:
    """WebP（アニメーション）の各フレームの (時間 ms, 重ねない 0/1, 背景に戻す 0/1)。ANMF のかたまりを読む。
    フラグの 1 バイトの bit1 が「前の絵に重ねない」（B）、bit0 が「見せたあと背景に戻す」（D）。2 つは別の値として返す。"""
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise DelayError("WebP ではありません")
    i, out = 12, []
    while i + 8 <= len(data):
        kind, size = data[i:i + 4], struct.unpack("<I", data[i + 4:i + 8])[0]
        body = data[i + 8:i + 8 + size]
        if kind == b"ANMF" and len(body) >= 16:
            out.append((int.from_bytes(body[12:15], "little"), (body[15] >> 1) & 1, body[15] & 1))
        i += 8 + size + (size & 1)
        if len(out) > MAX_FRAMES:
            break
    return out
