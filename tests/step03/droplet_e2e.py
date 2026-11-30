#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-2：作ったドロップレットに、本当に画像を「落として」動かす（パソコン側で動かす）。

落とす操作は、ファイルマネージャーと同じ GLib の部品（Gio.DesktopAppInfo）で .desktop を起動して再現する。
使い方: python3 tests/step03/droplet_e2e.py <GIMPの実行ファイル>
Gio（python3-gi）が要る。今の Python になければ /usr/bin/python3 で動かし直す。
"""
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
except (ImportError, ValueError):
    if sys.executable != "/usr/bin/python3" and Path("/usr/bin/python3").is_file() and not os.environ.get("GPM_E2E_AGAIN"):
        os.environ["GPM_E2E_AGAIN"] = "1"
        os.execv("/usr/bin/python3", ["/usr/bin/python3", __file__] + sys.argv[1:])
    print("Gio（python3-gi）がないので動かせません")
    print("GPM-TEST-NG")
    sys.exit(1)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))
from gpm_core import droplet, droplet_run  # noqa: E402

TMP = REPO / "tests" / "step03" / "_droplet_e2e_tmp"
ACTION = ('{"format": "gpm-action", "version": 1, "name": "mosaic", "steps": [{"op": "gegl:pixelize", '
          '"title": "Pixelize", "opacity": 1.0, "values": {"size-x": 8, "size-y": 8}}]}')
EVIL = "x'),print('PWNED-by-filename'),('.png"
NAMES = ["it's.png", "a b.png", "$HOME.png", "100%.png", EVIL]


def png(path, w=64, h=48):
    rows = b"".join(b"\0" + b"".join(bytes([(x * 4) % 256, (y * 5) % 256, 128]) for x in range(w)) for y in range(h))
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + c(b"IDAT", zlib.compress(rows)) + c(b"IEND", b""))


def short(text):
    return text.replace(str(TMP), "<一時>")


def drop(desktop, files, timeout=300):
    """ファイルマネージャーで落としたのと同じ形で .desktop を起動し、出た文を集める。"""
    app = Gio.DesktopAppInfo.new_from_filename(str(desktop))
    r, w = os.pipe()
    pids = []
    app.launch_uris_as_manager_with_fds([Gio.File.new_for_path(str(f)).get_uri() for f in files], None,
                                        GLib.SpawnFlags.DO_NOT_REAP_CHILD, None, None,
                                        lambda _a, pid, *_x: pids.append(pid), None, -1, w, w)
    os.close(w)
    t0 = time.monotonic()
    with os.fdopen(r, encoding="utf-8", errors="replace") as f:
        out = f.read()
    for pid in pids:
        os.waitpid(pid, 0)
    return out, time.monotonic() - t0


def main(argv):
    gimp = str(Path(argv[0]).resolve())
    if TMP.exists():
        shutil.rmtree(TMP)
    (TMP / "in").mkdir(parents=True)
    (TMP / "out").mkdir()
    (TMP / "my droplets").mkdir()
    ok = True
    try:
        print("1：空白のあるフォルダ「my droplets」に、ドロップレットを作る")
        d = droplet.write_droplet(TMP / "my droplets", "mosaic", "モザイク", [gimp], TMP / "out", ACTION,
                                  REPO / "core" / "gpm_core", sys.executable)
        desktop = d / "mosaic.desktop"
        exec_line = [x for x in desktop.read_text(encoding="utf-8").splitlines() if x.startswith("Exec=")][0]
        print("   ", short(exec_line))
        if shutil.which("desktop-file-validate"):
            v = subprocess.run(["desktop-file-validate", str(desktop)], capture_output=True, text=True, timeout=30)
            print("    desktop-file-validate：", "問題なし" if v.returncode == 0 and not v.stdout.strip() else short(v.stdout))
            ok &= v.returncode == 0 and not v.stdout.strip()
        else:
            print("    desktop-file-validate：入っていないので見ていません")

        print("2：変わった名前の画像 5 つと、画像でないファイルを落とす")
        for n in NAMES:
            png(TMP / "in" / n)
        (TMP / "in" / "notes.txt").write_text("画像ではない", encoding="utf-8")
        out, sec = drop(desktop, [TMP / "in" / n for n in NAMES + ["notes.txt"]])
        for line in out.splitlines():
            if not line.startswith("書き出し "):
                print("   ", short(line))
        made = sorted(p.name for p in (TMP / "out").iterdir())
        print(f"    書き出したフォルダ（{'終わるまで 60 秒以内' if sec < 60 else '60 秒より長い'}）：", made)
        ok &= set(NAMES) <= set(made) and "gpm-droplet-log.txt" in made
        ok &= not any(x.strip() == "PWNED-by-filename" for x in out.splitlines())

        print("3（失敗1）：ファイルの名前を、GIMP に渡すコードの中に直接書く")
        env = dict(os.environ, GIMP3_DIRECTORY=str(TMP / "profile1"))
        r = subprocess.run(droplet_run.gimp_command_naive([gimp], [TMP / "in" / EVIL]), capture_output=True,
                           text=True, timeout=120, env=env, shell=False)
        for line in (r.stdout + r.stderr).splitlines():
            if "PWNED" in line or "TypeError" in line:
                print("   ", short(line.strip()))
        ok &= "PWNED-by-filename" in r.stdout + r.stderr
        print("    このツールの -b のコード：", repr(droplet_run.BATCH_CODE.splitlines()[-1]))

        print("4（失敗2）：.desktop の Exec に、パスをそのまま空白でつないで書く")
        bad = TMP / "my droplets" / "naive.desktop"
        bad.write_text(droplet.desktop_entry("naive", "naive", [sys.executable, str(d / droplet.LAUNCHER_NAME)],
                                             naive=True), encoding="utf-8")
        print("   ", short([x for x in bad.read_text(encoding="utf-8").splitlines() if x.startswith("Exec=")][0]))
        out, _ = drop(bad, [TMP / "in" / "a b.png"], timeout=60)
        print("   ", short(out.strip()).replace(sys.executable, "python3"))
        ok &= "can't open file" in out

        print("5（失敗3）：--quit をつけずに GIMP を呼ぶ（20 秒で止める）")
        env = dict(os.environ, GIMP3_DIRECTORY=str(TMP / "profile2"))
        cmd = [gimp, "-i", "--batch-interpreter=python-fu-eval", "-b", "print('batch done')"]
        t0 = time.monotonic()
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=env, shell=False)
            print("    終わった")
            ok = False
        except subprocess.TimeoutExpired as e:
            print(f"    {type(e).__name__}：{round(time.monotonic() - t0)} 秒たっても終わらない")
            said = (e.stdout or b"") + (e.stderr or b"")
            said = said.decode("utf-8", "replace") if isinstance(said, bytes) else said
            for line in said.splitlines():
                if line.strip() in ("batch done", "batch command executed successfully") or "--quit" in line:
                    print("    止める前に出ていた文：", line.strip())
        print("    このツールの呼び方の最後：", droplet_run.gimp_command([gimp])[-1],
              f"／上限 {droplet_run.timeout_for(len(NAMES))} 秒（90 + 30×{len(NAMES)}）")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("GPM-TEST-OK" if ok else "GPM-TEST-NG")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
