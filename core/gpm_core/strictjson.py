# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""きびしい JSON の読み込み（レシピ用）。標準ライブラリだけで動く。

- NaN・Infinity を断る
- 同じ項目の2回書きを断る（Python の json は、黙って後の値を使うため）
- 大きさに上限をつける。リンクのファイルは読まない
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


class RecipeError(ValueError):
    """レシピが決まりに合わないときのエラー。"""


def _reject_constant(name):
    raise RecipeError(f"{name} は使えません")


def _no_duplicates(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise RecipeError(f"項目「{k}」が2回書かれています")
        d[k] = v
    return d


def load_json_text(text: str, max_bytes: int) -> Any:
    if len(text.encode("utf-8")) > max_bytes:
        raise RecipeError(f"レシピが大きすぎます（上限 {max_bytes // 1024}KB）")
    if text.startswith("\ufeff"):
        raise RecipeError("ファイルの先頭に BOM（見えない印）がついています。BOM なしの UTF-8 で保存し直してください")
    try:
        return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_duplicates)
    except RecipeError:
        raise
    except json.JSONDecodeError as e:
        raise RecipeError(f"JSON の書き方が違います（{e.lineno}行目 {e.colno}文字目）") from None
    except ValueError:                                   # 4300 けたを超える数など（Python の英語のエラーを出さない）
        raise RecipeError("JSON の中に、長すぎる数があります") from None


def read_text_file(path, max_bytes: int) -> str:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise RecipeError("レシピのファイルが見つかりません（リンクは使えません）")
    if p.stat().st_size > max_bytes:
        raise RecipeError(f"レシピが大きすぎます（上限 {max_bytes // 1024}KB）")
    return p.read_text(encoding="utf-8")


def keys(where: str, d: Any, required, optional=()) -> Dict[str, Any]:
    if not isinstance(d, dict):
        raise RecipeError(f"{where} は {{ }} の形で書いてください")
    unknown = set(d) - set(required) - set(optional)
    if unknown:
        raise RecipeError(f"{where} に知らない項目「{sorted(unknown)[0]}」があります")
    missing = [k for k in required if k not in d]
    if missing:
        raise RecipeError(f"{where} に「{missing[0]}」がありません")
    return d


def boolean(where: str, v: Any) -> bool:
    if not isinstance(v, bool):
        raise RecipeError(f"{where} は true か false で書いてください")
    return v


def array(where: str, v: Any, limit: int) -> list:
    if not isinstance(v, list):
        raise RecipeError(f"{where} は [ ] の形で書いてください")
    if len(v) > limit:
        raise RecipeError(f"{where} は {limit} 個までです（{len(v)} 個あります）")
    return v
