# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-13 レイヤースタイルのプリセット）。AI ではない手元の計算だけ
import json, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, layerstyle as S
APPLY, SAVE = "plug-in-gpm-layerstyle", "plug-in-gpm-layerstyle-save"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"
DST = OUT / "style_out"
DST.mkdir()


def run(proc_name, image, layers, **props):
    proc = Gimp.get_pdb().lookup_procedure(proc_name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", layers)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def shape(img, name):
    """100×60 のレイヤーの真ん中に、80×40 の赤い四角（まわりは透明）。"""
    layer = Gimp.Layer.new(img, name, 100, 60, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.set_offsets(100, 70)
    px = bytearray(100 * 60 * 4)
    for y in range(10, 50):
        for x in range(10, 90):
            i = (y * 100 + x) * 4
            px[i:i + 4] = bytes((230, 60, 40, 255))
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, 100, 60), FMT, bytes(px))
    buf.flush()
    return layer


def raw(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, layer.get_width(), layer.get_height()), 1.0, FMT,
                                        Gegl.AbyssPolicy.NONE))


def baked(img, layer):
    """フィルターを確定した複製を作って読む（元のレイヤーは変えない）。"""
    dup = layer.copy()
    img.insert_layer(dup, None, 0)
    dup.merge_filters()
    data, w, h = raw(dup), dup.get_width(), dup.get_height()
    img.remove_layer(dup)
    return data, w, h


def colors(data):
    n = len(data) // 4
    white = sum(1 for i in range(n) if data[i * 4 + 3] == 255 and min(data[i * 4:i * 4 + 3]) > 240)
    dark = sum(1 for i in range(n) if data[i * 4 + 3] > 0 and max(data[i * 4:i * 4 + 3]) < 20)
    return white, dark


def names(layer):
    return [f.get_name() for f in reversed(list(layer.get_filters()))]   # かけた順


def show(lines):
    for t in lines:
        print("   ", t)


img = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
a = shape(img, "見出し")
orig = raw(a)
print("100×60 のレイヤーに、80×40 の赤い四角")

print("1回目：プリセット「見出し（白フチ＋影）」をかける")
st, lines = run(APPLY, img, [a], preset="headline")
show(lines)
check(st == OK and names(a) == ["GPM スタイル：境界線", "GPM スタイル：影"], "境界線 → 影 の順に、フィルターを 2 つ足した")
check(raw(a) == orig, "元の画素は変えていない")
d1, w1, h1 = baked(img, a)
wh1, dk1 = colors(d1)
print(f"    確定した複製：{w1}×{h1}、白 {wh1} 画素・黒っぽい影 {dk1} 画素")
check(wh1 > 0 and dk1 > 0, "白いフチと影がついた")

print("2回目：別のプリセット「ネオン（光彩）」をかけ直す（ほかのフィルターは残す）")
other = Gimp.DrawableFilter.new(a, "gegl:invert-gamma", "自分でかけた反転")
a.append_filter(other)
other.set_visible(False)
st, lines = run(APPLY, img, [a], preset="neon")
show(lines)
check(st == OK and names(a) == ["自分でかけた反転", "GPM スタイル：境界線", "GPM スタイル：光彩"],
      "前のスタイルだけを外して置きかえ、自分でかけたフィルターは残した")
other.delete()

print("3回目：スタイルをファイルに書き、別のレイヤーに読みこむ")
st, lines = run(SAVE, img, [a], style_name="neon-sale", output_folder=DST)
show(lines)
saved = DST / "neon-sale.gpm-style.json"
data = json.loads(saved.read_text(encoding="utf-8"))
check(st == OK and data["effects"] == S.BUILTIN["neon"]["effects"], "書いたファイルの中身は、かけた値と同じ（色も #rrggbb で戻った）")
st, lines = run(SAVE, img, [a], style_name="neon-sale", output_folder=DST)
print("    2 回目に書いたファイル：", lines[0])
check(st == OK and sorted(p.name for p in DST.iterdir()) == ["neon-sale.gpm-style (2).json", "neon-sale.gpm-style.json"],
      "同じ名前があるときは、上書きしないで別の名前にした")
b = shape(img, "ボタン")
st, lines = run(APPLY, img, [b], preset="file", preset_file=saved)
show(lines[:1])
check(st == OK and baked(img, b)[0] == baked(img, a)[0], "読みこんだレイヤーは、元のレイヤーと 1 画素も違わない")
img.remove_layer(b)

print("4回目：文字レイヤーにかけて、あとから文字を直す")
t = Gimp.TextLayer.new(img, "Sale", Gimp.Font.get_by_name("Sans-serif Bold"), 40.0, Gimp.Unit.pixel())
img.insert_layer(t, None, 0)
st, lines = run(APPLY, img, [t], preset="headline")
show(lines[:1])
t.set_text("Sale!!")
t = img.get_layers()[0]
print(f"    直したあと：文字「{t.get_text()}」・幅 {t.get_width()}・スタイル {len(t.get_filters())} つ")
check(st == OK and t.get_text() == "Sale!!" and len(t.get_filters()) == 2, "文字を直しても、スタイルはついてきた")
st, lines = run(APPLY, img, [t], preset="headline", merge=True)
print("    確定を選ぶ：", lines[0])
check(st != OK, "文字レイヤーの確定は断った")
img.remove_layer(t)

print("5回目：断る場面")
before = [len(l.get_filters()) for l in img.get_layers()]
st, lines = run(APPLY, img, [a, shape(img, "もう1枚")], preset="headline")
print("    2 枚選ぶ：", lines[0])
check(st != OK, "2 枚は断った")
img.remove_layer(img.get_layers()[0])
grp = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(grp, None, 0)
st, lines = run(APPLY, img, [grp], preset="headline")
print("    グループ：", lines[0])
check(st != OK, "グループは断った")
img.remove_layer(grp)
far = dict(S.BUILTIN["headline"], effects={"shadow": {"x": 3000, "y": 3000, "blur": 0, "opacity": 0.6, "color": "#000000"}})
bad = OUT / "far.gpm-style.json"
bad.write_text(json.dumps(far), encoding="utf-8")
st, lines = run(APPLY, img, [a], preset="file", preset_file=bad)
print("    影が 3000 画素先のファイル：", lines[0])
check(st != OK, "上限を超える値のファイルは、かける前に断った")
broken = OUT / "broken.gpm-style.json"
broken.write_text('{"format": "gpm-style", "version": 1, "effects": {"stroke": {"width": NaN}}}', encoding="utf-8")
st, lines = run(APPLY, img, [a], preset="file", preset_file=broken)
print("    NaN の入ったファイル：", lines[0])
check(st != OK, "NaN の入ったファイルは断った")
check([len(l.get_filters()) for l in img.get_layers()] == before, "断ったときは、どのレイヤーのフィルターも変えていない")

print("6回目：プリセットの上限を、GEGL の受けつける範囲と比べる")
probe = shape(img, "範囲")
bad_ranges = []
for kind, (op, keys) in S.GEGL_KEYS.items():
    for field, prop in keys.items():
        lo, hi, _int = S.FIELDS[kind][field]
        f = Gimp.DrawableFilter.new(probe, op, "t")
        cfg = f.get_config()
        spec = cfg.find_property(prop)
        gmin, gmax = spec.minimum, spec.maximum
        for v in (lo, hi):
            cfg.set_property(prop, int(v) if _int else float(v))
        back = cfg.get_property(prop)
        ok = gmin <= lo and hi <= gmax and back == hi
        if not ok:
            bad_ranges.append(f"{kind}.{field}")
        print(f"    {kind}.{field}（{op} の {prop}）：このツール {lo:g}〜{hi:g}・GEGL {gmin:g}〜{gmax:g}・{hi:g} を入れて読むと {back:g}")
        f.delete()
img.remove_layer(probe)
check(not bad_ranges, "どの項目も、GEGL の範囲の中で、いちばん大きい値も入った")

print("7回目：リンクレイヤーで「画素に確定する」を選ぶ")
logo_img = Gimp.Image.new(40, 40, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(logo_img, None, "ロゴ", 0, 0, 40, 40, "#336699")
gimp_io.export_image(logo_img, OUT / "logo.png", "png")
logo_img.delete()
lk = Gimp.LinkLayer.new(img, Gio.File.new_for_path(str(OUT / "logo.png")))
img.insert_layer(lk, None, 0)
st, lines = run(APPLY, img, [lk], preset="headline", merge=True)
print("    リンクレイヤー：", lines[0])
check(st != OK and len(lk.get_filters()) == 0, "リンクレイヤーの確定は断り、フィルターも足していない")
img.remove_layer(lk)

print("失敗 1：影を先に、境界線をあとにかけた")

correct = S.plan(S.BUILTIN["headline"])
for label, order in (("境界線 → 影（このツール）", correct), ("影 → 境界線（逆）", list(reversed(correct)))):
    c = shape(img, label)
    for name, op, props in order:
        f = Gimp.DrawableFilter.new(c, op, name)
        cfg = f.get_config()
        for k, v in props.items():
            cfg.set_property(k, Gegl.Color.new(v) if k == "color" else v)
        c.append_filter(f)
    d, w, h = baked(img, c)
    wh, dk = colors(d)
    gray = sum(1 for i in range(w * h) if d[i * 4 + 3] == 255 and max(d[i * 4:i * 4 + 3]) - min(d[i * 4:i * 4 + 3]) < 10
               and 20 <= d[i * 4] <= 240)
    print(f"    {label}：白 {wh} 画素・黒っぽい影 {dk} 画素・灰色 {gray} 画素（{w}×{h}）")
    img.remove_layer(c)

print("失敗 2：人からもらったファイルの値（影を 3000 画素先へ）を、そのまま入れた")
c = shape(img, "大きすぎ")
f = Gimp.DrawableFilter.new(c, "gegl:dropshadow", "影")
cfg = f.get_config()
for k, v in {"x": 3000.0, "y": 3000.0, "radius": 0.0}.items():
    cfg.set_property(k, v)
c.append_filter(f)
c.merge_filters()
print(f"    レイヤーの大きさ：100×60 → {c.get_width()}×{c.get_height()}（画像は {img.get_width()}×{img.get_height()}）")
img.remove_layer(c)

print("失敗 3：文字レイヤーのスタイルを確定してから、文字を直した")
t = Gimp.TextLayer.new(img, "Sale", Gimp.Font.get_by_name("Sans-serif Bold"), 40.0, Gimp.Unit.pixel())
img.insert_layer(t, None, 0)
st, lines = run(APPLY, img, [t], preset="headline")
w0 = t.get_width()
t.merge_filters()
w1 = t.get_width()
t.set_text("Sale!!")
t = img.get_layers()[0]
print(f"    確定の前 幅 {w0} → 確定のあと 幅 {w1} → 「Sale!!」に直す命令のあと：文字「{t.get_text()}」・幅 {t.get_width()}")
img.delete()
print("GPM-TEST-OK")
