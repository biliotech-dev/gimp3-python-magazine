# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-22 枠に合わせた文字）。AI ではない手元の計算だけ
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, textfit
PROC = "plug-in-gpm-fittext"
OK = Gimp.PDBStatusType.SUCCESS
FONT = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
if FONT is None:
    skip("フォント Noto Sans CJK JP Bold がありません（fonts-noto-cjk）")
JA = "夏のセール、はじまります。人気の品が、きょうから全品20％オフ！"
EN = "Grand opening sale this weekend only. Everything must go!"


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def scene(s, frame, size=30.0, w=800, h=400):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    bg.fill(Gimp.FillType.WHITE)
    t = Gimp.TextLayer.new(img, s, FONT, size, Gimp.Unit.pixel())
    t.set_name("文字")
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#c0392b"))
    t.set_offsets(20, 20)
    if frame:
        img.select_rectangle(Gimp.ChannelOps.REPLACE, *frame)
    return img, bg, t


def sel(img):
    _ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    return "なし" if not nonempty else f"({x1}, {y1})-({x2}, {y2})"


def box(layer):
    _ok, x, y = layer.get_offsets()
    return x, y, x + layer.get_width(), y + layer.get_height()


def rgb(layer):
    return tuple(layer.get_color().get_bytes(Babl.format("R'G'B' u8")).get_data())


from gi.repository import Babl  # noqa: E402

print("800×400 の画像：文字レイヤー「文字」（Noto Sans CJK JP Bold・30px・#c0392b）と、枠にする選択範囲 (200, 100)-(600, 300)")
print(f"1回目：日本語「{JA}」を、400×200 の枠に（中央そろえ）")
IMG, bg, src = scene(JA, (200, 100, 400, 200))
before = (src.get_text(), src.get_font_size()[0], src.get_offsets()[1:])
st, lines = run(IMG, [src])
for t in lines:
    print("   ", t)
layers = IMG.get_layers()
out = layers[0]
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in layers)}")
check(st == OK and out.get_name() == "文字（枠に合わせた）" and layers[1] == src and len(layers) == 3,
      "文字レイヤーのすぐ上に、新しい文字レイヤーを 1 つ足した（作業用のレイヤーは残っていない）")
check(not src.get_visible() and (src.get_text(), src.get_font_size()[0], src.get_offsets()[1:]) == before,
      "元の文字レイヤーは、目のマークを外しただけ（文字・大きさ・位置はそのまま）")
got = out.get_text().split("\n")
for n, s in enumerate(got, 1):
    print(f"    {n} 行目：{s}")
size = int(out.get_font_size()[0])
x0, y0, x1, y1 = box(out)
print(f"    新しいレイヤーの位置：({x0}, {y0})-({x1}, {y1})・大きさ {size}px")
check(isinstance(out, Gimp.TextLayer) and 200 <= x0 and x1 <= 600 and 100 <= y0 and y1 <= 300, "枠の中に収まった")
check(textfit.bad_starts(got) == [], "行の頭に「、。」」がない")
probe = Gimp.TextLayer.new(IMG, "-", FONT, 10.0, Gimp.Unit.pixel())
IMG.insert_layer(probe, None, 0)
width = lambda s: Gimp.text_get_extents_font(s, float(size + 1), FONT)[1] if s else 0
probe.set_font_size(float(size + 1), Gimp.Unit.pixel())
probe.set_text("\n".join(textfit.wrap(JA, 400, width)[0]))
print(f"    1px 大きい {size + 1}px にすると：{probe.get_width()}×{probe.get_height()}")
check(probe.get_width() > 400 or probe.get_height() > 200, "1px 大きくすると、枠からはみ出す（いちばん大きい大きさを選んだ）")
IMG.remove_layer(probe)
check(rgb(out) == (192, 57, 43) and out.get_font().get_name() == "Noto Sans CJK JP Bold", "色（#c0392b）とフォントは元のまま")
check(sel(IMG) == "(200, 100)-(600, 300)", "選択範囲（枠）は変えていない")
check(any("試した大きさ" in t for t in lines) and int(lines[1].split("：")[1].split(" ")[0]) <= textfit.max_tries(8, 200),
      f"試した回数は {textfit.max_tries(8, 200)} 回まで（二分探索）")
IMG.delete()

print(f"2回目：英語「{EN}」を、300×150 の枠に（左そろえ）、元の文字レイヤーは見せたまま")
IMG, bg, src = scene(EN, (100, 100, 300, 150))
st, lines = run(IMG, [src], align="left", hide_original=False)
for t in lines:
    print("   ", t)
out = IMG.get_layers()[0]
got = out.get_text().split("\n")
for n, s in enumerate(got, 1):
    print(f"    {n} 行目：{s}")
x0, y0, x1, y1 = box(out)
check(st == OK and src.get_visible() and x0 == 100 and x1 <= 400 and y1 <= 250, "左そろえで枠に収め、元の文字は見せたまま")
check(all(w in EN.split() for s in got for w in s.split()), "英語は単語の途中で切っていない")
check(out.get_justification() == Gimp.TextJustification.LEFT, "そろえ方は左")
IMG.delete()
IMG, bg, src = scene("Supercalifragilisticexpialidocious", (100, 100, 120, 200))
st, lines = run(IMG, [src], max_size=60)
print("    幅 120 の枠に長い 1 単語：", " / ".join(lines[:3]))
check(st == OK and any("単語の途中で切りました" in t for t in lines), "枠より長い単語は、途中で切ったと書いた")
IMG.delete()

print("3回目：断る場面")
IMG, bg, src = scene(JA, (200, 100, 400, 200))
n0, s0 = len(IMG.get_layers()), sel(IMG)
cases = [("文字ではないレイヤーを選んだ", [bg], {}),
         ("2 つ選んだ", [bg, src], {}),
         ("いちばん小さいを 50・大きいを 20 にした", [src], {"min_size": 50, "max_size": 20}),
         ("いちばん小さい 60px でも収まらない", [src], {"min_size": 60})]
for label, ds, props in cases:
    st, lines = run(IMG, ds, **props)
    print(f"    {label}： {lines[0]}")
    check(st != OK, f"{label}ときは断った")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 5, 5)
st, lines = run(IMG, [src])
print("    5×5 の枠：", lines[0])
check(st != OK, "小さすぎる枠は断った")
check(len(IMG.get_layers()) == n0 and src.get_visible(), "断ったときは、レイヤーを足さず、元の文字も変えていない")
Gimp.Selection.none(IMG)
st, lines = run(IMG, [src])
print("    選択範囲なし：", lines[0])
check(st != OK, "枠（選択範囲）がないときは断った")
IMG.delete()
IMG, bg, src = scene("   ", (200, 100, 400, 200))
st, lines = run(IMG, [src])
print("    空白だけの文字：", lines[0])
check(st != OK and "文字がありません" in lines[0], "空白だけの文字は断った")
IMG.delete()

print("失敗 1：幅を 1 文字ずつ足して測った")
s = "AVATAR WAVE TOYOTA"
whole = Gimp.text_get_extents_font(s, 60.0, FONT)[1]
summed = sum(Gimp.text_get_extents_font(c, 60.0, FONT)[1] for c in s)
print(f"    「{s}」60px：1 文字ずつ足す {summed}px・まとめて測る {whole}px（差 {summed - whole}px）")
IMG, bg, src = scene(s, (100, 100, 560, 120))
def best(measure_kind):
    probe = Gimp.TextLayer.new(IMG, "-", FONT, 10.0, Gimp.Unit.pixel())
    IMG.insert_layer(probe, None, 0)
    def fits(sz):
        if measure_kind == "sum":
            m = lambda t: sum(Gimp.text_get_extents_font(c, float(sz), FONT)[1] for c in t)
        else:
            m = lambda t: Gimp.text_get_extents_font(t, float(sz), FONT)[1] if t else 0
        ls = textfit.wrap(s, 560, m)[0]
        if measure_kind == "sum" and max(m(x) for x in ls) > 560 or len(ls) * Gimp.text_get_extents_font(s, float(sz), FONT)[2] > 120:
            return False
        probe.set_font_size(float(sz), Gimp.Unit.pixel())
        probe.set_text("\n".join(ls))
        return measure_kind == "sum" or (probe.get_width() <= 560 and probe.get_height() <= 120)
    r = textfit.search(fits, 8, 200)[0]
    IMG.remove_layer(probe)
    return r
b_sum, b_whole = best("sum"), best("whole")
print(f"    枠 560×120 に 1 行で：1 文字ずつ足す {b_sum}px・まとめて測る {b_whole}px")
check(summed != whole and b_sum != b_whole, "1 文字ずつ足すと、つめの分がずれて、選ぶ大きさが変わる")
IMG.delete()

print("失敗 2：行の頭の「。」を気にしなかった")
found = None
for w in range(300, 461, 8):
    IMG, bg, src = scene(JA, (100, 50, w, 200))
    st, lines = run(IMG, [src], kinsoku=False)
    got = IMG.get_layers()[0].get_text().split("\n")
    if textfit.bad_starts(got):
        IMG.remove_layer(IMG.get_layers()[0])
        st2, _ = run(IMG, [src], kinsoku=True)
        got2 = IMG.get_layers()[0].get_text().split("\n")
        found = (w, got, got2)
        IMG.delete()
        break
    IMG.delete()
w, got, got2 = found or (0, [], [])
print(f"    枠 {w}×200・追い出しなし：" + " ／ ".join(got))
print(f"    枠 {w}×200・追い出しあり：" + " ／ ".join(got2))
check(found is not None, "追い出しを切ると、行の頭に「、。」が来る枠の幅があった")
check(textfit.bad_starts(got2) == [], "追い出しをすると、行の頭に「、。」が来ない")

print("失敗 3：折り返さずに、1 行のまま縮めた")
one = textfit.search(lambda sz: Gimp.text_get_extents_font(JA, float(sz), FONT)[1] <= 400, 4, 200)[0]
IMG, bg, src = scene(JA, (200, 100, 400, 200))
st, lines = run(IMG, [src])
wrapped = int(IMG.get_layers()[0].get_font_size()[0])
IMG.delete()
print(f"    枠 400×200：1 行のまま縮める {one}px・折り返す {wrapped}px")
check(one < wrapped / 2, "1 行のまま縮めると、折り返したときの半分より小さい")

print("記事の画像：400×200 の枠（うすい黄色）に、はみ出していた日本語を合わせた前とあと")
sc, bg, tt = scene(JA, None, size=30.0, w=800, h=400)
tt.set_offsets(40, 40)
frame = Gimp.Layer.new(sc, "枠", 400, 200, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sc.insert_layer(frame, None, 1)
frame.set_offsets(200, 120)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#fff3c4"))
frame.edit_fill(Gimp.FillType.FOREGROUND)
Gimp.context_pop()
shots = OUT / "fit_photo"
shots.mkdir(exist_ok=True)
d0 = sc.duplicate()
gimp_io.export_image(d0, shots / "step03-fittext-before.png", "png")
d0.delete()
sc.select_rectangle(Gimp.ChannelOps.REPLACE, 200, 120, 400, 200)
st, lines = run(sc, [tt])
print("   ", lines[0])
Gimp.Selection.none(sc)
d1 = sc.duplicate()
gimp_io.export_image(d1, shots / "step03-fittext-after.png", "png")
d1.delete()
check(st == OK and (shots / "step03-fittext-after.png").exists(), "前とあとの画像を 2 枚書き出した（800×400、このツールの本当の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    for f in shots.glob("step03-fittext-*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
sc.delete()
print("GPM-TEST-OK")
