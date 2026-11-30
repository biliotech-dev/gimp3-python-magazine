# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-8：サポートに渡す診断メモを作る（秘密や個人の情報は書かない。自動で送らない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import stat
from pathlib import Path
from typing import Dict, List, Mapping, Optional

from . import __version__ as CORE_VERSION
from . import safety, text
from . import selectai as S

MAX_FILES = 50
MAX_FILE_BYTES = 1_000_000
ENV_ALLOW = ("LANG", "LC_ALL", "XDG_CONFIG_HOME", "GIMP3_DIRECTORY", "GPM_AI_ALLOW_REAL_CALLS")
SECRET_WORDS = ("TOKEN", "KEY", "SECRET", "PASSWORD", "PASSWD", "COOKIE", "AUTH")
GIMP_VER_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{1,3}$")
NOTE = ("結果は目安です。このツールは診断メモを自動で送りません。"
        "送る前に全部を自分の目で読み、消したい行があれば消してから渡してください")


class DiagInfoError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_dump_env(env: Mapping[str, str]) -> List[str]:
    """失敗の見本：環境変数を全部そのまま書き出す（API キーやトークンが混ざる）。"""
    return [f"{k}={v}" for k, v in sorted(env.items())]


def count_secret_like(lines: List[str]) -> int:
    return sum(1 for l in lines if any(w in l.split("=", 1)[0].upper() for w in SECRET_WORDS))


def refuse_auto_send() -> None:
    raise DiagInfoError("診断メモをサポートの窓口へ自動で送ることはしません。中身を読んでから、自分で渡してください")


def mask_path(value: str, home: str, user: str) -> str:
    """ホームのフォルダを ~ に、ユーザー名を <user> に置きかえる。

    Windows では大文字と小文字を区別しない。ホームの末尾の区切りは除いてから比べ、
    パスの先頭がホームのときだけ置きかえる（途中の同じ文字列は触らない）。
    """
    out = value
    if home and home not in ("/", "\\"):
        home_clean = home.rstrip("/\\")
        if home_clean:
            norm_v = out.replace("\\", "/")
            norm_h = home_clean.replace("\\", "/")
            if norm_v.lower().startswith(norm_h.lower()) and len(out) >= len(home_clean):
                out = "~" + out[len(home_clean):]
    if user and len(user) >= 2:
        out = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(user)}(?![A-Za-z0-9_])",
                     "<user>", out, flags=re.IGNORECASE)
    return out

def _hash_nofollow(f: Path) -> tuple:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(f, flags)
    except OSError as e:
        raise DiagInfoError(f"開けないファイルです: {f.name}") from e
    with os.fdopen(fd, "rb") as fp:
        st = os.fstat(fp.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
            raise DiagInfoError(f"大きすぎるか、ふつうのファイルではありません: {f.name}")
        raw = fp.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise DiagInfoError(f"大きすぎるファイルです: {f.name}")
    return len(raw), hashlib.sha256(raw).hexdigest()


def collect(plugin_dir, gimp_version: str, env: Mapping[str, str],
            home: Optional[str] = None, user: Optional[str] = None) -> Dict[str, object]:
    if plugin_dir is None or str(plugin_dir).strip() == "":
        raise DiagInfoError("診断したいプラグインのフォルダを選んでください")
    p = Path(plugin_dir)
    if p.is_symlink() or not p.is_dir():
        raise DiagInfoError("プラグインのフォルダは、リンクではない、ふつうのフォルダを選んでください")
    base = safety.chosen_base(p)
    if not GIMP_VER_RE.match(gimp_version or ""):
        raise DiagInfoError("GIMP の版は 3.2.8 の形で渡してください")
    home = home if home is not None else str(Path.home())
    user = user if user is not None else os.path.basename(home.rstrip("/\\"))
    entries = sorted(base.iterdir(), key=lambda f: f.name)
    if len(entries) > MAX_FILES:
        raise DiagInfoError(f"フォルダの中は {MAX_FILES} 件までにしてください")
    files, dirs = [], []
    for f in entries:
        name = safety.safe_filename(f.name, default="file")
        safety.safe_join(base, name)
        if f.is_symlink():
            raise DiagInfoError(f"リンクが入っているフォルダは診断しません: {f.name}")
        if f.is_dir():
            dirs.append(name)
            continue
        size, digest = _hash_nofollow(f)
        files.append((name, size, digest))
    if not files:
        raise DiagInfoError("選んだフォルダの中にファイルがありません")
    env_rows = []
    for k in ENV_ALLOW:
        if k not in env:
            continue
        if k == "GPM_AI_ALLOW_REAL_CALLS":
            env_rows.append((k, "立っている（このツールでは使わない）"))
        else:
            v = text.preview(mask_path(str(env[k]), home, user), 80)
            env_rows.append((k, v))
    return {
        "plugin": safety.safe_filename(base.name, default="plugin"),
        "plugin_path": mask_path(str(base), home, user),
        "gimp": gimp_version,
        "python": platform.python_version(),
        "os": f"{platform.system()} {platform.release()}",
        "core": CORE_VERSION,
        "files": files,
        "dirs": dirs,
        "env": env_rows,
        "env_hidden": len([k for k in env if k not in ENV_ALLOW]),
    }


def build_report_text(info: Dict[str, object]) -> str:
    lines = [
        "# サポート用の診断メモ（送る前に、全部を自分で読んでください）",
        f"GIMP: {info['gimp']}",
        f"Python: {info['python']}",
        f"OS: {info['os']}",
        f"GPM 共通部品: {info['core']}",
        f"プラグイン: {info['plugin']}（場所: {info['plugin_path']}）",
        "",
        "環境変数（決めた名前だけ）:",
    ]
    lines += [f"  {k} = {v}" for k, v in info["env"]] or ["  （なし）"]
    lines.append(f"  ほかの環境変数 {info['env_hidden']} 件は、名前も中身も書いていません")
    lines += ["", "ファイルと SHA256（配布物と同じかを、作者が照らし合わせるため）:"]
    lines += [f"  {d}  {n} ({s} byte)" for n, s, d in info["files"]]
    if info["dirs"]:
        lines.append("  中のフォルダ（名前だけ）: " + "・".join(info["dirs"]))
    lines += ["", "書いていないもの: コンピューター名、IP アドレス、ユーザー名、ホームの場所、API キー、画像の中身"]
    return "\n".join(lines) + "\n"


def describe(info: Dict[str, object]) -> List[str]:
    return [
        f"診断メモ：{info['plugin']}（ファイル {len(info['files'])} 件・決めた環境変数 {len(info['env'])} 件だけ記録・ほかの環境変数は書かない）",
        NOTE,
    ]
