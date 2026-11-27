# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-4 バリエーション一覧）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import adjust

PROC = "plug-in-gpm-variations"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, 0
    return r.index(0), r.index(1), r.index(2), r.index(3)


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def rgb255(layer, x, y):
    """(x, y) の色を、ふだん目にする sRGB の 0〜255 で返す（get_rgba() は光の量に比例した値なので使わない）。"""
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def by_name(img):
    return {l.get_name(): l for l in img.get_layers()}


img = load(FIXTURES / "step01" / "photo_gps.jpg")          # 1200x800
orig_layer = img.get_layers()[0]
orig_hash = hashlib.sha256(pixels(orig_layer)).hexdigest()

print("1回目：明るさ・最初の値（-40, -20, 20, 40）")
st, sheet, copies, n = run(img)
check(st == OK, "実行が成功した")
check(n == 5, "0 を書かなくても「元のまま」を足して 5 通りになった")
check(copies is None, "仮想コピーは、最初は作らない")
names = [l.get_name() for l in sheet.get_layers() if not l.is_text_layer()]
print(f"    一覧の大きさ：{sheet.get_width()}x{sheet.get_height()}")
print("    マスの名前：" + "／".join(reversed(names[:-1])))
check((sheet.get_width(), sheet.get_height()) == (1160, 624), "360x240 のマス（見出し 40px）を 3 列 2 段で 1160x624 にした")
check(list(reversed(names[:-1])) == ["明るさ -40", "明るさ -20", "元のまま", "明るさ +20", "明るさ +40"],
      "小さい順に並んだ")
texts = sorted(l.get_text() for l in sheet.get_layers() if l.is_text_layer())
check(len(texts) == 5 and "元のまま" in texts, "見出しの文字が 5 つある")
L = by_name(sheet)
p_dark = rgb255(L["明るさ -40"], 180, 120)
p_mid = rgb255(L["元のまま"], 180, 120)
p_light = rgb255(L["明るさ +40"], 180, 120)
print(f"    マスの真ん中の色：-40 {p_dark}／元のまま {p_mid}／+40 {p_light}")
check(sum(p_dark) < sum(p_mid) < sum(p_light), "-40 は暗く、+40 は明るい")
check(hashlib.sha256(pixels(orig_layer)).hexdigest() == orig_hash and len(img.get_layers()) == 1,
      "開いている画像は、画素もレイヤーの数も変わっていない")
sheet.delete()

print("2回目：元の画像に直接 +40 をかけてから -40 で戻したとき（失敗談1）")
trial = img.duplicate()
t = trial.get_layers()[0]


def burn(layer, kind, s):
    op, params = adjust.preset_params(kind, s)
    f = Gimp.DrawableFilter.new(layer, op, "test")
    for k, v in params:
        f.get_config().set_property(k, v)
    layer.merge_filter(f)


spots = [(600, 400), (300, 200)]
before = [rgb255(t, x, y) for x, y in spots]
burn(t, "brightness", 40)
mid = [rgb255(t, x, y) for x, y in spots]
burn(t, "brightness", -40)
after = [rgb255(t, x, y) for x, y in spots]
for (x, y), b0, m0, a0 in zip(spots, before, mid, after):
    print(f"    ({x}, {y}) 元 {b0} → +40 {m0} → -40 {a0}")
check(after != before, "+40 のあと -40 をかけても、元の色に戻らない")
check(mid[1] == (255, 255, 255), "空の青は、+40 で真っ白 (255, 255, 255) になった")
check(after[1][0] == after[1][1] == after[1][2], "空の青は、色が抜けて灰色になった")
trial.delete()

print("3回目：選択範囲があるまま、調整をかけたとき（失敗談2）")
trial = img.duplicate()
Gimp.Image.select_rectangle(trial, Gimp.ChannelOps.REPLACE, 0, 0, 100, 100)
t = trial.get_layers()[0]
burn(t, "exposure", 40)
inside, outside = rgb255(t, 50, 50), rgb255(t, 600, 400)
print(f"    選択範囲の中 {inside}／外 {outside}（元は {rgb255(orig_layer, 50, 50)} と {rgb255(orig_layer, 600, 400)}）")
check(inside != rgb255(orig_layer, 50, 50) and outside == rgb255(orig_layer, 600, 400),
      "選択範囲があると、調整は選択範囲の中にしかかからない")
trial.delete()

print("4回目：仮想コピー・選択範囲あり")
Gimp.Image.select_rectangle(img, Gimp.ChannelOps.REPLACE, 0, 0, 100, 100)
st, sheet, copies, n = run(img, strengths="20, 40", copies=True, kind="exposure")
check(st == OK and n == 3, "露出 0・+20・+40 の 3 通り")
layers = copies.get_layers()
print("    仮想コピーのレイヤー：" + "／".join(f"{l.get_name()}（{'見える' if l.get_visible() else '隠す'}・フィルター {len(l.get_filters())} 個）" for l in layers))
check((copies.get_width(), copies.get_height()) == (1200, 800), "仮想コピーは元の大きさ")
check([l.get_name() for l in layers] == ["露出 +40", "露出 +20", "元のまま"], "強さごとのレイヤーが重なっている")
check([l.get_visible() for l in layers] == [False, False, True], "最初は「元のまま」だけが見える")
check([len(l.get_filters()) for l in layers] == [1, 1, 0], "調整は、あとから変えられるフィルターとして残っている")
f = layers[0].get_filters()[0]
check(abs(f.get_config().get_property("exposure") - 0.8) < 1e-6, "+40 のフィルターの値は 露出 0.8 EV")
non_empty = Gimp.Selection.bounds(copies)[1]
check(not non_empty, "仮想コピーには選択範囲を持ちこまない（フィルターが一部だけにかかるのを防ぐ）")
check(Gimp.Selection.bounds(img)[1], "開いている画像の選択範囲は、そのまま残っている")
view = copies.duplicate()
for l in view.get_layers():
    l.set_visible(l.get_name() == "露出 +40")
view.flatten()
seen = rgb255(view.get_layers()[0], 600, 400)
print(f"    「露出 +40」だけを見せたときの (600, 400)：{seen}")
check(seen != rgb255(orig_layer, 600, 400), "選択範囲の外（600, 400）にも、調整がかかっている")
view.delete()
path = OUT / "variations-copies.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, copies, Gio.File.new_for_path(str(path)), None)
again = load(path)
check([len(l.get_filters()) for l in again.get_layers()] == [1, 1, 0], "XCF に保存して開き直しても、フィルターは残っている")
again.delete()
sheet.delete()
copies.delete()
Gimp.Selection.none(img)

print("5回目：見出しなし・列 5")
st, sheet, copies, n = run(img, strengths="-60 -30 0 30 60", labels=False, columns=5, thumb=200, kind="saturation")
check(st == OK and n == 5, "空白で区切っても読めた")
print(f"    一覧の大きさ：{sheet.get_width()}x{sheet.get_height()}")
check((sheet.get_width(), sheet.get_height()) == (1112, 181), "200x133 のマス 5 列で 1112x181")
check(not any(l.is_text_layer() for l in sheet.get_layers()), "見出しの文字を作っていない")
sheet.delete()

print("6回目：間違った指定")
for label, props in {"10 通り": {"strengths": "-80,-60,-40,-20,10,20,40,60,80"},
                     "範囲外": {"strengths": "150"},
                     "数でない": {"strengths": "20; rm"},
                     "空": {"strengths": " "}}.items():
    st, sheet, copies, n = run(img, **props)
    check(st == Gimp.PDBStatusType.EXECUTION_ERROR, f"{label}は断った")
check(hashlib.sha256(pixels(orig_layer)).hexdigest() == orig_hash and len(Gimp.get_images()) == 1,
      "断ったとき、画像を作り残していない")
img.delete()
print("GPM-TEST-OK")
