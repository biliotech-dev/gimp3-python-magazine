# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ドロップレットの GIMP 側（バッチモードの GIMP の中で動く）。

job.json（droplet_run が一時フォルダに書いたもの）を読み、1 枚ずつ開いて、アクションの手順を
焼きこみ、決めたフォルダに書き出す。結果は result.json に書く。元のファイルは変えない。
"""
from __future__ import annotations

import json
from pathlib import Path

from . import action, export

KEYS = {"files", "output", "action", "export", "quality", "result"}


def load_job(path: str):
    p = Path(path)
    if p.stat().st_size > 256 * 1024:
        raise ValueError("job.json が大きすぎます")
    job = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(job, dict) or set(job) != KEYS or not isinstance(job["files"], list):
        raise ValueError("job.json の形が違います")
    if job["export"] not in ("png", "jpeg") or not all(isinstance(f, str) for f in job["files"]):
        raise ValueError("job.json の形が違います")
    return job


def main(job_path: str) -> None:
    from gi.repository import Gimp
    from . import gimp_io                       # GIMP の中だけで読む（外のテストでも load_job を使えるように）
    job = load_job(job_path)
    act = action.load_text(Path(job["action"]).read_text(encoding="utf-8"))
    steps = action.plan(act, list(Gimp.DrawableFilter.operation_get_available()), gimp_io.filter_pspecs)
    out_dir = export.check_out_dir(Path(job["output"]))
    results = []
    for f in job["files"]:
        src = Path(f)
        img = target = None
        try:
            img, _info = gimp_io.open_checked(src)
            layer = img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
            gimp_io.apply_filter_steps(layer, steps, "merge")
            target = export.reserve_output(out_dir, export.output_name(src, job["export"]))
            gimp_io.export_image(img, target, job["export"], job["quality"])
            results.append({"src": src.name, "out": target.name})
        except Exception as e:  # noqa: BLE001
            if target is not None:
                export.release_output(target)
            results.append({"src": src.name, "error": gimp_io.short_error(e)})
        finally:
            if img is not None:
                img.delete()
    Path(job["result"]).write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    print("GPM-DROPLET-DONE")
