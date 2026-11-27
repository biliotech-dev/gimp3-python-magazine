# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""小さな PNG の読み書き（core.pngio）。GIMP の外で、マスクを確かめたり作ったりするため。

- 読めるのは 8 ビット・インターレースなしの、グレー（0）・RGB（2）・グレー+α（4）・RGBA（6）だけ
- 大きさ（IHDR）を先に確かめ、展開する前に断る。展開も、要る大きさまでしか広げない（PNG 爆弾の対策、T10）
- 標準ライブラリ（zlib・struct）だけ。ネットにはつながない
"""
from __future__ import annotations

import struct
import zlib
from typing import List, Sequence, Tuple

SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}
MAX_PIXELS = 4_200_000            # 2048×2048 ほど。AI に渡す大きさ（長い辺 1024）より十分大きい


class PngError(ValueError):
    pass


def _chunks(data: bytes):
    if not data.startswith(SIGNATURE):
        raise PngError("PNG ではありません")
    pos = len(SIGNATURE)
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if len(body) != n or zlib.crc32(kind + body) != struct.unpack(">I", data[pos + 8 + n:pos + 12 + n] or b"\0\0\0\0")[0]:
            raise PngError("PNG が壊れています")
        yield kind, body
        if kind == b"IEND":
            return
        pos += 12 + n
    raise PngError("PNG が途中で切れています")


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def read(data: bytes, max_pixels: int = MAX_PIXELS) -> Tuple[int, int, int, List[bytes]]:
    """PNG を読み、（幅, 高さ, チャンネル数, 1 行ずつのバイト）を返す。"""
    it = _chunks(data)
    kind, head = next(it)
    if kind != b"IHDR" or len(head) != 13:
        raise PngError("PNG の最初に大きさ（IHDR）がありません")
    w, h, depth, color, _comp, _filt, interlace = struct.unpack(">IIBBBBB", head)
    if not w or not h or w * h > max_pixels:
        raise PngError(f"大きすぎるか、大きさが 0 です（{w}×{h}）。展開する前に止めました")
    if depth != 8 or color not in CHANNELS or interlace:
        raise PngError("8 ビット・インターレースなしの、グレーか RGB の PNG だけ読めます")
    ch = CHANNELS[color]
    stride = w * ch
    need = (stride + 1) * h
    z = zlib.decompressobj()
    raw = bytearray()
    for kind, body in it:
        if kind == b"IDAT":
            raw += z.decompress(z.unconsumed_tail + body, need + 1 - len(raw))
            if len(raw) > need:
                raise PngError("中身が大きさより多い PNG です")
    if len(raw) != need:
        raise PngError("中身が足りない PNG です")
    rows, prev = [], bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - ch] if i >= ch else 0
            b = prev[i]
            c = prev[i - ch] if i >= ch else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 255
            elif f != 0:
                raise PngError("知らないフィルターの PNG です")
        rows.append(bytes(line))
        prev = line
    return w, h, ch, rows


def to_rgba(w: int, ch: int, rows: Sequence[bytes]) -> List[List[Tuple[int, int, int, int]]]:
    """1 行ずつのバイトを、(R, G, B, A) の並びにする。"""
    out = []
    for r in rows:
        if ch == 4:
            out.append([tuple(r[i:i + 4]) for i in range(0, w * 4, 4)])
        elif ch == 3:
            out.append([(r[i], r[i + 1], r[i + 2], 255) for i in range(0, w * 3, 3)])
        elif ch == 2:
            out.append([(r[i], r[i], r[i], r[i + 1]) for i in range(0, w * 2, 2)])
        else:
            out.append([(v, v, v, 255) for v in r])
    return out


def write(w: int, h: int, ch: int, rows: Sequence[bytes]) -> bytes:
    """フィルターなしの PNG を作る（ch：1 グレー、2 グレー+α、3 RGB、4 RGBA）。"""
    color = {1: 0, 2: 4, 3: 2, 4: 6}[ch]
    if len(rows) != h or any(len(r) != w * ch for r in rows):
        raise PngError("行の数か長さが、大きさと合いません")
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    return (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
