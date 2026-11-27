# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# -*- coding: utf-8 -*-
"""安全のための共通関数（core.platform の一部）。標準ライブラリだけで動く。

どのプラグインも、ファイルの保存・外部コマンド・秘密情報の読み込みは
必ずこのモジュールを通す。理由は docs/security-guide.md を参照。
"""
from __future__ import annotations

import os
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Iterable, Optional, Sequence

# ---- 1. ファイル名とパス -------------------------------------------------

# Windowsで使えない名前（大文字小文字を区別しない）
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                     *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10)),
                     *(f"{p}{d}" for p in ("COM", "LPT") for d in "\u00b9\u00b2\u00b3")}   # COM¹ などの上つき数字も
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_NAME_LENGTH = 150


class UnsafePathError(ValueError):
    """保存先が決められた場所の外を指しているときのエラー。"""


def is_hidden_char(c: str) -> bool:
    """見えない文字か：制御文字（Cc）と、書式の文字（Cf。文字の向きを変える U+202E・U+2066〜2069、幅のない U+200B〜200F など）。"""
    return unicodedata.category(c) in ("Cc", "Cf")


def has_hidden_chars(text: str) -> bool:
    return any(is_hidden_char(c) for c in text)


def clean_text(text: str, repl: str = "?") -> str:
    """画面や結果の文に出すために、見えない文字を repl にかえる。"""
    return "".join(repl if is_hidden_char(c) else c for c in text)


# 空白に見えるのに、空白（isspace）でも書式の文字（Cf）でもない文字（ハングルの埋め字・点字の空白・結合の文字 U+034F）
FILLER_CHARS = frozenset("\u115f\u1160\u3164\uffa0\u2800\u034f")


def is_blank_char(c: str) -> bool:
    """画面で何も見えない文字か：空白（全角空白・NBSP を含む）、見えない文字、結合の文字だけのもの（Mn・Me。U+034F など）、埋め字。"""
    return c.isspace() or is_hidden_char(c) or c in FILLER_CHARS or unicodedata.category(c) in ("Zs", "Zl", "Zp", "Mn", "Me")


def looks_empty(text: str) -> bool:
    """見えない・空白に見える文字だけでできているか（空の文字列も含む）。"""
    return all(is_blank_char(c) for c in text)


def safe_filename(name: str, default: str = "output") -> str:
    """どのOSでも使える、安全なファイル名にする（フォルダの区切りは消す）。"""
    name = unicodedata.normalize("NFC", name or "")
    if looks_empty(name):              # 全角空白・NBSP・U+3164 などだけの名前は、一覧で空に見えるので、最初の名前にする
        return default
    name = clean_text(name, "_")       # 見えない文字（U+202E で拡張子を逆に見せる手口など）
    name = "".join("_" if c in FILLER_CHARS else c for c in name)
    name = _BAD_CHARS.sub("_", name)
    name = _strip_edges(name)          # 先頭・末尾の点と空白（隠しファイル化・Windowsの不具合）。全角空白・NBSP も
    if not name or looks_empty(name):
        name = default
    stem = name.split(".")[0].rstrip(" ").upper()      # 「con .txt」のように、点の前の空白があっても予約名
    if stem in _WINDOWS_RESERVED:
        name = "_" + name
    return name[:MAX_NAME_LENGTH]


def _strip_edges(name: str) -> str:
    i, j = 0, len(name)
    while i < j and (name[i] == "." or name[i].isspace()):
        i += 1
    while j > i and (name[j - 1] == "." or name[j - 1].isspace()):
        j -= 1
    return name[i:j]


def safe_join(base: os.PathLike | str, *parts: str) -> Path:
    """base の中に収まるパスだけを返す。外に出る（../ や絶対パス）ならエラー。

    一括処理の保存先や、zipの展開先を決めるときに使う（パストラバーサル・zip slip 対策）。
    """
    base_path = Path(base).resolve()
    target = base_path.joinpath(*parts).resolve()
    try:
        target.relative_to(base_path)
    except ValueError:
        raise UnsafePathError(f"保存先が {base_path} の外を指しています: {target}") from None
    return target


def no_overwrite_path(path: os.PathLike | str) -> Path:
    """同じ名前のファイルがあれば「名前 (2).png」のように別の名前にする（上書き防止）。"""
    p = Path(path)
    if not p.exists():
        return p
    for i in range(2, 10000):
        candidate = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"空いている名前が見つかりません: {p}")


def chosen_base(path: os.PathLike | str) -> Path:
    """利用者が選んだフォルダを、1 回だけ本当の場所に直す。

    選んだフォルダより上のリンク（macOS の /tmp→/private/tmp、~/Dropbox→~/Library/CloudStorage/Dropbox など）は、
    OS や同期のアプリ、本人が置いたものなので、ここで解いてから使う。見つからなければ FileNotFoundError。
    """
    p = Path(path)
    if not p.is_absolute():
        raise ValueError("フォルダは絶対パスで選んでください")
    return Path(os.path.realpath(p, strict=True))


def child_no_link(base: Path, *names: str) -> Path:
    """base から下は、1 段ずつリンクを断る（共有フォルダや、もらったフォルダの中に置かれたリンク対策）。"""
    p = Path(base)
    for n in names:
        if n in ("", ".", "..") or "/" in n or "\\" in n:
            raise ValueError("名前の形がちがいます")
        p = p / n
        if p.is_symlink():
            raise ValueError(f"「{n}」がリンクです。リンクは使いません")
    return p


# ---- 2. 画像の大きさ（解凍爆弾対策） ---------------------------------------

MAX_PIXELS = 100_000_000        # 1億画素（例：10000×10000）。用途に応じて設定で変える
MAX_SIDE = 30_000


class ImageTooLargeError(ValueError):
    pass


def check_image_size(width: int, height: int,
                     max_pixels: int = MAX_PIXELS, max_side: int = MAX_SIDE) -> None:
    """開く前・作る前に大きさを確かめる。小さなファイルが巨大な画像に化ける攻撃への備え。"""
    if width <= 0 or height <= 0:
        raise ImageTooLargeError("幅と高さは1以上にしてください")
    if width > max_side or height > max_side or width * height > max_pixels:
        raise ImageTooLargeError(
            f"{width}×{height} は上限（一辺{max_side}px・合計{max_pixels:,}画素）を超えています")


# ---- 3. 外部コマンド -----------------------------------------------------

class CommandError(RuntimeError):
    pass


def run_command(args: Sequence[str], timeout: int = 300,
                allowed: Optional[Iterable[str]] = None,
                cwd: Optional[os.PathLike | str] = None,
                env: Optional[dict] = None) -> subprocess.CompletedProcess:
    """外部コマンドを安全に実行する。

    - 必ずリストで渡す（shell=False）。文字列をシェルに渡さない。
    - allowed に、実行してよいプログラム名（またはフルパス）を限定できる。
    - 時間の上限をつける。
    - 標準入力は空にする（呼んだ側の標準入力を受けつがない。入力を待って止まらない）。
    """
    if isinstance(args, (str, bytes)):
        raise CommandError("コマンドは文字列ではなくリストで渡してください（shell injection 対策）")
    args = [str(a) for a in args]
    if not args:
        raise CommandError("コマンドが空です")
    if allowed is not None:
        allowed_set = set(allowed)
        if args[0] not in allowed_set and Path(args[0]).name not in allowed_set:
            raise CommandError(f"許可されていないプログラムです: {args[0]}")
    return subprocess.run(args, shell=False, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          timeout=timeout, cwd=cwd, check=False, env=env)


# ---- 4. 秘密情報（APIキーなど） -------------------------------------------

class SecretNotFoundError(RuntimeError):
    pass


def get_secret(name: str, service: str = "gpm") -> str:
    """APIキーなどを、環境変数 → OSの鍵の保管庫（keyring）の順に探す。

    コードや設定ファイルにキーを書くことは禁止。見つからなければ止まる。
    戻り値は、ログや画面に出さないこと。
    """
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", name):
        raise ValueError("環境変数名は大文字・数字・_ で書いてください")
    value = os.environ.get(name)
    if value:
        return value
    try:
        import keyring  # 任意。入っていなければ環境変数だけを使う
        value = keyring.get_password(service, name)
    except Exception:
        value = None
    if value:
        return value
    raise SecretNotFoundError(
        f"{name} が設定されていません。環境変数かOSの鍵の保管庫に登録してください（コードに書かないこと）")


def mask_secret(value: str) -> str:
    """ログに出すときは、最後の4文字以外を隠す。"""
    if not value:
        return ""
    return "*" * max(len(value) - 4, 4) + value[-4:] if len(value) > 8 else "*" * len(value)
