# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-43：画像の明るさと大きさのメモから alt 用 CSV を書く（画像説明のモデルは動かさない。GIMP なしで動く）。

- 画像の幅・高さ・向き・平均の明るさ・色みだけを手元で測る
- 画像説明のモデルや有料 API は呼ばず（GPM_AI_ALLOW_REAL_CALLS=1 でも開かない）、キーも読まない
- alt の欄は人の目で書く下書き印のまま CSV に出す（人が見て確かめてから使う）
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from . import selectai as S
from .ledger import report_csv

MAX_PIXELS = 1_000_000
MAX_NAME = 120
NOTE = ("結果は目安です。このツールは画像説明のモデルを動かしていません。"
        "大きさ・向き・明るさの色みを測って alt 用の下書き CSV を作っただけです。"
        "画像の説明文は人の目で書き、個人情報や写り込みがないか確かめてから使ってください")


class AltMemoError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise AltMemoError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise AltMemoError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_caption() -> None:
    raise AltMemoError("画像説明のモデルや有料 API は呼びません。大きさ・明るさのメモから下書き CSV を作るだけです")


def naive_would_send(url: str, sent: List[str]) -> None:
    """失敗の見本：送り先の URL を確かめずに記録する（実際には送らない）。"""
    sent.append(str(url))


def measure(data: bytes, w: int, h: int, name: str = "画像") -> Dict[str, str]:
    """大きさ・向き・明るさ・色みだけを測って辞書で返す。"""
    check_size(w, h)
    if len(data) != w * h * 4:
        raise AltMemoError("画素の数が合いません")
    clean_name = (name or "画像").strip()[:MAX_NAME] or "画像"
    sr = sg = sb = cnt = 0
    for i in range(w * h):
        r, g, b, a = data[i * 4:i * 4 + 4]
        if a >= 8:
            sr += r
            sg += g
            sb += b
            cnt += 1
    if cnt == 0:
        raise AltMemoError("不透明な画素がありません")
    mr, mg, mb = sr // cnt, sg // cnt, sb // cnt
    luma = (mr * 3 + mg * 6 + mb) // 10
    aspect = "正方形" if w == h else ("横長" if w > h else "縦長")
    tone = "明るい" if luma >= 170 else ("暗い" if luma <= 85 else "中間")
    if max(mr, mg, mb) - min(mr, mg, mb) < 18:
        tint = "無彩色寄り"
    elif mr >= mg and mr >= mb:
        tint = "赤み"
    elif mg >= mr and mg >= mb:
        tint = "緑み"
    else:
        tint = "青み"
    return {
        "name": clean_name,
        "size": f"{w}×{h}",
        "aspect": aspect,
        "tone": f"{tone}（平均 {luma}）",
        "tint": tint,
        "alt_draft": "【要記入：人が見て書く】",
        "tags": f"{aspect},{tone},{tint}",
    }


def csv_rows(items: Sequence[Dict[str, str]]) -> List[List[str]]:
    if not items:
        raise AltMemoError("書き出すメモがありません")
    rows: List[List[str]] = [[
        "対象", "大きさ", "向き", "明るさの目安", "色みの目安", "altの下書き（人の目で書く）", "手元タグ候補",
    ]]
    for it in items:
        rows.append([
            it["name"], it["size"], it["aspect"], it["tone"],
            it["tint"], it["alt_draft"], it["tags"],
        ])
    return rows


def build_csv(items: Sequence[Dict[str, str]]) -> str:
    return report_csv(csv_rows(items))


def describe(it: Dict[str, str]) -> str:
    return (f"{it['size']}・{it['aspect']}・{it['tone']}・{it['tint']} のメモを作りました"
            "（画像説明のモデルは動かしていない）")
