# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-50 モールごとの画像ルールの目安）。AI ではない手元の操作だけ
import os, random, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, mallrules as R
PROC = "plug-in-gpm-mallcheck"
OK = Gimp.PDBStatusType.SUCCESS
JP = "Noto Sans CJK JP Regular"
src, dst = fresh_dirs("mallcheck")
font = Gimp.Font.get_by_name(JP)
if font is None:
    skip(f"書体 {JP} がありません")
BUNDLED = Path(os.environ["GPM_REPO"]) / "code" / "step03" / "gpm-mallcheck" / "malls.json"


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def show(lines):
    for line in lines:
        print("   ", line)


def paint(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def rect(img, layer, x, y, w, h, color):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    paint(img, layer, color)


def text(img, s, size, x, y, color="#222222"):
    t = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def make(bg="#ffffff", name=None, mosaic=False):
    """1000×1000 の白い地に、丸い商品（直径 700px）。"""
    img = Gimp.Image.new(1000, 1000, Gimp.ImageBaseType.RGB)
    base = Gimp.Layer.new(img, "背景", 1000, 1000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, 0)
    rect(img, base, 0, 0, 1000, 1000, bg)
    if mosaic:                                    # 写真の背景のかわり：色のちがう 40px の四角を敷きつめる
        rnd = random.Random(49)
        for y in range(0, 1000, 40):
            for x in range(0, 1000, 40):
                rect(img, base, x, y, 40, 40, "#%02x%02x%02x" % (rnd.randrange(60, 230), rnd.randrange(60, 230), rnd.randrange(60, 230)))
    item = Gimp.Layer.new(img, "商品", 1000, 1000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(item, None, 0)
    img.select_ellipse(Gimp.ChannelOps.REPLACE, 150, 150, 700, 700)
    paint(img, item, "#2f5d7c")
    img.select_ellipse(Gimp.ChannelOps.REPLACE, 250, 250, 500, 500)
    paint(img, item, "#c9a46b")
    if name:
        flat = img.duplicate()
        gimp_io.flatten_onto(flat, "#ffffff")
        if name.endswith(".gif"):
            flat.convert_indexed(Gimp.ConvertDitherType.NONE, Gimp.ConvertPaletteType.GENERATE, 255, False, False, "")
            Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, flat, Gio.File.new_for_path(str(src / name)), None)
        else:
            gimp_io.export_image(flat, src / name, name.rsplit(".", 1)[1])
        flat.delete()
        img.delete()
        img = load(src / name)
    return img


def sel_mask(img):
    w, h = img.get_width(), img.get_height()
    return bytes(img.get_selection().get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))


print("失敗 1：文字の量を「文字の画素 ÷ 全部」で測った")
img = make()
text(img, "送料無料・ポイント10倍", 80, 40, 60)
text(img, "本日限定", 60, 760, 900)
dup = img.duplicate()
Gimp.Selection.none(dup)
for layer in dup.get_layers():
    if layer.is_text_layer():
        dup.select_item(Gimp.ChannelOps.ADD, layer)
naive = R.naive_text_pct(sel_mask(dup))
dup.delete()
print(f"    文字の画素：{naive:.1f}%（20% より少ないので ○ と判定）")
st, lines = run(img)
show(lines[1:3])
check(naive < 20 and "× 文字の量" in lines[2], "画素では少なくても、マス目で数えると 20% を超えた")
img.delete()

print("失敗 2：端の線に白でない画素が半分あれば「枠」とした")
img = make(mosaic=True)
lay = Gimp.Layer.new_from_visible(img, img, "見えている状態")
buf = lay.get_buffer()
edges = [bytes(buf.get(Gegl.Rectangle.new(*r), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
         for r in ((0, 0, 1000, 1), (0, 999, 1000, 1), (0, 0, 1, 1000), (999, 0, 1, 1000))]
lay.delete()
print(f"    「枠」と判定した辺：{'・'.join(R.naive_frame(edges))}")
st, lines = run(img)
show(lines[3:5])
check(R.naive_frame(edges) == list(R.SIDES) and lines[3].startswith("○ 枠") and lines[4].startswith("△ 背景"),
      "写真のような背景を 4 辺の枠と見なした。色のそろった帯を探すと、枠ではなかった")
img.delete()

print("失敗 3：ルールのファイルに、同じ項目を 2 回書いた")
dup_rules = src / "dup.json"
dup_rules.write_text(BUNDLED.read_text(encoding="utf-8").replace('"text_max_pct": 20,', '"text_max_pct": 20,\n      "text_max_pct": 50,'), encoding="utf-8")
print(f"    Python の json のまま読むと：text_max_pct = {R.naive_load(dup_rules.read_text(encoding='utf-8'))['malls']['rakuten']['text_max_pct']}")
img = make()
st, lines = run(img, rules_file=dup_rules)
print("    このツール： " + lines[0])
check(st != OK and "2回書かれています" in lines[0], "黙って 50% にせず、2 回書きを断った")
img.delete()

print("1回目：楽天市場・白い地に丸い商品と小さなロゴ（PNG）。既定の「見るだけ」")
img = make(name="good.png")
text(img, "GPM", 40, 40, 40, "#2f5d7c")
n0 = len(img.get_layers())
st, lines = run(img)
show(lines)
check(st == OK and lines[-1].startswith("目安：測った項目に × はありません") and len(img.get_layers()) == n0,
      "どれも × なし。見るだけなので、レイヤーは増えていない")
img.delete()

print("1回目の続き：楽天市場のおすすめ（RMS のコラム：正方形で 700×700px 以上）")
res = []
for size in ((1000, 1000), (600, 600), (1000, 800)):
    img = make()
    img.resize(*size, 0, 0)
    st, lines = run(img)
    rec = [l for l in lines if "おすすめ" in l][0]
    print(f"    {rec}")
    res.append((rec[0], lines[-1].startswith("目安：測った項目に × はありません")))
    img.delete()
check([r[0] for r in res] == ["○", "△", "△"] and all(r[1] for r in res), "おすすめを外れると △。目安の × の数には入れない")

print("2回目：下に赤い帯と白い文字を入れた。「マス目と帯の印を足す」")
img = make()
band = Gimp.Layer.new(img, "帯", 1000, 1000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
img.insert_layer(band, None, 0)
rect(img, band, 0, 860, 1000, 140, "#d0021b")
text(img, "送料無料", 80, 330, 880, "#ffffff")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 30, 30)
n0 = len(img.get_layers())
st, lines = run(img, mode="mark", count_selection=False)
show(lines)
ok, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
check(st == OK and "× 枠：帯状（下）。そろった色の帯（下 140px）" in lines and "× が 1 個" in lines[-1]
      and "4 マス" in lines[3],
      "帯は「帯状（下）」で 140px。文字は 4 マスで ○")
check(len(img.get_layers()) == n0 + 1 and img.get_layers()[0].get_name() == "モールの目安"
      and (x1, y1, x2, y2) == (10, 10, 40, 40), "足したのはグループ 1 つ。選択範囲は元のまま")
flat = img.duplicate()
flat.flatten()
flat.scale(600, 600)
shots = OUT / "mallcheck_photo"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(flat, shots / "step03-mallcheck.png", "png")
flat.delete()
check((shots / "step03-mallcheck.png").exists(), "記事の画像を書き出した（水色：文字がかかったマス、だいだい：帯）")
img.delete()

print("3回目：上と左に灰色の線（8px）、4 辺の線（8px）")
for sides, label in ((("上", "左"), "L 字"), (R.SIDES, "4 辺")):
    img = make()
    fr = Gimp.Layer.new(img, "線", 1000, 1000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(fr, None, 0)
    for s in sides:
        rect(img, fr, *{"上": (0, 0, 1000, 8), "下": (0, 992, 1000, 8), "左": (0, 0, 8, 1000), "右": (992, 0, 8, 1000)}[s], "#888888")
    st, lines = run(img)
    print(f"    {label}： " + [l for l in lines if "枠" in l][0])
    img.delete()
    check(st == OK, f"{label}の線を見つけた")

print("4回目：赤い単色の地（楽天市場と Amazon のメイン画像）")
img = make("#d0021b")
for key in ("rakuten", "amazon_main"):
    st, lines = run(img, mall=key)
    print(f"    {key}： " + [l for l in lines if "背景" in l][0])
    check(st == OK and "単色の地かもしれません" in [l for l in lines if "背景" in l][0], f"{key} でも、帯ではなく地と見た")
img.delete()

print("5回目：画像に焼きこんだ文字（文字のレイヤーを結合した）")
img = make()
t = text(img, "送料無料・ポイント10倍", 80, 40, 60)
img.merge_down(t, Gimp.MergeType.EXPAND_AS_NECESSARY)
st, lines = run(img)
print("    選択範囲なし： " + lines[2])
img.select_rectangle(Gimp.ChannelOps.REPLACE, 40, 60, 920, 130)
st2, lines2 = run(img)
print("    文字のところを選んだ： " + lines2[2])
check(lines[2].startswith("－ 文字の量") and "20 マス" in lines2[2] and "選択範囲も数えた" in lines2[1],
      "焼きこんだ文字は、選択範囲で知らせると数えた（2 行 10 列の 20 マス）")
img.delete()

print("6回目：レイヤーが 3 枚の GIF")
img = make(name="anim.gif")
for i in range(2):
    extra = Gimp.Layer.new(img, f"コマ {i + 2}", 1000, 1000, Gimp.ImageType.INDEXEDA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(extra, None, 0)
st, lines = run(img)
print("    " + [l for l in lines if "アニメーション" in l][0])
check(st == OK and "レイヤーが 3 枚の GIF" in lines[-2], "GIF でレイヤーが何枚もあれば、アニメーション GIF かもしれないと知らせた")
img.delete()

print("7回目：断る場面")
img = make()
bad = {
    "知らないモール": dict(mall="yahoo"),
    "http の出典": dict(rules_file=("http.json", BUNDLED.read_text(encoding="utf-8").replace("https://www.rakuten", "http://www.rakuten"))),
    "文字で書いた数": dict(rules_file=("str.json", BUNDLED.read_text(encoding="utf-8").replace('"text_max_pct": 20', '"text_max_pct": "20"'))),
    "BOM つき": dict(rules_file=("bom.json", "\ufeff" + BUNDLED.read_text(encoding="utf-8"))),
    "リンク": dict(rules_file=("link.json", None)),
}
res = []
for label, props in bad.items():
    if "rules_file" in props:
        name, body = props["rules_file"]
        p = src / name
        if body is None:
            p.symlink_to(BUNDLED)
        else:
            p.write_text(body, encoding="utf-8")
        props = dict(rules_file=p)
    st, lines = run(img, **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(img.get_layers()) == 2, "5 つとも断り、何も足さなかった")
img.delete()

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-mallcheck.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-mallcheck.png")
print("GPM-TEST-OK")
