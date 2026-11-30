# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-27 レイヤーから CSS を書き出す）。AI ではない手元の操作だけ
import os, re, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import cssgen, gimp_io
PROC = "plug-in-gpm-css"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "css"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)


def run(image, drawables=(), **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(drawables))
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def rect(img, parent, name, x, y, w, h, color, pos=0, half=None):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, parent, pos)
    l.set_offsets(x, y)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.edit_fill(Gimp.FillType.FOREGROUND)
    if half:                                                  # 右半分を別の色に（1 色ではない絵）
        img.select_rectangle(Gimp.ChannelOps.REPLACE, x + w // 2, y, w - w // 2, h)
        Gimp.context_set_foreground(Gegl.Color.new(half))
        l.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
    Gimp.context_pop()
    return l


def text(img, parent, s, x, y, size, color, pos=0):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name("Sans-serif"), size, Gimp.Unit.pixel())
    img.insert_layer(t, parent, pos)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def block(css, cls):
    return css.split(f".{cls} {{")[1].split("}")[0]


print("1回目：400×300 のバナー（banner.xcf）。背景・見出しの文字・写真・ボタンのグループ・隠したレイヤー")
IMG = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
rect(IMG, None, "背景", 0, 0, 400, 300, "#ffffff")
photo = rect(IMG, None, "写真", 20, 120, 220, 160, "#27ae60", half="#2e86c1")
photo.set_opacity(50.0)
grp = Gimp.GroupLayer.new(IMG, "ボタン")
IMG.insert_layer(grp, None, 0)
rect(IMG, grp, "台", 270, 190, 110, 50, "#e67e22")
btn = text(IMG, grp, "購入する", 285, 200, 20, "#ffffff")
head = text(IMG, None, "夏のセール", 20, 20, 32, "#1f3a5f")
head.set_name("1番 見出し")
hid = rect(IMG, None, "非表示", 0, 0, 50, 50, "#ff0000")
hid.set_visible(False)
IMG.set_file(Gio.File.new_for_path(str(BASE / "banner.xcf")))
for l in IMG.get_layers():
    print(f"    レイヤー：{l.get_name()}（{'見える' if l.get_visible() else '隠した'}）")
st, lines = run(IMG)
print("   ", lines[0])
css = "\n".join(lines[1:]) + "\n"
for t in lines[1:]:
    print("    |", t)
check(st == OK and "まだ書き出していません" in lines[0] and list(BASE.glob("*.css")) == [],
      "既定は見るだけ。ファイルは作っていない")
classes = re.findall(r"^\s*\.([^\s{]+) \{", css, re.M)
print(f"    クラス：{classes}")
check(classes == ["_1番_見出し", "ボタン", "購入する", "台", "写真", "背景"] and "非表示" not in css,
      "見えているレイヤーだけを、上から順にクラスにした（隠したレイヤーは書かない）")
b = block(css, "購入する")
check("left: 15px;" in b and "top: 10px;" in b and "color: #ffffff;" in b, "グループの中の文字は、グループからの位置（15px, 10px）")
h = block(css, "_1番_見出し")
check('font-family: "Sans-serif", sans-serif;' in h and "font-size: 32px;" in h and "color: #1f3a5f;" in h,
      "文字はフォント・大きさ・色（設定した #1f3a5f のまま）")
check("background-color: #e67e22;" in block(css, "台") and "background-color" not in block(css, "写真")
      and "opacity: 0.5;" in block(css, "写真"), "1 色の台は background-color、2 色の写真は書かず、不透明度 50% は opacity: 0.5")
check(len(IMG.get_layers()) == 5 and IMG.get_layers()[0].get_name() == "非表示", "開いている画像は変えていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "ファイルを書くツールなので、メニューは「ファイル」")

print("2回目：書き出す（2 回）")
st, lines = run(IMG, preview=False, output_folder=BASE)
print("   ", lines[0])
st2, lines2 = run(IMG, preview=False, output_folder=BASE)
print("   ", lines2[0])
got = sorted(p.name for p in BASE.glob("*.css"))
print(f"    できたファイル：{got}")
check(st == OK and st2 == OK and got == ["banner (2).css", "banner.css"] and (BASE / "banner.css").read_text(encoding="utf-8") == css,
      "banner.css を書き、2 回目は上書きせず「banner (2).css」にした（中身は見たときと同じ）")
st, lines = run(IMG, [btn], scope="selected")
print("    選んだレイヤーだけ：", [t.strip() for t in lines if t.strip().startswith(".")])
check(st == OK and [t.strip() for t in lines if t.strip().startswith(".")] == [".購入する {"], "選んだレイヤー 1 つだけを CSS にした")

print("3回目：断る場面")
st, lines = run(IMG, [], scope="selected")
print("    何も選んでいない：", lines[0])
check(st != OK and "選んでください" in lines[0], "選んだレイヤーがないときは断った")
lnk = BASE / "link-out"
(BASE / "elsewhere").mkdir()
lnk.symlink_to(BASE / "elsewhere", target_is_directory=True)
st, lines = run(IMG, preview=False, output_folder=lnk)
print("    書き出す先がリンク：", lines[0])
check(st != OK and list((BASE / "elsewhere").iterdir()) == [], "書き出す先のフォルダがリンクのときは断った")

print("4回目：名前に「</style>」のあるグループ（CSS を HTML の <style> にはりつける場面）")
from html.parser import HTMLParser


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


bad_img = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
bad = "}</style><script>alert(1)</script>"
g = Gimp.GroupLayer.new(bad_img, bad)
bad_img.insert_layer(g, None, 0)
rect(bad_img, g, "台", 10, 10, 80, 40, "#e67e22")
st, lines = run(bad_img)
body = "\n".join(lines[1:])
for t in lines:
    if "グループ" in t and "style" in t:
        print("   ", t)
naive = Tags()                                            # 前の版：名前をそのままコメントに入れた
naive.feed("<html><head><style>/* グループ レイヤー「" + bad + "」 */</style></head><body></body></html>")
print(f"    前の版（「</」をそのまま）を <style> にはりつけたときのタグ：{naive.tags}")
p = Tags()
p.feed("<html><head><style>" + body + "</style></head><body></body></html>")
print(f"    <style> にはりつけて HTMLParser で読んだタグ：{p.tags}")
check(st == OK and "</" not in body and "script" in naive.tags and p.tags == ["html", "head", "style", "body"],
      "コメントの「</」は「<\\/」に書きかえた。<style> にはりつけても script のタグはできない")
bad_img.delete()

print("失敗 1：レイヤーの名前を、そのままクラスの名前にした")
name = head.get_name()
print(f"    レイヤーの名前：「{name}」")
print(f"    そのまま：.{name} {{")
first = name.split()[0]
print(f"    セレクタの 1 つ目「.{first}」は CSS の名前の決まりに合うか：{'はい' if cssgen.IDENT.match(first) else 'いいえ（数字で始まる）'}・空白の後ろの「{name.split()[1]}」は、別の要素の名前として読まれる")
print(f"    このツール：.{cssgen.class_name(name, {})} {{")
check(not cssgen.IDENT.match(first) and cssgen.IDENT.match(cssgen.class_name(name, {})), "そのままではセレクタにならない。このツールは決まりに合う名前にした")

print("失敗 2：グループの中のレイヤーに、キャンバスからの位置を書いた")
_ok, gx, gy = grp.get_offsets()
_ok, bx, by = btn.get_offsets()
print(f"    グループ「ボタン」の位置：({gx}, {gy})・中の文字「購入する」のキャンバスからの位置：({bx}, {by})")
print(f"    そのまま書くと：left: {bx}px（親の div の中なので、画面では {gx + bx}px。キャンバスの幅は 400px）")
print(f"    このツール：left: {bx - gx}px; top: {by - gy}px;")
check(gx + bx > 400 and "left: 15px;" in block(css, "購入する"), "そのままだと右にはみ出す。このツールはグループからの位置にした")

print("失敗 3：レイヤーの名前を、そのままコメントに入れた")
evil = rect(IMG, None, "見出し */ body { display: none } /*", 0, 0, 10, 10, "#000000")
naive = f"/* レイヤー「{evil.get_name()}」 */\n.x {{ left: 0px; }}"
print(f"    そのまま：{naive.splitlines()[0]}")
print(f"    コメントを除いて残るもの：{' '.join(cssgen.strip_comments(naive).split())}")
st, lines = run(IMG, [evil], scope="selected")
mine = "\n".join(lines[1:])
print(f"    このツール：{[t for t in lines if 'レイヤー「見出し' in t][0].strip()}")
print(f"    コメントを除いて残るセレクタ：{re.findall(r'[^\s{}]+(?=\s*\{)', cssgen.strip_comments(mine))}")
check("body" in cssgen.strip_comments(naive) and "body {" not in cssgen.strip_comments(mine)
      and len(re.findall(r"\{", cssgen.strip_comments(mine))) == 1,
      "そのままだと「body { display: none }」がコメントの外に出る。このツールは「*/」で閉じないようにした")

print("記事の画像：左は元のバナー、右は書き出した CSS の数字だけで四角を描き直したもの")


def boxes_from_css(text_):
    """CSS の left・top・width・height を読み、グループの中は親の位置を足して、キャンバスの上の四角にする。"""
    out, stack, cur = [], {}, None
    for line in text_.splitlines():
        m = re.match(r"^(\s*)\.(\S+) \{", line)
        if m:
            cur = {"depth": len(m.group(1)) // 2, "name": m.group(2)}
            continue
        if cur is not None:
            v = re.match(r"^\s*(left|top|width|height): (-?\d+)px;", line)
            if v:
                cur[v.group(1)] = int(v.group(2))
            if line.strip() == "}":
                px, py = stack.get(cur["depth"] - 1, (0, 0))
                ax, ay = px + cur["left"], py + cur["top"]
                stack[cur["depth"]] = (ax, ay)
                out.append((cur["name"], ax, ay, cur["width"], cur["height"]))
                cur = None
    return out


sheet = Gimp.Image.new(840, 340, Gimp.ImageBaseType.RGB)
paper = rect(sheet, None, "紙", 0, 0, 840, 340, "#eeeeee")
flat = IMG.duplicate()
for l in flat.get_layers():
    if l.get_name().startswith("見出し */"):
        flat.remove_layer(l)
fl = flat.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
c = Gimp.Layer.new_from_drawable(fl, sheet)
sheet.insert_layer(c, None, 0)
c.set_offsets(10, 20)
flat.delete()
rect(sheet, None, "白", 430, 20, 400, 300, "#ffffff")
lines_l = Gimp.Layer.new(sheet, "線", 840, 340, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(lines_l, None, 0)
drawn = boxes_from_css((BASE / "banner.css").read_text(encoding="utf-8"))
print(f"    CSS から読んだ四角：{drawn}")
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#c0392b"))
for name_, x, y, w, h in drawn:
    if name_ == "背景":
        continue
    X0, Y0 = 430 + x, 20 + y
    for (rx, ry, rw, rh) in ((X0, Y0, w, 2), (X0, Y0 + h - 2, w, 2), (X0, Y0, 2, h), (X0 + w - 2, Y0, 2, h)):
        sheet.select_rectangle(Gimp.ChannelOps.REPLACE, rx, ry, rw, rh)
        lines_l.edit_fill(Gimp.FillType.FOREGROUND)
    t = Gimp.TextLayer.new(sheet, "." + name_, Gimp.Font.get_by_name("Sans-serif"), 12.0, Gimp.Unit.pixel())
    sheet.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#c0392b"))
    t.set_offsets(430 + x + 4, {"台": 20 + y + h - 16, "ボタン": 20 + y - 16}.get(name_, 20 + y + 3))
Gimp.Selection.none(sheet)
Gimp.context_pop()
shots = OUT / "css_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-css.png", "png")
d.delete()
check(len(drawn) == 6 and (430 + 285, 20 + 200) == (430 + drawn[2][1], 20 + drawn[2][2]) and (shots / "step03-css.png").exists(),
      "CSS の数字だけで描き直した四角は、元のレイヤーと同じ場所（購入するは 285, 200）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-css.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-css.png")
sheet.delete()
IMG.delete()
print("GPM-TEST-OK")
