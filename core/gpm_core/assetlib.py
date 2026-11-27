# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-31：素材ライブラリ（共有フォルダを、チームの素材置き場にする。GIMP なしで動く部分）。

決まり
- ライブラリは、利用者が選んだふつうのフォルダ（Google ドライブや Dropbox のアプリが同期しているフォルダでもよい）。
  この部品はネットにつながない。同期するのは、利用者が入れた同期のアプリ
- 素材 1 つは「<ID>.png」と「<ID>.json」の 2 つのファイル。全体の目次のファイルは作らない
  （2 人が同時に登録すると、目次の書きこみがぶつかって、片方の登録が消えるため）
- ID は「日付-時刻-ランダムな 8 けた」。ファイルの名前は ID だけで決め、JSON の中の名前や場所は使わない
  （共有フォルダの JSON は、ほかの人が書いたもの。「../」で外のファイルを指されても読まない）
- 書くときは、同じ名前があれば止める（open の "x"）。上書きしない
- JSON に入れるのは、名前・タグ・大きさ・中身のハッシュ（sha256）だけ。作った人の名前や、元のファイルの場所は入れない
- 読むときは、リンク・大きさ・PNG の見出し・ハッシュを確かめる
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import secrets
import stat
import struct
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .imageinfo import read_image_info
from .safety import check_image_size, chosen_base, clean_text, looks_empty
from .strictjson import RecipeError, keys, load_json_text

ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}")
MAX_ITEMS = 2000
MAX_JSON = 16 * 1024
MAX_PNG = 50 * 1024 * 1024
MAX_NAME = 60
MAX_TAGS = 10
MAX_TAG = 20
VERSION = 1


class LibraryError(ValueError):
    pass


@dataclass
class Item:
    id: str
    name: str
    tags: List[str]
    width: int
    height: int
    sha256: str

    @property
    def png(self) -> str:
        return self.id + ".png"


def check_library(folder) -> Path:
    """ライブラリのフォルダ。選んだフォルダは 1 回だけ本当の場所に直す（中の PNG・JSON のリンクは、読むときに断る）。"""
    if folder is None:
        raise LibraryError("素材ライブラリのフォルダを選んでください")
    try:
        p = chosen_base(folder)
    except FileNotFoundError:
        raise LibraryError("素材ライブラリのフォルダが見つかりません") from None
    except ValueError as e:
        raise LibraryError(str(e)) from None
    if not p.is_dir():
        raise LibraryError("素材ライブラリのフォルダが見つかりません")
    return p


def new_id(now: Optional[float] = None) -> str:
    t = time.localtime(time.time() if now is None else now)
    return time.strftime("%Y%m%d-%H%M%S", t) + "-" + secrets.token_hex(4)


def clean_name(name: str) -> str:
    n = unicodedata.normalize("NFC", clean_text(name or "", "")).strip()
    if looks_empty(n):
        raise LibraryError("素材の名前を入れてください")
    if len(n) > MAX_NAME:
        raise LibraryError(f"素材の名前は {MAX_NAME} 文字までです")
    return n


def parse_tags(text: str) -> List[str]:
    """「,」か「、」で区切ったタグ。空は入れない。同じものは 1 つに。"""
    out = []
    for t in re.split(r"[,、]", text or ""):
        t = unicodedata.normalize("NFC", clean_text(t, "")).strip()
        if not t or looks_empty(t):
            continue
        if len(t) > MAX_TAG:
            raise LibraryError(f"タグは 1 つ {MAX_TAG} 文字までです（「{t[:10]}…」）")
        if t not in out:
            out.append(t)
    if len(out) > MAX_TAGS:
        raise LibraryError(f"タグは {MAX_TAGS} 個までです")
    return out


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def item_json(item: Item) -> str:
    return json.dumps({"version": VERSION, "name": item.name, "tags": item.tags, "width": item.width,
                       "height": item.height, "sha256": item.sha256}, ensure_ascii=False, indent=1) + "\n"


def write_item(folder: Path, png_src: Path, name: str, tags: Sequence[str], item_id: Optional[str] = None) -> Item:
    """一時フォルダで作った PNG を、ライブラリに「<ID>.png」「<ID>.json」で書く（上書きしない）。"""
    folder = check_library(folder)
    item_id = item_id or new_id()
    if not ID_RE.fullmatch(item_id):
        raise LibraryError("ID の形がちがいます")
    info = read_image_info(png_src)
    if info.format != "png":
        raise LibraryError("素材は PNG で書きます")
    item = Item(item_id, clean_name(name), list(tags), info.width, info.height, sha256_file(png_src))
    png, js = folder / item.png, folder / (item_id + ".json")
    written = []
    try:
        with open(png, "xb") as out, open(png_src, "rb") as src:     # 先に PNG（JSON のない PNG は、読む側が無視する）
            written.append(png)
            for chunk in iter(lambda: src.read(1 << 20), b""):
                out.write(chunk)
        with open(js, "x", encoding="utf-8") as out:
            written.append(js)
            out.write(item_json(item))
    except Exception:
        for w in reversed(written):
            try:
                w.unlink()
            except OSError:
                pass
        raise
    return item


def _item_from(where: str, text: str, item_id: str) -> Item:
    d = keys(where, load_json_text(text, MAX_JSON), ["version", "name", "tags", "width", "height", "sha256"])
    if d["version"] != VERSION:
        raise LibraryError(f"{where}：知らない版です")
    if not isinstance(d["name"], str) or not isinstance(d["tags"], list) or not all(isinstance(t, str) for t in d["tags"]):
        raise LibraryError(f"{where}：名前かタグの形がちがいます")
    name = clean_name(d["name"])
    tags = parse_tags(",".join(d["tags"]))
    w, h = d["width"], d["height"]
    if type(w) is not int or type(h) is not int:
        raise LibraryError(f"{where}：大きさの形がちがいます")
    check_image_size(w, h)
    if not isinstance(d["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", d["sha256"]):
        raise LibraryError(f"{where}：ハッシュの形がちがいます")
    return Item(item_id, name, tags, w, h, d["sha256"])


class LinkError(OSError):
    pass


def _read_nofollow(p: Path, cap: int) -> bytes:
    """リンクをたどらずに開き（O_NOFOLLOW）、ふつうのファイルか確かめて、cap+1 バイトまでだけ読む。
    調べたあとでリンクや大きいファイルに入れかわっても、たどらず・全部は読まない。"""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not getattr(os, "O_NOFOLLOW", 0) and p.is_symlink():      # O_NOFOLLOW のない OS（Windows）
        raise LinkError("リンクです")
    try:
        fd = os.open(p, flags)
    except OSError as e:
        if e.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)) or p.is_symlink():   # O_NOFOLLOW でリンクだった
            raise LinkError("リンクです") from None
        raise e
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise LinkError("ふつうのファイルではありません")
        return f.read(cap + 1)


def list_items(folder) -> Tuple[List[Item], List[str]]:
    """ライブラリの素材と、読まなかったものの理由。JSON の名前が ID の形のものだけを見る。"""
    folder = check_library(folder)
    items, skipped = [], []
    names = sorted(p.name for p in folder.iterdir() if p.name.endswith(".json"))
    for n in names:
        item_id = n[:-5]
        if not ID_RE.fullmatch(item_id):
            continue
        if len(items) >= MAX_ITEMS:
            skipped.append(f"{n}：{MAX_ITEMS} 個を超えた分は読みません")
            break
        js = folder / n
        try:
            if js.is_symlink() or not js.is_file():
                raise LibraryError("リンクか、ふつうのファイルではありません")
            raw = _read_nofollow(js, MAX_JSON)              # 調べたあとの入れかえでも、たどらず・16KB+1 までだけ
            if len(raw) > MAX_JSON:
                raise LibraryError(f"{MAX_JSON // 1024}KB を超えています")
            items.append(_item_from("JSON", raw.decode("utf-8"), item_id))
        except (LibraryError, RecipeError, ValueError, UnicodeDecodeError) as e:
            skipped.append(f"{clean_text(n)[:40]}：{e}")
        except LinkError:
            skipped.append(f"{clean_text(n)[:40]}：リンクか、ふつうのファイルではありません")
        except OSError as e:                    # 読めない JSON（権限・ネットにだけあるファイル）は、理由を出して次へ
            skipped.append(f"{clean_text(n)[:40]}：読めません（{type(e).__name__}）")
    return items, skipped


def find(items: Sequence[Item], query: str) -> List[Item]:
    """名前かタグに query をふくむもの。名前がぴったりのものがあれば、それだけ。
    ID（全部か、後ろの 8 けた）でも選べる（同じ名前でタグのない素材を 1 つにしぼるため）。"""
    q = unicodedata.normalize("NFC", (query or "").strip())
    if ID_RE.fullmatch(q) or re.fullmatch(r"[0-9a-f]{8}", q):
        return [i for i in items if i.id == q or i.id.endswith("-" + q)]
    exact = [i for i in items if i.name == q]
    if exact:
        return exact
    return [i for i in items if q and (q in i.name or any(q in t for t in i.tags))]


def pick_error(hits: Sequence[Item]) -> str:
    """1 つにしぼれないときの文。"""
    if not hits:
        return "合う素材がありません。名前・タグ・ID（後ろの 8 けた）のどれかを入れてください"
    if len({i.name for i in hits}) == 1:
        return (f"同じ名前「{hits[0].name}」の素材が {len(hits)} 個あります。一覧の ID（後ろの 8 けた）を入れて、"
                "1 つを選んでください")
    return f"合う素材が {len(hits)} 個です。1 つにしぼれるように、名前をぴったり入れるか、ID（後ろの 8 けた）を入れてください"


def check_png(folder, item: Item) -> bytes:
    """置く前に：PNG を 1 回だけ読み、そのバイトで大きさの上限・見出しの大きさと形式・ハッシュを確かめて返す。
    確かめたあとで共有フォルダの PNG が入れかわっても、使うのは確かめたバイト（呼ぶ側は一時フォルダに書いて読む）。"""
    folder = check_library(folder)
    p = folder / item.png                        # 名前は ID だけで決める
    if p.is_symlink():
        raise LibraryError(f"「{item.name}」の PNG がリンクです（リンクは使いません）")
    if not p.is_file():
        raise LibraryError(f"「{item.name}」の PNG がありません（同期の途中かもしれません）")
    try:
        data = _read_nofollow(p, MAX_PNG)
    except LinkError:
        raise LibraryError(f"「{item.name}」の PNG がリンクです（リンクは使いません）") from None
    except OSError as e:
        raise LibraryError(f"「{item.name}」の PNG を読めません（{type(e).__name__}）") from None
    if len(data) > MAX_PNG:
        raise LibraryError(f"「{item.name}」の PNG が大きすぎます（{MAX_PNG // 2 ** 20}MB まで）")
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or \
            struct.unpack(">II", data[16:24]) != (item.width, item.height):
        raise LibraryError(f"「{item.name}」の PNG の形式か大きさが、登録のときとちがいます")
    if hashlib.sha256(data).hexdigest() != item.sha256:
        raise LibraryError(f"「{item.name}」の PNG の中身が、登録のときと変わっています")
    return data
