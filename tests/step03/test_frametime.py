# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-28 フレームの時間をまとめて決める）。AI ではない手元の操作だけ
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import framedelay, gimp_io
PROC = "plug-in-gpm-frametime"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "frametime"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)
COLORS = ["#2e86de", "#10ac84", "#ee5253", "#feca57"]


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def make(names):
    """names は 1 枚目（いちばん下）から。白い四角が右へ動くフレーム。"""
    img = Gimp.Image.new(80, 60, Gimp.ImageBaseType.RGB)
    for i, n in enumerate(names):
        l = Gimp.Layer.new(img, n, 80, 60, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        img.insert_layer(l, None, 0)
        Gimp.context_push()
        Gimp.context_set_foreground(Gegl.Color.new(COLORS[i % 4]))
        l.edit_fill(Gimp.FillType.FOREGROUND)
        img.select_rectangle(Gimp.ChannelOps.REPLACE, 6 + i * 16, 22, 16, 16)
        Gimp.context_set_foreground(Gegl.Color.new("#ffffff"))
        l.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
        Gimp.context_pop()
    return img


def export(img, name):
    """GIMP の GIF と WebP の書き出し（アニメーション、名前に時間がないフレームは 500ms）で書き、時間を読み直す。"""
    got = {}
    for kind, proc_name, flag in (("gif", "file-gif-export", "as-animation"), ("webp", "file-webp-export", "animation")):
        proc = Gimp.get_pdb().lookup_procedure(proc_name)
        cfg = proc.create_config()
        cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
        cfg.set_property("image", img)
        cfg.set_property("file", Gio.File.new_for_path(str(BASE / f"{name}.{kind}")))
        cfg.set_property(flag, True)
        cfg.set_property("default-delay", 500)
        assert proc.run(cfg).index(0) == OK
        reader = framedelay.read_gif_frames if kind == "gif" else framedelay.read_webp_frames
        got[kind] = reader(BASE / f"{name}.{kind}")
    return got


def names(img):
    return [l.get_name() for l in reversed(img.get_layers())]


def ms(frames):
    return [f[0] for f in frames]


print("1回目：4 枚のフレーム（下から 1 枚目）。名前はばらばら。既定の「見るだけ」")
START = ["コマ (1)", "コマ (2) (100 ms)", "コマ 3 (50ms) (200ms)(combine)", "コマ 4"]
IMG = make(START)
print(f"    前の名前（1 枚目から）：{names(IMG)}")
st, lines = run(IMG, delays="500,100,100,1000")
for t in lines:
    print("    " + t)
check(st == OK and "まだ名前を変えていません" in lines[0] and names(IMG) == START, "見るだけのときは、名前を変えていない")
check(lines[1].endswith("「コマ ［1］ (500ms)」") and lines[3].endswith("「コマ 3 (100ms)(combine)」"),
      "「(1)」は「［1］」に、前の 2 つの時間は消して 1 つに、（combine）は残す")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Image/GPM"], "レイヤーの名前（画像）を変えるツールなので、メニューは「画像」")
choice = Gimp.param_spec_choice_get_choice(Gimp.get_pdb().lookup_procedure(PROC).create_config().find_property("disposal"))
labels = [choice.get_label(n) for n in ("keep", "replace", "combine")]
print(f"    ダイアログの重ね方の選択肢：{labels}")
check(labels[1] == "背景に戻す（replace）", "replace の選択肢も、ログと同じ「背景に戻す」")

print("2回目：名前を変えて（重ね方は replace にそろえる）、GIF と WebP に書き出して時間を読み直す")
st, lines = run(IMG, delays="500,100,100,1000", disposal="replace", preview=False)
for t in lines:
    print("    " + t)
print(f"    今の名前：{names(IMG)}")
got = export(IMG, "walk")
print(f"    GIF から読んだ（時間 ms, 消し方）：{got['gif']}")
print(f"    WebP から読んだ（時間 ms, 重ねない, 背景に戻す）：{got['webp']}")
check(st == OK and "4 枚の名前を変えました" in lines[0], "4 枚とも名前を変えた")
check(ms(got["gif"]) == [500, 100, 100, 1000] and ms(got["webp"]) == [500, 100, 100, 1000],
      "GIF も WebP も、時間は 1 枚目から 500・100・100・1000ms")
check([f[1] for f in got["gif"][:3]] == [2, 2, 2], "GIF の消し方は 2（背景に戻す）。最後のフレームは 0")
st, lines = run(IMG, delays="500,100,100,1000", disposal="replace", preview=False)
check(st == OK and "0 枚の名前を変えました" in lines[0], "同じ指定でもう 1 回かけても、名前は変わらない")

print("3回目：15ms（GIF は 1/100 秒ごと）と、まちがった指定")
st, lines = run(IMG, delays="15", preview=False)
for t in lines[:2]:
    print("    " + t)
got = export(IMG, "fast")
print(f"    GIF：{ms(got['gif'])}　WebP：{ms(got['webp'])}")
check(st == OK and "GIF では 20ms になります" in lines[1] and ms(got["gif"]) == [20] * 4 and ms(got["webp"]) == [15] * 4,
      "15ms は、GIF では 20ms、WebP では 15ms。このツールは GIF で変わることを知らせた")
before = names(IMG)
bad = []
for d in ("100,200", "5", "1.5", ""):
    st, lines = run(IMG, delays=d, preview=False)
    print(f"    「{d}」→ {lines[0]}")
    bad.append(st != OK)
check(all(bad) and names(IMG) == before, "数が合わない・短すぎる・小数・空は断り、名前は変えていない")

print("4回目：重ね方を combine にそろえる")
st, lines = run(IMG, delays="100", disposal="combine", preview=False)
got = export(IMG, "combine")
print(f"    GIF から読んだ（時間 ms, 消し方）：{got['gif']}")
check(st == OK and all(n.endswith("(100ms)(combine)") for n in names(IMG)) and [f[1] for f in got["gif"][:3]] == [1, 1, 1],
      "名前は「(100ms)(combine)」、GIF の消し方は 1（前のフレームを残す）")
IMG.delete()

print("5回目：透明なところのあるフレーム（60×20 の透明な画像に、20×20 の赤・緑・青を左から 1 枚ずつ）")


def clear_frames():
    img = Gimp.Image.new(60, 20, Gimp.ImageBaseType.RGB)
    for i, col in enumerate(["#ff0000", "#00ff00", "#0000ff"]):
        l = Gimp.Layer.new(img, f"色{i + 1}", 60, 20, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        img.insert_layer(l, None, 0)
        l.edit_clear()
        img.select_rectangle(Gimp.ChannelOps.REPLACE, i * 20, 0, 20, 20)
        Gimp.context_push()
        Gimp.context_set_foreground(Gegl.Color.new(col))
        l.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.context_pop()
        Gimp.Selection.none(img)
    return img


def seen(path):
    """書き出した WebP を GIMP で開き直し、3 枚目のフレームで、赤・緑・青の場所に色が見えるか。"""
    img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(path)))
    third = list(reversed(img.get_layers()))[2]
    out = []
    for x in (10, 30, 50):
        px = bytes(third.get_buffer().get(Gegl.Rectangle.new(x, 10, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
        out.append(px[3] > 0)
    img.delete()
    return out


see = {}
for disp in ("replace", "combine"):
    img = clear_frames()
    run(img, delays="100", disposal=disp, preview=False)
    got = export(img, f"clear_{disp}")
    see[disp] = (got["webp"], seen(BASE / f"clear_{disp}.webp"))
    print(f"    {disp}：WebP の値（時間 ms, 重ねない, 背景に戻す）：{got['webp']}")
    print(f"    {disp}：開き直した 3 枚目に見える色（赤, 緑, 青）：{see[disp][1]}")
    img.delete()
check(see["replace"][1] == [False, False, True] and see["combine"][1] == [True, True, True],
      "replace では 3 枚目は青だけ、combine では赤・緑・青が全部残った（WebP でも重ね方は見え方に効く）")
check(any(f[2] for f in see["replace"][0]) and not any(f[2] for f in see["combine"][0]),
      "「背景に戻す」の値は replace のときだけ入った（最後のフレームは 0）")

print("失敗 1：「(100 ms)」と、空白を入れて書いた")
img = make(["f1 (100 ms)", "f2 (100 ms)", "f3 (100 ms)"])
naive = export(img, "space_naive")
print(f"    そのまま書き出す → GIF：{ms(naive['gif'])}　WebP：{ms(naive['webp'])}")
run(img, delays="100", preview=False)
mine = export(img, "space_mine")
print(f"    このツールで書き直す → {names(img)} → GIF：{ms(mine['gif'])}")
check(ms(naive["gif"]) == [500] * 3 and ms(naive["webp"]) == [500] * 3 and ms(mine["gif"]) == [100] * 3,
      "空白入りは読まれず 500ms（指定しない場合の時間）になった。このツールは決まった形に書き直した")
img.delete()

print("失敗 2：「コマ (2)」という名前のうしろに、時間を足した")
img = make(["コマ (1) (100ms)", "コマ (2) (100ms)", "コマ (3) (100ms)"])
naive = export(img, "paren_naive")
print(f"    そのまま書き出す → GIF：{ms(naive['gif'])}")
run(img, delays="100", preview=False)
mine = export(img, "paren_mine")
print(f"    このツールで書き直す → {names(img)} → GIF：{ms(mine['gif'])}")
check(ms(naive["gif"]) == [500] * 3 and ms(mine["gif"]) == [100] * 3,
      "数字で始まる「(2)」が先に読まれて、時間は 500ms になった。このツールは「［2］」にした")
img.delete()

print("失敗 3：レイヤーパネルの上から順に、時間を当てた（1 枚目を 1000ms にしたかった）")
img = make(["a", "b", "c", "d"])
for l, d in zip(img.get_layers(), [1000, 100, 100, 100]):          # get_layers() は上から
    l.set_name(f"{l.get_name()} ({d}ms)")
naive = export(img, "order_naive")
print(f"    上から当てる → GIF：{ms(naive['gif'])}")
run(img, delays="1000,100,100,100", preview=False)
mine = export(img, "order_mine")
print(f"    このツール（下から当てる）→ GIF：{ms(mine['gif'])}")
check(ms(naive["gif"]) == [100, 100, 100, 1000] and ms(mine["gif"])[0] == 1000,
      "上から当てると、最後のフレームが 1000ms になった。このツールは 1 枚目から当てた")
img.delete()

print("記事の画像：2回目の 4 枚のフレームと、GIF から読み直した時間")
img = make(START)
run(img, delays="500,100,100,1000", disposal="replace", preview=False)
frames = export(img, "sheet")["gif"]
layers = list(reversed(img.get_layers()))
sheet = Gimp.Image.new(4 * 170 + 10, 190, Gimp.ImageBaseType.RGB)
paper = Gimp.Layer.new(sheet, "紙", sheet.get_width(), 190, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(paper, None, 0)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#eeeeee"))
paper.edit_fill(Gimp.FillType.FOREGROUND)
Gimp.context_pop()
for i, (l, f) in enumerate(zip(layers, frames)):
    c = Gimp.Layer.new_from_drawable(l, sheet)
    sheet.insert_layer(c, None, 0)
    c.scale(160, 120, False)
    c.set_offsets(10 + i * 170, 10)
    c.set_name(f"f{i}")
    t = Gimp.TextLayer.new(sheet, f"{i + 1} 枚目\n{f[0]}ms", Gimp.Font.get_by_name("Sans-serif"), 18.0, Gimp.Unit.pixel())
    sheet.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(14 + i * 170, 136)
shots = OUT / "frametime_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-frametime.png", "png")
d.delete()
check(ms(frames) == [500, 100, 100, 1000] and (shots / "step03-frametime.png").exists(), "画像の時間は、GIF から読み直した数")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-frametime.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-frametime.png")
sheet.delete()
img.delete()
print("GPM-TEST-OK")
