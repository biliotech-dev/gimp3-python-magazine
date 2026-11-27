# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""スマートオブジェクト風の差し替え（core.mockup）。ステップ3-14。

- モックアップの画像にある「リンクレイヤー」（GIMP 3.2 の Gimp.LinkLayer）の中身を、
  フォルダの中のデザインの画像に 1 枚ずつ差し替えて、1 枚ずつ書き出す
- 差し替えると、リンクレイヤーにかけた遠近の変形が消える（GIMP 3.2.8 で、220×150 に変形したものが 400×400 に戻った）。
  なので、差し替えるたびに、パスで打った 4 点（なければ、レイヤーのいまの四角）に合わせて変形し直す
- GIMP は、画像ではないファイルや、ないファイルにリンクしても、レイヤーの絵を前のまま残す。
  差し替える前に、ファイルの先頭を読んで画像かどうかと大きさを確かめ、差し替えたあとにも大きさを確かめる
- リンクは PNG・JPEG・WebP だけ（SVG などの、ほかのファイルを読みこめる形式は使わない）。リンク（シンボリックリンク）は使わない
- この部品は GIMP なしで動く。どのファイルを、どの名前で、どこに書くかを決めるだけ
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Tuple

from .imageinfo import ImageInfo, read_image_info
from .safety import check_image_size, safe_filename

ALLOWED = ("png", "jpeg", "webp")
MAX_FILES = 100                       # 1 回に差し替える枚数
MAX_BYTES = 50 * 1024 * 1024          # 1 枚のファイルの大きさ
MAX_PIXELS = 25_000_000               # 1 枚のデザインの画素（5000×5000）
Point = Tuple[float, float]


class MockupError(ValueError):
    pass


def check_folders(src, dst) -> Tuple[Path, Path]:
    """デザインのフォルダと書き出すフォルダを確かめる。同じフォルダや、片方がもう片方の中にあるのは断る。"""
    if src is None or dst is None:
        raise MockupError("デザインのフォルダと、書き出すフォルダを選んでください")
    src, dst = Path(src), Path(dst)
    for p, what in ((src, "デザインのフォルダ"), (dst, "書き出すフォルダ")):
        if p.is_symlink() or not p.is_dir():
            raise MockupError(f"{what}がありません（リンクは使えません）")
    s, d = src.resolve(), dst.resolve()
    if s == d or s in d.parents or d in s.parents:
        raise MockupError("書き出すフォルダは、デザインのフォルダの外にしてください（書き出した画像を、次にデザインとして読まないように）")
    return s, d


UNSURE = "?"                    # 動くかどうか確かめきれない
MAX_CHUNKS = 10000              # 先頭から見るチャンクの数


def animation(path) -> str:
    """動く画像なら、その形式の名前（"PNG"・"WebP"）を返す。動かなければ ""。
    確かめきれないとき（チャンクの数の上限に届いた・絵のデータの前で切れている）は UNSURE を返す（断る側に倒す）。

    - PNG：IDAT より前に acTL のチャンクがあれば、動く PNG（APNG）
    - WebP：VP8X のアニメーションの印（0x02）か、ANIM・ANMF のチャンクがあれば、動く WebP
    GIMP 3.2.8 は、動く画像をリンクすると全部のコマを読む（2KB の WebP で約 390MB ふえた。審査での実測）ので、読む前に断る。
    """
    with open(path, "rb") as f:
        head = f.read(12)
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            f.seek(8)
            for _ in range(MAX_CHUNKS):
                h = f.read(8)
                if len(h) < 8:
                    return UNSURE                    # IDAT の前で切れている
                n, kind = int.from_bytes(h[:4], "big"), h[4:8]
                if kind == b"acTL":
                    return "PNG"
                if kind in (b"IDAT", b"IEND"):
                    return ""
                f.seek(n + 4, 1)                     # 中身と CRC を飛ばす
            return UNSURE                            # 上限まで見ても IDAT に届かない（知らないチャンクではさむ手口）
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            for _ in range(MAX_CHUNKS):
                h = f.read(8)
                if len(h) < 8:
                    return ""                        # 終わりまで見た（ANIM・ANMF・印なし）
                kind, n = h[:4], int.from_bytes(h[4:8], "little")
                if kind in (b"ANIM", b"ANMF"):
                    return "WebP"
                if kind == b"VP8X":
                    flags = f.read(1)
                    if flags and flags[0] & 0x02:
                        return "WebP"
                    f.seek(n - 1 + (n & 1), 1)
                    continue
                f.seek(n + (n & 1), 1)               # 奇数の長さは 1 バイト足して並ぶ
            return UNSURE
    return ""


def file_key(path) -> Tuple[int, int]:
    """ファイルそのものの印（デバイスと i ノード）。リンクはたどらない。"""
    st = os.lstat(path)
    return st.st_dev, st.st_ino


def list_designs(folder) -> Tuple[List[Tuple[Path, ImageInfo, Tuple[int, int]]], List[Tuple[str, str]]]:
    """フォルダの直下のデザインを、名前の順に返す。（使うもの（パス, 形式と大きさ, ファイルの印）, 飛ばしたもの（名前, わけ））。"""
    ok: List[Tuple[Path, ImageInfo, Tuple[int, int]]] = []
    skipped: List[Tuple[str, str]] = []
    entries = sorted(Path(folder).iterdir(), key=lambda p: p.name)
    for p in entries:
        if p.name.startswith("."):
            continue
        if p.is_symlink():
            skipped.append((p.name, "リンク（シンボリックリンク）は使いません"))
            continue
        if not p.is_file():
            continue
        if p.stat().st_size > MAX_BYTES:
            skipped.append((p.name, f"ファイルが大きすぎます（上限 {MAX_BYTES // 1024 // 1024}MB）"))
            continue
        try:
            info = read_image_info(p)
        except Exception:
            skipped.append((p.name, "画像のファイルではありません（先頭を読んで確かめました）"))
            continue
        if info.format not in ALLOWED:
            skipped.append((p.name, f"{info.format} は使いません（PNG・JPEG・WebP だけ）"))
            continue
        try:
            check_image_size(info.width, info.height, MAX_PIXELS)
        except Exception as e:
            skipped.append((p.name, str(e)))
            continue
        moving = animation(p)
        if moving == UNSURE:
            skipped.append((p.name, f"動く画像かどうか確かめきれません（チャンクが {MAX_CHUNKS} 個を超えるか、途中で切れています）"))
            continue
        if moving:
            skipped.append((p.name, f"動く {moving} は使いません（全部のコマを読むので、メモリーを大きく使います）"))
            continue
        ok.append((p, info, file_key(p)))
    if len(ok) > MAX_FILES:
        raise MockupError(f"デザインが多すぎます（{len(ok)} 枚。1 回に {MAX_FILES} 枚まで）")
    return ok, skipped


def output_name(mockup: str, design: Path, ext: str) -> str:
    stem = safe_filename(f"{Path(mockup).stem}-{Path(design).stem}", default="mockup")
    return stem[:140] + ext


def box_quad(x: float, y: float, w: float, h: float) -> List[Point]:
    """レイヤーのいまの四角（左上・右上・右下・左下）。"""
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def check_replaced(want: Path, got, want_size: Tuple[int, int], got_size: Tuple[int, int], key=None) -> None:
    """差し替えたあとの確かめ。リンク先と、変形する前の大きさが、デザインのファイルと同じか。

    key（list_designs で読んだファイルの印）を渡すと、リンク先がいまもシンボリックリンクでなく、
    同じファイル（デバイスと i ノード）かも確かめる（確かめたあとに、リンクへ差しかえられた場合に止める）。
    """
    if got is None or Path(got).resolve() != Path(want).resolve():
        raise MockupError(f"「{Path(want).name}」に差し替えられませんでした（リンク先が変わっていません）")
    if key is not None:
        if Path(got).is_symlink() or Path(want).is_symlink() or file_key(want) != tuple(key):
            raise MockupError(f"「{Path(want).name}」が、確かめたあとに別のファイルやリンクに変わっています")
    if tuple(got_size) != tuple(want_size):
        raise MockupError(f"「{Path(want).name}」に差し替えられませんでした（レイヤーの大きさが "
                          f"{got_size[0]}×{got_size[1]} のままで、ファイルの {want_size[0]}×{want_size[1]} ではありません）")

