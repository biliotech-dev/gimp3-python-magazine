# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ドロップレット（アイコンに画像を落とすと、決めた手順をかけて書き出す）の設定と、入口のファイルを作る。

ドロップレットのフォルダの中身（write_droplet が作る）：
- droplet.json            設定（GIMP の場所、アクション、書き出すフォルダ、形式、上限）
- action.gpm-action.json  3-1 で記録したアクション（読み直して確かめたもの）
- gpm-droplet-run.py      入口。落としたファイルを確かめ、GIMP をバッチモードで呼ぶ（中身は決まった数行）
- gpm_core/               共通部品のコピー（droplet_run・droplet_job・action など）
- 名前.desktop            Linux の入口（ファイルマネージャーやデスクトップに置く）
- README.txt              Windows・macOS での入口の作り方（要実機確認）

安全のための決まり
- 落としたファイルの名前は、コードにも、シェルにも入れない。GIMP に渡す -b のコードは決まった文字列で、
  ファイルの一覧は一時フォルダの JSON（job.json）で渡す（T06・T07）。
- .desktop の Exec は、Desktop Entry の決まり（引用符と \\ の逃がし方、%%）どおりに書く。
- 書き出しは決めたフォルダの直下だけ。同じ名前は「 (2)」（T04・T05）。元のファイルは変えない。
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Sequence

from . import action as _action
from .scaffold import windows_reserved

FORMAT = "gpm-droplet"
VERSION = 1
EXPORTS = ("png", "jpeg")
MAX_FILES = 50
MAX_FILE_BYTES = 200 * 1024 * 1024
NAME_RE = re.compile(r"[a-z][a-z0-9-]{1,39}")
RESERVED = set(" \t\n\"'\\><~|&;$*?#()`")
LAUNCHER = '''#!/usr/bin/env python3
# GPM のドロップレットの入口（決まった中身。ここに設定や名前は書かない）
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gpm_core import droplet_run
sys.exit(droplet_run.main(sys.argv[1:]))
'''
LAUNCHER_NAME = "gpm-droplet-run.py"
CONFIG_NAME = "droplet.json"
ACTION_NAME = "action.gpm-action.json"


class DropletError(ValueError):
    pass


def _no_control(s: str, what: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in s):
        raise DropletError(f"{what} に、改行や見えない制御の文字は使えません")
    return s


def exec_arg(arg: str) -> str:
    """Desktop Entry の Exec に入れる 1 つの引数を、決まりどおりに書く。

    1) 予約された文字があれば " で囲み、中の " ` $ \\ の前に \\ を置く
    2) % は %% にする
    3) 値全体の \\ を \\\\ にする（文字列の値の決まり。1 のあとに 2 回目の逃がしになる）
    """
    a = _no_control(str(arg), "Exec の引数")
    if not a or any(c in RESERVED for c in a):
        a = '"' + a.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$") + '"'
    return a.replace("%", "%%").replace("\\", "\\\\")


def exec_line(argv: Sequence[str]) -> str:
    return " ".join(exec_arg(a) for a in argv) + " %F"


def exec_line_naive(argv: Sequence[str]) -> str:
    """失敗の見本：そのまま空白でつなぐ（使わない）。"""
    return " ".join(argv) + " %F"


def desktop_entry(name: str, label: str, argv: Sequence[str], naive: bool = False) -> str:
    label = _no_control(label, "表示の名前").replace("\\", "\\\\")
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.5",
        f"Name={label}",
        f"Comment=GPM ドロップレット（{name}）：落とした画像に手順をかけて書き出します",
        f"Exec={exec_line_naive(argv) if naive else exec_line(argv)}",
        "Terminal=false",
        "NoDisplay=false",
        "MimeType=image/png;image/jpeg;image/webp;image/tiff;",
        "Categories=Graphics;",
        "",
    ])


def check_name(raw: str) -> str:
    s = (raw or "").strip()
    if not NAME_RE.fullmatch(s):
        raise DropletError("ドロップレットの名前は、小文字の英字で始まる 2〜40 文字の、小文字・数字・「-」にしてください")
    if windows_reserved(s):
        raise DropletError(f"「{s}」は Windows でファイル名に使えない名前なので、使えません")
    return s


def check_gimp(argv: Sequence[str]) -> List[str]:
    """GIMP を呼ぶ形。最初は、ある実行ファイルの絶対パス。残りは決まった形の引数だけ。"""
    argv = [str(a) for a in argv]
    if not argv or not Path(argv[0]).is_absolute():
        raise DropletError("GIMP の実行ファイルは、絶対パスで書いてください")
    for a in argv:
        _no_control(a, "GIMP の呼び方")
    if not Path(argv[0]).is_file():
        raise DropletError(f"GIMP の実行ファイルが見つかりません：{argv[0]}")
    for a in argv[1:]:
        if not re.fullmatch(r"(--command=[A-Za-z0-9._-]+|run|[A-Za-z0-9._-]+)", a):
            raise DropletError(f"GIMP の呼び方に使えない引数です：{a[:40]}")
    return argv


def make_config(name: str, gimp: Sequence[str], out_dir, export: str = "png", quality: int = 90) -> Dict[str, Any]:
    if export not in EXPORTS:
        raise DropletError(f"書き出しの形式は {'・'.join(EXPORTS)} のどれかです")
    if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
        raise DropletError("品質は 1〜100 の整数です")
    out = Path(out_dir)
    if not out.is_absolute() or out.is_symlink() or not out.is_dir():
        raise DropletError("書き出すフォルダは、ある（リンクでない）フォルダを絶対パスで選んでください")
    return {"format": FORMAT, "version": VERSION, "name": check_name(name), "gimp": check_gimp(gimp),
            "action": ACTION_NAME, "output": str(out.resolve()), "export": export, "quality": quality,
            "max_files": MAX_FILES, "max_file_bytes": MAX_FILE_BYTES}


def _reject_constant(name):
    raise DropletError(f"{name} は使えません")


def load_config(text: str) -> Dict[str, Any]:
    if len(text.encode("utf-8")) > 16 * 1024:
        raise DropletError("設定が大きすぎます")
    try:
        d = json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as e:
        raise DropletError(f"設定の JSON の書き方が違います（{e.lineno} 行目）") from None
    keys = {"format", "version", "name", "gimp", "action", "output", "export", "quality", "max_files", "max_file_bytes"}
    if not isinstance(d, dict) or set(d) != keys:
        raise DropletError("設定の項目が違います")
    if d["format"] != FORMAT or d["version"] != VERSION or d["action"] != ACTION_NAME:
        raise DropletError("このドロップレットの設定は読めません")
    if not isinstance(d["gimp"], list) or not all(isinstance(a, str) for a in d["gimp"]):
        raise DropletError("GIMP の呼び方が違います")
    for k, hi in (("max_files", MAX_FILES), ("max_file_bytes", MAX_FILE_BYTES)):
        v = d[k]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= hi:
            raise DropletError(f"{k} は 1〜{hi} です")
    cfg = make_config(d["name"], d["gimp"], d["output"], d["export"], d["quality"])
    cfg.update(max_files=d["max_files"], max_file_bytes=d["max_file_bytes"])
    return cfg


def folder_name(name: str) -> str:
    return f"{name}-droplet"


def write_droplet(base, name: str, label: str, gimp: Sequence[str], out_dir, action_text: str,
                  core_dir, python: str, export: str = "png", quality: int = 90) -> Path:
    """新しいフォルダ「名前-droplet」（あれば「 (2)」）を作り、中身を書く。失敗したら、そのフォルダだけ消す。"""
    base = Path(base)
    if base.is_symlink() or not base.is_dir():
        raise DropletError("ドロップレットを作るフォルダがありません（リンクは使えません）")
    cfg = make_config(name, gimp, out_dir, export, quality)
    act = _action.load_text(action_text)                     # 形を確かめる（フィルターは再生のときに GIMP で確かめる）
    if not Path(python).is_absolute():
        raise DropletError("Python の場所は絶対パスで書いてください")
    base = base.resolve()
    target = None
    for i in range(1, 101):
        cand = base / (folder_name(cfg["name"]) + ("" if i == 1 else f" ({i})"))
        try:
            cand.mkdir()
            target = cand
            break
        except FileExistsError:
            continue
    if target is None:
        raise DropletError("フォルダの名前を決められませんでした")
    try:
        def put(rel: str, text: str, mode: int = 0o644):
            p = (target / rel).resolve()
            if p.parent != target:
                raise DropletError("フォルダの外には書きません")
            with open(p, "x", encoding="utf-8", newline="\n") as f:
                f.write(text)
            p.chmod(mode)
        put(CONFIG_NAME, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
        put(ACTION_NAME, _action.dump(act))
        put(LAUNCHER_NAME, LAUNCHER, 0o755)
        argv = [python, str(target / LAUNCHER_NAME)]
        put(f"{cfg['name']}.desktop", desktop_entry(cfg["name"], label, argv), 0o755)
        put("README.txt", readme(cfg, argv))
        shutil.copytree(Path(core_dir), target / "gpm_core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


def readme(cfg: Dict[str, Any], argv: Sequence[str]) -> str:
    return "\n".join([
        f"GPM ドロップレット「{cfg['name']}」",
        "",
        "落とした画像に、action.gpm-action.json の手順をかけて、次のフォルダに書き出します（元の画像は変えません）。",
        f"  書き出すフォルダ：{cfg['output']}",
        f"  形式：{cfg['export']}（同じ名前があれば「 (2)」をつけます）",
        f"  1 回に {cfg['max_files']} 個まで。1 つ {cfg['max_file_bytes'] // (1024 * 1024)}MB まで",
        "",
        "Linux：名前.desktop をデスクトップか ~/.local/share/applications に置き、画像をその上に落とします。",
        "  置いたあと、ファイルマネージャーで「起動を許可」が要ることがあります（要実機確認）。",
        "Windows：「送る」に入れる方法を予定しています（要実機確認。この版では作りません）。",
        "macOS：ショートカット（クイックアクション）から呼ぶ方法を予定しています（要実機確認。この版では作りません）。",
        "",
        "手で試すとき（どの OS でも同じ）：",
        "  " + " ".join(f'"{a}"' for a in argv) + " 画像1 画像2 ...",
        "",
    ])
