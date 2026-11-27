# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-14 スマートオブジェクト風の差し替え）。AI ではない手元の計算だけ
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io
PROC = "plug-in-gpm-mockup"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "mock"
SRC, DST = BASE / "in", BASE / "out"
for d in (SRC, DST):
    d.mkdir(parents=True)


def solid(path, w, h, rgb, fmt="png"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(img, "x", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(lay, None, 0)
    buf = lay.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B' u8", bytes(rgb) * (w * h))
    buf.flush()
    gimp_io.export_image(img, path, fmt, quality=95)
    img.delete()


def apng(path, w, h, colors):
    """コマを len(colors) 枚もつ、動く PNG（APNG）を書く。"""
    import struct, zlib
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    out = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)),
           chunk(b"acTL", struct.pack(">II", len(colors), 0))]
    seq = 0
    for i, rgb in enumerate(colors):
        out.append(chunk(b"fcTL", struct.pack(">IIIIIHHBB", seq, w, h, 0, 0, 1, 10, 0, 0)))
        seq += 1
        data = zlib.compress(b"".join(b"\x00" + bytes(rgb) * w for _ in range(h)))
        if i == 0:
            out.append(chunk(b"IDAT", data))
        else:
            out.append(chunk(b"fdAT", struct.pack(">I", seq) + data))
            seq += 1
    out.append(chunk(b"IEND", b""))
    path.write_bytes(b"".join(out))


def anim_webp(path, w, h, colors):
    """コマを len(colors) 枚もつ、動く WebP を GIMP で書く。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    for rgb in colors:
        lay = Gimp.Layer.new(img, "f", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(lay, None, 0)
        buf = lay.get_buffer()
        buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B' u8", bytes(rgb) * (w * h))
        buf.flush()
    proc = Gimp.get_pdb().lookup_procedure("file-webp-export")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    cfg.set_property("animation", True)
    proc.run(cfg)
    img.delete()


def rgb_at(img_or_layer, x, y):
    lay = img_or_layer if isinstance(img_or_layer, Gimp.Layer) else img_or_layer.get_layers()[0]
    ox, oy = lay.get_offsets()[1:]
    return tuple(lay.get_buffer().get(Gegl.Rectangle.new(x - ox, y - oy, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def run(image, layers, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", layers)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def show(lines):
    for t in lines:
        print("   ", t)


solid(SRC / "a.png", 200, 100, (220, 40, 40))
solid(SRC / "b.png", 120, 120, (40, 60, 220))
solid(SRC / "c.jpg", 80, 160, (240, 200, 30), "jpeg")
(SRC / "note.txt").write_text("メモ", encoding="utf-8")
(SRC / "fake.png").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
secret = BASE / "secret.png"
solid(secret, 10, 10, (0, 0, 0))
os.symlink(secret, SRC / "link.png")
apng(SRC / "moving.png", 200, 200, [(255, 0, 0), (0, 255, 0), (0, 0, 255)])
anim_webp(SRC / "moving.webp", 200, 200, [(255, 0, 0), (0, 255, 0), (0, 0, 255)])
apng(BASE / "plain.apng", 200, 200, [(255, 0, 0), (0, 255, 0), (0, 0, 255)])
import struct, zlib
raw = (BASE / "plain.apng").read_bytes()
empty_chunk = struct.pack(">I", 0) + b"prVt" + struct.pack(">I", zlib.crc32(b"prVt") & 0xffffffff)
(SRC / "padded.png").write_bytes(raw[:33] + empty_chunk * 10001 + raw[33:])   # IHDR と acTL のあいだに空のチャンク 10001 個
holder = BASE / "placeholder.png"
solid(holder, 100, 100, (40, 180, 60))

img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "背景", 0, 0, 400, 300, "#808080")
link = Gimp.LinkLayer.new(img, Gio.File.new_for_path(str(holder)))
img.insert_layer(link, None, 0)
link.set_offsets(40, 40)
img.set_file(Gio.File.new_for_path(str(BASE / "tshirt.xcf")))
QUAD = [(120, 60), (300, 80), (290, 220), (110, 200)]
def make_path(name, pts):
    p = Gimp.Path.new(img, name)
    img.insert_path(p, None, 0)
    flat = []
    for x, y in pts:
        flat += [x, y, x, y, x, y]
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, True)
    img.set_selected_paths([p])
    return p


path = make_path("置く場所", QUAD)
print("400×300 のモックアップ（灰色の背景＋リンクレイヤー 100×100）、デザインのフォルダに 9 つのファイル")

print("1回目：パスの 4 点に合わせて、フォルダのデザインに差し替えて書き出す")
st, lines = run(img, [link], input_folder=SRC, output_folder=DST)
show(lines)
outs = sorted(p.name for p in DST.iterdir())
check(st == OK and outs == ["tshirt-a.png", "tshirt-b.png", "tshirt-c.png"], "画像の 3 枚を書き出した")
cols = {}
for n in outs:
    im = load(DST / n)
    cols[n] = (im.get_width(), im.get_height(), rgb_at(im, 205, 140), rgb_at(im, 30, 280), rgb_at(im, 80, 80))
    im.delete()
for n, v in cols.items():
    print(f"    {n}：{v[0]}×{v[1]}、四角の真ん中 {v[2]}・外の角 {v[3]}・前のリンクの場所 {v[4]}")
check(cols["tshirt-a.png"][2] == (220, 40, 40) and cols["tshirt-b.png"][2] == (40, 60, 220)
      and all(v[3] == (128, 128, 128) and v[4] == (128, 128, 128) for v in cols.values()),
      "4 点の四角の中はデザインの色、外は背景の灰色のまま")
check(link.get_file().get_path() == str(holder) and (link.get_width(), link.get_height()) == (100, 100)
      and len(img.get_layers()) == 2, "開いている画像のリンクレイヤーは、元のファイルのまま")
check(sum(1 for t in lines if t.startswith("  ×")) == 6, "テキスト・画像のふりをしたファイル・リンク・動く PNG・動く WebP・チャンクで水増しした PNG の 6 つは飛ばした")
moving = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(SRC / "moving.webp")))
print(f"    参考：moving.webp を GIMP で開くと、レイヤー {len(moving.get_layers())} 枚（コマの数）")
moving.delete()

print("2回目：パスを選ばずに（レイヤーのいまの四角に合わせて）、もう一度書き出す")
img.remove_path(path)
for p in list(DST.iterdir()):
    p.unlink()
st, lines = run(img, [link], input_folder=SRC, output_folder=DST)
show(lines[:2])
im = load(DST / "tshirt-a.png")
inside, outside = rgb_at(im, 90, 90), rgb_at(im, 205, 140)
im.delete()
print(f"    tshirt-a.png：前のリンクの場所 {inside}・パスの四角の真ん中 {outside}")
check(st == OK and inside == (220, 40, 40) and outside == (128, 128, 128), "レイヤーのいまの四角（40,40 から 100×100）に入れた")

print("3回目：同じフォルダに、もう一度書き出す")
st, lines = run(img, [link], input_folder=SRC, output_folder=DST)
show(lines[1:2])
check(st == OK and (DST / "tshirt-a (2).png").exists(), "上書きしないで、別の名前にした")

print("4回目：断る場面")
st, lines = run(img, [img.get_layers()[1]], input_folder=SRC, output_folder=DST)
print("    ふつうのレイヤー：", lines[0])
check(st != OK, "リンクレイヤーでなければ断った")
inner = SRC / "out"
inner.mkdir()
st, lines = run(img, [link], input_folder=SRC, output_folder=inner)
print("    書き出し先がデザインのフォルダの中：", lines[0])
check(st != OK, "デザインのフォルダの中への書き出しは断った")
inner.rmdir()
empty = BASE / "empty"
empty.mkdir()
st, lines = run(img, [link], input_folder=empty, output_folder=DST)
print("    デザインのないフォルダ：", lines[0])
check(st != OK, "デザインがなければ断った")
three = make_path("3点", [(10, 10), (200, 10), (100, 200)])
n_before = len(list(DST.iterdir()))
st, lines = run(img, [link], input_folder=SRC, output_folder=DST)
print("    3 点のパス：", lines[0])
check(st != OK and len(list(DST.iterdir())) == n_before, "4 点でないパスは、1 枚も書き出す前に断った")
img.remove_path(three)

print("失敗 1：遠近の変形をしたリンクレイヤーを、そのまま差し替えた")
dup = img.duplicate()
dl = [l for l in dup.get_layers() if isinstance(l, Gimp.LinkLayer)][0]
dl = dl.transform_perspective(120, 60, 300, 80, 110, 200, 290, 220)
print(f"    変形したあと：{dl.get_width()}×{dl.get_height()}（位置 {dl.get_offsets()[1]},{dl.get_offsets()[2]}）")
dl.set_file(Gio.File.new_for_path(str(SRC / "a.png")))
dl = [l for l in dup.get_layers() if isinstance(l, Gimp.LinkLayer)][0]
print(f"    a.png に差し替えたあと：{dl.get_width()}×{dl.get_height()}（位置 {dl.get_offsets()[1]},{dl.get_offsets()[2]}）")

print("失敗 2：画像でないファイルに差し替えた")
before = rgb_at(dl, dl.get_offsets()[1] + 5, dl.get_offsets()[2] + 5)
try:
    dl.set_file(Gio.File.new_for_path(str(SRC / "note.txt")))
    said = "エラーなし"
except Exception as e:
    said = "エラー"
dl = [l for l in dup.get_layers() if isinstance(l, Gimp.LinkLayer)][0]
after = rgb_at(dl, dl.get_offsets()[1] + 5, dl.get_offsets()[2] + 5)
print(f"    set_file：{said}・リンク先 {Path(dl.get_file().get_path()).name}・大きさ {dl.get_width()}×{dl.get_height()}・色 {before} → {after}")

dup.delete()

print("失敗 3：書き出した画像を、デザインと同じフォルダに置いたまま、もう一度かけた")
import shutil
loop, loop_out = BASE / "loop", BASE / "loop_out"
loop.mkdir()
loop_out.mkdir()
for n in ("a.png", "b.png"):
    shutil.copy2(SRC / n, loop / n)
st, lines = run(img, [link], input_folder=loop, output_folder=loop_out)
for p in loop_out.iterdir():
    shutil.move(str(p), str(loop / p.name))          # 同じフォルダに書き出したのと同じ状態にする
st, lines = run(img, [link], input_folder=loop, output_folder=loop_out)
print(f"    2 回目：{lines[0]}")
print(f"    書き出した名前：{'・'.join(sorted(p.name for p in loop_out.iterdir()))}")
img.delete()
print("GPM-TEST-OK")
