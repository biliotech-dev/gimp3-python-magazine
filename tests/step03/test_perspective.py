# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-9 遠近法に沿って貼る）。AI ではない
import math, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import perspective
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-perspective"
OK = Gimp.PDBStatusType.SUCCESS
W, H = 400, 300
PW, PH = 100, 80
QUAD = [(80, 40), (300, 60), (290, 200), (70, 260)]          # 左上・右上・右下・左下
NAMES = {(230, 40, 40): "赤", (40, 180, 60): "緑", (40, 70, 220): "青", (240, 210, 40): "黄"}


def poster(img):
    """左上が赤・右上が緑・左下が青・右下が黄の、4 色のポスター（100×80）。"""
    layer = Gimp.Layer.new(img, "ポスター", PW, PH, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    data = bytearray()
    for y in range(PH):
        for x in range(PW):
            c = [(230, 40, 40), (40, 180, 60), (40, 70, 220), (240, 210, 40)][(y >= PH // 2) * 2 + (x >= PW // 2)]
            data += bytes((*c, 255))
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, PW, PH), "R'G'B'A u8", bytes(data))
    buf.flush()
    layer.set_offsets(10, 10)
    return layer


def make_path(img, pts):
    p = Gimp.Path.new(img, "4点")
    img.insert_path(p, None, 0)
    flat = []
    for x, y in pts:
        flat += [x, y, x, y, x, y]
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, True)
    img.set_selected_paths([p])
    return p


def px(layer, x, y):
    """画像の座標 (x, y) の色。レイヤーの外なら None。"""
    _ok, ox, oy = layer.get_offsets()
    lx, ly = x - ox, y - oy
    if not (0 <= lx < layer.get_width() and 0 <= ly < layer.get_height()):
        return None
    b = bytes(layer.get_buffer().get(Gegl.Rectangle.new(lx, ly, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    return tuple(b)


def name(c):
    if c is None or c[3] < 128:
        return "透明"
    return NAMES[min(NAMES, key=lambda k: sum((a - b) ** 2 for a, b in zip(k, c[:3])))]


def corner_colors(layer, q=None):
    """四角の四隅から、真ん中へ 12px 入ったところの色（左上・右上・右下・左下）。"""
    q = q or QUAD
    cx, cy = sum(p[0] for p in q) / 4, sum(p[1] for p in q) / 4
    out = []
    for x, y in q:
        d = ((cx - x) ** 2 + (cy - y) ** 2) ** 0.5
        out.append(name(px(layer, round(x + (cx - x) * 12 / d), round(y + (cy - y) * 12 / d))))
    return out


def inside(x, y, q):
    return all(perspective.cross(q[i], q[(i + 1) % 4], (x, y)) >= 0 for i in range(4))


def outside_count(layer):
    """四角の外に出た、不透明な画素の数（ふちの 2px は数えない）。"""
    _ok, ox, oy = layer.get_offsets()
    w, h = layer.get_width(), layer.get_height()
    data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    n = 0
    for y in range(h):
        for x in range(w):
            if data[(y * w + x) * 4 + 3] >= 128:
                gx, gy = x + ox + 0.5, y + oy + 0.5
                if not inside(gx, gy, QUAD) and min(dist_edge(gx, gy, i) for i in range(4)) > 2:
                    n += 1
    return n


def dist_edge(x, y, i):
    (ax, ay), (bx, by) = QUAD[i], QUAD[(i + 1) % 4]
    return abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5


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


img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "壁", W, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
pl = poster(img)
print(f"画像 {W}×{H}、ポスター {PW}×{PH}（左上 赤・右上 緑・左下 青・右下 黄）")
print("壁の四隅（左上・右上・右下・左下）：" + "・".join(f"({x}, {y})" for x, y in QUAD))

print("1回目：右下→左上→左下→右上 の順に点を打って、貼る")
make_path(img, [QUAD[2], QUAD[0], QUAD[3], QUAD[1]])
img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 50, 50)
st, lines, out = run(img, pl)
for t in lines:
    print("   ", t)
cc = corner_colors(out)
print("    四隅の色（左上・右上・右下・左下）：" + "・".join(cc))
n_out = outside_count(out)
print(f"    四角の外に出た画素：{n_out} 個")
check(st == OK and cc == ["赤", "緑", "黄", "青"], "四隅にそれぞれの色が来た")
check(n_out == 0, "四角の外にはみ出していない")
check(not pl.get_visible() and Gimp.Selection.value(img, 10, 10) == 255 and Gimp.Selection.value(img, 100, 100) == 0,
      "元のレイヤーは隠しただけ、選択範囲は元のまま")
img.remove_layer(out)
pl.set_visible(True)

print("2回目：うまくいかない点の打ち方")
n_layers = len(img.get_layers())
for label, pts in (("3 点だけ", QUAD[:3]),
                   ("へこんだ四角", [(80, 40), (300, 60), (150, 120), (70, 260)]),
                   ("画像から遠い点", [(80, 40), (300, 60), (290, 200), (-2000, 260)]),
                   ("つぶれた四角", [(50, 100), (350, 95), (350, 105), (70, 101)])):
    make_path(img, pts)
    st, lines, out = run(img, pl)
    print(f"    {label}：{lines[0]}")
    check(st != OK, f"{label}は断った")
check(len(img.get_layers()) == n_layers, "断ったときは、レイヤーを足していない")

print("3回目：45 度近く回したひし形に、上→右→下→左 の順に点を打って、貼る")
DIA = [(200, 50), (350, 150), (200, 250), (50, 150)]
make_path(img, DIA)
st, lines, out = run(img, pl)
print("   ", lines[0])
cd = corner_colors(out, DIA)
print("    上・右・下・左 の角の色：" + "・".join(cd))
check(st == OK and cd == ["赤", "緑", "黄", "青"], "上の点が左上になり、ポスターは 90 度回っていない")
img.remove_layer(out)
pl.set_visible(True)
old = sorted(DIA, key=lambda p: math.atan2(p[1] - 150, p[0] - 200))
s0 = min(range(4), key=lambda i: old[i][0] + old[i][1])
old = old[s0:] + old[:s0]
print("    前の決め方（x＋y がいちばん小さい点を左上に）：左上 " + f"({old[0][0]}, {old[0][1]})")
Gimp.Selection.none(img)
tmp = pl.copy()
img.insert_layer(tmp, None, 0)
tmp = tmp.transform_perspective(*perspective.gimp_args(old))
print("    前の決め方で貼ったときの 上・右・下・左 の角の色：" + "・".join(corner_colors(tmp, DIA)))
img.remove_layer(tmp)

print("失敗 1：時計回り（左上・右上・右下・左下）のまま transform_perspective に渡した")
Gimp.Selection.none(img)
bad = pl.copy()
img.insert_layer(bad, None, 0)
ul, ur, lr, ll = QUAD
bad = bad.transform_perspective(*ul, *ur, *lr, *ll)
print("    四隅の色（左上・右上・右下・左下）：" + "・".join(corner_colors(bad)))
print(f"    できたレイヤー {bad.get_width()}×{bad.get_height()}、四角の外に出た画素 {outside_count(bad)} 個")
img.remove_layer(bad)

print("失敗 2：四角を囲む長方形に、拡大・縮小だけで合わせた")
box = pl.copy()
img.insert_layer(box, None, 0)
xs, ys = [p[0] for p in QUAD], [p[1] for p in QUAD]
box.scale(max(xs) - min(xs), max(ys) - min(ys), False)
box.set_offsets(min(xs), min(ys))
print(f"    角のずれ（いちばん大きいところ）：{perspective.bbox_fit_error(QUAD):.1f}px")
print(f"    四角の外に出た画素 {outside_count(box)} 個")
img.remove_layer(box)

print("失敗 3：選択範囲を残したまま transform_perspective を呼んだ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 50, 40)
sel = pl.copy()
img.insert_layer(sel, None, 0)
moved = sel.transform_perspective(*perspective.gimp_args(QUAD))
fs = img.get_floating_sel()
print(f"    返ってきたもの：{type(moved).__name__}「{moved.get_name()}」{moved.get_width()}×{moved.get_height()}、"
      f"浮動選択 {'あり' if fs else 'なし'}")
print("    四隅の色（左上・右上・右下・左下）：" + "・".join(corner_colors(moved)))
if fs:
    Gimp.floating_sel_remove(fs)
img.delete()
print("GPM-TEST-OK")
