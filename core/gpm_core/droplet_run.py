# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ドロップレットの入口の中身（GIMP の外で動く。標準ライブラリと gpm_core だけ）。

1. 落とされたファイルを確かめる（数・大きさ・リンク・中身の形式）
2. 一時フォルダに job.json を書く（ファイルの一覧は、ここにだけ書く）
3. GIMP をバッチモードで呼ぶ。-b に渡すコードは決まった文字列（BATCH_CODE）で、名前は入らない
4. 結果を、書き出すフォルダのログ（gpm-droplet-log.txt。同じ名前は「 (2)」）に書く

GIMP の設定フォルダは、毎回一時フォルダにする（ふだんの設定やプラグインを読まない。終わったら消す）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from . import action, droplet, export
from .imageinfo import read_image_info
from .safety import run_command

BATCH_CODE = ("import os, sys\n"
              "sys.path.insert(0, os.environ['GPM_DROPLET_DIR'])\n"
              "from gpm_core import droplet_job\n"
              "droplet_job.main(os.environ['GPM_DROPLET_JOB'])\n")
FORMATS = {"png", "jpeg", "gif", "webp", "tiff", "bmp"}
BASE_TIMEOUT = 90
PER_FILE_TIMEOUT = 30
MAX_TIMEOUT = 1800


def check_files(args: Sequence[str], max_files: int, max_bytes: int) -> Tuple[List[Path], List[str]]:
    """（使うファイル, 使わない理由の文）。1 つも使えなくても、ここではエラーにしない。"""
    ok, notes, seen = [], [], set()
    if len(args) > max_files:
        notes.append(f"1 回に {max_files} 個までです。{len(args)} 個のうち、最初の {max_files} 個だけ使います")
        args = list(args)[:max_files]
    for a in args:
        p = Path(a)
        name = p.name or str(a)
        try:
            if p.is_symlink():
                notes.append(f"{name}：リンクは使いません")
                continue
            p = p.resolve()
            if not p.is_file():
                notes.append(f"{name}：ファイルではありません")
                continue
            if p in seen:
                continue
            if p.stat().st_size > max_bytes:
                notes.append(f"{name}：大きすぎます（{max_bytes // (1024 * 1024)}MB まで）")
                continue
            info = read_image_info(p)
            if info.format not in FORMATS:
                notes.append(f"{name}：この形式は使いません（{info.format}）")
                continue
        except Exception as e:  # noqa: BLE001
            notes.append(f"{name}：画像として読めません（{type(e).__name__}）")
            continue
        seen.add(p)
        ok.append(p)
    return ok, notes


def gimp_command(gimp: Sequence[str]) -> List[str]:
    return list(gimp) + ["-i", "--batch-interpreter=python-fu-eval", "-b", BATCH_CODE, "--quit"]


def gimp_command_naive(gimp: Sequence[str], files: Sequence[Path]) -> List[str]:
    """失敗の見本：ファイルの名前を、-b のコードの中に直接書く（使わない）。"""
    code = "from gi.repository import Gimp, Gio\n" + "".join(
        f"Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path('{f}'))\n" for f in files)
    return list(gimp) + ["-i", "--batch-interpreter=python-fu-eval", "-b", code, "--quit"]


def timeout_for(n: int) -> int:
    return min(BASE_TIMEOUT + PER_FILE_TIMEOUT * n, MAX_TIMEOUT)


def run(droplet_dir: Path, args: Sequence[str]) -> Tuple[int, List[str]]:
    cfg = droplet.load_config((droplet_dir / droplet.CONFIG_NAME).read_text(encoding="utf-8"))
    action.load_text((droplet_dir / droplet.ACTION_NAME).read_text(encoding="utf-8"))
    files, notes = check_files(args, cfg["max_files"], cfg["max_file_bytes"])
    lines = [f"ドロップレット「{cfg['name']}」：落とされたもの {len(args)} 個、使うもの {len(files)} 個"] + notes
    if not files:
        return 1, lines + ["使えるファイルがないので、GIMP は呼びませんでした"]
    tmp = Path(tempfile.mkdtemp(prefix="gpm-droplet-"))
    try:
        job = tmp / "job.json"
        job.write_text(json.dumps({"files": [str(f) for f in files], "output": cfg["output"],
                                   "action": str(droplet_dir / droplet.ACTION_NAME), "export": cfg["export"],
                                   "quality": cfg["quality"], "result": str(tmp / "result.json")},
                                  ensure_ascii=False), encoding="utf-8")
        (tmp / "profile").mkdir()
        env = dict(os.environ)
        env.update(GIMP3_DIRECTORY=str(tmp / "profile"), GPM_DROPLET_DIR=str(droplet_dir), GPM_DROPLET_JOB=str(job))
        t0 = time.monotonic()
        try:
            res = run_command(gimp_command(cfg["gimp"]), timeout=timeout_for(len(files)), env=env)
            code = res.returncode
        except subprocess.TimeoutExpired:
            return 1, lines + [f"GIMP が {timeout_for(len(files))} 秒で終わらなかったので止めました"]
        result_path = tmp / "result.json"
        if not result_path.is_file():
            tail = [x for x in (res.stderr or "").splitlines() if x.strip()][-3:]
            return 1, lines + [f"GIMP の処理が最後まで進みませんでした（終了コード {code}）"] + ["  " + x[:200] for x in tail]
        results = json.loads(result_path.read_text(encoding="utf-8"))
        n_ok = 0
        for r in results:
            if r.get("out"):
                n_ok += 1
                lines.append(f"  ○ {r['src']} → {r['out']}")
            else:
                lines.append(f"  × {r['src']}：{r.get('error', '?')}")
        lines.append(f"書き出し {n_ok} 個／{len(files)} 個（{time.monotonic() - t0:.0f} 秒）。元の画像は変えていません")
        return (0 if n_ok == len(files) and not notes else 1), lines
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def write_log(out_dir: str, lines: Sequence[str]) -> str:
    target = export.reserve_output(Path(out_dir), "gpm-droplet-log.txt")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target.name


def main(args: Sequence[str]) -> int:
    droplet_dir = Path(__file__).resolve().parent.parent
    try:
        code, lines = run(droplet_dir, args)
    except Exception as e:  # noqa: BLE001
        print(f"ドロップレットを動かせませんでした：{e}")
        return 2
    print("\n".join(lines))
    try:
        cfg = droplet.load_config((droplet_dir / droplet.CONFIG_NAME).read_text(encoding="utf-8"))
        print(f"ログ：{write_log(cfg['output'], lines)}")
    except Exception as e:  # noqa: BLE001
        print(f"ログを書けませんでした：{e}")
    return code
