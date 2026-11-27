# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-54 アクリルキーホルダーの白版とカットライン）。AI は使わない
import hashlib, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import acrylic as A, gimp_io
PROC = "plug-in-gpm-acrylic"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("acrylic")
W0, H0 = 640, 720                   # 約 46×52mm（350dpi）
OFF = A.mm_px(2, 350)               # 2mm ＝ 28px


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    props.setdefault("output_folder", dst)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), "", [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def new_layer(img, name, opacity=100.0):
    l = Gimp.Layer.new(img, name, W0, H0, Gimp.ImageType.RGBA_IMAGE, opacity, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    return l


def fill(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def ellipse(img, cx, cy, rx, ry, op=Gimp.ChannelOps.REPLACE):
    img.select_ellipse(op, cx - rx, cy - ry, 2 * rx, 2 * ry)


def artwork():
    """ねこの顔（耳つき）と、右下の輪の取っ手。下に 30% の影。左上に、はなれたハート、左下に遠い星（どちらも最初は隠す）。"""
    img = Gimp.Image.new(W0, H0, Gimp.ImageBaseType.RGB)
    shadow = new_layer(img, "影", 30.0)
    ellipse(img, 300, 615, 190, 35)
    fill(img, shadow, "#000000")
    body = new_layer(img, "ねこ")
    ellipse(img, 300, 380, 200, 200)
    ellipse(img, 170, 200, 60, 60, Gimp.ChannelOps.ADD)
    ellipse(img, 430, 200, 60, 60, Gimp.ChannelOps.ADD)
    fill(img, body, "#f4a261")
    ellipse(img, 520, 520, 110, 110)
    ellipse(img, 520, 520, 60, 60, Gimp.ChannelOps.SUBTRACT)
    fill(img, body, "#e76f51")
    for x in (230, 370):
        ellipse(img, x, 350, 22, 22)
        fill(img, body, "#264653")
    heart = new_layer(img, "ハート")
    ellipse(img, 70, 70, 30, 30)
    fill(img, heart, "#e63946")
    heart.set_visible(False)
    star = new_layer(img, "星")
    ellipse(img, 40, 690, 20, 20)
    fill(img, star, "#e9c46a")
    star.set_visible(False)
    img.set_resolution(350, 350)
    return img, heart, star


def selection_bytes(img):
    ch = img.get_selection()
    return bytes(ch.get_buffer().get(Gegl.Rectangle.new(0, 0, W0, H0), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))


def rows_of(sel):
    t = bytes(49 if v else 48 for v in range(256))
    return [int(sel[y * W0:(y + 1) * W0].translate(t)[::-1], 2) for y in range(H0)]


def visible_selection(img):
    """GIMP のふつうのやり方：見えている状態をレイヤーにして、「不透明部分を選択範囲に」。"""
    v = Gimp.Layer.new_from_visible(img, img, "見えている状態")
    img.insert_layer(v, None, 0)
    img.select_item(Gimp.ChannelOps.REPLACE, v)
    return v


def rgba(img, x, y):
    layer = img.get_layers()[0]
    return "#%02x%02x%02x/%d" % tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def layer_px(layer, x, y):
    ox, oy = layer.get_offsets()[1:]
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x - ox, y - oy, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


art, heart, star = artwork()
before = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()
n0 = len(art.get_layers())

print("失敗 1：「不透明部分を選択範囲に」をそのまま黒でぬって、白版にした")
d = art.duplicate()
visible_selection(d)
sel = selection_bytes(d)
some = len(sel) - sel.count(0)
soft = sum(sel.count(bytes((v,))) for v in range(1, 128))
d.delete()
print(f"    選択範囲 {some}px のうち、半分より透明な所（影）{soft}px")
check(soft > 10000, "影まで白版に入った（白版に影やぼかしは使えない、と書く印刷所がある）")

print("失敗 2：選択範囲を 2mm（28px）広げて、カットラインにした")
d = art.duplicate()
visible_selection(d)
Gimp.Selection.grow(d, OFF)
grown = rows_of(selection_bytes(d))
d.delete()
inner = A.holes(grown, W0)
print(f"    中抜き {A.pieces(inner)} つ（{A.count(inner)}px）：輪の取っ手の中")
check(A.pieces(inner) == 1, "輪の中が、切り抜く穴として残った")

print("失敗 3：はなれたハートを見せたまま、広げた")
heart.set_visible(True)
d = art.duplicate()
visible_selection(d)
Gimp.Selection.grow(d, OFF)
n = A.pieces(rows_of(selection_bytes(d)))
d.delete()
heart.set_visible(False)
print(f"    カットした形：{n} つ")
check(n == 2, "ハートが、べつのかけらになった")

print("1回目：見るだけ（350dpi・2mm・0.1mm・うすい影はカットに入れない・上のまんなかに穴）")
st, name, lines = run(art)
for l in lines:
    print("   ", l)
check(st == OK and name == "" and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")
check(lines[0].startswith("注意：絵のふちに、うすい影やぼかし") and "切り落とされます" in lines[1],
      "うすい影があることを、結果の文の最初に知らせた")
check(any("ふさぎました" in l for l in lines), "輪の中の穴をふさいだ")

print("2回目：作って書き出す")
st, name, lines = run(art, mode="write")
for l in lines[-2:]:
    print("   ", l)
psd = load(dst / name)
names = [l.get_name() for l in psd.get_layers()]
PW, PH = psd.get_width(), psd.get_height()
print(f"    {name}：{PW}×{PH}・レイヤー {' / '.join(names)}")
check(st == OK and names == ["カットライン", "絵", "白版"], "PSD に、カットライン・絵・白版の 3 つのレイヤーが入った")
L = {l.get_name(): l for l in psd.get_layers()}
cut_l, art_l, white_l = L["カットライン"], L["絵"], L["白版"]
ox, oy = art_l.get_offsets()[1:]
face = (ox + 300, oy + 380)                       # ねこの顔のまんなか
shade = (ox + 300, oy + 640)                      # 影だけの所
ring_in = (ox + 520, oy + 520)                    # 輪の取っ手の中
w_face, w_shade, w_ring = layer_px(white_l, *face), layer_px(white_l, *shade), layer_px(white_l, *ring_in)
print(f"    白版：顔 {w_face}・影 {w_shade}・輪の中 {w_ring}")
check(w_face == (0, 0, 0, 255) and w_shade[3] == 0 and w_ring[3] == 0, "白版は不透明な所だけ（影と輪の中には入れない）")
left_edge = ox + 100                              # 顔の左のふち（x＝100）
line_x = [x for x in range(PW) if layer_px(cut_l, x, oy + 380)[3]]
print(f"    顔の左のふち x＝{left_edge}・カットライン x＝{line_x[0]}〜{line_x[2]}（{left_edge - line_x[0]}px 外）")
check(line_x and left_edge - line_x[0] in (OFF, OFF + 1), "カットラインは、絵から 2mm（28px）外")
ring_line = layer_px(cut_l, *ring_in)
check(ring_line[3] == 0, "輪の中には、カットラインを引かなかった")
col = ox + 300
low = max(y for y in range(PH) if layer_px(cut_l, col, y)[3])
print(f"    まんなかの列：顔の下のはし y＝{oy + 580}・影の下のはし y＝{oy + 650}・カットライン y＝{low}")
check(oy + 580 < low < oy + 650, "カットラインは不透明な絵に合わせ、影の下のはしは外に出た")
prev = load(dst / lines[-1].split("→ ")[1])
print(f"    {prev.get_width()}×{prev.get_height()} の確かめる用 PNG")
check((prev.get_width(), prev.get_height()) == (PW, PH), "確かめる用の PNG も書き出した")
prev.delete()
psd.delete()
v2 = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()
check(v2 == before and len(art.get_layers()) == n0, "開いている画像は変えていない")

print("3回目：うすい影もカットに入れる・穴なし・カットラインまで 3mm（見るだけ）")
st, _n, lines3 = run(art, soft_edges="include", hole="none", offset_mm=3.0)
for l in lines3[1:5]:
    print("   ", l)
check(st == OK and "うすい影・ぼかしもカットの形に入れました（白の下地なしで透けます）" in lines3, "選べば、うすい影もカットの形に入れる")
check("金具の穴はつけていません" in lines3, "穴なしにできた")

print("4回目：同じ名前でもう 1 回")
st, name4, lines4 = run(art, mode="write")
print(f"    {name} → {lines4[-2].split('→ ')[1]}・{lines4[-1].split('→ ')[1]}")
check(name4 == "キーホルダー (2).psd" and (dst / "キーホルダー (2)_確認.png").is_file(), "上書きせず、別の名前にした")

print("5回目：はなれたハート（広げたあとのすき間 2mm より細い）を見せる（見るだけ）")
heart.set_visible(True)
st, _n, l5 = run(art)
heart.set_visible(False)
print("   ", [l for l in l5 if l.startswith("くぼみ")][0])
check(st == OK, "2mm より細いすき間はつないで、1 つの形にした")

print("6回目：断る場面")
star.set_visible(True)
empty = Gimp.Image.new(200, 200, Gimp.ImageBaseType.RGB)
el = Gimp.Layer.new(empty, "透明", 200, 200, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
empty.insert_layer(el, None, 0)
big = Gimp.Image.new(12000, 12000, Gimp.ImageBaseType.RGB)
before_files = sorted(q.name for q in dst.iterdir())
res = []
for label, im in (("遠い星", art), ("透明だけの画像", empty), ("大きすぎる画像（12000×12000px）", big)):
    st, _n, l5 = run(im, mode="write")
    print(f"    {label}： {l5[0]}")
    res.append(st != OK)
star.set_visible(False)
empty.delete()
big.delete()
check(all(res) and sorted(q.name for q in dst.iterdir()) == before_files, "3 つとも断り、何も書き出さなかった")

print("7回目：名前に「../」を入れる")
st, name6, _ = run(art, mode="write", name="../外")
print(f"    ../外 → {name6}")
check(st == OK and (dst / name6).is_file() and not (dst.parent / "外.psd").exists(), "保存先のフォルダの外には書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    p = load(dst / "キーホルダー_確認.png")
    gimp_io.export_image(p, save / "step03-acrylic.png", "png")
    p.delete()
    s = load(dst / "キーホルダー.psd")
    for l in s.get_layers():
        l.set_visible(l.get_name() == "白版")
    gimp_io.flatten_onto(s, "#d9d9d9")
    gimp_io.export_image(s, save / "step03-acrylic-white.png", "png")
    s.delete()
art.delete()
print("GPM-TEST-OK")
