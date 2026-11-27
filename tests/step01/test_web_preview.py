# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-17 Web 用プレビュー比較）
import glob, math, os, random, sys, tempfile
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import compare, gimp_io, imageinfo

PROC = "plug-in-gpm-web-preview"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("web-preview", ["step01/photo_gps.jpg"])


def make_sample(path):
    """800x600。左半分は、ざらつきのある模様（決まった乱数）。右半分は白地に黒い線と赤い四角。"""
    img = Gimp.Image.new(800, 600, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "見本", 800, 600, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.WHITE)
    rnd = random.Random(1)
    tex = bytearray()
    for y in range(600):
        for x in range(400):
            v = 128 + 60 * math.sin(x / 7.0) * math.cos(y / 11.0)
            for c in (v, v * 0.8 + 40, 200 - v * 0.5):
                tex.append(max(0, min(255, int(c + rnd.randint(-20, 20)))))
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, 400, 600), "R'G'B' u8", bytes(tex))
    buf.flush()
    Gimp.context_push()
    for i, x in enumerate(range(420, 780, 8)):
        img.select_rectangle(Gimp.ChannelOps.ADD if i else Gimp.ChannelOps.REPLACE, x, 50, 2, 500)
    Gimp.context_set_foreground(Gegl.Color.new("#000000"))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 600, 250, 150, 100)
    Gimp.context_set_foreground(Gegl.Color.new("#E00000"))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)
    gimp_io.export_image(img, path, "png")
    img.delete()


def run_get(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, os.PathLike):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def leftover_tmp():
    return glob.glob(os.path.join(tempfile.gettempdir(), "gpm-web-preview-*"))


make_sample(src / "sample.png")
art = load(src / "sample.png")
n_images = len(Gimp.get_images())
before_tmp = leftover_tmp()

print("0回目：保存先なし（最初の値：JPEG と WebP、品質 90, 75, 60）")
st, sheet = run_get(art)
names = [l.get_name() for l in sheet.get_layers() if not l.is_text_layer() and l.get_name() != "下地"]
for n in reversed(names):
    print("    " + n)
check(st == OK and len(names) == 7, "元の画像と、6通り（2形式×3品質）を並べた")
check(names[-1] == "元の画像（書き出す前）", "いちばん初めは、書き出す前の元の画像")
check(leftover_tmp() == before_tmp, "保存先を選ばないときは、一時フォルダを消した")
check(list(dst.iterdir()) == [], "保存先を選ばないときは、何も残さない")
sheet.delete()

print("1回目：保存先を選ぶ")
st, sheet = run_get(art, output_folder=dst)
files = sorted(p.name for p in dst.iterdir())
print("    ファイル:", files)
rows = read_report(dst / "gpm-web-preview-report.csv")
for r in rows:
    print("    " + " | ".join(r))
body = rows[1:]
size = {(r[0], int(r[1])): int(r[3]) for r in body}
check(st == OK and len(body) == 6 and "sample-compare.png" in files, "6通りのファイル・見比べ用の画像・一覧を書いた")
check(size[("JPEG", 90)] > size[("JPEG", 75)] > size[("JPEG", 60)]
      and size[("WebP", 90)] > size[("WebP", 75)] > size[("WebP", 60)], "品質を下げるほど、ファイルは小さくなった")
check(all(r[5].endswith("dB") for r in body), "どれも元とは少し違う（差なし、はなかった）")
check(all(int(r[3]) == (dst / r[2]).stat().st_size for r in body), "一覧のバイト数は、ファイルの大きさと同じ")
jpg = (dst / "sample-q75.jpg").read_bytes()
check(b"Exif" not in jpg and imageinfo.read_image_info(dst / "sample-q75.webp").width == 800,
      "JPEG に EXIF がない。WebP も 800px で書けた")
png_size = (src / "sample.png").stat().st_size
print(f"    元の PNG：{png_size} バイト（{compare.size_text(png_size)}）")
sheet.delete()

print("2回目：選択範囲のところを、拡大なしで見比べる")
art.select_rectangle(Gimp.ChannelOps.REPLACE, 600, 250, 150, 100)
st, sheet = run_get(art, formats="jpeg", qualities="60", zoom=1)
box = compare.compare_box(800, 600, 160, (600, 250, 150, 100))
ref_tile = [l for l in sheet.get_layers() if l.get_name() == "元の画像（書き出す前）"][0]
got = ref_tile.get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 160), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
want = art.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(*box), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
print(f"    見比べた場所：{box}")
check(st == OK and bytes(got) == bytes(want), "選択範囲の真ん中（赤い四角）を切り出した")
ok, ne, *_ = Gimp.Selection.bounds(art)
check(ne, "開いている画像の選択範囲は、そのまま")
Gimp.Selection.none(art)
sheet.delete()

print("3回目：長い辺 400px に縮めてから比べる")
d3 = dst / "small"
d3.mkdir()
st, sheet = run_get(art, formats="webp", qualities="75", long_edge=400, output_folder=d3)
info = imageinfo.read_image_info(d3 / "sample-q75.webp")
print(f"    sample-q75.webp：{info.width} x {info.height}")
check(st == OK and (info.width, info.height) == (400, 300), "長い辺を 400px にしてから書き出した")
sheet.delete()
st, sheet = run_get(art, formats="webp", qualities="75", long_edge=400, output_folder=d3)
check((d3 / "sample-q75 (2).webp").exists(), "上書きせず「(2)」をつけた")
sheet.delete()

st, sheet = run_get(art, formats="jpeg", qualities="75", long_edge=2000, output_folder=d3)
info = imageinfo.read_image_info(d3 / "sample-q75.jpg")
check(st == OK and (info.width, info.height) == (800, 600), "元より大きい長い辺（2000）では、大きくせず、そのまま")
sheet.delete()

print("4回目：位置情報の入った写真")
photo = load(src / "photo_gps.jpg")
check(gimp_io.metadata_summary(photo).get("gps"), "元の写真には、位置情報がある")
d4 = dst / "gps"
d4.mkdir()
st, sheet = run_get(photo, qualities="75", output_folder=d4)
outs = [p for p in d4.iterdir() if p.suffix in (".jpg", ".webp")]
check(st == OK and len(outs) == 2 and all(b"Exif" not in p.read_bytes() and b"EXIF" not in p.read_bytes() for p in outs),
      "書き出した JPEG・WebP に、EXIF（位置情報の入れ物）がない")
sheet.delete()
photo.delete()

print("比べるため：GIMP で書き出しても、開いている画像は変わらない（プラグインは使わない）")
before_px = art.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 800, 600), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
gimp_io.export_image(art, dst / "direct-q60.jpg", "jpeg", 60)
after_px = art.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 800, 600), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
again = load(dst / "direct-q60.jpg")
again_px = again.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 800, 600), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
print(f"    書き出す前と後の画面の画像：同じ={bytes(before_px) == bytes(after_px)}／開き直したファイル：同じ={bytes(before_px) == bytes(again_px)}")
check(bytes(before_px) == bytes(after_px) and bytes(before_px) != bytes(again_px),
      "書き出しても画面の画像は変わらない。違いは、開き直して初めて見える")
again.delete()

print("断る場面")
bad = OUT / "web-preview" / "bad"
bad.mkdir()
for props, why in [(dict(qualities="90; import os"), "数字とくぎり以外が入った品質"),
                   (dict(qualities="0"), "品質 0"),
                   (dict(qualities="95,90,80,70,60,50,40"), "7個の品質"),
                   (dict(long_edge=10), "長い辺 10px")]:
    p = dict(output_folder=bad)
    p.update(props)
    check(run_get(art, **p)[0] != OK, f"{why}は断った")
check(list(bad.iterdir()) == [], "断ったときは、何も書かない")
check(len(Gimp.get_images()) == n_images and len(art.get_layers()) == 1, "画像は増えていない。開いている画像も変わっていない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
