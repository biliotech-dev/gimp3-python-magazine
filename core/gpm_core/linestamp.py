# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""LINE スタンプの規格での書き出し（core.export・core.layout の続き、ステップ3-55）。標準ライブラリだけで動く。

値は LINE Creators Market の制作ガイドライン（スタンプ）の表から取った（2026-11-19 に確認）。
- スタンプ画像：最大 370×320px・8/16/24/32/40 個・1 個 1MB 以下
- メイン画像：240×240px・タブ画像：96×74px・どちらも 1MB 以下
- PNG・大きさは偶数・72dpi 以上・RGB・背景は透過・ZIP は 60MB 以下
- 外枠と絵のあいだに 10px ぐらいの余白
ZIP の中の名前（main.png・tab.png・01.png〜）は、ガイドラインのページには書かれていない。
GIMP は使わない。
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
COUNTS = (8, 16, 24, 32, 40)
STICKER_MAX = (370, 320)
MAIN = (240, 240)
TAB = (96, 74)
FILE_MAX = 1024 * 1024            # 1MB（1 個あたり。1MB を 1024×1024 バイトとみなした）
ZIP_MAX = 60 * 1024 * 1024        # 60MB
MARGIN = (0, 30, 10)              # スタンプとメインの余白（px）。ガイドラインは「10px ぐらい」
TAB_MARGIN = 4                    # タブの余白（px）。ガイドラインに値はない。私が決めた値
ALPHA_SEEN = 1                    # これより不透明な画素を「絵」とみなす


class StampError(ValueError):
    pass


@dataclass(frozen=True)
class Fit:
    sw: int          # 絵を縮めたあとの大きさ
    sh: int
    W: int           # 画像の大きさ
    H: int
    ox: int          # 絵を置く位置
    oy: int
    scale: float


def alpha_bbox(px: bytes, w: int, h: int) -> Optional[Tuple[int, int, int, int]]:
    """RGBA の画素で、アルファが ALPHA_SEEN 以上の所を囲む四角（x, y, 幅, 高さ）。"""
    if len(px) != w * h * 4:
        raise StampError("画素の数が合いません")
    a = px[3::4]
    ys = [y for y in range(h) if a[y * w:(y + 1) * w].strip(b"\0")]
    if not ys:
        return None
    x0, x1 = w, 0
    for y in ys:
        row = a[y * w:(y + 1) * w]
        l = len(row) - len(row.lstrip(b"\0"))
        r = len(row.rstrip(b"\0"))
        x0, x1 = min(x0, l), max(x1, r)
    return x0, ys[0], x1 - x0, ys[-1] - ys[0] + 1


def opaque_share(px: bytes) -> float:
    """まったく透明でない画素の割合（背景が透過かを見る）。"""
    a = px[3::4]
    return 1 - a.count(b"\0") / len(a) if a else 0.0


def has_background(px: bytes, w: int, h: int) -> bool:
    """四すみの画素がどれも不透明なら True（白などの背景が残っている）。"""
    a = px[3::4]
    return all(a[i] == 255 for i in (0, w - 1, (h - 1) * w, h * w - 1))


def fit(cw: int, ch: int, box: Tuple[int, int], margin: int, fixed: bool) -> Fit:
    """絵（cw×ch）を、余白を残して box に入れる。大きくはしない（ぼやけるので）。

    fixed=True：画像の大きさは box のまま（メイン・タブ）。
    fixed=False：画像の大きさは、絵＋余白を偶数にしたもの（box が最大。スタンプ）。
    """
    bw, bh = box[0] - 2 * margin, box[1] - 2 * margin
    if bw < 2 or bh < 2:
        raise StampError("余白が大きすぎます")
    s = min(bw / cw, bh / ch, 1.0)
    sw, sh = max(1, min(bw, round(cw * s))), max(1, min(bh, round(ch * s)))
    if fixed:
        W, H = box
    else:
        W, H = sw + 2 * margin, sh + 2 * margin
        W, H = W + W % 2, H + H % 2                 # 偶数に（box は偶数なので、はみ出さない）
    return Fit(sw, sh, W, H, (W - sw) // 2, (H - sh) // 2, s)


def naive_fit(cw: int, ch: int, box: Tuple[int, int]) -> Tuple[int, int]:
    """失敗の見本：縦横の比を保って、box いっぱいに縮めただけ（余白なし・奇数のまま）。"""
    s = min(box[0] / cw, box[1] / ch)
    return round(cw * s), round(ch * s)


def check_count(n_layers: int, count: int) -> None:
    if count not in COUNTS:
        raise StampError(f"スタンプの個数は {'・'.join(map(str, COUNTS))} のどれかです（いまは {count}）")
    if n_layers != count:
        raise StampError(f"見えているレイヤーが {n_layers} 枚です。スタンプの個数（{count}）と同じにしてください")


def pick(n: int, which: int, label: str) -> int:
    if isinstance(which, bool) or not isinstance(which, int) or not 1 <= which <= n:
        raise StampError(f"{label}にするスタンプの番号は 1〜{n} です（いまは {which}）")
    return which - 1


def names(count: int) -> List[str]:
    return ["main.png", "tab.png"] + [f"{i:02d}.png" for i in range(1, count + 1)]


def check_files(files: Dict[str, bytes]) -> List[str]:
    """書き出した PNG の容量を確かめる。1MB を超えるものがあれば断る。"""
    big = [f"{k}（{len(v):,} バイト）" for k, v in files.items() if len(v) > FILE_MAX]
    if big:
        raise StampError("1MB を超える画像があります：" + "・".join(big))
    return [f"いちばん大きい画像：{max(files, key=lambda k: len(files[k]))}（{max(map(len, files.values())):,} バイト。1MB まで）"]


def make_zip(files: Dict[str, bytes], count: int) -> bytes:
    """決まった名前だけを、フォルダなしで ZIP にする。"""
    want = names(count)
    if sorted(files) != sorted(want):
        raise StampError("ZIP に入れる画像の名前がそろっていません")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in want:
            info = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[n])
    data = buf.getvalue()
    if len(data) > ZIP_MAX:
        raise StampError(f"ZIP が 60MB を超えます（{len(data):,} バイト）")
    return data


def describe(count: int, fits: Sequence[Fit], labels: Sequence[str], main: int, tab: int, margin: int) -> List[str]:
    out = [f"スタンプ {count} 個・余白 {margin}px・メインは {main + 1} 番・タブは {tab + 1} 番"]
    for i, (f, lab) in enumerate(zip(fits, labels), 1):
        out.append(f"{i:02d}.png：{f.W}×{f.H}（絵 {f.sw}×{f.sh}・{lab}）")
    return out
