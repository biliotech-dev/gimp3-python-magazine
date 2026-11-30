# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-54：チャット貼り付け用にメタデータなしの PNG と添え文メモを作る（Webhook 送信はしない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List, Optional

from . import ledger, safety, text
from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_NOTE_LEN = 200
NOTE = ("結果は目安です。このツールは Slack や Discord の Webhook へ送信しません。"
        "Webhook URL の保存や読み取りもしません。メタデータを外した PNG と添え文メモを出しただけです。"
        "貼り付ける前に、画像の中身と送信先チャンネルを自分の目で確かめてください")


class ChatPrepError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部送信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_webhook_send() -> None:
    raise ChatPrepError("Slack や Discord の Webhook へ自動送信しません。手元に控えを作るだけです")


def naive_embed_webhook(url: str) -> str:
    """失敗の見本：Webhook URL をコードや設定にそのまま書こうとする。"""
    if not url:
        raise ChatPrepError("空です")
    return url[:24] + "..."


def check_caption(raw: str) -> str:
    s = text.check_user_text("添え文", raw, MAX_NOTE_LEN)
    low = s.lower()
    if "hooks.slack.com" in low or "discord.com/api/webhooks" in low:
        raise ChatPrepError("添え文に Webhook URL を入れないでください")
    if "@everyone" in low or "@here" in low or "<!channel>" in low:
        raise ChatPrepError("全体通知（@everyone / @here / <!channel>）は入れないでください")
    return s


def check_dest_dir(folder) -> Path:
    if folder is None or str(folder).strip() == "":
        raise ChatPrepError("保存先のフォルダを選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise ChatPrepError("保存先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def note_text(png_name: str, caption: str, png_bytes: bytes, w: int, h: int) -> str:
    digest = hashlib.sha256(png_bytes).hexdigest()[:16]
    return (
        f"画像：{png_name}（{w}×{h}、{len(png_bytes)} bytes、SHA256={digest}、メタデータなし）\n"
        f"添え文：{caption}\n"
        "確認：送信先チャンネル・写り込み・個人情報を人の目で確かめてから貼ってください\n"
    )


def describe(caption: str, w: int, h: int) -> List[str]:
    return [
        f"チャット用控え（{w}×{h}、メタデータなし・添え文 {len(caption)} 文字）の準備をしました（送信はしない）",
        NOTE,
    ]
