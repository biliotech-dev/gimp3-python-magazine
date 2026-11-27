# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""テスト用の CMYK の ICC プロファイルを、その場で作る（ダウンロードしない・repo に .icc を入れない）。

わざと「墨に置きかえない」単純な分版にしてある：C = 1 - R'、M = 1 - G'、Y = 1 - B'、K = 1 - max(R', G', B')。
真っ黒は 100+100+100+100 = 400% になる。総インキ量が 300% を超える場面を、自動テストで通すためだけのもの。
印刷に使うプロファイルではない。ICC v2 の lut16（mft2）で、PCS は Lab。
"""
import struct

D50 = (0.9642, 1.0, 0.8249)
# sRGB（線形）→ XYZ（D50、Bradford で合わせた値）
M = ((0.4360747, 0.3850649, 0.1430804), (0.2225045, 0.7168786, 0.0606169), (0.0139322, 0.0971045, 0.7141733))
MI = ((3.1338561, -1.6168667, -0.4906146), (-0.9787684, 1.9161415, 0.0334540), (0.0719453, -0.2289914, 1.4052427))


def _s15(v):
    return struct.pack(">i", int(round(v * 65536)))


def _enc(v):
    v = min(max(v, 0.0), 1.0)
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def _dec(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _f(t):
    return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116


def _fi(t):
    return t ** 3 if t ** 3 > 216 / 24389 else (116 * t - 16) / (24389 / 27)


def _lab_to_rgb(L, a, b):
    fy = (L + 16) / 116
    xyz = (_fi(fy + a / 500) * D50[0], _fi(fy) * D50[1], _fi(fy - b / 200) * D50[2])
    return [_enc(sum(MI[i][j] * xyz[j] for j in range(3))) for i in range(3)]


def _rgb_to_lab(rgb):
    lin = [_dec(c) for c in rgb]
    x, y, z = (sum(M[i][j] * lin[j] for j in range(3)) / D50[i] for i in range(3))
    return 116 * _f(y) - 16, 500 * (_f(x) - _f(y)), 200 * (_f(y) - _f(z))


def _lab16(L, a, b):
    q = lambda v, lo, hi: int(round(min(max(v, lo), hi)))
    return (q(L / 100 * 65280, 0, 65280), q((a + 128) * 256, 0, 65535), q((b + 128) * 256, 0, 65535))


def _mft2(inp, out, grid, func):
    body = b"mft2" + bytes(4) + bytes([inp, out, grid, 0])
    body += b"".join(_s15(1.0 if i == j else 0.0) for i in range(3) for j in range(3))
    body += struct.pack(">HH", 2, 2)
    body += struct.pack(">HH", 0, 65535) * inp
    pts = []
    def walk(prefix):
        if len(prefix) == inp:
            pts.append(func([p / (grid - 1) for p in prefix]))
            return
        for k in range(grid):
            walk(prefix + [k])
    walk([])
    body += b"".join(struct.pack(f">{out}H", *p) for p in pts)
    body += struct.pack(">HH", 0, 65535) * out
    return body


def _b2a(v):                                   # Lab（0〜1 に直した値）→ CMYK
    L, a, b = v[0] * 65535 / 65280 * 100, v[1] * 65535 / 256 - 128, v[2] * 65535 / 256 - 128
    r, g, bb = _lab_to_rgb(L, a, b)
    cmyk = (1 - r, 1 - g, 1 - bb, 1 - max(r, g, bb))
    return tuple(int(round(min(max(c, 0), 1) * 65535)) for c in cmyk)


def _a2b(v):                                   # CMYK → Lab
    c, m, y, k = v
    rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return _lab16(*_rgb_to_lab(rgb))


def _desc(text):
    t = text.encode("ascii") + b"\0"
    return b"desc" + bytes(4) + struct.pack(">I", len(t)) + t + bytes(4) + bytes(4) + bytes(2) + bytes(1) + bytes(67)


def _text(text):
    return b"text" + bytes(4) + text.encode("ascii") + b"\0"


def _xyz(x, y, z):
    return b"XYZ " + bytes(4) + _s15(x) + _s15(y) + _s15(z)


def build(label="GPM test CMYK (no black replacement, 400%)") -> bytes:
    tags = [(b"desc", _desc(label)), (b"cprt", _text("No copyright, test data only")),
            (b"wtpt", _xyz(*D50)), (b"A2B0", _mft2(4, 3, 9, _a2b)), (b"B2A0", _mft2(3, 4, 17, _b2a))]
    table_len = 4 + 12 * len(tags)
    offset = 128 + table_len
    entries, blobs = b"", b""
    for sig, data in tags:
        while (offset + len(blobs)) % 4:
            blobs += b"\0"
        entries += sig + struct.pack(">II", offset + len(blobs), len(data))
        blobs += data
    while len(blobs) % 4:
        blobs += b"\0"
    size = 128 + table_len + len(blobs)
    head = struct.pack(">I", size) + b"lcms" + struct.pack(">I", 0x02100000) + b"prtrCMYKLab "
    head += struct.pack(">6H", 2026, 11, 18, 0, 0, 0) + b"acsp" + b"APPL" + bytes(4) + bytes(4) + bytes(4) + bytes(8)
    head += struct.pack(">I", 0) + _s15(D50[0]) + _s15(D50[1]) + _s15(D50[2]) + b"lcms" + bytes(16) + bytes(28)
    assert len(head) == 128
    return head + struct.pack(">I", len(tags)) + entries + blobs


def write(path) -> str:
    data = build()
    with open(path, "wb") as f:
        f.write(data)
    return str(path)
