# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-53：コマンドライン（バッチモード）用の引数リストと確認計画を作る（シェルで直接実行はしない。GIMP なしで動く）。"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import Dict, List, Optional

from . import batch, safety, text
from . import selectai as S

NOTE = ("結果は目安です。このツールはプラグインの中から別の GIMP やシェルを実行しません。"
        "手順 JSON を検証して、shell=False 向けの安全な引数リストを作っただけです。"
        "実行する前に引数の内容を自分の目で確かめてください")


class CliRunnerError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部コマンド実行はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_shell_exec() -> None:
    raise CliRunnerError("shell=True での実行や、プラグインからの再帰起動は行いません。引数の見本を作るだけです")


def naive_shell_line(raw_path: str) -> str:
    """失敗の見本：引用符も検証もなしに文字列へつなげてシェルへ渡そうとする。"""
    return f"gimp -i -b {raw_path} --quit"


def build_plan(recipe_path, in_dir, out_dir, w: int = 80, h: int = 60) -> Dict[str, object]:
    """手順 JSON と入出力フォルダを確かめ、shell=False 用の引数リストと予測寸法を返す。"""
    if recipe_path is None or str(recipe_path).strip() == "":
        raise CliRunnerError("手順の JSON ファイルを選んでください")
    rp = Path(recipe_path)
    if rp.is_symlink() or not rp.is_file():
        raise CliRunnerError("手順の JSON は、リンクではない、ふつうのファイルを選んでください")
    try:
        recipe = batch.load_batch_file(rp)
        steps = recipe["steps"]
        in_p, out_p = batch.check_folders(in_dir, out_dir)
    except Exception as e:
        raise CliRunnerError(str(e)) from e
    for p in (rp, in_p, out_p):
        text.check_user_text("パス", str(p), 240)
    pw, ph = batch.planned_size(w, h, steps)
    argv = [
        "gimp",
        "-i",
        "--batch-interpreter=python-fu-eval",
        "-b",
        f"# recipe={rp.name} in={in_p.name} out={out_p.name}",
        "--quit",
    ]
    return {
        "steps": steps,
        "summary": batch.describe(steps),
        "planned_size": f"{pw}×{ph}",
        "argv": argv,
        "shell_preview": shlex.join(argv),
    }


def describe(plan: Dict[str, object]) -> List[str]:
    return [
        f"手順（{plan['summary']}）・見込み {plan['planned_size']} の引数リストを作りました（実行はしない）",
        NOTE,
    ]
