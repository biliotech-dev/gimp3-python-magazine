# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-35：設定を同期（1 枚の写真にかけた「あとから直せるフィルター」を、ほかの開いている写真へ写す）。

決まり（GIMP なしで動く部分）
- 写すのは、手本のレイヤーに残っているフィルターの名前と設定の値と不透明度（読み方は core.action と同じ）
- 写した先のフィルターの名前には「同期：」をつける。「置きかえる」は、前に同期で足したものだけを外す（自分でかけたものは消さない）
- 手本の画像には写さない（同じ画像に 2 回かかる）
- 選ぶフィルターは番号で書く（「1,3」「2-3」。空なら全部）。30 個まで
- 内容をロックしたレイヤー（親のグループのロックもふくむ）と、大きすぎる画像には写さない（0.76.0）
- 見るだけの一覧と、写すときの写す先を結びつける。見るだけで出した一覧（フルパスと画像の ID）と、写すときの一覧がちがえば写さない（0.76.0）
"""
from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Sequence, Tuple

from . import safety
from .action import ActionError, MAX_STEPS

PREFIX = "同期："
MODES = ("add", "replace")
MAX_TARGETS = 50


class SyncError(ValueError):
    pass


def synced_title(title: str) -> str:
    """写した先の名前。もう「同期：」がついていれば、重ねない。"""
    t = (title or "").strip() or "フィルター"
    return t if t.startswith(PREFIX) else PREFIX + t


def is_synced(name: str) -> bool:
    return (name or "").startswith(PREFIX)


def parse_pick(text: str, n: int) -> List[int]:
    """「1,3」「2-3」「１、３」→ 0 から数えた番号（かけた順のまま）。空なら全部。"""
    if n <= 0:
        raise SyncError("写すフィルターがありません。手本のレイヤーに「あとから直せる形」でかけたフィルターを残してください")
    if n > MAX_STEPS:
        raise SyncError(f"フィルターが多すぎます（上限 {MAX_STEPS}）")
    t = (text or "").strip()
    if not t:
        return list(range(n))
    t = t.translate(str.maketrans("０１２３４５６７８９、，－〜～", "0123456789,,---"))
    out = set()
    for part in re.split(r"[,\s]+", t):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", part)
        if not m:
            raise SyncError(f"「{part}」は番号の形ではありません。「1,3」や「2-3」のように書いてください")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if not (1 <= a <= b <= n):
            raise SyncError(f"番号は 1〜{n} です（{part}）")
        out.update(range(a - 1, b))
    return sorted(out)


def check_mode(mode: str) -> str:
    if mode not in MODES:
        raise SyncError("かけかたは add（足す）か replace（前の同期を置きかえる）です")
    return mode


MAX_LABEL = 160


def label(path: Optional[str], image_id: int) -> str:
    """一覧に出す名前：フルパスと画像の ID（同じ名前のファイルを見分ける）。長いパスは頭を「…」で縮める。"""
    if not path:
        return f"保存していない画像（ID {image_id}）"
    p = safety.clean_text(str(path))
    if len(p) > MAX_LABEL:
        p = "…" + p[-(MAX_LABEL - 1):]
    return f"{p}（ID {image_id}）"


def choose_targets(images: Sequence[Dict], source_id: int) -> Tuple[List[Dict], List[str]]:
    """写す先を決める。images は {"id", "name", "size": (幅, 高さ), "layers": [{"name", "group", "nested", "locked"}...]（選んだレイヤー）}。
    locked は、そのレイヤーか親のグループが内容をロックしているとき True。
    返り値：（写す先, 写さなかった理由）。手本の画像は入れない。"""
    ok, skipped = [], []
    for im in images:
        if im["id"] == source_id:
            continue
        name = im["name"]
        sel = im["layers"]
        size_error = None
        if im.get("size"):
            try:
                safety.check_image_size(*im["size"])
            except safety.ImageTooLargeError as e:
                size_error = str(e)
        if len(sel) != 1:
            skipped.append(f"「{name}」：レイヤーを 1 つだけ選んでいないので、写しませんでした（選んだレイヤー {len(sel)} 個）")
        elif sel[0]["group"]:
            skipped.append(f"「{name}」：選んだのがグループなので、写しませんでした")
        elif sel[0].get("locked"):
            skipped.append(f"「{name}」：レイヤー「{sel[0]['name']}」は内容をロックしている（親のグループのロックをふくむ）ので、写しませんでした")
        elif size_error:
            skipped.append(f"「{name}」：画像が大きすぎるので、写しませんでした（{size_error}）")
        elif sel[0]["nested"]:
            skipped.append(f"「{name}」：グループの中のレイヤーなので、写しませんでした")
        else:
            ok.append(im)
    if len(ok) > MAX_TARGETS:
        raise SyncError(f"写す先の画像が多すぎます（上限 {MAX_TARGETS} 枚）")
    return ok, skipped


def preview_record(source_id: int, layer_id: int, pick: Sequence[int], mode: str,
                   titles: Sequence[str], targets: Sequence[Dict]) -> str:
    """見るだけで出した中身を、くらべられる形（JSON）にする。写す先は（画像の ID, フルパス, レイヤーの ID）。"""
    return json.dumps({"source": source_id, "layer": layer_id, "pick": list(pick), "mode": mode, "titles": list(titles),
                       "targets": [[t["id"], t.get("path") or "", t.get("layer_id", 0)] for t in targets]},
                      ensure_ascii=False, sort_keys=True)


def preview_mismatch(saved: Optional[str], now: str) -> List[str]:
    """見るだけのときと、いまの中身のちがい（人が読める文）。同じなら空。"""
    if not saved:
        return ["見るだけの記録がありません（写したあとは、記録を消します）"]
    try:
        a = json.loads(saved)
    except ValueError:
        return ["見るだけの記録が読めません"]
    b = json.loads(now)
    out = []
    for key, what in (("source", "手本の画像"), ("layer", "手本のレイヤー"), ("pick", "写すフィルターの番号"),
                      ("mode", "かけかた"), ("titles", "手本のフィルターか、その設定の値")):
        if a.get(key) != b.get(key):
            out.append(f"{what}が、見るだけのときと変わりました")
    ta = {tuple(t) for t in a.get("targets", [])}
    tb = {tuple(t) for t in b.get("targets", [])}
    new, gone = sorted(tb - ta), sorted(ta - tb)
    both = {t[:2] for t in new} & {t[:2] for t in gone}       # 同じ画像で、写すレイヤーだけが変わった
    for key in sorted(both):
        was = "・".join(str(t[2]) for t in gone if t[:2] == key)
        now_ = "・".join(str(t[2]) for t in new if t[:2] == key)
        out.append(f"{label(key[1], key[0])}の写すレイヤーが、見るだけのときと変わりました（レイヤー ID {was} → {now_}）")
    for t in new:
        if t[:2] not in both:
            out.append(f"見るだけの一覧になかった写す先：{label(t[1], t[0])}")
    for t in gone:
        if t[:2] not in both:
            out.append(f"見るだけの一覧にあったのに、いまはない写す先：{label(t[1], t[0])}")
    return out


def removable(names_top_first: Sequence[str]) -> List[int]:
    """「置きかえる」で外すフィルターの位置（get_filters の順）。同期で足したものだけ。"""
    return [i for i, n in enumerate(names_top_first) if is_synced(n)]


__all__ = ["PREFIX", "SyncError", "ActionError", "synced_title", "is_synced", "parse_pick", "check_mode",
           "choose_targets", "removable", "label", "preview_record", "preview_mismatch"]
