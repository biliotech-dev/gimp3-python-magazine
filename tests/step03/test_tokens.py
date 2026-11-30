# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-41 デザイントークン）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, json, os, re, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, tokens
PROC = "plug-in-gpm-tokens"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "tokens"
DST = BASE / "out"
DST.mkdir(parents=True)
LINE = re.compile(r"^(/\* GIMP の gpm-tokens で書き出したデザイントークン \*/|:root \{|@theme \{|\}|  --[a-z0-9-]+: (#[0-9a-f]{6}|[0-9.]+px);)$")


def run(image, **props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(image.get_selected_layers()))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def text(img, s, size, color, x, y, name, unit=None, font="Sans-serif"):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), size, unit or Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    t.set_name(name)
    return t


def pick_font(names):
    """入っている書体から、最初に見つかったものの名前（なければ None）。"""
    for n in names:
        if Gimp.Font.get_by_name(n) is not None:
            return n
    return None


JP = pick_font(["Noto Sans CJK JP", "Noto Sans CJK JP Regular", "IPAexGothic", "IPAGothic"])     # ひらがなまで同じ書体で出すため
JPB = pick_font(["Noto Sans CJK JP Bold", "Noto Sans CJK JP Black"]) or JP
if JP:
    WORDS = ("冬期講習 受付中", "数学と英語", "12月26日から 毎日 90 分", "※ 定員 20 名")
else:                                              # 日本語の書体がないときは、画像に日本語を入れない
    WORDS = ("Winter Course", "Math & English", "From Dec 26, 90 min daily", "* 20 seats")
    JP = JPB = "Sans-serif"


def banner(name="banner.xcf"):
    img = Gimp.Image.new(480, 200, Gimp.ImageBaseType.RGB)
    img.set_resolution(144, 144)
    gimp_io.add_rect_layer(img, None, "地", 0, 0, 480, 200, "#ffffff")
    gimp_io.add_rect_layer(img, None, "帯", 0, 0, 480, 56, "#1F3A5F")
    text(img, WORDS[0], 28, "#FFFFFF", 20, 10, "見出し [h1]", font=JPB)
    text(img, WORDS[1], 15, "#1F3A5F", 20, 66, "小見出し [h2]", unit=Gimp.Unit.point(), font=JP)     # 15pt・144dpi
    text(img, WORDS[2], 16, "#333333", 20, 116, "本文 [body]", font=JP)
    text(img, WORDS[3], 12, "#F2A900", 20, 160, "注", font=JP)
    img.set_file(Gio.File.new_for_path(str(BASE / name)))
    return img


def state(img):
    out = []
    for l in img.get_layers():
        s = [l.get_name(), l.get_offsets()[1:], l.get_width(), l.get_height()]
        if l.is_text_layer():
            s += [l.get_text(), l.get_font_size()[0], l.get_font().get_name()]
        out.append(tuple(s))
    return out


pal = Gimp.Palette.new("GPM トークン：テスト")
for n, h in (("藍 [ai]", "#1F3A5F"), ("白 [white]", "#FFFFFF"), ("山吹 [accent]", "#F2A900")):
    pal.add_entry(n, Gegl.Color.new(h))
b = banner()
before = state(b)

print("1回目：見るだけ（パレット「GPM トークン：テスト」・CSS の変数）")
st, lines = run(b, palette="GPM トークン：テスト")
for t in lines:
    print("    " + t)
check(st == OK and lines[0].startswith("まだ書き出していません") and "色 3 個" in lines[1] and "文字の大きさ 4 個" in lines[1]
      and list(DST.iterdir()) == [], "パレットの 3 色と、文字レイヤー 4 枚の大きさを一覧にし、ファイルは書かなかった")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "ファイルを書くツールなので、メニューは「ファイル」")

print("2回目：3 つの形で書き出す")
res = {}
for fmt in ("css", "json", "tailwind"):
    st, lines = run(b, palette="GPM トークン：テスト", format=fmt, preview=False, output_folder=DST)
    print("    " + lines[0])
    res[fmt] = st == OK
files = sorted(p.name for p in DST.iterdir())
print(f"    フォルダの中：{files}")
css = (DST / "banner.tokens.css").read_text(encoding="utf-8")
for t in css.rstrip("\n").split("\n"):
    print("      " + t)
data = json.loads((DST / "banner.tokens.json").read_text(encoding="utf-8"))
print("    JSON の色 ai：" + json.dumps(data["color"]["ai"], ensure_ascii=False))
print("    JSON の大きさ h2：" + json.dumps(data["font-size"]["h2"], ensure_ascii=False))
theme = (DST / "banner.theme.css").read_text(encoding="utf-8")
print("    Tailwind：" + " ".join(t.strip() for t in theme.split("\n")[1:4]) + " …")
check(all(res.values()) and files == ["banner.theme.css", "banner.tokens.css", "banner.tokens.json"]
      and "  --color-ai: #1f3a5f;" in css and "  --font-size-h1: 28px;" in css
      and data["color"]["ai"]["$value"]["hex"] == "#1f3a5f" and "  --text-body: 16px;" in theme,
      "CSS の変数・トークンの JSON・Tailwind の @theme を、それぞれ書いた")
check(data["font-size"]["h2"]["$value"] == {"value": 30, "unit": "px"} and "  --font-size-h2: 30px;" in css,
      "15pt の小見出しは、画像の解像度 144dpi で 30px にした")
st, lines = run(b, palette="GPM トークン：テスト", preview=False, output_folder=DST)
print("    もう一度 CSS：" + lines[0])
check(st == OK and "banner-2.tokens.css" in lines[0] and (DST / "banner.tokens.css").read_text(encoding="utf-8") == css
      and state(b) == before, "同じ名前があれば「banner-2.tokens.css」にして、前のファイルも画像も変えなかった")

print("3回目：パレットを選ばない（文字レイヤーの色）")
st, lines = run(b)
for t in lines:
    print("    " + t)
check(st == OK and "文字レイヤーの色" in lines[1] and any("--color-h1 = #ffffff" in t for t in lines) and any("--color-1 = #f2a900" in t for t in lines),
      "文字レイヤーの色を使い、英数字のない「注」は番号の名前（--color-1）にした")

print("4回目：人からもらったファイルの、あやしい名前")
evil = banner("evil.xcf")
names = ["x; } body { background: url(https://example.invalid/a) } :root { --y", "*/ @import url(x); /*",
         "</style><script>alert(1)</script>", "\u202e見出し", "{color.ai}"]
for i, n in enumerate(names):
    text(evil, "あ", 20 + i, "#000000", 300, 10 + 30 * i, n)
epal = Gimp.Palette.new("GPM トークン：あやしい")
for n in names[:3]:
    epal.add_entry(n, Gegl.Color.new("#123456"))
outs = []
for fmt in ("css", "json", "tailwind"):
    st, lines = run(evil, palette="GPM トークン：あやしい", format=fmt, preview=False, output_folder=DST)
    outs.append(st == OK)
    if fmt == "css":
        for t in lines[2:]:
            print("    " + t)
ecss = (DST / "evil.tokens.css").read_text(encoding="utf-8").rstrip("\n").split("\n") + \
    (DST / "evil.theme.css").read_text(encoding="utf-8").rstrip("\n").split("\n")
ejson = json.loads((DST / "evil.tokens.json").read_text(encoding="utf-8"))
print(f"    CSS の行が全部、決まった形か：{all(LINE.match(t) for t in ecss)}・JSON の名前：{sorted(ejson['font-size'])}")
check(all(outs) and all(LINE.match(t) for t in ecss) and all(re.fullmatch(r"[a-z0-9-]+", k) for g in ejson.values() for k in g),
      "CSS を閉じる「}」・コメントを閉じる「*/」・<script>・向きを変える文字・{ } の名前を、どれもファイルに書かなかった")
evil.delete()

print("5回目：断る場面")
cases = []
link_dir = BASE / "link_out"
os.symlink(DST, link_dir)
big = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
huge = text(big, "あ", 1200, "#000000", 0, 0, "とても大きい")
for what, img, kw in (("ないパレット", b, dict(palette="ないパレット")),
                      ("書き出す先がリンク", b, dict(preview=False, output_folder=link_dir)),
                      ("書き出す先を選ばない", b, dict(preview=False)),
                      ("文字レイヤーもパレットもない", Gimp.Image.new(10, 10, Gimp.ImageBaseType.RGB), dict())):
    st, lines = run(img, **kw)
    print(f"    {what}： {lines[0]}")
    cases.append(st != OK)
many = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
for i in range(201):
    text(many, "あ", 10, "#000000", 0, 0, f"t{i}")
st, lines = run(many)
print(f"    文字レイヤー 201 枚： {lines[0]}")
cases.append(st != OK)
check(all(cases) and len(list(DST.iterdir())) == 7, "ないパレット・リンクの書き出し先・書き出し先なし・何もない画像・201 枚を、5 つとも断り、ファイルを増やさなかった")
st, lines = run(big)
print(f"    1200px の文字： {lines[-1]}")
check(st == OK and lines[-1].startswith("外したもの：") and "1200px" in lines[-1] and not any("font-size" in t for t in lines),
      "1000px を超える文字の大きさは、トークンにせずに理由を出した")
big.delete()
many.delete()

print("6回目：一部だけ大きさを変えた文字・長い名前・JSON の一覧・500 枚")
mk = Gimp.Image.new(300, 120, Gimp.ImageBaseType.RGB)
mk.set_resolution(72, 72)
ml = text(mk, "本文", 16, "#333333", 0, 0, "本文 [body]", font=JP)
h0 = ml.get_height()
ml.set_markup('<markup><span size="61440">大</span>きい</markup>')
st, lines = run(mk)
print(f"    レイヤーの高さ {h0}px → {ml.get_height()}px")
for t in lines[-2:]:
    print("    " + t)
check(st == OK and any("--font-size-body = 16px" in t for t in lines) and lines[-1].startswith("注意：")
      and "一部だけ大きさが違います" in lines[-1] and 'size="61440"' in lines[-1],
      "マークアップで一部を 60pt にした文字は、16px のままトークンにし、「一部だけ大きさが違います」と出した")
mk.delete()
long_name = "冬期講習のバナー" * 12                       # 96 文字
lg = banner(long_name + ".xcf")
LONG = BASE / "long"
LONG.mkdir()
got = []
for _ in range(2):
    st, lines = run(lg, palette="GPM トークン：テスト", preview=False, output_folder=LONG)
    got.append(lines[0])
print(f"    長い名前の 2 回目：{got[1][:24]}…{got[1][-40:]}")
check(len(list(LONG.iterdir())) == 2 and "-2.tokens.css" in got[1], "96 文字の画像の名前でも、2 回目は名前を縮めて「-2」をつけた")
st, lines = run(lg, palette="GPM トークン：テスト", format="json")
print("    見るだけ（JSON）：" + [t for t in lines if "h1" in t and "大きさ" in t][0])
check(any("font-size.h1 = 28px" in t for t in lines), "見るだけの一覧の JSON の名前も、ファイルの中と同じ「font-size」のグループ")
lg.delete()
counts = {}
for n in (500, 501):
    many2 = Gimp.Image.new(50, 50, Gimp.ImageBaseType.RGB)
    for i in range(n):
        text(many2, "a", 10, "#000000", 0, 0, f"t{i}")
    st, lines = run(many2)
    counts[n] = lines[0]
    print(f"    文字レイヤー {n} 枚： {lines[0]}")
    many2.delete()
check(counts[500].startswith("トークンが多すぎます") and counts[501].startswith("文字レイヤーが多すぎます"),
      "500 枚は枚数の上限を通り（トークンの数で断る）、501 枚は枚数の上限で断った")

print("失敗 1：レイヤーの名前を、そのまま CSS の変数の名前にした")
q = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
ql = text(q, "あ", 20, "#000000", 0, 0, names[0])
naive = ":root {\n  --" + ql.get_name() + ": 20px;\n}\n"
for t in naive.rstrip("\n").split("\n"):
    print("    " + t)
check("body { background: url(" in naive and naive.count("{") == 3, "名前の中の「}」で :root が閉じ、body に背景の画像を読ませる行ができた")
q.delete()

print("失敗 2：文字の大きさ（get_font_size）を、単位を見ずに px にした")
h2 = [l for l in b.get_layers() if l.get_name() == "小見出し [h2]"][0]
size, unit = h2.get_font_size()
print(f"    get_font_size：{size:g}（単位 {unit.get_name()}）・画像の解像度 {b.get_resolution()[2]:g}dpi・レイヤーの高さ {h2.get_height()}px")
check(size == 15 and unit.get_name() != "pixels" and h2.get_height() > 15 * 1.5, "15 と返るが単位はポイント。144dpi の画像では 30px にあたり、15px として書くと半分の大きさになる")

print("失敗 3：日本語の名前を、英数字だけにして JSON のキーにした")
pal_names = [pal.get_entry_name(i)[1] for i in range(pal.get_color_count())]
plain = [n.split(" [")[0] for n in pal_names]
naive_keys = {re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-"): i for i, n in enumerate(plain)}
print(f"    パレットの名前（角かっこなし） {plain} → JSON のキー {list(naive_keys)}")
check(len(naive_keys) == 1 and list(naive_keys) == [""], "3 色とも空の名前になり、JSON では最後の 1 色しか残らなかった")

print(f"記事の画像：左がバナー、右が書き出したトークンを GIMP で並べたもの（書体 {JP}・{JPB}）")
sheet = Gimp.Image.new(980, 220, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(sheet, None, "地", 0, 0, 980, 220, "#eeeeee")
dd = b.duplicate()
dd.flatten()
lay = Gimp.Layer.new_from_drawable(dd.get_layers()[0], sheet)
sheet.insert_layer(lay, None, 0)
lay.set_offsets(10, 10)
dd.delete()
toks, _ = tokens.build([(n, h) for n, h in (("藍 [ai]", "#1f3a5f"), ("白 [white]", "#ffffff"), ("山吹 [accent]", "#f2a900"))],
                       [("h1", 28), ("h2", 30), ("body", 16), ("1", 12)])
y = 14
for t in toks:
    if t.kind == "color":
        gimp_io.add_rect_layer(sheet, None, t.name, 505, y, 36, 26, "#999999")
        gimp_io.add_rect_layer(sheet, None, t.name, 507, y + 2, 32, 22, t.value)
        text(sheet, f"--color-{t.name}  {t.value}", 16, "#222222", 552, y + 3, "名前")
        y += 34
y = 118
x = 505
for line in [l for l in css.split("\n") if "font-size" in l][:4]:
    text(sheet, line.strip(), 14, "#222222", x, y, "名前", font="Monospace")
    y += 24
sheet.flatten()
shots = OUT / "tokens_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-tokens.png", "png")
sheet.delete()
check((shots / "step03-tokens.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-tokens.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-tokens.png")
print("GPM-TEST-OK")
