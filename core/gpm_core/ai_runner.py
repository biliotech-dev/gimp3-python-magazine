# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""AI のツールに頼む係（core.ai_runner）。最初の使い道は、背景を消すためのマスク作り（3-4）。

決まり（DESIGN.md 7.1・ai_guard.py）：
- 既定は、本物の AI を呼ばない。手元の「単色の背景」（AI ではない計算）か、テストの偽の相手だけ。
- 本物（rembg を自分のパソコンで動かす）は、GPM_AI_ALLOW_REAL_CALLS=1 のときだけ。
  回数と時間の上限は ai_guard.Budget。1 回でも失敗したら止まり、やり直さない。
- rembg に渡すモデルは、名前を決めた 2 つだけ（商用で使える表示のもの）。rembg の既定のモデル
  （BRIA RMBG-2.0。商用は有料の契約が要る）や、クラウドの API に送るモデルは使わない。
- モデルのファイルが手元になければ動かさない（その場でダウンロードさせない）。
- rembg に渡す環境変数から、API キーなど（…_API_KEY・…_TOKEN・…_SECRET）とハッシュ確認を切る変数を消す。
- この部品はネットにつながない。キーも読まない。
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

from . import pngio
from .ai_guard import Budget, BudgetExceeded, GuardStopped, RealCallsNotAllowed, ENV_ALLOW
from .safety import run_command

MAX_SIDE = 1024                 # AI に渡す画像の長い辺（大きければ縮めて渡し、マスクを戻す）
ALLOWED_MODELS = {              # 2026-11-17 に配布元のリポジトリのライセンス表示を確認
    "u2net": "U-2-Net・Apache-2.0",
    "birefnet-general": "BiRefNet・MIT",
}
DROP_ENV = re.compile(r"(_API_KEY|_TOKEN|_SECRET)$|^MODEL_CHECKSUM_DISABLED$")


class AiRunnerError(RuntimeError):
    pass


def inference_size(w: int, h: int, max_side: int = MAX_SIDE) -> Tuple[int, int]:
    """AI に渡す大きさ。長い辺が max_side より大きければ、比を保って縮める。"""
    r = min(1.0, max_side / max(w, h))
    return max(1, round(w * r)), max(1, round(h * r))


# ---- 手元の計算：単色の背景（AI ではない。テストの偽の相手も兼ねる） ----------------

def border_color(px) -> Tuple[int, int, int]:
    """外周の画素の、色ごとの真ん中の値。"""
    h, w = len(px), len(px[0])
    edge = px[0] + px[-1] + [px[y][0] for y in range(h)] + [px[y][w - 1] for y in range(h)]
    return tuple(sorted(p[i] for p in edge)[len(edge) // 2] for i in range(3))


def solid_mask(px, threshold: int = 40, soft: bool = True) -> List[bytes]:
    """背景の色からの離れ具合でマスクを作る（255 が残す、0 が消す）。

    soft=True：threshold〜threshold×4 のあいだは、なだらかに（縁の混ざった画素は少しだけ残る）
    soft=False：threshold より離れていれば、全部残す（失敗の見本）
    """
    bg = border_color(px)
    lo, hi = threshold, threshold * 4
    rows = []
    for line in px:
        out = bytearray(len(line))
        for x, (r, g, b, a) in enumerate(line):
            d = ((r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2) ** 0.5
            if soft:
                v = 0 if d <= lo else 255 if d >= hi else round((d - lo) * 255 / (hi - lo))
            else:
                v = 255 if d > lo else 0
            out[x] = v * a // 255
        rows.append(bytes(out))
    return rows


class SolidBackground:
    """単色の背景（白い紙の上の物撮りなど）を消すマスクを作る。AI ではないので、許可なしで使える。"""
    is_real = False
    name = "単色の背景（AI なし）"

    def __init__(self, threshold: int = 40, soft: bool = True):
        if isinstance(threshold, bool) or not isinstance(threshold, int) or not 5 <= threshold <= 100:
            raise AiRunnerError("背景との色の差は 5〜100 の整数にしてください")
        self.threshold, self.soft = threshold, soft

    def segment(self, src: Path, dst: Path, timeout_sec: int) -> None:
        w, h, ch, rows = pngio.read(Path(src).read_bytes())
        px = pngio.to_rgba(w, ch, rows)
        Path(dst).write_bytes(pngio.write(w, h, 1, solid_mask(px, self.threshold, self.soft)))


# ---- 本物：自分のパソコンの rembg（許可したときだけ） ------------------------------

def model_file(model: str, env: Mapping[str, str]) -> Optional[Path]:
    """手元にあるモデルのファイル（rembg の置き場所の決まり）。なければ None。"""
    home = Path(env.get("HOME") or "~").expanduser()
    bases = [Path(env[k]) for k in ("U2NET_HOME", "REMBG_HOME") if env.get(k)]
    bases.append(Path(env["XDG_DATA_HOME"]) / "rembg" if env.get("XDG_DATA_HOME") else home / ".rembg")
    for b in bases:
        for p in (b / "models" / model / f"{model}.onnx", b / f"{model}.onnx"):
            if p.is_file():
                return p
    legacy = home / ".u2net" / f"{model}.onnx"
    return legacy if legacy.is_file() else None


def child_env(env: Mapping[str, str]) -> Dict[str, str]:
    """rembg に渡す環境変数。API キーなどと、ハッシュ確認を切る変数を消す。"""
    return {k: v for k, v in env.items() if not DROP_ENV.search(k)}


def rembg_command(exe: str, model: str, src: Path, dst: Path) -> List[str]:
    return [exe, "i", "-om", "-m", model, str(src), str(dst)]


class RembgCommand:
    """自分のパソコンに入れた rembg を、別のプロセスで動かす（要実機確認）。"""
    is_real = True
    name = "rembg（自分のパソコンの AI）"

    def __init__(self, exe: str, model: str, env: Optional[Mapping[str, str]] = None):
        self.env = dict(os.environ if env is None else env)
        if model not in ALLOWED_MODELS:
            raise AiRunnerError(f"モデル「{model[:30]}」は使いません。使えるのは {'・'.join(ALLOWED_MODELS)} だけです"
                                "（rembg の既定のモデルは、商用に有料の契約が要ります）")
        if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():
            raise AiRunnerError("rembg の実行ファイルを、絶対パスで選んでください（見つかりません）")
        if model_file(model, self.env) is None:
            raise AiRunnerError(f"モデル「{model}」のファイルが手元にありません。配布元から入れて、"
                                "ハッシュ値を確かめてから使ってください（その場ではダウンロードさせません）")
        self.exe, self.model = exe, model

    def segment(self, src: Path, dst: Path, timeout_sec: int) -> None:
        res = run_command(rembg_command(self.exe, self.model, src, dst), timeout=timeout_sec,
                          env=child_env(self.env))
        if res.returncode != 0:
            raise AiRunnerError(f"rembg が失敗しました（終了コード {res.returncode}）")


# ---- 係：上限と「1 回失敗したら止まる」 ---------------------------------------------

class Runner:
    def __init__(self, provider, budget: Budget):
        if getattr(provider, "is_real", True) and not budget.real_allowed:
            raise RealCallsNotAllowed(f"本物の AI は呼びません。呼ぶときは {ENV_ALLOW}=1 をはっきり設定してください")
        self.provider, self.budget = provider, budget
        self.count = 0
        self.stopped: Optional[str] = None

    def segment(self, src: Path, dst: Path) -> None:
        if self.stopped:
            raise GuardStopped(f"前の失敗で止めています（{self.stopped}）。やり直しはしません")
        if self.count >= self.budget.max_calls:
            raise BudgetExceeded(f"呼ぶ回数の上限（{self.budget.max_calls} 回）に来たので止めます")
        self.count += 1
        try:
            self.provider.segment(Path(src), Path(dst), self.budget.timeout_sec)
        except Exception as e:  # noqa: BLE001
            self.stopped = type(e).__name__
            raise GuardStopped(f"マスク作りが失敗したので、ここで止めます（{type(e).__name__}：{str(e)[:80]}）。"
                               "自動のやり直しはしません") from None


# ---- 返ってきたマスクの確かめと、GIMP に渡す形 ----------------------------------------

def read_mask(data: bytes, w: int, h: int) -> List[bytes]:
    """マスクを確かめて、1 行ずつの 0〜255 にする。大きさが違えば断る。"""
    mw, mh, ch, rows = pngio.read(data)
    if (mw, mh) != (w, h):
        raise AiRunnerError(f"マスクの大きさが違います（渡した {w}×{h}、返った {mw}×{mh}）")
    if ch == 1:
        return [bytes(r) for r in rows]
    if ch in (2, 4):                       # α のある形なら、α をマスクにする
        return [bytes(r[ch - 1::ch]) for r in rows]
    raise AiRunnerError("マスクは、グレーか α のある PNG にしてください")


def mask_from_cutout_naive(rows_rgba) -> List[bytes]:
    """失敗の見本：切り抜いた画像（RGBA）の明るさを、マスクにする（使わない）。"""
    return [bytes(round(0.299 * r + 0.587 * g + 0.114 * b) for r, g, b, _a in line) for line in rows_rgba]


def alpha_png(mask: List[bytes]) -> bytes:
    """マスクを「白で、α がマスク」の PNG にする（GIMP で α から選択範囲を作るため）。"""
    rows = [bytes(v for m in line for v in (255, 255, 255, m)) for line in mask]
    return pngio.write(len(mask[0]), len(mask), 4, rows)


def fringe_count(px, mask: List[bytes], light: int = 170) -> int:
    """全部残した（255）のに明るい（背景の白が混ざった）画素の数。暗い背景に置くと白いフチになる。"""
    n = 0
    for line, m in zip(px, mask):
        for (r, g, b, _a), v in zip(line, m):
            if v == 255 and (r + g + b) / 3 > light:
                n += 1
    return n
