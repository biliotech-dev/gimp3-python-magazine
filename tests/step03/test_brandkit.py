# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-39 ブランドキット）。AI ではない手元の操作だけ。ネットにはつながない
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
import gi
gi.require_version('Babl', '0.1')
from gi.repository import Babl, GLib, Gegl, Gio
from gpm_core import gimp_io
CHECK = "plug-in-gpm-brandkit-check"
PALETTE = "plug-in-gpm-brandkit-palette"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "brandkit"
KITDIR = BASE / "kit"
KITDIR.mkdir(parents=True)
KIT = {"format": "gpm-brandkit/1", "name": "ひかり塾",
       "colors": [{"name": "藍", "hex": "#1F3A5F"}, {"name": "白", "hex": "#FFFFFF"}, {"name": "山吹", "hex": "#F2A900"}],
       "fonts": ["Sans-serif", "Noto Sans CJK JP"], "logos": ["logo.png"]}


def write_kit(name, data, folder=KITDIR):
    p = folder / name
    p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def run(proc, image, drawables=None, **props):
    pr = Gimp.get_pdb().lookup_procedure(proc)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(drawables if drawables is not None else image.get_selected_layers()))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def part(path, w, h, color):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "部品", 0, 0, w, h, color)
    gimp_io.export_image(img, path, "png")
    img.delete()
    return path


def text(img, s, font, size, color, x, y, name):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    t.set_name(name)
    return t


def rect(img, x, y, w, h, fill, name, stroke=False):
    p = Gimp.Path.new(img, name)
    img.insert_path(p, None, 0)
    pts = []
    for px, py in ((x, y), (x + w, y), (x + w, y + h), (x, y + h)):
        pts += [px, py] * 3
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, pts, True)
    v = Gimp.VectorLayer.new(img, p)
    img.insert_layer(v, None, 0)
    v.set_fill_color(Gegl.Color.new(fill))
    v.set_enable_fill(True)
    if not stroke:
        v.set_enable_stroke(False)
    v.set_name(name)
    return v


def link(img, path, x, y, name):
    l = Gimp.LinkLayer.new(img, Gio.File.new_for_path(str(path)))
    img.insert_layer(l, None, 0)
    l.set_offsets(x, y)
    l.set_name(name)
    return l


def banner():
    img = Gimp.Image.new(480, 200, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "地", 0, 0, 480, 200, "#ffffff")
    gimp_io.add_rect_layer(img, None, "写真", 300, 70, 160, 110, "#88aa66")
    rect(img, 0, 0, 480, 60, "#1F3A5F", "帯（上）")
    text(img, "冬期講習 受付中", "Sans-serif Bold", 28, "#FFFFFF", 20, 12, "見出し")
    sub = text(img, "12月26日から", "Serif", 22, "#D0021B", 20, 80, "日付")
    btn = rect(img, 20, 130, 160, 44, "#E5005A", "ボタン")
    text(img, "申しこむ", "Sans-serif Bold", 22, "#FFFFFF", 52, 138, "ボタンの文字")
    link(img, logo, 410, 8, "ロゴ（上）")
    link(img, old_logo, 200, 140, "ロゴ（下）")
    return img


def state(img):
    out = []
    for l in img.get_layers():
        s = [l.get_name(), l.get_offsets()[1:], l.get_width(), l.get_height()]
        if l.is_text_layer():
            s += [l.get_text(), l.get_markup(), l.get_font().get_name(), tuple(l.get_color().get_rgba())]
        if l.is_vector_layer():
            s += [tuple(l.get_fill_color().get_rgba()), l.get_enable_stroke()]
        out.append(tuple(s))
    return out


logo = part(KITDIR / "logo.png", 56, 44, "#F2A900")
old_logo = part(BASE / "old_logo.png", 56, 44, "#999999")
kit = write_kit("brand.json", KIT)
gdir = Path(os.environ["GIMP3_DIRECTORY"])
img0 = Gimp.Image.new(10, 10, Gimp.ImageBaseType.RGB)

print("1回目：キットの色をパレットに登録")
st, lines = run(PALETTE, img0, [], kit_file=kit)
for t in lines:
    print("    " + t)
pal = Gimp.Palette.get_by_name("GPM ブランド：ひかり塾")
gpl = sorted(p.name for p in (gdir / "palettes").glob("*.gpl"))
print(f"    パレットの色の数 {pal.get_color_count() if pal else 0}・1 つめの名前 {pal.get_entry_name(0)[1] if pal else '-'}・palettes のファイル {gpl}")
check(st == OK and pal is not None and pal.get_color_count() == 3 and pal.get_entry_name(0)[1] == "藍",
      "「GPM ブランド：ひかり塾」のパレットができ、藍・白・山吹の 3 色が名前つきで入った")
print("    メニューの場所：" + str(Gimp.get_pdb().lookup_procedure(CHECK).get_menu_paths()) + "・"
      + str(Gimp.get_pdb().lookup_procedure(PALETTE).get_menu_paths()))
check(Gimp.get_pdb().lookup_procedure(CHECK).get_menu_paths() == ["<Image>/Image/GPM"]
      and Gimp.get_pdb().lookup_procedure(PALETTE).get_menu_paths() == ["<Image>/File/GPM"],
      "確かめるのは「画像」、パレットのファイルを書くのは「ファイル」")

print("2回目：もう一度登録する（同じ名前のパレットがある）")
st, lines = run(PALETTE, img0, [], kit_file=kit)
print("    " + lines[0])
gpl2 = sorted(p.name for p in (gdir / "palettes").glob("*.gpl"))
check(st != OK and Gimp.Palette.get_by_name("GPM ブランド：ひかり塾 #1") is None and gpl2 == gpl,
      "上書きも、「#1」つきの作り直しもせずに断った")

print("3回目：バナーを確かめる")
b = banner()
before = state(b)
st, lines = run(CHECK, b, [], kit_file=kit)
for t in lines:
    print("    " + t)
bad = [t for t in lines[1:] if t.startswith("「")]
check(st == OK and len(bad) == 4 and any("日付" in t and "書体" in t for t in bad) and any("日付" in t and "#D0021B" in t for t in bad)
      and any("ボタン」" in t and "#E5005A" in t for t in bad) and any("ロゴ（下）" in t and "old_logo.png" in t for t in bad),
      "日付の書体と色、ボタンの塗り、キットにないロゴ、の外れを出した（見出し・帯・ロゴ（上）は外れにしない）")
check(any("入っていない" in t and "Noto Sans CJK JP" in t for t in lines) and any("ふつうのレイヤー 2 枚" in t for t in lines)
      and state(b) == before, "入っていない書体と、見ていないふつうのレイヤーを出し、画像は変えなかった")

print("4回目：一部だけ色を変えた文字・近い色・線")
c = Gimp.Image.new(300, 120, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(c, None, "地", 0, 0, 300, 120, "#ffffff")
m = text(c, "ここだけ", "Sans-serif", 20, "#1F3A5F", 10, 10, "一部の色")
m.set_markup('<markup>ここ<span foreground="#00A0E9">だけ</span></markup>')
text(c, "近い藍", "Sans-serif", 20, "#213C61", 10, 50, "近い色")
text(c, "遠い藍", "Sans-serif", 20, "#2E5A8C", 150, 50, "遠い色")
rect(c, 150, 10, 60, 30, "#F2A900", "線つき", stroke=True)
st, lines = run(CHECK, c, [], kit_file=kit)
for t in lines:
    print("    " + t)
bad = [t for t in lines[1:] if t.startswith("「")]
check(st == OK and len(bad) == 3 and any("一部の文字の色 #00A0E9" in t for t in bad) and any("遠い色" in t for t in bad)
      and not any("近い色" in t for t in bad) and any("線つき" in t and "線の色" in t for t in bad),
      "一部だけ変えた色・ΔE 3 を超える色・何もしないとつく黒い線を外れにし、ΔE 3 までの近い色は合っているとした")

print("5回目：選んだレイヤーだけ")
d = banner()
pick = [l for l in d.get_layers() if l.get_name() in ("見出し", "ボタン")]
st, lines = run(CHECK, d, pick, kit_file=kit, scope="selected")
for t in lines[:3]:
    print("    " + t)
check(st == OK and lines[0].startswith("ブランドキット「ひかり塾」で 2 枚") and sum(t.startswith("「") for t in lines) == 1,
      "選んだ 2 枚だけを確かめ、ボタンの外れだけを出した")
d.delete()

print("6回目：断るキット")
big = dict(KIT, colors=KIT["colors"] + [{"name": "x" * 30 + str(i), "hex": "#000000"} for i in range(29)])
os.symlink(kit, KITDIR / "link.json")
os.mkfifo(KITDIR / "pipe.json")
(KITDIR / "pickle.json").write_bytes(b"\x80\x04\x95\x10\x00\x00\x00\x00\x00\x00\x00\x8c\x05posix\x94.")
(KITDIR / "sjis.json").write_bytes(json.dumps(KIT, ensure_ascii=False).encode("cp932"))
cases = {"知らない項目": write_kit("k1.json", dict(KIT, script="os.system('x')")),
         "同じ項目の 2 回書き": write_kit("k2.json", '{"format": "gpm-brandkit/1", "name": "a", "name": "b", "colors": [{"name": "x", "hex": "#000000"}]}'),
         "NaN": write_kit("k3.json", '{"format": "gpm-brandkit/1", "name": "a", "colors": [{"name": "x", "hex": "#000000"}], "tolerance": NaN}'),
         "色が 33 個": write_kit("k4.json", dict(big, colors=big["colors"] + [{"name": "y", "hex": "#000000"}])),
         "向きを変える文字の名前": write_kit("k5.json", dict(KIT, name="ひかり\u202e塾")),
         "フォルダの外のロゴ": write_kit("k6.json", dict(KIT, logos=["../old_logo.png"])),
         "書体の名前に \"": write_kit("k7.json", dict(KIT, fonts=['Sans" font="Serif'])),
         "70KB": write_kit("k8.json", dict(KIT, name="a", pad=" " * 70000)),
         "リンク": KITDIR / "link.json", "FIFO": KITDIR / "pipe.json", "pickle のバイト列": KITDIR / "pickle.json",
         "Shift_JIS": KITDIR / "sjis.json"}
res = []
for what, p in cases.items():
    st, lines = run(CHECK, img0, [], kit_file=p)
    print(f"    {what}： {lines[0]}")
    res.append(st != OK)
check(all(res), f"知らない項目・2 回書き・NaN・多すぎる色・見えない文字・外のロゴ・書体の \"・大きすぎ・リンク・FIFO・pickle・Shift_JIS を、{len(res)} 個とも断った")

print("7回目：マークアップの色の、いろいろな書き方")
e = Gimp.Image.new(400, 80, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(e, None, "地", 0, 0, 400, 80, "#ffffff")
mm = text(e, "あいうえお", "Sans-serif", 20, "#1F3A5F", 10, 10, "書き方いろいろ")
mm.set_markup('<markup><span foreground="#fff">あ</span><span foreground="rebeccapurple">い</span>'
              '<span foreground="#E5005A80">う</span><span foreground="#1f3a5f">え</span>'
              '<span background="#ffff00">お</span>'
              '<span underline="single" underline_color="#00ff00" strikethrough="true" strikethrough_color="red">か</span></markup>')
print(f"    マークアップ：{mm.get_markup()}")
st, lines = run(CHECK, e, [], kit_file=kit)
for t in lines:
    print("    " + t)
bad = [t for t in lines[1:] if t.startswith("「")]
check(st == OK and len(bad) == 2 and any("#663399" in t for t in bad) and any("#E5005A" in t for t in bad),
      "#fff（白）と #1f3a5f（藍）はキットの色、rebeccapurple（#663399）と #E5005A80（透明さは見ない）は外れにした")
check(any("背景の色" in t and "#ffff00" in t for t in lines), "文字の背景の色は、くらべずに「見ていないもの」に出した")
check(any("下線・取り消し線の色" in t and "underline_color=#00ff00" in t and "strikethrough_color=red" in t for t in lines),
      "下線と取り消し線の色も、くらべずに「見ていないもの」に出した")
e.delete()

print("失敗 1：文字レイヤーの色（get_color）だけを見た")
u8 = bytes(m.get_color().get_bytes(Babl.format("R'G'B'A u8")).get_data())
print(f"    レイヤーの色 #{u8[0]:02X}{u8[1]:02X}{u8[2]:02X}・マークアップ {m.get_markup()}")
check("#00A0E9" in m.get_markup() and u8[:3] == bytes([0x1F, 0x3A, 0x5F]),
      "レイヤーの色はキットの藍のまま。一部だけ変えた水色は、マークアップの中にしかない")

print("失敗 2：ベクターレイヤーの塗りの色を、get_rgba に 255 をかけて読んだ")
v = [l for l in b.get_layers() if l.get_name() == "帯（上）"][0]
r, g, bl, _ = v.get_fill_color().get_rgba()
naive = "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(bl * 255))
print(f"    塗ったのは #1F3A5F・get_rgba からは {naive}")
r, g, bl, _ = m.get_color().get_rgba()
print("    文字レイヤーの色も同じ：藍の文字が get_rgba からは " + "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(bl * 255)))
check(naive != "#1F3A5F", "リニアの小数が返るので、キットの藍で塗った帯（と文字）が、キットにない暗い色に見えた")

print("失敗 3：GIMP のパレットを、名前を確かめずに作った")
p2 = Gimp.Palette.new("GPM ブランド：ひかり塾")
print(f"    できたパレットの名前：{p2.get_name()}")
check(p2.get_name() == "GPM ブランド：ひかり塾 #1", "同じ名前があると、GIMP は黙って「#1」をつけた別のパレットを作った")
p2.delete()

print("記事の画像：左がバナー、右が外れを赤い枠で囲んだもの")
sheet = Gimp.Image.new(980, 200, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(sheet, None, "地", 0, 0, 980, 200, "#dddddd")
st, lines = run(CHECK, b, [], kit_file=kit)
names = {t[1:t.index("」")] for t in lines[1:] if t.startswith("「")}


def paste(src, x):
    dd = src.duplicate()
    dd.flatten()
    l = Gimp.Layer.new_from_drawable(dd.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, 0)
    dd.delete()


paste(b, 0)
paste(b, 500)
for l in b.get_layers():
    if l.get_name() in names:
        _, x, y = l.get_offsets()
        w, h = l.get_width(), l.get_height()
        for bx, by, bw, bh in ((x - 3, y - 3, w + 6, 3), (x - 3, y + h, w + 6, 3), (x - 3, y, 3, h), (x + w, y, 3, h)):
            gimp_io.add_rect_layer(sheet, None, "枠", 500 + bx, by, bw, bh, "#ff0000")
sheet.flatten()
shots = OUT / "brandkit_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-brandkit.png", "png")
sheet.delete()
check(st == OK and names == {"日付", "ボタン", "ロゴ（下）"} and (shots / "step03-brandkit.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):
    shutil.copy2(shots / "step03-brandkit.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-brandkit.png")
print("GPM-TEST-OK")
