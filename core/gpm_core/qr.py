# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""QRコードの模様を作る（core.platform）。標準ライブラリだけで動く。

ステップ2-7（QRコード）で使う。「QRコード」は株式会社デンソーウェーブの登録商標。

- JIS X 0510／ISO/IEC 18004 の決まりにそって、バイトモード（UTF-8）の文字を、型番 1〜10 の模様にする
- 誤り訂正のレベル L・M・Q・H。入る中で、いちばん小さい型番を選ぶ
- 外部ライブラリ（segno・qrcode）は使わない（T02）。開発のときだけ、segno の模様と同じになるかを確かめる
- 色は「暗いところが明るいところより暗い」「コントラスト比が目安以上」のときだけ受け付ける
- ロゴを真ん中に置くときは、レベル H にし、ロゴの大きさに上限をつける
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .annotate import contrast, luminance
from .text import TextError, check_color, check_user_text

LEVELS = ("L", "M", "Q", "H")
LEVEL_NAMES = {"L": "L（約7%）", "M": "M（約15%）", "Q": "Q（約25%）", "H": "H（約30%）"}
MAX_VERSION = 10
QUIET = 4                       # まわりの余白（モジュール 4 つ分。決まりで必要）
MIN_CONTRAST = 4.5              # 目安（WCAG の AA と同じ数字）
LOGO_MIN, LOGO_MAX = 5, 25      # ロゴの一辺は、模様の幅の 5〜25%（30% では読めない例があった）
MAX_TEXT = 500
BAD_SCHEMES = ("javascript:", "data:", "vbscript:", "file:")

_FORMAT_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}
# 型番ごと・レベルごとの (1ブロックの誤り訂正の数, [(ブロックの数, 1ブロックのデータの数), ...])
_BLOCKS = {
    1: {"L": (7, [(1, 19)]), "M": (10, [(1, 16)]), "Q": (13, [(1, 13)]), "H": (17, [(1, 9)])},
    2: {"L": (10, [(1, 34)]), "M": (16, [(1, 28)]), "Q": (22, [(1, 22)]), "H": (28, [(1, 16)])},
    3: {"L": (15, [(1, 55)]), "M": (26, [(1, 44)]), "Q": (18, [(2, 17)]), "H": (22, [(2, 13)])},
    4: {"L": (20, [(1, 80)]), "M": (18, [(2, 32)]), "Q": (26, [(2, 24)]), "H": (16, [(4, 9)])},
    5: {"L": (26, [(1, 108)]), "M": (24, [(2, 43)]), "Q": (18, [(2, 15), (2, 16)]), "H": (22, [(2, 11), (2, 12)])},
    6: {"L": (18, [(2, 68)]), "M": (16, [(4, 27)]), "Q": (24, [(4, 19)]), "H": (28, [(4, 15)])},
    7: {"L": (20, [(2, 78)]), "M": (18, [(4, 31)]), "Q": (18, [(2, 14), (4, 15)]), "H": (26, [(4, 13), (1, 14)])},
    8: {"L": (24, [(2, 97)]), "M": (22, [(2, 38), (2, 39)]), "Q": (22, [(4, 18), (2, 19)]), "H": (26, [(4, 14), (2, 15)])},
    9: {"L": (30, [(2, 116)]), "M": (22, [(3, 36), (2, 37)]), "Q": (20, [(4, 16), (4, 17)]), "H": (24, [(4, 12), (4, 13)])},
    10: {"L": (18, [(2, 68), (2, 69)]), "M": (26, [(4, 43), (1, 44)]), "Q": (24, [(6, 19), (2, 20)]), "H": (28, [(6, 15), (2, 16)])},
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
          7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}

QRError = TextError

# ---- GF(256) と Reed-Solomon ----
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gmul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(n: int) -> List[int]:
    g = [1]
    for i in range(n):                       # (x - α^i) をかけていく
        ng = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            ng[j] ^= c
            ng[j + 1] ^= _gmul(c, _EXP[i])
        g = ng
    return g


def rs_remainder(data: Sequence[int], n: int) -> List[int]:
    """data の誤り訂正の符号（n 個）。"""
    g = _rs_generator(n)
    rem = [0] * n
    for b in data:
        f = b ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(n):
            rem[j] ^= _gmul(g[j + 1], f)
    return rem


# ---- 文字を入れる ----
def data_capacity(version: int, level: str) -> int:
    """データの数（バイト）。"""
    return sum(n * k for n, k in _BLOCKS[version][level][1])


def byte_capacity(version: int, level: str) -> int:
    """バイトモードで入る文字のバイト数。"""
    count_bits = 8 if version <= 9 else 16
    return (data_capacity(version, level) * 8 - 4 - count_bits) // 8


def check_text(s) -> str:
    """入れる文字。空・制御文字・危ない種類の URL を断る。"""
    s = check_user_text("QRコードに入れる文字", s, MAX_TEXT)
    low = s.strip().lower()
    for scheme in BAD_SCHEMES:
        if low.startswith(scheme):
            raise QRError(f"「{scheme}」で始まる文字は入れません（読み取った人の端末で動くおそれがあるため）")
    return s


def choose_version(nbytes: int, level: str) -> int:
    for v in range(1, MAX_VERSION + 1):
        if nbytes <= byte_capacity(v, level):
            return v
    raise QRError(f"長すぎます（{nbytes} バイト。レベル {level} では {byte_capacity(MAX_VERSION, level)} バイトまで）")


def _codewords(data: bytes, version: int, level: str) -> List[int]:
    bits: List[int] = []

    def put(value: int, n: int):
        bits.extend((value >> (n - 1 - i)) & 1 for i in range(n))

    put(0b0100, 4)                                   # バイトモード
    put(len(data), 8 if version <= 9 else 16)
    for b in data:
        put(b, 8)
    cap = data_capacity(version, level) * 8
    put(0, min(4, cap - len(bits)))                  # 終わりの印
    put(0, (-len(bits)) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    ec_n, groups = _BLOCKS[version][level]
    blocks, pos = [], 0
    for count, k in groups:
        for _ in range(count):
            blocks.append(words[pos:pos + k])
            pos += k
    ecs = [rs_remainder(b, ec_n) for b in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):     # ブロックを交互に並べる
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ec_n):
        out += [e[i] for e in ecs]
    return out


# ---- 模様 ----
def _format_bits(level: str, mask: int) -> int:
    data = (_FORMAT_BITS[level] << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | (rem & 0x3FF)) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | (rem & 0xFFF)


def _mask_on(mask: int, x: int, y: int) -> bool:
    return [
        (x + y) % 2 == 0, y % 2 == 0, x % 3 == 0, (x + y) % 3 == 0,
        (y // 2 + x // 3) % 2 == 0, (x * y) % 2 + (x * y) % 3 == 0,
        ((x * y) % 2 + (x * y) % 3) % 2 == 0, ((x + y) % 2 + (x * y) % 3) % 2 == 0,
    ][mask]


class _Grid:
    def __init__(self, version: int):
        self.v = version
        self.n = 17 + 4 * version
        self.m = [[False] * self.n for _ in range(self.n)]
        self.fn = [[False] * self.n for _ in range(self.n)]

    def put(self, x, y, dark):
        self.m[y][x] = dark
        self.fn[y][x] = True

    def functions(self):
        n = self.n
        for i in range(n):                               # タイミングパターン
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):  # 位置検出パターン（と分離帯）
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        d = max(abs(dx), abs(dy))
                        self.put(x, y, d not in (2, 4))
        al = _ALIGN[self.v]
        for ay in al:                                     # 位置合わせパターン
            for ax in al:
                if (ax, ay) in ((6, 6), (6, al[-1]), (al[-1], 6)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0, "L")                               # 場所の予約（あとで書き直す）
        if self.v >= 7:
            bits = _version_bits(self.v)
            for i in range(18):
                b = (bits >> i) & 1 == 1
                a, c = n - 11 + i % 3, i // 3
                self.put(a, c, b)
                self.put(c, a, b)

    def format(self, mask, level):
        n, bits = self.n, _format_bits(level, mask)
        bit = [(bits >> i) & 1 == 1 for i in range(15)]
        for i in range(6):
            self.put(8, i, bit[i])
        self.put(8, 7, bit[6])
        self.put(8, 8, bit[7])
        self.put(7, 8, bit[8])
        for i in range(9, 15):
            self.put(14 - i, 8, bit[i])
        for i in range(8):
            self.put(n - 1 - i, 8, bit[i])
        for i in range(8, 15):
            self.put(8, n - 15 + i, bit[i])
        self.put(8, n - 8, True)                          # いつも暗いモジュール

    def place(self, words):
        n, i, total = self.n, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    up = ((right + 1) & 2) == 0
                    y = n - 1 - vert if up else vert
                    if not self.fn[y][x] and i < total:
                        self.m[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def apply_mask(self, mask):
        for y in range(self.n):
            for x in range(self.n):
                if not self.fn[y][x] and _mask_on(mask, x, y):
                    self.m[y][x] = not self.m[y][x]


def penalty(m: List[List[bool]]) -> int:
    """マスクを選ぶための点（小さいほどよい）。"""
    n = len(m)
    score = 0
    lines = [row for row in m] + [[m[y][x] for y in range(n)] for x in range(n)]
    pat = [True, False, True, True, True, False, True]
    for line in lines:
        run, prev = 0, None
        for c in line:
            if c == prev:
                run += 1
            else:
                if run >= 5:
                    score += 3 + run - 5
                run, prev = 1, c
        if run >= 5:
            score += 3 + run - 5
        for i in range(n - 6):
            if line[i:i + 7] == pat:
                before = line[max(0, i - 4):i]
                after = line[i + 7:i + 11]
                if (len(before) == 4 and not any(before)) or (len(after) == 4 and not any(after)):
                    score += 40
    for y in range(n - 1):
        for x in range(n - 1):
            c = m[y][x]
            if c == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(sum(row) for row in m)
    score += (abs(dark * 100 // (n * n) - 50) // 5) * 10
    return score


@dataclass
class QR:
    text: str
    level: str
    version: int
    mask: int
    modules: List[List[bool]]     # True が暗いところ。余白は入っていない

    @property
    def size(self) -> int:
        return len(self.modules)


def encode(text: str, level: str = "M", mask: Optional[int] = None) -> QR:
    """文字を QR コードの模様にする。mask を決めないときは、点がいちばん小さいものを選ぶ。"""
    text = check_text(text)
    if level not in LEVELS:
        raise QRError("誤り訂正のレベルは L・M・Q・H のどれかです")
    data = text.encode("utf-8")
    version = choose_version(len(data), level)
    words = _codewords(data, version, level)
    best = None
    for k in (range(8) if mask is None else [mask]):
        g = _Grid(version)
        g.functions()
        g.place(words)
        g.apply_mask(k)
        g.format(k, level)
        p = penalty(g.m)
        if best is None or p < best[0]:
            best = (p, k, [row[:] for row in g.m])
    return QR(text, level, version, best[1], best[2])


# ---- 色・大きさ・ロゴ ----
def hex_rgb(s: str) -> Tuple[int, int, int]:
    s = check_color(s)
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def check_colors(dark: str, light: str) -> float:
    """暗いところと明るいところの色を確かめて、コントラスト比を返す。"""
    d, l = hex_rgb(dark), hex_rgb(light)
    if luminance(d) >= luminance(l):
        raise QRError("模様の色は、背景の色より暗くしてください（明暗が逆だと読めない読み取りアプリがあります）")
    c = contrast(d, l)
    if c < MIN_CONTRAST:
        raise QRError(f"模様と背景の色の差が小さすぎます（コントラスト比 {c:.1f}。{MIN_CONTRAST} 以上にしてください）")
    return c


def check_module_px(px) -> int:
    if isinstance(px, bool) or not isinstance(px, int) or not 1 <= px <= 40:
        raise QRError("1 モジュールの大きさは 1〜40px です")
    return px


def check_logo_pct(pct) -> int:
    if isinstance(pct, bool) or not isinstance(pct, int) or not LOGO_MIN <= pct <= LOGO_MAX:
        raise QRError(f"ロゴの大きさは、模様の幅の {LOGO_MIN}〜{LOGO_MAX}% です")
    return pct


def side_px(qr: QR, module_px: int) -> int:
    """余白を入れた一辺（px）。"""
    return (qr.size + 2 * QUIET) * module_px


def logo_box(qr: QR, pct: int) -> Tuple[int, int]:
    """ロゴの下に敷く四角の (左上のモジュール, 一辺のモジュール数)。余白を除いた模様の座標。
    真ん中に置き、ロゴより 1 モジュールずつ大きくする。"""
    pct = check_logo_pct(pct)
    k = max(1, round(qr.size * pct / 100))
    k += 2                                   # まわりに 1 モジュールずつ
    if (qr.size - k) % 2:
        k += 1
    return (qr.size - k) // 2, k


def rgba_bytes(qr: QR, module_px: int, dark: str, light: str) -> bytes:
    """余白つきの模様を R'G'B'A u8 の並びにする（1 モジュール = module_px の正方形）。"""
    module_px = check_module_px(module_px)
    d = bytes(hex_rgb(dark)) + b"\xff"
    l = bytes(hex_rgb(light)) + b"\xff"
    n = qr.size + 2 * QUIET
    rows = []
    for y in range(n):
        my = y - QUIET
        line = b"".join(
            (d if 0 <= my < qr.size and 0 <= x - QUIET < qr.size and qr.modules[my][x - QUIET] else l) * module_px
            for x in range(n))
        rows.append(line * module_px)
    return b"".join(rows)


def describe(qr: QR) -> str:
    return f"型番 {qr.version}（{qr.size}x{qr.size} モジュール）・誤り訂正 {LEVEL_NAMES[qr.level]}"
