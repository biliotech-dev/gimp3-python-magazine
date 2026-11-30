# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-26 フォントのライセンス確認メモ）
import os, shutil, struct, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import fontinfo, fontmemo, gimp_io
from gpm_core.report import write_report

PROC = "plug-in-gpm-fontmemo"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
SYS_FONTS = Path(os.environ.get("GPM_NOTO_DIR", "/usr/share/fonts/opentype/noto"))   # Ubuntu の fonts-noto-cjk（OFL）
NEED = ("NotoSansCJK-Bold.ttc", "NotoSerifCJK-Bold.ttc", "NotoSansCJK-Regular.ttc")
missing = [n for n in NEED if not (SYS_FONTS / n).is_file()]
if missing:
    skip(f"テストに使うフォントがありません（{SYS_FONTS} に {'・'.join(missing)}）。"
         "Ubuntu なら fonts-noto-cjk を入れてください（sudo apt install fonts-noto-cjk）")
FONTS = OUT / "fontmemo_fonts"
FONTS.mkdir()
MEMO = OUT / "fontmemo_out"
MEMO.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, r.index(1)
    return r.index(0), list(r.index(1)), r.index(2), r.index(3)


def show(lines):
    for t in lines[:-1]:
        print("   ", t)


def text(img, s, font, x, y, name):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), 40.0, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_offsets(x, y)
    t.set_name(name)
    return t


def sample_font(license_text):
    """作り物のフォント（名前の表と OS/2 の表だけ。字の形はない）。"""
    def name_table(records):
        data, recs = b"", b""
        for n, s in records:
            raw = s.encode("utf-16-be")
            recs += struct.pack(">HHHHHH", 3, 1, 0x409, n, len(raw), len(data))
            data += raw
        return struct.pack(">HHH", 0, len(records), 6 + len(recs)) + recs + data
    tables = {b"name": name_table([(0, "Copyright 2026 Sample Foundry"), (1, "GPM Sample Sans"), (2, "Regular"),
                                   (4, "GPM Sample Sans Regular"), (13, license_text)]),
              b"OS/2": struct.pack(">HhHHH", 4, 500, 400, 5, 0) + b"\0" * 86}
    tags = sorted(tables)
    head = b"\x00\x01\x00\x00" + struct.pack(">HHHH", len(tags), 0, 0, 0)
    off, dirs, body = 12 + 16 * len(tags), b"", b""
    for t in tags:
        d = tables[t]
        dirs += t + struct.pack(">III", 0, off + len(body), len(d))
        body += d + b"\0" * (-len(d) % 4)
    return head + dirs + body


for n in ("NotoSansCJK-Bold.ttc", "NotoSerifCJK-Bold.ttc"):
    shutil.copy2(SYS_FONTS / n, FONTS / n)
(FONTS / "GPMSample-Regular.ttf").write_bytes(sample_font(
    "All rights reserved. Use in printed matter for sale requires a separate commercial license."))
(FONTS / "broken.otf").write_bytes(b"not a font" * 10)
(FONTS / "sub").mkdir()
shutil.copy2(SYS_FONTS / "NotoSansCJK-Regular.ttc", FONTS / "sub" / "NotoSansCJK-Regular.ttc")

flyer = Gimp.Image.new(900, 600, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(flyer, None, "背景", 0, 0, 900, 600, "#FFFFFF")
text(flyer, "春の講習会", "Noto Sans CJK JP Bold", 40, 40, "見出し")
text(flyer, "4月6日から", "Noto Sans CJK JP Bold", 40, 120, "本文")
d = text(flyer, "日付", "Noto Sans CJK JP Regular", 40, 200, "日付")
d.set_markup('<markup>申込 <span font="Noto Serif CJK JP Bold">3月末まで</span></markup>')
d.set_name("日付")                                  # set_markup で名前が文字に変わるので、あとでつけ直す
h = text(flyer, "draft", "IBM Plex Sans Regular", 40, 280, "下書き")
h.set_visible(False)
flyer.set_file(Gio.File.new_for_path(str(OUT / "work" / "flyer.xcf")))
n_layers = len(flyer.get_layers())

print("1回目：フォントの一覧だけを出す（フォントのフォルダもメモのフォルダも選ばない）")
st, lines, name, count = run(flyer)
show(lines)
print("    （最後の文）", lines[-1])
check(st == OK and count == 4 and name == "", "フォントは 4 個。メモは書いていない")
check(any("Noto Serif CJK JP Bold｜日付" in t for t in lines), "マークアップで一部に使ったフォントも数えた")
check(any("下書き（見えない）" in t for t in lines), "見えないレイヤーのフォントも、印をつけて数えた")
check(lines[-1] == fontmemo.DISCLAIMER, "最後に、ライセンスは判定しないと書いた")
check(len(flyer.get_layers()) == n_layers, "画像は変えていない")

print("2回目（失敗1）：フォントのファイルを、ファイル名で探す")
print("    フォルダの中：", sorted(p.name for p in FONTS.iterdir() if p.is_file()))
print("    「Noto Sans CJK JP Bold」をファイル名で探すと：", fontmemo.match_naive("Noto Sans CJK JP Bold", FONTS))
check(fontmemo.match_naive("Noto Sans CJK JP Bold", FONTS) is None, "ファイル名では見つからない")
st, lines, name, count = run(flyer, font_folder=FONTS)
show(lines)
check(any(t.startswith("Noto Sans CJK JP Bold｜本文・見出し｜NotoSansCJK-Bold.ttc（中の 1 番目）") for t in lines),
      "名前の表で探すと、NotoSansCJK-Bold.ttc の 1 番目が見つかった")
check(any(t.startswith("Noto Sans CJK JP Regular｜日付｜（見つからず）") for t in lines),
      "下のフォルダ（sub）にあるフォントは読まない")
check(any(t.startswith("読めなかったフォント：broken.otf") for t in lines), "読めないファイルは、理由を出して飛ばした")

print("3回目（失敗2）：fsType が 0 なら「使える」と決めた")
face = fontinfo.read_font_file(FONTS / "GPMSample-Regular.ttf")[0]
print("    作り物のフォント：", face.names["full_name"])
print("    fsType：", fontinfo.fs_type_text(face.fs_type))
print("    ライセンスの欄：", face.names["license"])
print("    fsType で決めると：", fontmemo.judge_naive(face))
print("    このツールの手がかり：", fontinfo.license_hint(face))
check(fontmemo.judge_naive(face) == "使える" and "Commercial" not in fontinfo.license_hint(face),
      "fsType が 0 でも、ライセンスの欄には「販売する印刷物には別のライセンスが要る」とある")

print("4回目：メモを書いて、自分で書く欄を埋める")
st, lines, name, count = run(flyer, font_folder=FONTS, output_folder=MEMO)
print("   ", lines[-2])
check(st == OK and name == "flyer-font-license.csv", "flyer-font-license.csv に書いた")
rows = read_report(MEMO / name)
check(tuple(rows[0]) == fontmemo.HEADER and len(rows) == 5, "見出しとフォント 4 行")
filled = [r[:8] + (["SIL OFL 1.1", "https://openfontlicense.org", "2026-11-17", "チラシ・販売物 可（フォント単体の販売は不可）",
                    "=社内で確認済み"] if r[0] == "Noto Sans CJK JP Bold" else [""] * 5) for r in rows[1:]]
write_report(MEMO / "filled.csv", fontmemo.HEADER, filled)
cell = read_report(MEMO / "filled.csv")[1 + [r[0] for r in filled].index("Noto Sans CJK JP Bold")][12]
print("    自分で書いたメモの欄（CSV の中）：", cell)

print("5回目（失敗3）：表計算ソフトで Shift_JIS で保存し直したメモを、UTF-8 だけで読む")
sjis = MEMO / "filled-sjis.csv"
with open(sjis, "w", encoding="cp932", errors="replace", newline="") as f:   # 表計算ソフトで「CSV」として保存し直したつもり（© などは ? になる）
    import csv
    w = csv.writer(f)
    w.writerow(fontmemo.HEADER)
    w.writerows(read_report(MEMO / "filled.csv")[1:])
try:
    fontmemo.read_previous_naive(sjis)
    naive_ok = True
except UnicodeDecodeError as e:
    print("    UTF-8 だけで読むと：", type(e).__name__, f"（{e.start} バイト目）")
    naive_ok = False
check(not naive_ok, "UTF-8 だけで読むと、エラーで止まる")
before = digest_dir(MEMO)
st, lines, name, count = run(flyer, font_folder=FONTS, output_folder=MEMO, previous_memo=sjis)
show(lines)
new = {r[0]: r for r in read_report(MEMO / name)}
print("    引きついだメモの欄：", new["Noto Sans CJK JP Bold"][12])
check(st == OK and name == "flyer-font-license (2).csv", "新しいメモは「 (2)」をつけて書いた")
check(new["Noto Sans CJK JP Bold"][8] == "SIL OFL 1.1" and new["Noto Serif CJK JP Bold"][8] == "", "自分で書いた欄は、同じフォントの行に引きついだ")
check(new["Noto Sans CJK JP Bold"][12] == "'=社内で確認済み", "= で始まる欄は、' を 1 つだけつけて書いた（ふえない）")
check(all(digest_dir(MEMO)[k] == v for k, v in before.items()), "前のメモは、1 バイトも変わっていない")

print("6回目：断るもの")
before = digest_dir(MEMO)
bad = MEMO / "bad.csv"
bad.write_text("名前,ライセンス\nNoto,OFL\n", encoding="utf-8")
st, l, n, err = run(flyer, previous_memo=bad)
check(st == ERR, f"見出しの違う CSV は読まない（{err}）")
big = OUT / "big.csv"
big.write_bytes(b"x" * (fontmemo.MAX_MEMO_BYTES + 1))
st, l, n, err = run(flyer, previous_memo=big)
check(st == ERR, f"大きすぎる前のメモは読まない（{err}）")
link = OUT / "fontmemo_link.csv"
os.symlink(MEMO / "filled.csv", link)
st, l, n, err = run(flyer, previous_memo=link)
check(st == ERR, f"リンクの前のメモは読まない（{err}）")
flink = OUT / "fontmemo_fontlink"
os.symlink(FONTS, flink)
st, l, n, err = run(flyer, font_folder=flink)
check(st == ERR, f"リンクのフォントのフォルダは読まない（{err}）")
plain = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(plain, None, "背景", 0, 0, 100, 100, "#FFFFFF")
st, l, n, err = run(plain, output_folder=MEMO)
check(st == ERR, f"文字レイヤーがなければ断った（{err}）")
check(digest_dir(MEMO) == dict(before, **{"bad.csv": digest_dir(MEMO)["bad.csv"]}), "断ったときは、メモを書いていない")
print("GPM-TEST-OK")
