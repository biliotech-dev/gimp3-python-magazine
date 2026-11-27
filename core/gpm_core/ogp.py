# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ブログの記事の一覧（CSV か、Markdown の頭の情報）から、OGP 画像（1200×630）を作る部品（core.recipe・core.io）。

- 読むのは、決まった形の CSV（UTF-8。Excel の BOM つきも読む）と、Markdown の頭の「---」で囲んだ「名前: 値」の行だけ。
  YAML の load は使わない。値は、ただの文字として読む（T03・T07）
- 書き出す名前は、記事の slug（英小文字・数字・「-」）だけから作る。「../」や「/」のある slug は飛ばす（T04）
- 上書きしない（呼ぶ側で reserve_output を使う。T05）
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from . import text, textfit

W, H = 1200, 630                       # Facebook の説明の「少なくとも 1200×630」。比は 1.91:1
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
MAX_POSTS = 200
MAX_CSV_BYTES = 1_000_000
MAX_MD_BYTES = 256 * 1024
MAX_HEAD_LINES = 100
MAX_TITLE = 120
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?")
MARGIN = 80
TITLE_BOX = (MARGIN, 96, W - 2 * MARGIN, 360)      # x, y, w, h
SITE_BOX = (MARGIN, 520, W - 2 * MARGIN, 40)
SIZES = (40, 88)
LINE_GAP = 1.35
MAX_LINES = 3
KEEP_SHARE = 0.7                       # 区切りで折り返した文字が、詰めたときの 7 割以上なら、区切りのほうにする
_PHRASE = re.compile(r"[^、。！？　 ]+[、。！？　 ]*|[、。！？　 ]+")


class OgpError(ValueError):
    pass


class Post(NamedTuple):
    slug: str
    title: str
    where: str                          # 「2 行目」や「a.md」


def decode(data: bytes, where: str) -> str:
    """UTF-8 だけ読む。先頭の BOM（EF BB BF）は外す。"""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise OgpError(f"{where} が UTF-8 ではありません。UTF-8 で保存し直してください") from None


def naive_header(data: bytes) -> List[str]:
    """失敗の見本：BOM を気にせず utf-8 で読んだときの、1 行目の名前。"""
    return next(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))


def check_slug(s) -> str:
    if not isinstance(s, str) or not SLUG.fullmatch(s):
        raise OgpError(f"slug「{str(s)[:40]}」は使えません（英小文字・数字・「-」だけ、80 文字まで）")
    return s


def check_title(s) -> str:
    return text.check_user_text("タイトル", s.strip() if isinstance(s, str) else s, MAX_TITLE)


def read_csv(data: bytes) -> Tuple[List[Post], List[Tuple[str, str]]]:
    """（使える記事, 飛ばした記事の (どこ, 理由)）。1 行目に title と slug が要る。"""
    if len(data) > MAX_CSV_BYTES:
        raise OgpError(f"CSV が大きすぎます（{MAX_CSV_BYTES // 1000}KB まで）")
    rows = csv.reader(io.StringIO(decode(data, "CSV"), newline=""))
    head = [h.strip() for h in next(rows, [])]
    missing = [k for k in ("title", "slug") if k not in head]
    if missing:
        raise OgpError(f"CSV の 1 行目に「{missing[0]}」がありません（いまは {'・'.join(head)[:60]}）")
    ti, si = head.index("title"), head.index("slug")
    posts, skipped = [], []
    for n, row in enumerate(rows, 2):
        if not any(c.strip() for c in row):
            continue
        if len(posts) + len(skipped) >= MAX_POSTS:
            raise OgpError(f"記事は {MAX_POSTS} 件までです")
        where = f"{n} 行目"
        try:
            if len(row) <= max(ti, si):
                raise OgpError("列が足りません")
            posts.append(Post(check_slug(row[si].strip()), check_title(row[ti]), where))
        except (OgpError, ValueError) as e:
            skipped.append((where, str(e)))
    return posts, skipped


def front_matter(data: bytes, name: str) -> Post:
    """Markdown の頭の「---」から「---」までの「名前: 値」を読む。slug がなければファイル名の stem。"""
    if len(data) > MAX_MD_BYTES:
        raise OgpError(f"大きすぎます（{MAX_MD_BYTES // 1024}KB まで）")
    lines = decode(data, name).splitlines()
    if not lines or lines[0].strip() != "---":
        raise OgpError("頭に「---」で囲んだ情報がありません")
    info: Dict[str, str] = {}
    for line in lines[1:MAX_HEAD_LINES + 1]:
        if line.strip() == "---":
            break
        key, sep, val = line.partition(":")
        if sep and key.strip() in ("title", "slug") and key == key.strip():
            v = val.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            info[key] = v
    else:
        raise OgpError(f"閉じる「---」が {MAX_HEAD_LINES} 行の中にありません")
    if "title" not in info:
        raise OgpError("title がありません")
    return Post(check_slug(info.get("slug", Path(name).stem)), check_title(info["title"]), name)


def read_folder(files: Sequence[Tuple[str, bytes]]) -> Tuple[List[Post], List[Tuple[str, str]]]:
    if len(files) > MAX_POSTS:
        raise OgpError(f"記事は {MAX_POSTS} 件までです")
    posts, skipped = [], []
    for name, data in files:
        try:
            posts.append(front_matter(data, name))
        except (OgpError, ValueError) as e:
            skipped.append((name, str(e)))
    return posts, skipped


def dedupe(posts: Sequence[Post]) -> Tuple[List[Post], List[Tuple[str, str]]]:
    seen, keep, skipped = set(), [], []
    for p in posts:
        if p.slug in seen:
            skipped.append((p.where, f"slug「{p.slug}」が前の記事と同じです"))
        else:
            seen.add(p.slug)
            keep.append(p)
    return keep, skipped


def naive_path(out_dir, slug: str) -> Path:
    """失敗の見本：slug をそのままファイル名にした。"""
    return Path(out_dir) / f"{slug}.png"


def file_name(slug: str) -> str:
    return f"{check_slug(slug)}.png"


def phrase_wrap(title: str, width: float, measure: Callable[[str], float]) -> List[str]:
    """「、」「。」や空白のあとで切るように折り返す。1 つの区切りが長すぎるときだけ、禁則つきで詰める。"""
    lines: List[str] = []
    cur = ""
    for ph in _PHRASE.findall(title):
        if measure((cur + ph).strip()) <= width:
            cur += ph
            continue
        if cur.strip():
            lines.append(cur.strip())
        cur = ph
        if measure(ph.strip()) > width:
            sub, _ = textfit.wrap(ph.strip(), width, measure)
            lines += sub[:-1]
            cur = sub[-1] + ph[len(ph.rstrip()):]          # 区切りのあとの空白は残す
    if cur.strip():
        lines.append(cur.strip())
    return lines


def fit_title(title: str, measure: Callable[[str, int], float]) -> Tuple[int, List[str]]:
    """枠に収まる、いちばん大きい文字と、その行。区切りで切る折り返しを優先し、小さくなりすぎるなら詰める。"""
    _x, _y, bw, bh = TITLE_BOX

    def fits(lines, size):
        return len(lines) <= MAX_LINES and len(lines) * size * LINE_GAP <= bh and all(measure(l, size) <= bw for l in lines)

    def packed(size):
        return textfit.wrap(title, bw, lambda t: measure(t, size))

    best, _ = textfit.search(lambda z: not packed(z)[1] and fits(packed(z)[0], z), *SIZES)
    if best is None:
        raise OgpError(f"タイトルが長すぎて、{SIZES[0]}px・{MAX_LINES} 行に収まりません")
    nice, _ = textfit.search(lambda z: fits(phrase_wrap(title, bw, lambda t: measure(t, z)), z), SIZES[0], best)
    if nice is not None and nice >= best * KEEP_SHARE:
        return nice, phrase_wrap(title, bw, lambda t: measure(t, nice))
    return best, packed(best)[0]


def describe(post: Post, size: int, lines: Sequence[str]) -> str:
    return f"{file_name(post.slug)}：文字 {size}px・{len(lines)} 行（{' ／ '.join(lines)}）"
