# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-9 SNS のセーフエリア）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io

PROC = "plug-in-gpm-safe-area"
OK = Gimp.PDBStatusType.SUCCESS
RECIPES = REPO / "code" / "step01" / "gpm-safe-area" / "recipes"
src, dst = fresh_dirs("safe-area", ["step01/rotated.jpg"])


def text(img, s, size, x, y, visible=True):
    t = Gimp.TextLayer.new(img, s, Gimp.context_get_font(), size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_offsets(x, y)
    t.set_visible(visible)
    return t


def box_layer(img, name, x, y, w, h, color):
    return gimp_io.add_rect_layer(img, None, name, x, y, w, h, color)


# 1080x1920 の縦長の画像を作って XCF で保存し、開き直す
img = Gimp.Image.new(1080, 1920, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 1080, 1920, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
box_layer(img, "飾りの帯", 0, 0, 1080, 120, "#3949AB")          # 対象ではない
box_layer(img, "[守る]顔", 850, 1000, 200, 200, "#8D6E63")      # 右にはみ出す
text(img, "INSIDE", 60, 300, 900)
text(img, "TOP", 60, 400, 100)
edge = text(img, "EDGE", 40, 300, 262)                          # 枠は上にはみ出すが、文字は中
text(img, "HIDDEN", 60, 0, 0, visible=False)
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(src / "poster.xcf")), None)
img.delete()
img = load(src / "poster.xcf")
ok, ex, ey = [l for l in img.get_layers() if l.get_name() == "EDGE"][0].get_offsets()
print("    EDGE の枠の上端:", ey, "（安全な範囲の上端は 269）")
n_before = len(img.get_layers())

print("1回目：ガイドを重ねる（Instagram ストーリーズ広告）")
st = run_proc(PROC, image=img, mode="overlay", preset="instagram-stories-ad")
check(st == OK, "実行が成功した")
top = img.get_layers()[0]
check(top.is_group() and top.get_name().startswith("GPM セーフエリア"), "いちばん上にガイドのグループが足された")
kids = top.get_children()
boxes = sorted((k.get_name(), k.get_offsets()[1:], k.get_width(), k.get_height()) for k in kids)
for b in boxes:
    print("   ", b)
check(len(kids) == 4, "上・下・左・右の4枚")
check(("隠れる範囲（上）", (0, 0), 1080, 269) in boxes and ("隠れる範囲（下）", (0, 1248), 1080, 672) in boxes,
      "上 269px・下 672px（14%・35%）")
check(len(img.get_layers()) == n_before + 1, "ほかのレイヤーの数は変わっていない")
check((img.get_width(), img.get_height()) == (1080, 1920), "画像の大きさは変わっていない")

print("2回目：確かめる（ガイドが重なったまま）")
st = run_proc(PROC, image=img, mode="check", preset="instagram-stories-ad", output_folder=dst)
check(st == OK, "実行が成功した")
rows = read_report(dst / "gpm-safe-area-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
check(res["INSIDE"][2] == "OK", "真ん中の文字は OK")
check(res["TOP"][2] == "はみ出し" and res["TOP"][3] == "上", "上の文字は「上」にはみ出し")
check(res["EDGE"][2] == "OK", "枠は上に出ていても、文字そのものが中なら OK（色のついた部分で測る）")
check(res["[守る]顔"][2] == "はみ出し" and res["[守る]顔"][3] == "右", "[守る] の顔は「右」にはみ出し")
check("HIDDEN" not in res and "飾りの帯" not in res, "隠れたレイヤーと、対象でないレイヤーは調べない")
check(not any(k.startswith("隠れる範囲") for k in res), "ガイドのグループは対象にしない")
check(len(img.get_layers()) == n_before + 1, "開いている画像のレイヤーは増えていない")
check(Gimp.Selection.is_empty(img), "開いている画像の選択範囲は変えていない")
pv = load(dst / "poster_safe-area.png")
layer = pv.get_layers()[0]
r1 = layer.get_pixel(540, 200).get_rgba()      # 上の帯（白の上に赤 40%）
r2 = layer.get_pixel(540, 600).get_rgba()      # 安全な範囲（白のまま）
print("    帯の色:", [round(v, 2) for v in r1[:3]], "中の色:", [round(v, 2) for v in r2[:3]])
check(r1[0] > 0.8 and r1[1] < 0.8 and r2[1] > 0.95, "確認用の画像に、隠れる範囲が赤く入っている")
meta = gimp_io.metadata_summary(pv)
print("    メタデータ:", {k: v for k, v in meta.items() if v})
check(not any(meta[k] for k in ("gps", "location_text", "camera", "owner_serial", "datetime", "comment")),
      "確認用の画像に、撮影場所・カメラ・日時・コメントがない")
pv.delete()


def png_chunks(path):
    import struct
    data, pos, out = path.read_bytes(), 8, []
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        out.append(kind.decode("latin-1"))
        pos += 12 + n
    return out


chunks = png_chunks(dst / "poster_safe-area.png")
print("    PNG の中の区切り:", sorted(set(chunks)))
check(not {"eXIf", "tEXt", "iTXt", "zTXt"} & set(chunks), "ファイルそのものにも、EXIF・文字の情報が入っていない")

print("3回目：もう一度確かめる")
run_proc(PROC, image=img, mode="check", preset="instagram-stories-ad", output_folder=dst)
check((dst / "poster_safe-area (2).png").exists() and (dst / "gpm-safe-area-report (2).csv").exists(),
      "上書きせず「(2)」をつけた")

print("4回目：比率の違う基準（YouTube のバナー）で確かめる")
d4 = OUT / "safe-area" / "yt"
d4.mkdir()
run_proc(PROC, image=img, mode="check", preset="youtube-banner", output_folder=d4)
rows = read_report(d4 / "gpm-safe-area-report.csv")
check(rows[1][1] == "比率" and rows[1][2] == "注意", "比率が違うと、一覧の最初に注意を出した")

print("5回目：レシピで決める")
d5 = OUT / "safe-area" / "recipe"
d5.mkdir()
st = run_proc(PROC, image=img, mode="check", preset="recipe",
              recipe_file=RECIPES / "example-custom.json", output_folder=d5)
check(st == OK, "例のレシピで実行できた")
res = {r[0]: r for r in read_report(d5 / "gpm-safe-area-report.csv")[1:]}
print("    TOP:", res["TOP"], "／ EDGE:", res["EDGE"])
check(res["EDGE"][2] == "はみ出し" and "上" in res["EDGE"][3], "上を 15% にすると、EDGE も上にはみ出す")
img.delete()

print("6回目：向きの情報がある写真")
ph = load(src / "rotated.jpg")
d6 = OUT / "safe-area" / "rot"
d6.mkdir()
st = run_proc(PROC, image=ph, mode="check", preset="note-site-header", output_folder=d6, fix_orientation=False)
check(st != OK and (ph.get_width(), ph.get_height()) == (800, 600), "回すのを許可しないときは断り、画像を変えなかった")
st = run_proc(PROC, image=ph, mode="check", preset="note-site-header", output_folder=d6)
check(st == OK and (ph.get_width(), ph.get_height()) == (600, 800), "向きを直してから確かめた（600x800）")
check(gimp_io.orientation_tag(ph) == 1, "向きの情報は「そのまま」になった")
ph.delete()

print("断る場面")
bad = OUT / "safe-area" / "bad"
bad.mkdir()
img = Gimp.Image.new(1080, 1920, Gimp.ImageBaseType.RGB)
l = Gimp.Layer.new(img, "bg", 1080, 1920, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(l, None, 0)
recipes = {
    "nan.json": '{"version":1,"presets":[{"id":"a","label":"a","canvas":[1080,1920],"unit":"px",'
                '"safe":{"top":NaN,"bottom":0,"left":0,"right":0}}]}',
    "dup.json": '{"version":1,"version":1,"presets":[]}',
    "unknown.json": '{"version":1,"presets":[{"id":"a","label":"a","canvas":[1080,1920],"unit":"px",'
                    '"safe":{"top":0,"bottom":0,"left":0,"right":0},"exec":"rm -rf /"}]}',
    "toobig.json": '{"version":1,"presets":[{"id":"a","label":"a","canvas":[1080,1920],"unit":"percent",'
                   '"safe":{"top":60,"bottom":50,"left":0,"right":0}}]}',
    "http.json": '{"version":1,"presets":[{"id":"a","label":"a","canvas":[1080,1920],"unit":"px",'
                 '"safe":{"top":0,"bottom":0,"left":0,"right":0},"source":"http://example.com/"}]}',
}
rdir = OUT / "safe-area" / "recipes"
rdir.mkdir()
for name, body in recipes.items():
    (rdir / name).write_text(body, encoding="utf-8")
    check(run_proc(PROC, image=img, mode="check", preset="recipe", recipe_file=rdir / name,
                   output_folder=bad) != OK, f"おかしなレシピ（{name}）は断った")
(rdir / "link.json").symlink_to(RECIPES / "example-custom.json")
check(run_proc(PROC, image=img, mode="check", preset="recipe", recipe_file=rdir / "link.json",
               output_folder=bad) != OK, "シンボリックリンクのレシピは断った")
check(run_proc(PROC, image=img, mode="check", preset="recipe", output_folder=bad) != OK,
      "レシピを選ばずに「レシピで決める」は断った")
check(run_proc(PROC, image=img, mode="check", preset="instagram-stories-ad") != OK, "保存先を選ばずに確かめるのは断った")
check(list(bad.iterdir()) == [], "断ったときは、何も書き出していない")
img.delete()
print("GPM-TEST-OK")
