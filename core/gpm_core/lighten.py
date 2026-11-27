# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""比較明合成（星の軌跡・花火）のための計算（core.platform）。標準ライブラリだけで動く。
ステップ2-16 で使う。

考え方
- 比較明合成は、何枚もの写真を重ねて、画素ごと・色（R・G・B）ごとに、いちばん明るい値を残すこと。
  GIMP のレイヤーモード「比較 (明)」（Lighten only）と同じ計算。重ねる順番を変えても、結果は同じ
- 全部をレイヤーとして開かず、1 枚ずつ開いて重ね、すぐに閉じる（メモリを 2 枚ぶんほどにする）
- 大きさが 1 枚めと違う写真は使わない（縦と横が入れ替わったものも）。理由をつけて飛ばす
- 明るさ（R'G'B' の平均に Rec.601 の重み。0〜100）が、全体の真ん中の値より大きく明るい写真は知らせる。比較明合成では、明るい 1 枚が
  そのまま全体に残るため（車のライト・空が明るくなった・露出の違い）。最初は知らせるだけで、外すかは選べる
- 最初は試し運転（数・大きさ・明るさを調べるだけで、合成しない）
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Iterable, List, Optional, Sequence, Tuple

STACK_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
MIN_FILES = 2
MAX_FILES = 500                 # 1 回に重ねる数の上限（export.list_images と同じ）
MAX_STEP = 100
DEFAULT_STEP = 10               # 真ん中の値より、何ポイント（0〜100 の目盛り）明るければ知らせるか
BYTES_PER_PX = 3                # 8 ビットの RGB（透明なし）で、1 画素 3 バイトとして計算する


class LightenError(ValueError):
    """設定が決まりに合わないときのエラー。"""


@dataclass
class Shot:
    name: str
    width: int
    height: int
    bright: float               # 明るさ（0〜100）


def check_step(n) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or not (0 <= n <= MAX_STEP):
        raise LightenError(f"知らせる明るさの差は 0〜{MAX_STEP} です（0 は知らせない）")
    return n


def pick(files: Iterable[Path]) -> Tuple[List[Path], List[Tuple[str, str]]]:
    """重ねる候補（JPEG・PNG・TIFF）と、飛ばすもの。"""
    keep, skipped = [], []
    for f in files:
        if f.suffix.lower() in STACK_EXTS:
            keep.append(f)
        else:
            skipped.append((f.name, "比較明合成には使いません（JPEG・PNG・TIFF だけ）"))
    return keep, skipped


def size_reason(first: Tuple[int, int], size: Tuple[int, int]) -> Optional[str]:
    """1 枚めと大きさが違えば、その理由。同じなら None。"""
    if size == first:
        return None
    if size == (first[1], first[0]):
        return f"縦と横が入れ替わっています（{size[0]}x{size[1]}。1 枚めは {first[0]}x{first[1]}）"
    return f"大きさが違います（{size[0]}x{size[1]}。1 枚めは {first[0]}x{first[1]}）"


def luma_points(r: float, g: float, b: float) -> float:
    """R'・G'・B'（ガンマのかかった 0〜255 の値。平均でもよい）から、明るさ（0〜100）を出す。
    重みは Rec.601 の 0.299・0.587・0.114。重みをかけて足すだけなので、平均どうしで計算しても同じ値になる。
    """
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return max(0.0, min(100.0, y * 100.0 / 255.0))


def bright_outliers(shots: Sequence[Shot], step: int) -> List[Shot]:
    """真ん中の値より step ポイント以上明るい写真。step が 0 なら調べない。"""
    if step == 0 or len(shots) < 3:
        return []
    mid = median(s.bright for s in shots)
    return [s for s in shots if s.bright - mid >= step]


def layers_bytes(n: int, w: int, h: int) -> int:
    """n 枚を全部レイヤーとして開いたときの、画素だけのバイト数（8 ビットの RGB）。"""
    return n * w * h * BYTES_PER_PX


def human_bytes(b: int) -> str:
    if b >= 1024 ** 3:
        return f"{b / 1024 ** 3:.1f}GB"
    return f"{b / 1024 ** 2:.1f}MB"


def describe(used: int, skipped: int, size: Tuple[int, int]) -> str:
    return f"{used} 枚を重ねる（{size[0]}x{size[1]}）・飛ばした {skipped}"


def bright_note(shots: Sequence[Shot], outs: Sequence[Shot], skip: bool) -> List[str]:
    if not outs:
        return []
    mid = median(s.bright for s in shots)
    names = "、".join(f"{s.name}（{s.bright:.1f}）" for s in outs)
    tail = "外しました" if skip else "重ねるなら、空や地面が明るくなります。外すなら「明るすぎる写真を外す」をオンに"
    return [f"ほかより明るい写真があります：{names}。真ん中の値は {mid:.1f}。{tail}"]


def result_name(n: int) -> str:
    return f"比較明合成（{n} 枚）"
