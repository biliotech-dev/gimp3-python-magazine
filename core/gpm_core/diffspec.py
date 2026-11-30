# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-58：2 枚の画像の画素差とテスト設定メモを作る（プラグインから別の GIMP は起動しない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import shlex
from typing import Dict, List, Optional, Tuple

from . import safety, text
from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_TOL = 20
NOTE = ("結果は目安です。このツールはプラグインの中から別の GIMP バッチテストを起動しません。"
        "2 枚の画像の画素差と、端末で流す確認メモを作っただけです。"
        "テストの合否は端末で実際のテストコマンドを実行して確かめてください")


class DiffSpecError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部起動はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_recursive_gimp() -> None:
    raise DiffSpecError("プラグインの中から別の GIMP バッチテストは起動しません。比較結果とテスト設定メモを作るだけです")


def naive_ignore_diff(diff_count: int) -> str:
    """失敗の見本：画素に差があっても確かめずに合格と言い切る。"""
    return f"合格（差 {diff_count} 画素は無視）"


def check_tol(tol: int) -> int:
    if isinstance(tol, bool) or not isinstance(tol, int) or tol < 0 or tol > MAX_TOL:
        raise DiffSpecError(f"許す色の差は 0〜{MAX_TOL} にしてください")
    return tol


def compare_rgba(buf_a: bytes, buf_b: bytes, w: int, h: int, tol: int = 2) -> Tuple[Dict[str, object], bytes]:
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        raise DiffSpecError(f"画像が大きすぎます（{MAX_PIXELS:,} 画素まで）")
    tol = check_tol(tol)
    if len(buf_a) != w * h * 4 or len(buf_b) != w * h * 4:
        raise DiffSpecError("2 枚の画像（レイヤー）の大きさをそろえてください")
    diff_pixels = 0
    max_delta = 0
    out = bytearray(w * h * 4)
    for i in range(0, w * h * 4, 4):
        d = max(abs(buf_a[i] - buf_b[i]),
                abs(buf_a[i + 1] - buf_b[i + 1]),
                abs(buf_a[i + 2] - buf_b[i + 2]),
                abs(buf_a[i + 3] - buf_b[i + 3]))
        if d > max_delta:
            max_delta = d
        if d > tol:
            diff_pixels += 1
            out[i:i + 4] = b"\xdc\x2d\x2d\xff"
        else:
            g = (buf_a[i] + buf_a[i + 1] + buf_a[i + 2]) // 3
            out[i:i + 4] = bytes((g, g, g, 255))
    info = {
        "total": w * h,
        "diff_pixels": diff_pixels,
        "max_delta": max_delta,
        "tol": tol,
        "sha_a": hashlib.sha256(buf_a).hexdigest()[:16],
        "sha_b": hashlib.sha256(buf_b).hexdigest()[:16],
        "passed": diff_pixels == 0,
    }
    return info, bytes(out)


def build_plan_text(label: str, info: Dict[str, object]) -> str:
    safe_label = safety.safe_filename(text.check_user_text("テスト名", label, 40), default="test_sample")
    cmd = ["python3", "tests/run_batch_test.py", "<GIMP>", f"tests/step04/test_{safe_label}.py", f"code/step04/gpm-{safe_label}"]
    return (
        f"テスト名：{safe_label}\n"
        f"総画素数：{info['total']}／差が出た画素：{info['diff_pixels']}（許容 {info['tol']}・最大差 {info['max_delta']}）\n"
        f"基準SHA256：{info['sha_a']}\n"
        f"比較SHA256：{info['sha_b']}\n"
        f"判定目安：{'一致(許容内)' if info['passed'] else '差あり'}\n"
        f"端末での実行例：{shlex.join(cmd)}\n"
    )


def describe(info: Dict[str, object]) -> List[str]:
    state = "許容内" if info["passed"] else "差あり"
    return [
        f"画素比較：{state}（差 {info['diff_pixels']} / {info['total']} 画素、最大差 {info['max_delta']}、許容 {info['tol']}）",
        NOTE,
    ]
