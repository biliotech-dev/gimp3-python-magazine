# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-7 翻訳のひな形を作る）。プラグインは実行しない。機械翻訳もしない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import i18nkit as M
OK = Gimp.PDBStatusType.SUCCESS


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    if drawables:
        cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), 0, [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def show(lines):
    for l in lines:
        print("    " + l)


def save_diagram(path, title, left_cap, left_lines, right_cap, right_lines):
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    pw, ph = 300, 170
    out_w = max(pw * 2 + 80, title_w + 80)
    out_h = ph + 140
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    for idx, (x, bg, bd, cap, ls) in enumerate([
        (20, "#EAF2FA", "#3B78B8", left_cap, left_lines),
        (40 + pw, "#EEF6EC", "#2E7D32", right_cap, right_lines),
    ]):
        gimp_io.add_rect_layer(out, None, f"box{idx}", x, 74, pw, ph, bd)
        gimp_io.add_rect_layer(out, None, f"in{idx}", x + 3, 77, pw - 6, ph - 6, bg)
        for li, text_line in enumerate(ls):
            tl = Gimp.TextLayer.new(out, text_line, font, 14.0, Gimp.Unit.pixel())
            out.insert_layer(tl, None, 0)
            tl.set_color(Gegl.Color.new("#1F2933"))
            tl.set_offsets(x + 14, 92 + li * 28)
        cl = Gimp.TextLayer.new(out, cap, font, 16.0, Gimp.Unit.pixel())
        out.insert_layer(cl, None, 0)
        cl.set_color(Gegl.Color.new("#444444"))
        cl.set_offsets(x, 74 + ph + 10)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()


PROC = "plug-in-gpm-i18nkit"
src, dst = fresh_dirs("i18nkit")
sample = src / "sample-plug.py"
sample.write_text(
    'raise SystemExit("この行が動いたら、実行してしまっている")\n'
    'MENU = _("画像を開く")\n'
    '# MENU_OLD = _("古い文言")\n'
    "SAVE = _('保存する')\n"
    'n = 3\n'
    'COUNT = _(f"{n} 枚")\n'
    'AGAIN = _("画像を開く")\n'
    'HELP = _("改行の\\nある説明")\n',
    encoding="utf-8")
not_py = src / "notes.txt"
not_py.write_text('_("これは .txt")\n', encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と見本の .py")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：正規表現で文言を拾う見本")
naive = M.naive_regex_extract(sample.read_text(encoding="utf-8"))
print(f"    正規表現で拾った文言：{naive}")
check("古い文言" in naive and "保存する" not in naive, "失敗見本はコメントの中を拾い、' で囲んだ文言を落とした")

print("失敗 2：文言を集めるためにプラグインを import しようとした")
try:
    M.refuse_import_plugin()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("import したり実行したり" in msg, "プラグインを実行せず、構文だけを調べると断った")

print("失敗 3：許可の環境変数が立っていても断った")
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    try:
        M.refuse_real_model(None)
        msg = ""
    except Exception as e:
        msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {msg}")
check("GPM_AI_ALLOW_REAL_CALLS" in msg, "環境変数が立っていても断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], source_file=sample, lang="en", mode="preview")
show(lines)
check(st == OK and n == 0 and "3 件（取り出せない書き方 1 件）" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは、3 件と取り出せない書き方 1 件を示した")

print("2回目：ひな形を書く")
st, n, lines = run(img, [layer], source_file=sample, lang="en", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
pot = (dst / "messages.pot").read_text(encoding="utf-8")
po = (dst / "en.po").read_text(encoding="utf-8")
check(st == OK and n == 2 and "#: sample-plug.py:2 sample-plug.py:7" in pot and 'msgid "改行の\\nある説明"' in pot
      and "古い文言" not in pot and '"Language: en\\n"' in po,
      "messages.pot と en.po を書き出した（コメントの中は入れない）")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], source_file=sample, lang="en", mode="write", output_folder=dst)
check(st2 == OK and n2 == 2 and (dst / "messages (2).pot").exists() and (dst / "en (2).po").exists(),
      "既存のひな形を上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], source_file=sample, lang="en;rm", mode="preview")
print(f"    言語コードの形が違う： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], source_file=not_py, lang="en", mode="preview")
print(f"    .py ではないファイル： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], source_file=sample, lang="en", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-i18nkit.png",
        "翻訳のひな形を作る（プラグインは実行しない。機械翻訳もしない）",
        ".py を構文だけで読む",
        ['sample-plug.py', '_("…") だけを取り出す', 'コメントの中は拾わない', 'f 文字列は行番号で知らせる'],
        "ひな形を書く",
        ['messages.pot / en.po', '同じ文言は 1 つにまとめる', '訳は人が入れる', '上書きせず (2) を付ける'],
    )
img.delete()
print("GPM-TEST-OK")
