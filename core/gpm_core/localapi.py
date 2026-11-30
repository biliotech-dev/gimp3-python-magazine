# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-2：ローカル API の受付仕様と安全検査を作る（常駐サーバーは立てない・通信部品は import しない。GIMP なしで動く）。"""
from __future__ import annotations

import json
import os
import shlex
import stat
from pathlib import Path
from typing import Dict, List, Optional

from . import safety, text
from . import selectai as S

MAX_JSON_BYTES = 64_000
ALLOWED_HOSTS = frozenset({"127.0.0.1"})
ALLOWED_ACTIONS = frozenset({"resize_preview", "export_png_strip"})
NOTE = ("結果は目安です。このツールは常駐サーバーや待ち受けポートを開きません。"
        "設定仕様と安全検査の結果を手元に出しただけです。"
        "実際に外部から呼び出す窓口を立てるときは 127.0.0.1 限定・停止手順の確認が必要です")


class LocalApiError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_bind_all() -> str:
    """失敗の見本：0.0.0.0 で待ち受けて同じ LAN の別端末へ窓口をさらす。"""
    return "0.0.0.0:8765"


def refuse_start_daemon() -> None:
    raise LocalApiError("プラグインの中からローカル HTTP サーバーを常駐起動しません。受付仕様の検査とメモ作成だけを行います")


def check_spec_file(spec_path) -> Path:
    if spec_path is None or str(spec_path).strip() == "":
        raise LocalApiError("受付仕様 JSON ファイルを選んでください")
    p = Path(spec_path)
    if p.is_symlink() or not p.is_file():
        raise LocalApiError("受付仕様 JSON は、リンクではない、ふつうのファイルを選んでください")
    return p


def load_spec(spec_path) -> Dict[str, object]:
    p = check_spec_file(spec_path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise LocalApiError("リンクまたは開けないファイルは読みません") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise LocalApiError("ふつうのファイルだけを読みます")
        if st.st_size > MAX_JSON_BYTES:
            raise LocalApiError(f"仕様 JSON が大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
        raw = f.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise LocalApiError(f"仕様 JSON が大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise LocalApiError(f"JSON の形が正しくありません: {e}") from e
    if not isinstance(obj, dict):
        raise LocalApiError("JSON の最上位はオブジェクトにしてください")
    return obj


def validate_spec(obj: Dict[str, object], port: int = 8765) -> Dict[str, object]:
    host = str(obj.get("bind_host", "")).strip()
    if host not in ALLOWED_HOSTS:
        raise LocalApiError(f"待ち受け先は 127.0.0.1 だけにしてください: {host or '未指定'}")
    try:
        pnum = int(obj.get("port", port))
    except (TypeError, ValueError) as e:
        raise LocalApiError("ポート番号は 1024〜65535 の整数にしてください") from e
    if pnum < 1024 or pnum > 65535:
        raise LocalApiError("ポート番号は 1024〜65535 の整数にしてください")
    action = str(obj.get("action", "")).strip()
    if action not in ALLOWED_ACTIONS:
        raise LocalApiError(f"許可していない処理名です（{', '.join(sorted(ALLOWED_ACTIONS))} のみ）: {action or '未指定'}")
    if "api_key" in obj or "secret" in obj or "token" in obj:
        raise LocalApiError("JSON の中に秘密の値（api_key / secret / token）を書かないでください。環境変数や鍵の保管庫から渡します")
    try:
        max_items = int(obj.get("max_items", 5))
    except (TypeError, ValueError) as e:
        raise LocalApiError("1 回の処理件数上限は 1〜20 の整数にしてください") from e
    if max_items < 1 or max_items > 20:
        raise LocalApiError("1 回の処理件数上限は 1〜20 の整数にしてください")
    label = text.check_user_text("窓口名", str(obj.get("name", "local-worker")), 40)
    cmd = ["gimp", "-i", "--batch-interpreter=python-fu-eval", "-b", f"# localapi={label} action={action}", "--quit"]
    return {
        "name": safety.safe_filename(label, default="local-worker"),
        "bind_host": host,
        "port": pnum,
        "action": action,
        "max_items": max_items,
        "consent_required": True,
        "cmd_preview": shlex.join(cmd),
    }


def build_plan_text(validated: Dict[str, object], env_hint: str = "") -> str:
    masked = safety.mask_secret(env_hint) if env_hint else "未設定"
    lines = [
        f"窓口名: {validated['name']}",
        f"許可ホスト: {validated['bind_host']}:{validated['port']}（外部公開しない）",
        f"許可処理: {validated['action']}（上限 {validated['max_items']} 件／実行前に都度同意）",
        f"秘密情報マスク例: {masked}",
        f"呼び出しメモ（shell=False）: {validated['cmd_preview']}",
        "止め方: 常駐起動したプロセスは Ctrl+C または PID 指定の終了で確認する（このプラグインからは起動しない）",
        "注意: 結果のファイルは別名で保存し、元の画像を上書きしません。",
    ]
    return "\n".join(lines) + "\n"


def describe(validated: Dict[str, object]) -> List[str]:
    return [
        f"窓口検査：{validated['bind_host']}:{validated['port']} / {validated['action']}（上限 {validated['max_items']} 件）",
        NOTE,
    ]
