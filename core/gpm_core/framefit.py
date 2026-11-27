# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-24：フレーム（枠）に画像をはめるときの、大きさと位置の計算（GIMP なしで動く部分）。

- 「うめる」（cover）：枠にすき間ができないように、はみ出す分は枠の形で隠す。ふつうはこちら
- 「おさめる」（contain）：画像の全部が見えるように、枠の中に収める。すき間ができる
- 縦横の比は変えない。1 倍より大きくする（引きのばす）ときは、そのことを知らせる
- はめる画像の縦横は、GIMP が読みこむ前に、ファイルの先頭（見出し）だけを読んで確かめる（check_source。圧縮爆弾の対策）
"""
from __future__ import annotations

import math
import struct
from typing import Tuple

from . import imageinfo

MODES = ("cover", "contain")
LABELS = {"cover": "うめる", "contain": "おさめる"}
MIN_SIDE, MAX_SIDE = 4, 30000
MAX_PIXELS = 100_000_000          # はめたあとの画像の画素数
MAX_SOURCE_PIXELS = 100_000_000   # はめる画像の画素数（コマ・ページは合計）。読みこむ前に見出しで確かめる
# はめる画像を GIMP が読んだときの画素のデータの目安（画素数 × チャンネル数 × 1 チャンネルのバイト数）の上限。
# 512MiB にすると、8 ビット RGBA の 1 億画素（400MB）は通り、16 ビット RGBA（800MB）や 16 ビット RGB（600MB）の 1 億画素は断る。
# 16 ビット RGBA なら約 6,700 万画素（8192×8192）まで。GIMP は読むときに、このほかにも作業用のメモリを使う
MAX_SOURCE_BYTES = 512 * 1024 * 1024
MAX_FILE_BYTES = 200 * 1024 * 1024


class FrameError(ValueError):
    pass


def check_side(where: str, w: int, h: int) -> Tuple[int, int]:
    if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
        raise FrameError(f"{where}は、1 辺 {MIN_SIDE}〜{MAX_SIDE} 画素にしてください（いまは {w}×{h}）")
    return w, h


def check_source(path) -> "imageinfo.FrameInfo":
    """GIMP が読みこむ前に、ファイルの見出しだけで縦横を確かめる。分からない・大きすぎるときは FrameError。"""
    try:
        fi = imageinfo.read_frames(path)
        lay = imageinfo.read_layout(path)
        need = imageinfo.estimate_bytes(path, fi)            # TIFF はページごとに数えて足す。読めないページがあれば止める
    except struct.error:                                    # 見出しの途中でファイルが終わった
        raise FrameError("画像として読めませんでした（ファイルが途中で切れています）。GIMP で開く前に止めました") from None
    except (imageinfo.UnknownImageError, OSError, ValueError) as e:
        raise FrameError(f"画像として読めませんでした（{e}）。GIMP で開く前に止めました") from None
    if fi.pixels > MAX_SOURCE_PIXELS:
        many = f"・{fi.frames} {'ページ' if fi.format == 'tiff' else 'コマ'}" if fi.frames > 1 else ""
        raise FrameError(f"はめる画像が大きすぎます（{fi.width}×{fi.height}{many}、{fi.pixels:,} 画素。"
                         f"{MAX_SOURCE_PIXELS:,} 画素まで）。GIMP で開く前に断りました")
    if need > MAX_SOURCE_BYTES:
        many = f"・{fi.frames} {'ページ' if fi.format == 'tiff' else 'コマ'}" if fi.frames > 1 else ""
        how = "ページごとに数えて" if fi.format == "tiff" and fi.frames > 1 else f"{lay.label()} で"
        raise FrameError(f"はめる画像が大きすぎます（{fi.width}×{fi.height}{many}、{how}約 {need / 1e6:,.0f}MB。"
                         f"{MAX_SOURCE_BYTES // 2**20}MiB まで）。GIMP で開く前に断りました")
    check_side("はめる画像", fi.width, fi.height)
    return fi


def fit(src_w: int, src_h: int, box_w: int, box_h: int, mode: str = "cover"):
    """（はめたあとの幅, 高さ, 枠の左上からのずれ x, y, 倍率）を返す。真ん中に合わせる。"""
    check_side("はめる画像", src_w, src_h)
    check_side("枠", box_w, box_h)
    if mode not in MODES:
        raise FrameError(f"はめ方は {'・'.join(MODES)} のどちらかです")
    sx, sy = box_w / src_w, box_h / src_h
    s = max(sx, sy) if mode == "cover" else min(sx, sy)
    w, h = max(1, round(src_w * s)), max(1, round(src_h * s))
    if mode == "cover":                                  # 丸めで 1 画素足りなくならないように
        w, h = max(w, box_w), max(h, box_h)
    if w * h > MAX_PIXELS:
        raise FrameError(f"はめたあとの画像が大きすぎます（{w}×{h}。1 億画素まで）")
    return w, h, (box_w - w) // 2, (box_h - h) // 2, s


def gap(w: int, h: int, box_w: int, box_h: int) -> Tuple[int, int]:
    """枠の中のすき間（横の合計, 縦の合計）。"""
    return max(0, box_w - w), max(0, box_h - h)


def upscale_note(scale: float):
    if scale > 1.0 + 1e-9:
        return f"元の画像を {scale:.2f} 倍に引きのばしました。ぼやけて見えるときは、大きい画像を使ってください"
    return None


def describe(name: str, mode: str, src: Tuple[int, int], size: Tuple[int, int], box: Tuple[int, int]) -> str:
    return (f"「{name}」（{src[0]}×{src[1]}）を、枠 {box[0]}×{box[1]} に「{LABELS[mode]}」ではめました"
            f"（{size[0]}×{size[1]}）")
