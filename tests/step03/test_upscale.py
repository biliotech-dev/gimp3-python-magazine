# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-7 拡大）。本物の AI（Real-ESRGAN）は動かさない
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, pngio, upscale
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-upscale"
OK = Gimp.PDBStatusType.SUCCESS
W, H = 120, 80


def scene():
    """左が灰色 90、右が灰色 170 の境目。左上 20×20 は透明。"""
    rows = []
    for y in range(H):
        line = bytearray()
        for x in range(W):
            g = 90 if x < 60 else 170
            line += bytes((g, g, g, 0 if x < 20 and y < 20 else 255))
        rows.append(bytes(line))
    return rows


def pixels(image):
    layer = image.get_layers()[0]
    w, h = image.get_width(), image.get_height()
    fmt = "R'G'B'A u8" if layer.has_alpha() else "R'G'B' u8"
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, fmt, Gegl.AbyssPolicy.NONE)), \
        (4 if layer.has_alpha() else 3)


def at(data, ch, w, x, y):
    i = (y * w + x) * ch
    return tuple(data[i:i + ch])


def reds(data, ch, w, y0, y1):
    return [data[(y * w + x) * ch] for y in range(y0, y1) for x in range(w)]


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", image.get_layers()[:1])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


src = OUT / "edge.png"
src.write_bytes(pngio.write(W, H, 4, scene()))
img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(src)))
orig, _ = pixels(img)
before = reds(orig, 4, W, 30, H)
print(f"元の画像：{W}×{H}、左が 90・右が 170、左上 20×20 は透明")
n_images = len(Gimp.get_images())

print("1回目：最初の値（GIMP の拡大、シャープ 0.5）で 2 倍")
st, lines, out = run(img, scale=2)
for t in lines:
    print("   ", t)
d, ch = pixels(out)
n1, w1 = upscale.halo(before, reds(d, ch, 240, 60, 160))
print(f"    フチ（90 より暗い・170 より明るい画素）：{n1} 個、はみ出し幅は最大 {w1}")
check(st == OK and (out.get_width(), out.get_height()) == (240, 160), "240×160 の新しい画像を作った")
check(at(d, ch, 240, 10, 10)[3] == 0 and at(d, ch, 240, 200, 100)[3] == 255, "透明な角は透明のまま")
check(w1 <= 12, "フチのはみ出しは 12 以下（控えめ）")
check(pixels(img)[0] == orig and img.get_width() == W, "元の画像は変えていない")
out.delete()

print("2回目：ドット絵のまま 3 倍（PNG で渡して PNG で受け取る道）")
st, lines, out = run(img, scale=3, provider="pixel")
for t in lines:
    print("   ", t)
d, ch = pixels(out)
same = all(at(d, ch, 360, 3 * x + 1, 3 * y + 1)[:3] == at(orig, 4, W, x, y)[:3]
           for y in range(20, H, 7) for x in range(0, W, 7))
print(f"    角 (10,10) の α {at(d, ch, 360, 10, 10)[3]}、(300,200) の色 {at(d, ch, 360, 300, 200)}")
check(st == OK and (out.get_width(), out.get_height()) == (360, 240) and same, "1 画素が 3×3 にそのまま広がった")
check(at(d, ch, 360, 10, 10)[3] == 0 and at(d, ch, 360, 300, 200)[3] == 255, "色だけ返ってきたが、透明は元から戻した")
check(not list(Path(tempfile.gettempdir()).glob("gpm-upscale-*")), "一時フォルダは残っていない")
out.delete()

print("3回目：Real-ESRGAN（AI）を、許可なしで選んだ")
st, lines, out = run(img, scale=4, provider="realesrgan", realesrgan_path="/usr/bin/false")
print("   ", lines[0])
check(st != OK and "GPM_AI_ALLOW_REAL_CALLS=1" in lines[0] and len(Gimp.get_images()) == n_images,
      "実行ファイルを見る前に断り、画像は増えていない")

print("4回目：4000×3000 を 4 倍にしようとした")
big = Gimp.Image.new(4000, 3000, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "大", 4000, 3000, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
n_big = len(Gimp.get_images())
st, lines, out = run(big, scale=4)
print("   ", lines[0])
print(f"    （作っていたら RGBA 8 ビットで約 {upscale.memory_mb(16000, 12000)} MB）")
check(st != OK and "上限" in lines[0] and len(Gimp.get_images()) == n_big, "作る前に断った")
big.delete()

print("失敗 1：JPEG で渡したら、透明が消えた")
dup = gimp_io.visible_copy(img, "png")
gimp_io.export_image(dup, OUT / "handoff.jpg", "jpeg", quality=95)
dup.delete()
back = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(OUT / "handoff.jpg")))
d, ch = pixels(back)
print(f"    読みもどした JPEG：α あり {back.get_layers()[0].has_alpha()}、角 (5,5) の色 {at(d, ch, W, 5, 5)}")
back.delete()

print("失敗 3：シャープを強くした（GIMP で 2 倍にしてから unsharp-mask）")
for amount in (0.0, 0.5, 3.0):
    dup = img.duplicate()
    gimp_io.scale_to(dup, 240, 160)
    layer = dup.get_layers()[0]
    if amount:
        gimp_io.apply_filter_steps(layer, [{"op": "gegl:unsharp-mask", "title": "シャープ", "opacity": 1.0,
                                            "values": [("std-dev", "double", 1.0), ("scale", "double", amount),
                                                       ("threshold", "double", 0.0)]}])
    d, ch = pixels(dup)
    r = reds(d, ch, 240, 60, 160)
    n, wd = upscale.halo(before, r)
    print(f"    強さ {amount:g}：フチ {n} 個、はみ出し幅は最大 {wd}（いちばん暗い {min(r)}・いちばん明るい {max(r)}）")
    dup.delete()
img.delete()
print("GPM-TEST-OK")
