#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ダウンロードしたファイルのSHA256ハッシュ値を、公式の値と比べる。

使い方:
    python3 verify_sha256.py <ファイル> <公式ページに書かれたSHA256の値>

- 標準ライブラリだけで動きます（追加のインストールは不要）。
- ネットにはつながりません。公式の値は、自分で gimp.org のダウンロードページから写してください。
- 大きなファイルでもメモリを食わないよう、少しずつ読みます。
"""
import hashlib
import hmac
import string
import sys
from pathlib import Path

CHUNK = 1024 * 1024  # 1MBずつ読む


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def normalize(expected: str) -> str:
    value = expected.strip().lower()
    if len(value) != 64 or any(c not in string.hexdigits for c in value):
        raise ValueError("SHA256の値は、0〜9とa〜fの64文字です。写し間違いがないか確かめてください。")
    return value


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = Path(argv[0])
    if not path.is_file():
        print(f"ファイルが見つかりません: {path}")
        return 2
    try:
        expected = normalize(argv[1])
    except ValueError as e:
        print(e)
        return 2
    actual = sha256_of(path)
    print(f"計算した値: {actual}")
    print(f"公式の値　: {expected}")
    # 比較は compare_digest で行う（文字を1つずつ比べて途中で止まらない方法）
    if hmac.compare_digest(actual, expected):
        print("一致しました。インストールに進んでかまいません。")
        return 0
    print("一致しません。このファイルは開かずに削除し、公式ページからもう一度ダウンロードしてください。")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
