# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-6 段階・円形フィルター）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import adjust, gimp_io

PROC = "plug-in-gpm-gradfilter"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def gray(w=1200, h=800):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "灰色", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new("#808080"))
    l.fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return img


def seen(img):
    """見えている状態を1枚にまとめたコピーのレイヤー（呼んだ側で image を消す）。"""
    d = img.duplicate()
    d.flatten()
    return d, d.get_layers()[0]


def srgb(layer, x, y):
    """(x, y) の色を、ふだん目にする sRGB の 0〜255 で返す（get_rgba() は光の量に比例した値なので使わない）。"""
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def v(layer, x, y):
    return srgb(layer, x, y)[0]


def column(layer, x, h):
    return [v(layer, x, y) for y in range(h)]


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


print("1回目：段階・上から 50%・明るさ -40（灰色 128 の画像）")
img = gray()
base = img.get_layers()[0]
before = hashlib.sha256(pixels(base)).hexdigest()
st, group = run(img)
check(st == OK, "実行が成功した")
print(f"    グループ：{group.get_name()}")
check(group.get_mode() == Gimp.LayerMode.PASS_THROUGH and len(group.get_filters()) == 1,
      "パススルーのグループに、フィルターが1つついている")
d, flat = seen(img)
col = column(flat, 600, 800)
print("    上からの明るさ：" + "／".join(f"{y}px {col[y]}" for y in (0, 100, 200, 300, 399, 400, 799)))
jump = max(abs(col[y + 1] - col[y]) for y in range(799))
print(f"    となりの行との差の最大：{jump}")
check(col[0] < col[100] < col[200] < col[300] <= col[399] and col[400] == col[799] == 128,
      "上ほど暗く、400px（50%）から下は元の 128 のまま")
check(jump <= 2, "途中に、はっきりした境目がない（となりの行との差が 2 以下）")
d.delete()
check(hashlib.sha256(pixels(base)).hexdigest() == before, "灰色のレイヤーの画素は変わっていない")
check(Gimp.Selection.is_empty(img) and len(img.get_channels()) == 0, "選択範囲も作業用のチャンネルも残っていない")

print("2回目：四角い選択範囲で空を選んで暗くしたとき（失敗談1）")
hard = gray()
Gimp.Image.select_rectangle(hard, Gimp.ChannelOps.REPLACE, 0, 0, 1200, 400)
hl = hard.get_layers()[0]
op, params = adjust.preset_params("brightness", -40)
f = Gimp.DrawableFilter.new(hl, op, "test")
for k, val in params:
    f.get_config().set_property(k, val)
hl.merge_filter(f)
print(f"    399px {v(hl, 600, 399)}／400px {v(hl, 600, 400)}")
check(v(hl, 600, 400) - v(hl, 600, 399) > 20, "選択範囲の端で、明るさが急に変わる（はっきりした線になる）")
hard.delete()

print("3回目：あとから強さを直す・XCF に保存する（失敗談2）")
f = group.get_filters()[0]
cfg = f.get_config()
print(f"    最初の値：brightness {cfg.get_property('brightness'):.2f}")
cfg.set_property("brightness", -0.05)
f.update()
d, flat = seen(img)
top_after = v(flat, 600, 0)
print(f"    -10 にあたる値（-0.05）に直したあとの、いちばん上：{top_after}")
check(col[0] < top_after < 128 and v(flat, 600, 600) == 128, "あとから弱くできた。効く場所（上の半分）はそのまま")
d.delete()
path = OUT / "gradfilter.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(path)), None)
again = load(path)
d, flat = seen(again)
check(v(flat, 600, 0) == top_after and v(flat, 600, 600) == 128, "XCF に保存して開き直しても、効き方と場所が同じ")
d.delete()
again.delete()
img.remove_layer(group)
d, flat = seen(img)
check(v(flat, 600, 0) == 128, "グループを消すと、元の明るさに戻った")
d.delete()
img.delete()

print("4回目：円形・露出 -30（失敗談3）")
for inside in (False, True):
    img = gray()
    st, g = run(img, shape="radial", kind="exposure", strength=-30, radius=100, inside=inside)
    d, flat = seen(img)
    center, corner, half = v(flat, 600, 400), v(flat, 0, 0), v(flat, 900, 400)
    label = "内側" if inside else "外側"
    print(f"    {label}：真ん中 {center}／中間（900, 400）{half}／左上の角 {corner}")
    if inside:
        check(center < half < corner and corner == 128, "「内側」は真ん中が暗く、角は元のまま")
    else:
        check(corner < half < center and center == 128, "「外側」（最初の値）は角が暗く、真ん中は元のまま")
    d.delete()
    img.delete()

print("5回目：もともと選択範囲があるとき")
img = gray()
Gimp.Image.select_rectangle(img, Gimp.ChannelOps.REPLACE, 100, 100, 50, 50)
st, g = run(img, edge="bottom", length=30)
ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
check(st == OK and (x1, y1, x2, y2) == (100, 100, 150, 150), "元の選択範囲（100, 100 から 50x50）に戻した")
check(len(img.get_channels()) == 0, "作業用のチャンネルを残していない")
d, flat = seen(img)
print(f"    下から 30%：799px {v(flat, 600, 799)}／600px {v(flat, 600, 600)}／559px {v(flat, 600, 559)}")
check(v(flat, 600, 799) < v(flat, 600, 600) < 128 and v(flat, 600, 559) == 128 and v(flat, 125, 125) == 128,
      "下ほど暗く、元の選択範囲には関係なく効いた")
d.delete()

print("6回目：間違った指定")
n = len(img.get_layers())
st, g = run(img, strength=0)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR and len(img.get_layers()) == n, "強さ 0 は断り、グループを作らなかった")
img.delete()
print("7回目：自作の絵（空・夕日・草原。tests/fixtures/step01/photo_gps.jpg）に、上から 60%・明るさ -40")
img = load(FIXTURES / "step01" / "photo_gps.jpg")
base = img.get_layers()[0]
d0, flat0 = seen(img)
pts = [(100, 0), (100, 240), (100, 479), (600, 400), (100, 700)]
b0 = [srgb(flat0, x, y) for x, y in pts]
before = hashlib.sha256(pixels(base)).hexdigest()
st, group = run(img, length=60)
check(st == OK, "自作の絵でも成功した")
d1, flat1 = seen(img)
b1 = [srgb(flat1, x, y) for x, y in pts]
for (x, y), c0, c1 in zip(pts, b0, b1):
    print(f"    ({x}, {y})：{c0} → {c1}")
check(b1[0][2] < b0[0][2] - 20 and b1[1][2] < b0[1][2] and b1[2] == b0[2] and b1[4] == b0[4],
      "空の上ほど暗くなり、480px（60%）より下の草原は元のまま")
check(hashlib.sha256(pixels(base)).hexdigest() == before, "絵のレイヤーの画素は変わっていない")
photo = OUT / "gradfilter_photo"
photo.mkdir(exist_ok=True)
for name, dd in (("before", d0), ("after", d1)):
    dd.scale(600, 400)
    gimp_io.export_image(dd, photo / f"step02-gradfilter-{name}.png", "png")
    dd.delete()
check((photo / "step02-gradfilter-after.png").exists(), "比べる画像を2枚書き出した（600x400、GIMP の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（例：GPM_SAVE_IMAGES=docs/images）
    for f in photo.glob("step02-gradfilter-*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
img.delete()
print("GPM-TEST-OK")
