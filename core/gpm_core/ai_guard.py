# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""AI・従量課金 API を呼ぶときの費用の安全装置（core.ai_runner の手前に置く決まり）。

この雑誌の決まり（DESIGN.md「AI と従量課金 API の決まり」、docs/security-guide.md T11・T12）：

- 既定は、ネットにつながず、本物の API も呼ばない。テストは偽の相手（FakeProvider）だけを使う。
- 本物を呼ぶ道は、環境変数 GPM_AI_ALLOW_REAL_CALLS=1 で、はっきり許したときだけ開く。
- 許したときも、呼ぶ回数・出力の上限（max output tokens）・入力の長さ・時間に、かたい上限がある。
  環境変数で上限より大きくしようとしても、上限で止める（大きくはできない）。
- 1 回でも失敗したら、そこで止まり、やり直さない（429 や課金のエラーも同じ）。
- この部品は API キーを読まない。キーを読むのは、本物を許したあとの、各回の相手の部品だけ（get_secret）。
- この部品にはネットにつなぐコードがない（tests/repo で、core にネットの部品の import がないことを見る）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Mapping, Optional

ENV_ALLOW = "GPM_AI_ALLOW_REAL_CALLS"
ENV_MAX_CALLS = "GPM_AI_MAX_CALLS"
ENV_MAX_OUTPUT = "GPM_AI_MAX_OUTPUT_TOKENS"
ENV_TIMEOUT = "GPM_AI_TIMEOUT_SEC"

# かたい上限（環境変数でもこれより大きくはできない）
HARD_MAX_CALLS = 2            # 1 回の実行で呼べる回数
HARD_MAX_OUTPUT_TOKENS = 2048
HARD_TIMEOUT_SEC = 60
HARD_MAX_INPUT_CHARS = 8000

DEFAULT_MAX_CALLS = 1
DEFAULT_MAX_OUTPUT_TOKENS = 512
DEFAULT_TIMEOUT_SEC = 30


class AiGuardError(RuntimeError):
    """AI の呼び出しを止めたときのエラー。理由を日本語で伝える。"""


class RealCallsNotAllowed(AiGuardError):
    pass


class BudgetExceeded(AiGuardError):
    pass


class GuardStopped(AiGuardError):
    pass


def _small_int(env: Mapping[str, str], name: str, default: int, hard: int) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    if not raw.isdigit() or not 1 <= int(raw) <= 10 ** 6:
        raise AiGuardError(f"{name} は 1 以上の整数にしてください（いまは {raw!r}）")
    return min(int(raw), hard)


@dataclass(frozen=True)
class Budget:
    real_allowed: bool
    max_calls: int
    max_output_tokens: int
    timeout_sec: int
    max_input_chars: int = HARD_MAX_INPUT_CHARS

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Budget":
        """環境変数から上限を読む。許可は "1" ちょうどのときだけ（"true" や "yes" では開かない）。"""
        return cls(real_allowed=env.get(ENV_ALLOW) == "1",
                   max_calls=_small_int(env, ENV_MAX_CALLS, DEFAULT_MAX_CALLS, HARD_MAX_CALLS),
                   max_output_tokens=_small_int(env, ENV_MAX_OUTPUT, DEFAULT_MAX_OUTPUT_TOKENS, HARD_MAX_OUTPUT_TOKENS),
                   timeout_sec=_small_int(env, ENV_TIMEOUT, DEFAULT_TIMEOUT_SEC, HARD_TIMEOUT_SEC))

    def describe(self) -> str:
        state = "本物の API を許可" if self.real_allowed else "本物の API は呼ばない（偽の相手だけ）"
        return (f"{state}／呼ぶ回数 {self.max_calls} 回まで／出力 {self.max_output_tokens} トークンまで／"
                f"1 回 {self.timeout_sec} 秒まで／入力 {self.max_input_chars} 文字まで")


@dataclass
class FakeProvider:
    """テスト用の偽の相手。ネットにつながず、決まった答えを返す。呼ばれた中身を記録する。"""
    reply: str = "（偽の答え）"
    fail_on: Optional[int] = None          # この回数目で、429 のような失敗をまねる
    calls: List[Dict] = field(default_factory=list)
    is_real: bool = False

    def __call__(self, prompt: str, *, max_output_tokens: int, timeout_sec: int) -> str:
        self.calls.append({"prompt": prompt, "max_output_tokens": max_output_tokens, "timeout_sec": timeout_sec})
        if self.fail_on is not None and len(self.calls) == self.fail_on:
            raise RuntimeError("429 Too Many Requests（偽の失敗）")
        return self.reply[: max_output_tokens * 4]


class Guard:
    """相手（provider）を包んで、上限と「1 回失敗したら止まる」を守らせる。"""

    def __init__(self, provider: Callable, budget: Budget):
        if getattr(provider, "is_real", True) and not budget.real_allowed:
            raise RealCallsNotAllowed(f"本物の API は呼びません。呼ぶときは {ENV_ALLOW}=1 をはっきり設定してください")
        self.provider = provider
        self.budget = budget
        self.count = 0
        self.stopped: Optional[str] = None

    def call(self, prompt: str) -> str:
        if self.stopped:
            raise GuardStopped(f"前の失敗で止めています（{self.stopped}）。やり直しはしません")
        if not isinstance(prompt, str) or not prompt.strip():
            raise AiGuardError("送る文が空です")
        if len(prompt) > self.budget.max_input_chars:
            raise BudgetExceeded(f"送る文が長すぎます（上限 {self.budget.max_input_chars} 文字）")
        if self.count >= self.budget.max_calls:
            raise BudgetExceeded(f"呼ぶ回数の上限（{self.budget.max_calls} 回）に来たので止めます")
        self.count += 1
        try:
            return self.provider(prompt, max_output_tokens=self.budget.max_output_tokens,
                                 timeout_sec=self.budget.timeout_sec)
        except Exception as e:  # noqa: BLE001  どんな失敗でも止める
            self.stopped = type(e).__name__
            raise GuardStopped(f"呼び出しが失敗したので、ここで止めます（{type(e).__name__}）。自動のやり直しはしません") from None
