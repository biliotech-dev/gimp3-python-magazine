# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-30：タイムラプス（制作の途中を PNG で記録して、動画にする。GIMP なしで動く部分）。

決まり
- 記録のフォルダは、保存した XCF の横の「<名前>-timelapse」。リンクのフォルダ・ファイルは使わない（途中のフォルダのリンクも）
- 記録の名前は 0001.png… の 4 桁。次の番号は、いまある番号のいちばん大きいもの＋1（9999 まで）。上書きしない
- 動画にするときは、記録を番号の順に読み、一時フォルダに 000001.png… と抜けのない番号で並べ直す
  （記録のフォルダの名前の「%」や、消した番号の抜けを、ffmpeg に見せない）
- 大きさのちがう記録は、いちばん大きい幅と高さのキャンバスの真ん中に、伸ばさずに置く（すき間は白）
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Sequence, Tuple

from .safety import chosen_base, child_no_link
from .videoio import even, frame_steps

SNAP_RE = re.compile(r"\d{4}\.png")
MAX_SNAPS = 9999
LONG_SIDE = 1920                 # 記録と動画の長い辺の上限（フルHD）
SUFFIX = "-timelapse"


class TimelapseError(ValueError):
    pass


def snap_folder(saved_file) -> Path:
    """保存した画像のファイル → 記録のフォルダ（まだないこともある）。"""
    if not saved_file:
        raise TimelapseError("先に画像を保存してください（記録は、保存したファイルの横のフォルダに置きます）")
    f = Path(saved_file)
    try:
        base = chosen_base(f.parent)               # 保存したフォルダより上のリンクは、ここで 1 回だけ解く
    except FileNotFoundError:
        raise TimelapseError("保存したファイルのフォルダが見つかりません") from None
    except ValueError as e:
        raise TimelapseError(str(e)) from None
    if (f.parent / (f.stem + SUFFIX)).is_symlink():
        raise TimelapseError("記録のフォルダがリンクです。リンクのフォルダは使いません")
    try:
        folder = child_no_link(base, f.stem + SUFFIX)  # 記録のフォルダから下は、リンクを断る
    except ValueError as e:
        raise TimelapseError(str(e)) from None
    if folder.exists() and not folder.is_dir():
        raise TimelapseError(f"「{folder.name}」がフォルダではありません")
    return folder


def list_snaps(folder: Path) -> List[Path]:
    """0001.png… を番号の順に（リンクと、ほかの名前のファイルは入れない）。"""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if SNAP_RE.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
                  key=lambda p: int(p.stem))


def next_snap(folder: Path) -> Path:
    snaps = list_snaps(folder)
    n = int(snaps[-1].stem) + 1 if snaps else 1
    if n > MAX_SNAPS:
        raise TimelapseError(f"記録は {MAX_SNAPS} 枚までです。新しいフォルダにしてください")
    p = Path(folder) / f"{n:04d}.png"
    if p.exists() or p.is_symlink():
        raise TimelapseError(f"{p.name} がもうあります")
    return p


MAX_SNAP_BYTES = 200 * 1024 * 1024


def _next_name(names) -> str:
    nums = [int(n[:4]) for n in names if SNAP_RE.fullmatch(n)]
    n = max(nums) + 1 if nums else 1
    if n > MAX_SNAPS:
        raise TimelapseError(f"記録は {MAX_SNAPS} 枚までです。新しいフォルダにしてください")
    return f"{n:04d}.png"


def write_snap(folder: Path, data: bytes) -> Path:
    """記録のフォルダに、次の番号のファイルを作って data を書く（上書きしない）。
    調べたあとでフォルダがリンクに入れかわっても、リンク先には書かない：
    フォルダはリンクをたどらずに開き（O_NOFOLLOW）、その中にファイルを作る（dir_fd・O_EXCL・O_NOFOLLOW）。
    dir_fd のない OS（Windows）では、書く直前にもう一度リンクでないか確かめてから、O_EXCL で作る。"""
    folder = Path(folder)
    if len(data) > MAX_SNAP_BYTES:
        raise TimelapseError("記録の PNG が大きすぎます")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow | getattr(os, "O_BINARY", 0)
    if nofollow and hasattr(os, "O_DIRECTORY") and os.open in os.supports_dir_fd:
        try:
            dfd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | nofollow)
        except OSError:
            raise TimelapseError("記録のフォルダを開けません（リンクに入れかわったかもしれません。リンクのフォルダは使いません）") from None
        try:
            name = _next_name(os.listdir(dfd))
            try:
                fd = os.open(name, flags, 0o644, dir_fd=dfd)
            except FileExistsError:
                raise TimelapseError(f"{name} がもうあります") from None
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        finally:
            os.close(dfd)
        return folder / name
    if folder.is_symlink() or not folder.is_dir():
        raise TimelapseError("記録のフォルダがリンクです。リンクのフォルダは使いません")
    p = next_snap(folder)
    try:
        fd = os.open(p, flags, 0o644)
    except FileExistsError:
        raise TimelapseError(f"{p.name} がもうあります") from None
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return p


def snap_size(w: int, h: int, long_side: int = LONG_SIDE) -> Tuple[int, int]:
    """記録の大きさ。長い辺が上限を超えるときだけ、縦横の比を変えずに縮める。"""
    m = max(w, h)
    if m <= long_side:
        return w, h
    return max(1, round(w * long_side / m)), max(1, round(h * long_side / m))


def target_canvas(sizes: Sequence[Tuple[int, int]]) -> Tuple[int, int]:
    """動画の大きさ：いちばん大きい幅と高さ（長い辺は上限まで。偶数にそろえる）。"""
    if not sizes:
        raise TimelapseError("記録がありません。先に「タイムラプスに 1 枚記録」を使ってください")
    w, h = snap_size(max(s[0] for s in sizes), max(s[1] for s in sizes))
    return even(w), even(h)


def place(w: int, h: int, cw: int, ch: int) -> Tuple[int, int, int, int]:
    """記録 w×h をキャンバス cw×ch の真ん中に置く (幅, 高さ, x, y)。はみ出すときだけ縮める（伸ばさない）。"""
    s = min(1.0, cw / w, ch / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    return nw, nh, (cw - nw) // 2, (ch - nh) // 2


def plan_delays(count: int, frame_ms: int, hold_ms: int) -> Tuple[List[int], int, List[int]]:
    """各記録の時間（最後だけ hold_ms）→ (時間, 1 フレームの ms, 並べる回数)。"""
    if count < 2:
        raise TimelapseError("記録が 2 枚以上ないと、動画にできません")
    delays = [frame_ms] * (count - 1) + [max(frame_ms, hold_ms)]
    step, counts = frame_steps(delays)
    return delays, step, counts


def output_name(saved_file, ext: str) -> str:
    return Path(saved_file).stem + SUFFIX + ext
