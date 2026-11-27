# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-4 背景を消す）。本物の AI は呼ばない（単色の背景の計算だけ）
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import ai_runner, gimp_io, pngio
from gi.repository import GLib
PROC = "plug-in-gpm-cutout"
OK = Gimp.PDBStatusType.SUCCESS


def product_png(path, w, h, ink=(25, 25, 30)):
    """白い紙の上の、黒い楕円の製品（縁は 4×4 の平均でなめらかに）。"""
    rows = []
    for y in range(h):
        line = bytearray()
        for x in range(w):
            k = sum(1 for i in range(4) for j in range(4)
                    if ((x + (i + .5) / 4 - w / 2) / (w * .35)) ** 2 + ((y + (j + .5) / 4 - h / 2) / (h * .35)) ** 2 <= 1) / 16
            line += bytes(round(255 * (1 - k) + c * k) for c in ink)
        rows.append(bytes(line))
    path.write_bytes(pngio.write(w, h, 3, rows))
    return path


def run(image, layer, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


def mask_at(layer, x, y):
    return round(layer.get_mask().get_pixel(x, y).get_rgba()[0] * 255)


def leftovers():
    return sorted(p for p in os.listdir(tempfile.gettempdir()) if p.startswith("gpm-cutout-"))


SRC = product_png(OUT / "product.png", 240, 160)
img = Gimp.Image.new(480, 320, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "台紙", 0, 0, 480, 320, "#2E4A7A")
prod = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(SRC)))
img.insert_layer(prod, None, 0)
prod.set_name("製品")
prod.set_offsets(160, 100)
CX, CY = 160 + 120, 100 + 80
before_px = [prod.get_pixel(x, y).get_rgba()[:3] for x, y in ((0, 0), (120, 80), (40, 80))]
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 50, 40)
TMP0 = leftovers()

print("1回目：単色の背景（AI なし）で、背景を消す")
st, lines, cut = run(img, prod)
for t in lines:
    print("   ", t)
check(st == OK and cut.get_name() == "製品（切り抜き）" and len(img.get_layers()) == 3, "切り抜きのレイヤーを 1 枚足した")
check(cut.get_mask() is not None and not prod.get_visible() and cut.get_visible(), "複製にレイヤーマスクをつけ、元は隠しただけ")
print(f"    マスクの値：真ん中 {mask_at(cut, 120, 80)}、すみ {mask_at(cut, 0, 0)}（255 が残す、0 が消す）")
check(mask_at(cut, 120, 80) == 255 and mask_at(cut, 0, 0) == 0, "製品は残り、白い紙は消えた")
check([prod.get_pixel(x, y).get_rgba()[:3] for x, y in ((0, 0), (120, 80), (40, 80))] == before_px, "元のレイヤーの画素は変えていない")
ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
check((x1, y1, x2, y2) == (10, 10, 60, 50), "作業の前の選択範囲に戻した")
check(leftovers() == TMP0, "一時フォルダは消した")

w, h, ch, rows = pngio.read(SRC.read_bytes())
px = pngio.to_rgba(w, ch, rows)
soft = ai_runner.solid_mask(px)

print("失敗 1：切り抜いた画像（RGBA）の明るさを、マスクにした")
cutpx = [[(r, g, b, v) for (r, g, b, _a), v in zip(line, m)] for line, m in zip(px, soft)]
naive = ai_runner.mask_from_cutout_naive(cutpx)
print(f"    真ん中の値：明るさだと {naive[80][120]}、α だと {soft[80][120]}")
check(naive[80][120] < 40 and soft[80][120] == 255, "明るさだと黒い製品が消える。α を使えば残る")

print("失敗 2：マスクを、レイヤーの位置（160, 100）に合わせなかった")
mpath = OUT / "mask-alpha.png"
mpath.write_bytes(ai_runner.alpha_png(soft))
for label, move in (("合わせない", False), ("合わせる", True)):
    pic = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(mpath)))
    img.insert_layer(pic, None, 0)
    if move:
        pic.set_offsets(160, 100)
    img.select_item(Gimp.ChannelOps.REPLACE, pic)
    print(f"    {label}：製品の真ん中（{CX}, {CY}）の選択 {Gimp.Selection.value(img, CX, CY)}、"
          f"画像の左上（20, 20）の選択 {Gimp.Selection.value(img, 20, 20)}")
    if not move:
        bad = (Gimp.Selection.value(img, CX, CY), Gimp.Selection.value(img, 20, 20))
    img.remove_layer(pic)
check(bad[0] == 0 and Gimp.Selection.value(img, CX, CY) == 255, "合わせないと製品の真ん中が消え、合わせると残る")
Gimp.Selection.none(img)

print("失敗 3：色の差で、ぱきっと 0 か 255 に分けた")
hard = ai_runner.solid_mask(px, soft=False)
fh, fs = ai_runner.fringe_count(px, hard), ai_runner.fringe_count(px, soft)
print(f"    全部残したのに明るい縁の画素：ぱきっと {fh} 個、なだらか {fs} 個")
check(fh > 0 and fs == 0, "なだらかにすると、暗い台紙に置いたときの白いフチが消える")

print("2回目：rembg（AI）を、許可なしで選んだ")
n0 = len(img.get_layers())
st, lines, _ = run(img, prod, provider="rembg", rembg_path="/usr/bin/rembg")
for t in lines:
    print("   ", t)
check(st != OK and "GPM_AI_ALLOW_REAL_CALLS" in lines[0] and len(img.get_layers()) == n0, "本物の AI は呼ばずに断り、画像も変えない")

print("3回目：大きな写真（2400×1600）")
big = Gimp.Image.new(2400, 1600, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(big, None, "紙", 0, 0, 2400, 1600, "#FFFFFF")
gimp_io.add_rect_layer(big, None, "箱", 800, 500, 800, 600, "#202020")
paper = big.merge_down(big.get_layers()[0], Gimp.MergeType.EXPAND_AS_NECESSARY)
st, lines, cut2 = run(big, paper)
print("   ", lines[0])
m2 = cut2.get_mask() if cut2 else None
print(f"    マスクの大きさ {m2.get_width()}×{m2.get_height()}、箱の真ん中 {mask_at(cut2, 1200, 800)}、紙のすみ {mask_at(cut2, 5, 5)}")
check(st == OK and (m2.get_width(), m2.get_height()) == (2400, 1600), "長い辺 1024 に縮めて渡し、マスクはもとの大きさに戻した")
check(mask_at(cut2, 1200, 800) == 255 and mask_at(cut2, 5, 5) == 0, "大きな写真でも、箱は残り紙は消えた")
big.delete()

print("4回目：一部が画像の外にはみ出したレイヤー")
out_l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(SRC)))
img.insert_layer(out_l, None, 0)
out_l.set_name("はみ出し")
out_l.set_offsets(-100, 0)
st, lines, cut3 = run(img, out_l)
print("   ", lines[0])
check(st == OK and mask_at(cut3, 50, 80) == 0 and mask_at(cut3, 150, 80) == 255,
      "見えている部分だけ調べ、外の部分は消したままにした")

print("5回目：文字のレイヤーとグループ")
font = Gimp.Font.get_by_name("Noto Sans CJK JP Regular") or Gimp.context_get_font()
t = Gimp.TextLayer.new(img, "文字", font, 20.0, Gimp.Unit.pixel())
img.insert_layer(t, None, 0)
g = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(g, None, 0)
res = [run(img, x)[0] for x in (t, g)]
check(all(s != OK for s in res), "ふつうのレイヤーでなければ断った")
check(leftovers() == TMP0, "一時フォルダは、どの回も残っていない")
print("GPM-TEST-OK")
