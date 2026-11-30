# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-10：文章で塗る・広げるツールは、この部品では動かない。

- 生成のモデルも、有料の API も、この部品では呼ばない。モデルをその場で取ることも、
  ネットに画像や文章を送ることもない（GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
- API キーは読まない。キーを置く場所もない
- 結果の画像は作らない。断りと、選択範囲の大きさの目安だけを返す
"""
from __future__ import annotations

from typing import List, Optional

from . import selectai as S

NOTE = ("このツールは、文章から画像を作ったり、選択範囲を広げたりしません。"
        "モデルを取らず、API も呼ばず、画像も文章もネットに送りません")
MAX_PROMPT = 400


class GenError(ValueError):
    pass


def refuse_generate(prompt: Optional[str] = None, url: Optional[str] = None,
                    model: Optional[str] = None) -> None:
    """文章・URL・モデルを渡されても、この回では動かさない。"""
    S.refuse_real_model(url or model or (prompt if prompt and prompt.startswith(("http://", "https://")) else None))
    raise GenError("このツールは、文章から画像を作りません。モデルをその場で取ることも、API を呼ぶことも、画像を送ることもありません")


def naive_would_send(url: str, sent: list) -> None:
    """失敗の見本：送り先の URL を、確認せずにリストへ足す（実際には送らない）。"""
    sent.append(str(url))


def describe_refusal(w: int, h: int, selected: int, prompt: Optional[str]) -> List[str]:
    S.check_size(w, h)
    plen = len(prompt or "")
    if plen > MAX_PROMPT:
        raise GenError(f"文章が長すぎます（{MAX_PROMPT} 文字まで）。このツールは、長くても送りません")
    return [
        f"選択範囲の画素 {selected}（{w}×{h} のうち {100.0 * selected / (w * h):.1f}%）",
        f"文章の長さ {plen} 文字（このツールは送りません）",
        NOTE,
    ]


__all__ = [
    "NOTE", "MAX_PROMPT", "GenError", "refuse_generate", "naive_would_send", "describe_refusal",
]
