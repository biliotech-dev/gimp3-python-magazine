# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-55 LINE スタンプの規格で書き出す）。AI は使わない
import hashlib, os, struct, sys, zipfile
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, linestamp as L
PROC = "plug-in-gpm-linestamp"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("linestamp")
W0, H0 = 800, 600
FMT = "R'G'B'A u8"


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    props.setdefault("output_folder", dst)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), "", [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def pixels(img):
    layer = img.get_layers()[0]
    if not layer.has_alpha():
        layer.add_alpha()
    w, h = img.get_width(), img.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def shape(img, name, color, *ellipses, rect=None, white=False):
    l = Gimp.Layer.new(img, name, W0, H0, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    Gimp.context_push()
    if white:
        Gimp.context_set_foreground(Gegl.Color.new("#ffffff"))
        l.fill(Gimp.FillType.FOREGROUND)
    op = Gimp.ChannelOps.REPLACE
    if rect:
        img.select_rectangle(op, *rect)
        op = Gimp.ChannelOps.ADD
    for x, y, w, h in ellipses:
        img.select_ellipse(op, x, y, w, h)
        op = Gimp.ChannelOps.ADD
    if rect or ellipses:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        l.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)
    return l


def artwork():
    """8 枚のスタンプ（上から 01〜08）と、隠した「白い背景つき」「からっぽ」。"""
    img = Gimp.Image.new(W0, H0, Gimp.ImageBaseType.RGB)
    extra = [shape(img, "からっぽ", "#000000"),
             shape(img, "白い背景つき", "#2a9d8f", (250, 150, 300, 300), white=True)]
    for e in extra:
        e.set_visible(False)
    shape(img, "08 ちいさい星", "#e9c46a", (370, 280, 61, 41))
    shape(img, "07 つき", "#8d99ae", (200, 100, 400, 400))
    shape(img, "06 たまご", "#f4a261", (170, 171, 451, 257))
    shape(img, "05 ふきだし", "#457b9d", (600, 380, 120, 90), rect=(50, 100, 701, 301))
    shape(img, "04 ねこ", "#e76f51", (250, 150, 300, 300), (240, 100, 120, 120), (440, 100, 120, 120))
    shape(img, "03 たてなが", "#264653", rect=(300, 20, 201, 561))
    shape(img, "02 まる", "#e63946", (200, 100, 400, 400))
    shape(img, "01 ひろい雲", "#a8dadc", (0, 40, 800, 521))
    img.set_resolution(350, 350)
    return img, extra


art, (empty, white_bg) = artwork()
before = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, FMT, Gegl.AbyssPolicy.NONE))).hexdigest()
n0 = len(art.get_layers())

print("失敗 1：01 を切り抜いて、370×320 に収まるように縦横比を保って縮めた")
cloud = art.get_layers()[0]
d = gimp_io.layer_to_image(art, cloud, "canvas")
x, y, w, h = gimp_io.content_bounds(d, d.get_layers()[0])
d.crop(w, h, x, y)
nw, nh = L.naive_fit(w, h, L.STICKER_MAX)
gimp_io.scale_to(d, nw, nh)
print(f"    絵 {w}×{h} → {d.get_width()}×{d.get_height()}")
check(d.get_height() % 2 == 1, "高さが奇数になった（ガイドラインは、画像の大きさを「偶数にしてください」）")

print("失敗 2：その画像のまわりを見た")
box = L.alpha_bbox(pixels(d), d.get_width(), d.get_height())
print(f"    絵のある所 {box}（画像は {d.get_width()}×{d.get_height()}）")
check(box == (0, 0, d.get_width(), d.get_height()), "余白が 0px（ガイドラインは「10pxぐらいの余白が必要」）")
d.delete()

print("失敗 3：白い背景つきのレイヤーを、そのまま PNG に書き出した")
d = gimp_io.layer_to_image(art, white_bg, "canvas")
gimp_io.export_image(d, src / "白い背景.png", "png")
d.delete()
d = load(src / "白い背景.png")
px = pixels(d)
print(f"    左上の画素 {tuple(px[:4])}・透明でない所 {L.opaque_share(px):.0%}")
check(L.has_background(px, d.get_width(), d.get_height()), "背景が白のまま残った（ガイドラインは「背景は透過にしてください」）")
d.delete()

print("1回目：見るだけ（8 個・余白 10px・メインとタブは 1 番）")
st, name, lines = run(art)
for l in lines:
    print("   ", l)
sizes = [tuple(map(int, l.split("：")[1].split("（")[0].split("×"))) for l in lines[1:9]]
check(st == OK and name == "" and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")
check(all(a % 2 == 0 and b % 2 == 0 and a <= 370 and b <= 320 for a, b in sizes), "8 個とも、偶数で 370×320 以内")
check(sizes[7] == (82, 62), "小さい絵（61×41）は大きくせず、余白だけつけた")

print("2回目：作って書き出す（メインは 4 番・タブは 2 番）")
st, name, lines = run(art, mode="write", main=4, tab=2)
for l in lines[-4:]:
    print("   ", l)
zp = dst / name
z = zipfile.ZipFile(zp)
print(f"    {name} の中：{' '.join(z.namelist())}")
check(st == OK and z.namelist() == L.names(8), "ZIP に main.png・tab.png・01〜08.png だけが、フォルダなしで入った")
ex = dst.parent / "zip"
z.extractall(ex)
info = {}
for n in z.namelist():
    im = load(ex / n)
    p = pixels(im)
    W, H = im.get_width(), im.get_height()
    bx, by, bw, bh = L.alpha_bbox(p, W, H)
    info[n] = (W, H, min(bx, by, W - bx - bw, H - by - bh), L.has_background(p, W, H), round(im.get_resolution()[1]))
    im.delete()
for n in ("main.png", "tab.png", "01.png", "05.png", "08.png"):
    W, H, m, bg, dpi = info[n]
    print(f"    {n}：{W}×{H}・いちばんせまい余白 {m}px・{dpi}dpi")
check(info["main.png"][:2] == (240, 240) and info["tab.png"][:2] == (96, 74), "メインは 240×240、タブは 96×74")
check(all(v[0] % 2 == 0 and v[1] % 2 == 0 for v in info.values()), "10 個とも、縦横が偶数")
check(all(v[2] >= 10 for k, v in info.items() if k != "tab.png") and info["tab.png"][2] >= L.TAB_MARGIN,
      "まわりに余白がある（スタンプとメインは 10px 以上）")
check(not any(v[3] for v in info.values()), "10 個とも、四すみが透明")
check(all(v[4] == 72 for v in info.values()), "10 個とも 72dpi")
def chunks(data):
    i, out = 8, []
    while i < len(data):
        n, t = struct.unpack(">I4s", data[i:i + 8])
        out.append(t.decode())
        i += 12 + n
    return out, data[24], data[25]                # 種類の並び・ビットの深さ・色の型（6 は RGBA）


kinds = {n: chunks(z.read(n)) for n in z.namelist()}
seen = sorted({c for k in kinds.values() for c in k[0]})
print(f"    PNG の中の種類：{' '.join(seen)}・ビット {kinds['01.png'][1]}・色の型 {kinds['01.png'][2]}")
check(not set(seen) & {"eXIf", "iTXt", "tEXt", "zTXt", "iCCP"} and all(k[1:] == (8, 6) for k in kinds.values()),
      "10 個とも 8bit の RGBA で、Exif・XMP・文字の情報・ICC プロファイルは入っていない")
sheet = load(dst / lines[-1].split("→ ")[1])
print(f"    一覧の PNG：{sheet.get_width()}×{sheet.get_height()}")
check(sheet.get_width() == 4 * 380 + 10, "一覧の PNG も書き出した")
sheet.delete()
v2 = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, FMT, Gegl.AbyssPolicy.NONE))).hexdigest()
check(v2 == before and len(art.get_layers()) == n0, "開いている画像は変えていない")

print("3回目：同じ名前でもう 1 回")
st, name3, lines3 = run(art, mode="write")
print(f"    {name} → {name3}・{lines3[-1].split('→ ')[1]}")
check(name3 == "スタンプ (2).zip", "上書きせず、別の名前にした")

print("4回目：断る場面")
before_files = sorted(q.name for q in dst.iterdir())
top = [l for l in art.get_layers() if l.get_name() == "08 ちいさい星"][0]
res = []
cases = [("個数が合わない（16 個を選んだ）", dict(count="16"), None),
         ("メインの番号が 9", dict(main=9), None),
         ("08 のかわりに白い背景つき", {}, white_bg),
         ("08 のかわりにからっぽ", {}, empty)]
for label, kw, swap in cases:
    if swap:
        top.set_visible(False)
        swap.set_visible(True)
    st, _n, l4 = run(art, mode="write", **kw)
    if swap:
        swap.set_visible(False)
        top.set_visible(True)
    print(f"    {label}： {l4[0]}")
    res.append(st != OK)
check(all(res) and sorted(q.name for q in dst.iterdir()) == before_files, "4 つとも断り、何も書き出さなかった")

print("5回目：名前に「../」を入れる")
st, name5, _ = run(art, mode="write", name="../外")
print(f"    ../外 → {name5}")
check(st == OK and (dst / name5).is_file() and not (dst.parent / "外.zip").exists(), "保存先のフォルダの外には書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    p = load(dst / "スタンプ_一覧.png")
    gimp_io.export_image(p, save / "step03-linestamp.png", "png")
    p.delete()
art.delete()
print("GPM-TEST-OK")
