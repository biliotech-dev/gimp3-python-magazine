# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-49：書き出した記事一覧の JSON から見出し画像を作る（Notion API は使わない。GIMP なしで動く）。"""
from __future__ import annotations

from typing import Dict, List, Optional

from . import ledger, safety, strictjson, text
from . import selectai as S

MAX_BYTES = 65_536
MAX_ITEMS = 20
NOTE = ("結果は目安です。このツールは Notion API やトークンを使いません。"
        "手元へ書き出した JSON から見出し画像を作っただけです。"
        "最後は、自分の目で確かめてください")


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや有料 API、外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


class DbBannerError(ValueError):
    pass


def refuse_notion_api(path: Optional[str] = None) -> None:
    """Notion API 呼び出しやトークンの埋め込みは行わない。"""
    S.refuse_real_model(path)
    raise DbBannerError("Notion API やトークンは使いません。手元へ書き出した JSON を選んでください")


def naive_embed_token(tok: str) -> str:
    """失敗の見本：コードや設定にトークン文字列をそのまま書こうとする。"""
    if not tok:
        raise DbBannerError("空です")
    return tok[:4] + "..."


def load_items(path) -> List[Dict[str, str]]:
    """手元の記事一覧 JSON（{"items": [{"title": ..., "tag": ...}]}）を読む。"""
    if path is None or str(path).strip() == "":
        raise DbBannerError("記事一覧の JSON ファイルを選んでください")
    try:
        raw = strictjson.read_text_file(path, MAX_BYTES)
        data = strictjson.load_json_text(raw, MAX_BYTES)
        top = strictjson.keys("記事一覧 JSON", data, ("items",))
        arr = strictjson.array("items", top["items"], MAX_ITEMS)
    except Exception as e:
        raise DbBannerError(str(e)) from e
    if not arr:
        raise DbBannerError("items が空です")
    out: List[Dict[str, str]] = []
    for i, entry in enumerate(arr, 1):
        try:
            obj = strictjson.keys(f"items[{i}]", entry, ("title",), ("tag",))
        except Exception as e:
            raise DbBannerError(str(e)) from e
        title = text.check_user_text(f"items[{i}].title", obj["title"], 48)
        tag_raw = obj.get("tag", "記事")
        tag = text.check_user_text(f"items[{i}].tag", tag_raw, 20)
        fname = safety.safe_filename(f"{i:02d}_{tag}_{title}.png", default=f"banner_{i:02d}.png")
        if not fname.lower().endswith(".png"):
            fname += ".png"
        out.append({"index": str(i), "title": title, "tag": tag, "file": fname})
    return out


def rows_for_csv(items: List[Dict[str, str]]) -> List[List[str]]:
    out = [["番号", "タグ", "題名", "予定ファイル名"]]
    for it in items:
        out.append([
            ledger.cell_safe(it["index"]),
            ledger.cell_safe(it["tag"]),
            ledger.cell_safe(it["title"]),
            ledger.cell_safe(it["file"]),
        ])
    return out


def describe(items: List[Dict[str, str]]) -> List[str]:
    return [
        f"JSON から {len(items)} 件の見出し画像を作る準備をしました（Notion API は使わない）",
        NOTE,
    ]
