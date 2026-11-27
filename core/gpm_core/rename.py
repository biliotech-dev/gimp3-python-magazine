# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""一括リネームの計画を作る（core.recipe）。標準ライブラリだけで動く。

ステップ2-9（一括リネーム）で使う。

- 名前のひな形（例：{date}_{n:3}）から、新しいファイル名の一覧（計画）を作る
  使える印：{n}（連番）・{n:3}（3 けたの連番）・{name}（元の名前）・{date}（撮影日）・{time}（撮影時刻）・{code}（商品コード）
- 新しい名前は、どの OS でも使える形だけを受け付ける。直さずに断って、一覧に理由を書く（T04）
- 大文字・小文字だけが違う名前も「同じ名前」とみなす。同じ名前が 1 つでもあれば、計画全体を止める（T05）
- 商品コードは CSV（元のファイル,コード）で渡す。知らない形・2 回書き・大きすぎるファイルは断る
- 保存先にすでにある名前とも、NFC にそろえて大文字・小文字をなくして比べる（same_key）
- コピーが途中で失敗したら、この回で作ったファイルだけを消して、元に戻す（copy_all）
- 位置情報を消す設定のときは、JPEG だけ、Exif の GPS・サムネイル・XMP の位置情報・IPTC を消してから書く（location.strip_location）
"""
from __future__ import annotations

import csv
import io
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import location
from .export import natural_key
from .safety import safe_filename
from .text import bad_char

MAX_TEMPLATE = 80
MAX_NAME = 120
MAX_CODES_BYTES = 64 * 1024
MAX_CODES = 1000
SORTS = ("name", "date")
SORT_NAMES = {"name": "元の名前の順", "date": "撮影日の順（撮影日がないものは最後）"}
_TOKEN = re.compile(r"\{([a-z]+)(?::(\d))?\}")
_TOKENS = ("n", "name", "date", "time", "code")
_CODE = re.compile(r"[A-Za-z0-9_-]{1,32}")


class RenameError(ValueError):
    """ひな形・商品コードの CSV が決まりに合わないときのエラー。"""


def parse_template(t) -> List[Tuple[str, object]]:
    """ひな形を [("text", "文字") / ("n", けた数) / ("name"|"date"|"time"|"code", None)] にする。"""
    if not isinstance(t, str) or not t:
        raise RenameError("名前のひな形が空です")
    if len(t) > MAX_TEMPLATE:
        raise RenameError(f"名前のひな形は {MAX_TEMPLATE} 文字までです")
    bad = bad_char(t)
    if bad:
        raise RenameError(f"名前のひな形に、見えない文字や制御文字（{bad}）が入っています")
    parts: List[Tuple[str, object]] = []
    pos = 0
    for m in _TOKEN.finditer(t):
        if m.start() > pos:
            parts.append(("text", t[pos:m.start()]))
        key, digits = m.group(1), m.group(2)
        if key not in _TOKENS:
            raise RenameError(f"知らない印「{{{key}}}」があります（使えるのは {{n}} {{name}} {{date}} {{time}} {{code}}）")
        if digits is not None and key != "n":
            raise RenameError("けた数をつけられるのは {n} だけです（例：{n:3}）")
        if key == "n":
            d = int(digits) if digits else 1
            if not 1 <= d <= 6:
                raise RenameError("連番のけた数は 1〜6 です")
            parts.append(("n", d))
        else:
            parts.append((key, None))
        pos = m.end()
    if pos < len(t):
        parts.append(("text", t[pos:]))
    for kind, value in parts:
        if kind == "text" and ("{" in value or "}" in value):
            raise RenameError("{ } の書き方が正しくありません（例：{n:3}）")
    if not any(k == "n" for k, _ in parts) and not any(k in ("name", "code") for k, _ in parts):
        raise RenameError("名前が全部同じにならないよう、{n}・{name}・{code} のどれかを入れてください")
    return parts


def check_new_name(name: str) -> Optional[str]:
    """使えない名前なら理由を返す。使えれば None。"""
    if not name or name.startswith("."):
        return "名前が空か、「.」で始まります"
    if len(name) > MAX_NAME:
        return f"名前が長すぎます（{MAX_NAME} 文字まで）"
    if bad_char(name):
        return "見えない文字や制御文字が入っています"
    if unicodedata.normalize("NFC", name) != safe_filename(name):
        return "どの OS でも使える名前になりません（使えない記号・末尾の点や空白・予約された名前）"
    return None


def load_codes_text(text: str) -> Dict[str, str]:
    """商品コードの CSV（見出し：元のファイル,コード）を読む。"""
    if len(text.encode("utf-8")) > MAX_CODES_BYTES:
        raise RenameError(f"商品コードの CSV が大きすぎます（{MAX_CODES_BYTES // 1024}KB まで）")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    if not rows or [c.strip() for c in rows[0]] != ["元のファイル", "コード"]:
        raise RenameError("商品コードの CSV の 1 行目は「元のファイル,コード」にしてください")
    codes: Dict[str, str] = {}
    for i, row in enumerate(rows[1:], start=2):
        if not row or all(not c.strip() for c in row):
            continue
        if len(row) != 2:
            raise RenameError(f"商品コードの CSV の {i} 行目は、2 つの欄にしてください")
        src, code = row[0].strip(), row[1].strip()
        if not _CODE.fullmatch(code):
            raise RenameError(f"{i} 行目のコード「{code[:20]}」は、英数字・「-」・「_」の 32 文字までにしてください")
        key = src.casefold()
        if key in codes:
            raise RenameError(f"{i} 行目の「{src[:40]}」は、2 回書かれています")
        codes[key] = code
        if len(codes) > MAX_CODES:
            raise RenameError(f"商品コードは {MAX_CODES} 行までです")
    return codes


@dataclass
class Item:
    src: str                   # 入力のフォルダの中の名前
    date: Optional[str]        # 撮影日 YYYY-MM-DD
    time: Optional[str]        # 撮影時刻 HHMMSS
    gps: bool                  # 位置情報がある（Exif の GPS か、XMP の緯度・経度）
    where: str = ""            # 「あり（Exif・XMP）」など


@dataclass
class Row:
    src: str
    new: Optional[str]         # 新しい名前（作れなかったら None）
    reason: str                # 作れなかった理由／注意
    gps: bool
    where: str = ""
    strip: bool = False        # 位置情報を消してから書く


def same_key(name: str) -> str:
    """同じ名前かを比べるための形（NFC にそろえて、大文字・小文字をなくす）。"""
    return unicodedata.normalize("NFC", name).casefold()


def order(items: Sequence[Item], sort: str) -> List[Item]:
    if sort not in SORTS:
        raise RenameError("並べ方が正しくありません")
    if sort == "name":
        return sorted(items, key=lambda i: natural_key(i.src))
    return sorted(items, key=lambda i: (i.date is None, i.date or "", i.time or "", natural_key(i.src)))


def make_plan(items: Sequence[Item], template: str, start: int = 1, sort: str = "name",
              codes: Optional[Dict[str, str]] = None) -> Tuple[List[Row], bool]:
    """(計画の行, 全部そろったか) を返す。同じ名前があれば、その行に理由を書き、False を返す。"""
    parts = parse_template(template)
    if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= 99999:
        raise RenameError("連番の始まりは 0〜99999 です")
    if any(k == "code" for k, _ in parts) and codes is None:
        raise RenameError("ひな形に {code} があるので、商品コードの CSV を選んでください")
    rows: List[Row] = []
    n = start
    for it in order(items, sort):
        stem = it.src.rsplit(".", 1)[0]
        ext = "." + it.src.rsplit(".", 1)[1].lower() if "." in it.src else ""
        out, why = [], ""
        for kind, value in parts:
            if kind == "text":
                out.append(value)
            elif kind == "n":
                out.append(str(n).zfill(value))
            elif kind == "name":
                out.append(stem)
            elif kind in ("date", "time"):
                v = it.date if kind == "date" else it.time
                if v is None:
                    why = "撮影日の情報がありません"
                    break
                out.append(v)
            else:
                c = (codes or {}).get(it.src.casefold())
                if c is None:
                    why = "商品コードの CSV に、このファイルがありません"
                    break
                out.append(c)
        if why:
            rows.append(Row(it.src, None, why, it.gps, it.where))
            continue
        name = "".join(out) + ext
        bad = check_new_name(name)
        if bad:
            rows.append(Row(it.src, None, bad, it.gps, it.where))
            continue
        rows.append(Row(it.src, name, "", it.gps, it.where))
        n += 1
    seen: Dict[str, List[Row]] = {}
    for r in rows:
        if r.new:
            seen.setdefault(unicodedata.normalize("NFC", r.new).casefold(), []).append(r)
    ok = True
    for same in seen.values():
        if len(same) > 1:
            ok = False
            for r in same:
                r.reason = f"ほかのファイルと同じ名前になります（{len(same)} 件。大文字・小文字の違いも同じとみなす）"
    if any(r.new is None for r in rows):
        ok = False
    return rows, ok


def mark_taken(rows: Sequence[Row], existing_names) -> bool:
    """保存先にすでにある名前と重なる行に理由を書く。重なりがなければ True。"""
    taken = {same_key(n) for n in existing_names}
    ok = True
    for r in rows:
        if r.new and not r.reason and same_key(r.new) in taken:
            r.reason = "保存先に、同じ名前のファイルがもうあります（大文字・小文字や、文字の組み立て方の違いも同じとみなす）"
            ok = False
    return ok


def plan_strip(rows: Sequence[Row], src_dir, strip: bool) -> bool:
    """位置情報を消す設定のとき、消せるかを先に確かめる（書く前に）。全部消せれば True。"""
    if not strip:
        return True
    ok = True
    for r in rows:
        if not (r.new and not r.reason and r.gps):
            continue
        try:
            location.strip_location(Path(src_dir, r.src).read_bytes())
            r.strip = True
        except (location.LocationError, OSError) as e:
            r.reason = str(e) if isinstance(e, location.LocationError) else "読めませんでした"
            ok = False
    return ok


class CopyError(RuntimeError):
    """コピーの途中で失敗したときのエラー（作ったファイルは消してある）。"""


def _write_all(fout, data) -> None:
    view = memoryview(data)
    while view:
        n = fout.write(view)          # ためこまない書き方では、一部だけ書けることがある
        if not n:
            raise OSError("書きこめませんでした")
        view = view[n:]


def _write(src: Path, fout, strip: bool) -> None:
    if strip:
        _write_all(fout, location.strip_location(src.read_bytes()))
        return
    with open(src, "rb") as fin:
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            _write_all(fout, chunk)


def _ident(st) -> Tuple[int, int, int, int]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def _undo(made) -> List[str]:
    """この回で作ったファイルだけを消す。(装置, 番号, 大きさ, 時刻) が変わっていたら（置きかえられていたら）消さない。"""
    left = []
    for p, ident in reversed(made):
        try:
            if _ident(p.stat(follow_symlinks=False)) == ident:
                p.unlink()
            else:
                left.append(p.name)
        except FileNotFoundError:
            pass
        except OSError:
            left.append(p.name)
    return left


def copy_all(src_dir, dst_dir, rows: Sequence[Row], progress: Optional[Callable[[int, int, str], None]] = None,
             write: Callable[[Path, object, bool], None] = _write) -> int:
    """計画どおりにコピーする。途中で失敗したら、この回で作ったファイルだけを消して CopyError。

    「作ったファイル」は、xb（なければ作る）で作れた名前と、書いたあとの (装置, 番号, 大きさ, 時刻) で覚える。
    """
    dst = Path(dst_dir).resolve()
    made: List[Tuple[Path, Tuple[int, int, int, int]]] = []
    todo = [r for r in rows if r.new and not r.reason]
    for i, r in enumerate(todo):
        if progress:
            progress(i, len(todo), f"コピー {i + 1}/{len(todo)}: {r.new}")
        target = dst / r.new
        try:
            if target.parent != dst or target.name != r.new:
                raise ValueError("保存先のフォルダの直下にだけ保存します")
            with open(target, "xb", buffering=0) as fout:      # ためこまずに書く（覚える大きさがずれないように）
                made.append((target, _ident(os.fstat(fout.fileno()))))
                try:
                    write(Path(src_dir) / r.src, fout, r.strip)
                finally:
                    made[-1] = (target, _ident(os.fstat(fout.fileno())))   # 書いたあとの大きさと時刻で覚えなおす
        except Exception as e:
            left = _undo(made)
            detail = e.strerror if isinstance(e, OSError) and e.strerror else str(e)[:80]   # 長いパスは出さない
            msg = (f"{r.src} のコピーで失敗しました（{type(e).__name__}: {detail}）。"
                   f"この回で作った {len(made)} 個のファイルを消して、元に戻しました")
            if left:
                msg += "。消せなかった（ほかで置きかえられた）ファイル：" + "、".join(left)
            raise CopyError(msg) from None
    return len(made)


def gps_cell(r: Row) -> str:
    if not r.gps:
        return ""
    return r.where + ("→ 消してコピー" if r.strip else "")


def describe_row(r: Row) -> str:
    gps = ("（位置情報あり → 消してコピー）" if r.strip else "（位置情報あり）") if r.gps else ""
    if r.new and not r.reason:
        return f"{r.src} → {r.new}{gps}"
    return f"{r.src} → 作れない：{r.reason}"
