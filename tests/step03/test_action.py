# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-1 アクションの記録と再生）
import json, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import action, gimp_io
REC, PLAY = "plug-in-gpm-action-record", "plug-in-gpm-action-play"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
DST = OUT / "action_out"
DST.mkdir()
def run(proc_name, image, layer, **props):
    proc = Gimp.get_pdb().lookup_procedure(proc_name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    n = len(proc.get_return_values())
    return r.index(0), [r.index(i) for i in range(1, n + 1)], ""
def px(layer, xs=(20, 50, 58, 62, 70, 100), y=40):
    return [round(layer.get_pixel(x, y).get_rgba()[0], 3) for x in xs]
def look(image):
    """見えている状態を、複製で 1 枚にまとめて読む（フィルターも焼きこまれる）。"""
    dup = image.duplicate()
    lay = dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    v = px(lay)
    dup.delete()
    return v
def add(layer, op, title, **values):
    f = Gimp.DrawableFilter.new(layer, op, title)
    cfg = f.get_config()
    for k, v in values.items():
        cfg.set_property(k.replace("_", "-"), v)
    f.update()
    layer.append_filter(f)
    return f
def write(name, text):
    p = OUT / name
    p.write_text(text, encoding="utf-8")
    return p

img = Gimp.Image.new(120, 80, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "白", 0, 0, 120, 80, "#FFFFFF")
gimp_io.add_rect_layer(img, None, "黒", 0, 0, 60, 80, "#000000")
layer = img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
layer.set_name("写真")
add(layer, "gegl:gaussian-blur", "ぼかし", std_dev_x=6.0, std_dev_y=6.0)
add(layer, "gegl:pixelize", "モザイク", size_x=10, size_y=10)
ov = add(layer, "gegl:color-overlay", "色をのせる", value=Gegl.Color.new("#336699"))
ov.set_opacity(0.5)
ov.update()
hidden = add(layer, "gegl:invert-gamma", "隠した反転")
hidden.set_visible(False)
hidden.update()
raw_before = px(layer)
look_before = look(img)

print("1回目：レイヤーに残っているフィルターを記録する")
st, (lines, fname, text), err = run(REC, img, layer, action_name="mosaic-blue", output_folder=DST)
for t in lines:
    print("   ", t)
data = json.loads(text)
check(st == OK and fname == "mosaic-blue.gpm-action.json" and (DST / fname).read_text(encoding="utf-8") == text,
      "アクションのファイルを書いた")
check([s["op"] for s in data["steps"]] == ["gegl:gaussian-blur", "gegl:pixelize", "gegl:color-overlay"],
      "かけた順（ぼかし→モザイク→色）に記録した。隠したフィルターは記録しない")
check(data["steps"][2]["values"]["value"] == "#336699FF" and data["steps"][2]["opacity"] == 0.5,
      "色は #RRGGBBAA、不透明度も記録した")

print("2回目：記録したアクションを、別の画像で再生する（焼きこむ）")
img2 = Gimp.Image.new(120, 80, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img2, None, "白", 0, 0, 120, 80, "#FFFFFF")
gimp_io.add_rect_layer(img2, None, "黒", 0, 0, 60, 80, "#000000")
layer2 = img2.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
plain = px(layer2)
n_images = len(Gimp.get_images())
st, (lines, out_img), err = run(PLAY, img2, layer2, action_file=DST / fname, apply_mode="merge")
for t in lines:
    print("   ", t)
print("    元の画像の見た目：    ", look_before)
print("    再生した複製の見た目：", px(out_img.get_layers()[0]))
check(st == OK and max(abs(a - b) for a, b in zip(px(out_img.get_layers()[0]), look_before)) <= 0.01,
      "再生した結果は、元の画像の見た目と同じ（差 0.01 以内）")
check(px(layer2) == plain and len(Gimp.get_images()) == n_images + 1, "開いている画像は変えず、複製を 1 つ作った")
out_img.delete()
st, (lines, out_img), err = run(PLAY, img2, layer2, action_file=DST / fname, apply_mode="append")
names = [f.get_name() for f in action.play_order(out_img.get_layers()[0].get_filters())]
print("    あとから直せる形で足したフィルター：", names)
check(names == ["ぼかし", "モザイク", "色をのせる"], "あとから直せる形でも、同じ順に足した")
out_img.delete()

print("3回目（失敗1）：読んだ値を、そのまま JSON にする")
cfg = ov.get_config()
raw = {"value": cfg.get_property("value"), "srgb": cfg.get_property("srgb")}
try:
    action.dump_naive(raw)
    naive_msg = "書けた"
except TypeError as e:
    naive_msg = f"TypeError（{e}）"
print("    色をのせるフィルターの設定を json.dumps すると：", naive_msg)
check(naive_msg.startswith("TypeError"), "GEGL の色は、そのままでは JSON に書けない")
print("    このツールが書いた値：", json.dumps(data["steps"][2]["values"], ensure_ascii=False))
check(action.color_hex(cfg.get_property("value").get_rgba()) == "#336699FF", "色は sRGB の #RRGGBBAA に直して書いた")

print("4回目（失敗2）：get_filters() の順のまま記録する")
order = [f.get_name() for f in layer.get_filters()]
print("    get_filters() の順：", order)
naive = dict(data, steps=list(reversed(data["steps"])))
st, (lines, out_img), err = run(PLAY, img2, layer2, action_file=write("naive-order.gpm-action.json", json.dumps(naive)),
                                apply_mode="merge")
print("    その順で再生した見た目：", px(out_img.get_layers()[0]))
check(px(out_img.get_layers()[0]) != look_before, "上から順に再生すると、元の見た目にならない")
out_img.delete()
check(order == ["隠した反転", "色をのせる", "モザイク", "ぼかし"], "get_filters() は、あとからかけたものから返す。このツールは逆にして記録した")

print("5回目（失敗3）：1 つずつかけながら確かめる")
broken = dict(data, steps=[data["steps"][0], dict(data["steps"][1], op="gegl:pixelise")])
bpath = write("broken.gpm-action.json", json.dumps(broken))
dup = img2.duplicate()
lay = dup.get_layers()[0]
try:
    for s_ in broken["steps"]:
        f = Gimp.DrawableFilter.new(lay, s_["op"], s_["title"])
        f.update()
        lay.append_filter(f)
    half = "最後までかかった"
except TypeError as e:
    half = f"TypeError（{e}）"
print("    2 番目の名前をまちがえたファイルを、1 つずつかけると：", half)
print("    レイヤーに残ったフィルター：", [f.get_name() for f in lay.get_filters()])
check(half.startswith("TypeError") and len(lay.get_filters()) == 1, "1 番目だけかかって止まり、途中の状態が残った")
dup.delete()
n_images = len(Gimp.get_images())
st, r, err = run(PLAY, img2, layer2, action_file=bpath)
check(st == ERR and len(Gimp.get_images()) == n_images, f"このツールは、先に全部を確かめて、何もかけずに止めた（{err}）")

print("6回目：信用できないアクションのファイル")
def bad_file(name, mutate):
    d = json.loads(text)
    mutate(d)
    return write(name, json.dumps(d))
cases = [
    ("範囲の外の数", bad_file("a1.json", lambda d: d["steps"][0]["values"].update({"std-dev-x": 5000}))),
    ("数のところに true", bad_file("a2.json", lambda d: d["steps"][0]["values"].update({"std-dev-x": True}))),
    ("ない設定の名前", bad_file("a3.json", lambda d: d["steps"][0]["values"].update({"std-dev": 3}))),
    ("知らない選択肢", bad_file("a4.json", lambda d: d["steps"][0]["values"].update({"filter": "bogus"}))),
    ("見えない文字の名前", bad_file("a5.json", lambda d: d["steps"][0].update({"title": "ぼかし\u202e"}))),
    ("NaN", write("a6.json", text.replace('"std-dev-x": 6.0', '"std-dev-x": NaN'))),
    ("同じ項目が 2 回", write("a7.json", text.replace('"std-dev-x": 6.0', '"std-dev-x": 6.0, "std-dev-x": 1.0'))),
    ("大きすぎるファイル", write("a8.json", text + " " * (action.MAX_BYTES + 1))),
    ("手順が 31 個", bad_file("a9.json", lambda d: d.update({"steps": d["steps"][:1] * 31}))),
]
link = OUT / "action_link.json"
os.symlink(DST / fname, link)
cases.append(("リンクのファイル", link))
for label, path in cases:
    st, r, err = run(PLAY, img2, layer2, action_file=path)
    check(st == ERR, f"「{label}」は断った（{err}）")
check(px(layer2) == plain, "断ったときは、開いている画像を変えていない")
made = []
for op in ("gegl:save", "gegl:load"):
    try:
        Gimp.DrawableFilter.new(layer2, op, "x")
        made.append(op)
    except TypeError:
        pass
check(made == [] and "gegl:save" not in Gimp.DrawableFilter.operation_get_available(),
      "ファイルを読み書きするフィルター（gegl:save・gegl:load）は、GIMP が一覧に出さず、作りもしない")

print("7回目：もう一度記録する・断るもの")
st, (lines, fname2, text2), err = run(REC, img, layer, action_name="mosaic-blue", output_folder=DST)
print("   ", lines[-1] if lines else err)
check(fname2 == "mosaic-blue.gpm-action (2).json" and (DST / fname).read_text(encoding="utf-8") == text,
      "2 回目は「 (2)」。前のファイルは上書きしない")
dlink = OUT / "action_dir_link"
os.symlink(DST, dlink)
st, r, err = run(REC, img, layer, action_name="x", output_folder=dlink)
check(st == ERR, f"リンクのフォルダには書かない（{err}）")
plain_img = Gimp.Image.new(40, 40, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(plain_img, None, "白", 0, 0, 40, 40, "#FFFFFF")
st, r, err = run(REC, plain_img, plain_img.get_layers()[0], action_name="x", output_folder=DST)
check(st == ERR, f"フィルターがなければ断った（{err}）")
check(px(layer) == raw_before and len(layer.get_filters()) == 4 and look(img) == look_before,
      "記録しても、開いている画像は変えていない")
rp = Gimp.get_pdb().lookup_procedure(REC).get_menu_paths()
pp = Gimp.get_pdb().lookup_procedure(PLAY).get_menu_paths()
print("    メニュー：", list(rp), list(pp))
check("<Image>/File/GPM" in rp and "<Image>/Image/GPM" in pp, "記録は「ファイル」、再生は「画像」のメニュー")
print("GPM-TEST-OK")
