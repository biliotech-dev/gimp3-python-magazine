#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-11：フォントのファイルを、入れる前に調べる（GIMP なしで動く）

使い方（リポジトリの中で動かす）:
    python3 code/step01/tools/font_check.py ~/Downloads/fonts/
    python3 code/step01/tools/font_check.py a.ttf b.otf --csv fonts.csv

すること
- フォントのファイルの「名前の表」と「埋め込みの許可の印（fsType）」を読んで表示する
- フォントを OS や GIMP に入れない。フォントとして描画もしない（ファイルの決まった場所を読むだけ）
- ライセンスを判定しない。最後は、配布元のライセンスの文書を読んで決める
- fsType は文書への埋め込みの許可の印。画像やチラシに文字を描いてよいかの判定ではない
- 「OFL の記載あり」は、欄にその文言があったという手がかり。使ってよいことの保証ではない

セキュリティの方針
- 調べるのは、指定したファイルと、指定したフォルダの直下だけ（下のフォルダには入らない）。リンクは読まない
- ファイルは 200 個まで、1つ 64MB まで
- CSV は、まだないファイル名のときだけ書く（上書きしない）。セルは safe_cell を通す
- ネットにつながない（ライセンスの URL は表示するだけで、開かない）
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "core"))
from gpm_core import fontinfo  # noqa: E402
from gpm_core.report import write_report  # noqa: E402

MAX_FILES = 200


def collect(args):
    files = []
    for a in args:
        p = Path(a).expanduser()
        if p.is_symlink():
            print(f"× {p.name}：リンクなので読みません")
        elif p.is_dir():
            for c in sorted(p.iterdir()):
                if c.suffix.lower() in fontinfo.FONT_EXTS and c.is_file() and not c.is_symlink():
                    files.append(c)
        elif p.is_file():
            files.append(p)
        else:
            print(f"× {a}：見つかりません")
    if len(files) > MAX_FILES:
        raise SystemExit(f"ファイルが多すぎます（{MAX_FILES} 個まで。いまは {len(files)} 個）")
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(description="フォントのファイルを、入れる前に調べる")
    ap.add_argument("paths", nargs="+", help="フォントのファイルか、フォルダ")
    ap.add_argument("--csv", help="結果を CSV にも書く（まだないファイル名だけ）")
    a = ap.parse_args(argv)
    rows = []
    for f in collect(a.paths):
        try:
            faces = fontinfo.read_font_file(f)
        except fontinfo.FontInfoError as e:
            print(f"× {f.name}：{e}")
            rows.append([f.name, "", "読めない", str(e), "", "", ""])
            continue
        for face in faces:
            n = face.names
            print(f"○ {f.name} [{face.index}] {n.get('full_name', face.family)}")
            print(f"    バージョン：{n.get('version', '（なし）')}")
            print(f"    埋め込みの印：{fontinfo.fs_type_text(face.fs_type)}")
            print(f"    ライセンス：{fontinfo.license_hint(face)}")
            if n.get("license_url"):
                print(f"    ライセンスの URL（開いていません）：{n['license_url']}")
            rows.append([f.name, face.index, n.get("full_name", face.family), n.get("version", ""),
                         fontinfo.fs_type_text(face.fs_type), fontinfo.license_hint(face),
                         n.get("license_url", "")])
    if a.csv:
        out = Path(a.csv).expanduser()
        try:
            with open(out, "xb"):              # まだないときだけ作る（上書きしない）
                pass
        except FileExistsError:
            raise SystemExit(f"{out} はもうあります。上書きしないので、別の名前にしてください")
        write_report(out, ["ファイル", "番号", "名前", "バージョン", "埋め込みの印", "ライセンスの手がかり",
                           "ライセンスの URL"], rows)
        print(f"一覧：{out}")
    print("注意：ライセンスは、この表示ではなく、配布元のライセンスの文書で確かめてください")
    return 0


if __name__ == "__main__":
    sys.exit(main())
