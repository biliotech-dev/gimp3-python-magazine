# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-51 YouTube のサムネイルの型）。AI は使わない
import os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, thumbnail as T
PROC = "plug-in-gpm-thumbnail"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("thumbnail")
FONT = "Noto Sans CJK JP Bold"


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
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


def paint(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def person(name, cut=True):
    """切り抜いた人物の見本（600×900）：髪・顔・目・肩。cut=False なら白い背景が残ったまま。"""
    img = Gimp.Image.new(600, 900, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "人物", 600, 900, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    if not cut:
        img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 600, 900)
        paint(img, l, "#ffffff")
    for x, y, w, h, c in [(20, 560, 560, 520, "#1e88e5"), (130, 60, 340, 400, "#3b2a1a"),
                          (150, 120, 300, 380, "#f1c27d"), (220, 260, 50, 50, "#222222"), (330, 260, 50, 50, "#222222")]:
        img.select_ellipse(Gimp.ChannelOps.REPLACE, x, y, w, h)
        paint(img, l, c)
    p = src / name
    gimp_io.export_image(img, p, "png")
    img.delete()
    return p


def rgba(layer, x, y, w, h, scale=1.0):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), scale, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def dark_in_small(t, size, word):
    """4K の画像に、黄色の文字と縁取り t px を描き、幅 320 に縮めて、暗い画素を数える。"""
    W, H = 3840, 2160
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, W, H)
    paint(img, bg, "#C62828")
    rim = Gimp.Layer.new(img, "縁取り", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(rim, None, 0)
    tl = Gimp.TextLayer.new(img, word, Gimp.Font.get_by_name(FONT), size, Gimp.Unit.pixel())
    img.insert_layer(tl, None, 0)
    tl.set_color(Gegl.Color.new("#FFE600"))
    tl.set_offsets(200, 700)
    img.select_item(Gimp.ChannelOps.REPLACE, tl)
    Gimp.Selection.grow(img, t)
    paint(img, rim, "#111111")
    img.flatten()
    img.scale(320, 180)
    px = rgba(img.get_layers()[0], 0, 0, 320, 180)
    img.delete()
    return sum(1 for i in range(0, len(px), 4) if max(px[i:i + 3]) < 80)


if Gimp.Font.get_by_name(FONT) is None:
    skip(f"書体 {FONT} がありません")
face = person("face.png")
font = Gimp.Font.get_by_name(FONT)

print("失敗 1：縁取りを 8px に決め打ちした（4K で作って、幅 320 に縮めて見る）")
size = 420
naive, good = dark_in_small(T.NAIVE_OUTLINE, size, "GIMPで"), dark_in_small(T.outline_px(size), size, "GIMPで")
print(f"    8px：縮めると {T.view_px(T.NAIVE_OUTLINE, 3840):.2f}px・暗い画素 {naive} 個")
print(f"    文字の 10%（{T.outline_px(size)}px）：縮めると {T.view_px(T.outline_px(size), 3840):.2f}px・暗い画素 {good} 個")
check(naive * 3 < good, "8px の縁取りは、縮めるとほとんど消えた")

print("失敗 2：人物を「幅の 45%」で合わせた（縦長の写真 600×900）")
n = T.naive_person_box(600, 900, 3840, 2160)
b = T.person_box(600, 900, 3840, 2160)
print(f"    幅で合わせる：{n.w}×{n.h}・上が {n.h - 2160}px はみ出す")
print(f"    高さで合わせる：{b.w}×{b.h}・位置 ({b.x}, {b.y})")
check(n.h > 2160 and b.h <= 2160, "幅で合わせると頭が切れ、高さで合わせると収まった")

print("失敗 3：文字を 200px に決め打ちした（1280×720・1 行 13 文字）")
word = "サムネイルを自動で作る方法"
w200 = Gimp.text_get_extents_font(word, 200.0, font)[1]
box = T.text_box(1280, 720)
fit = T.fit_size([word], box, lambda s, z: Gimp.text_get_extents_font(s, float(z), font)[1])
wfit = Gimp.text_get_extents_font(word, float(fit), font)[1]
print(f"    200px：幅 {w200}px（左の枠は {box.w}px・画像の幅は 1280px）")
print(f"    収まる大きさ {fit}px：幅 {wfit}px＋縁取り {T.outline_px(fit)}px×2")
check(w200 > 1280 and wfit + 2 * T.outline_px(fit) <= box.w, "200px でははみ出し、探した大きさでは枠に収まった")

print("1回目：見るだけ")
before = sorted(p.name for p in dst.iterdir())
st, name, lines = run(person_file=face, line1="GIMPで", line2="サムネを作る")
for l in lines:
    print("   ", l)
check(st == OK and name == "" and sorted(p.name for p in dst.iterdir()) == before, "見るだけでは、何も書き出さなかった")

print("2回目：作って書き出す（4K・JPEG）")
st, name, lines = run(person_file=face, line1="GIMPで", line2="サムネを作る", mode="write")
for l in lines:
    print("   ", l)
out = dst / name
data = out.read_bytes()
img = load(out)
W, H = img.get_width(), img.get_height()
layer = img.get_layers()[0]
face_px = rgba(layer, b.x + b.w // 2, b.y + b.h * 2 // 5, 1, 1)
img.scale(384, 216)
small = rgba(img.get_layers()[0], 0, 0, 384, 216)
yellow = sum(1 for i in range(0, len(small), 4) if small[i] > 200 and small[i + 1] > 180 and small[i + 2] < 90)
print(f"    {name}：{W}×{H}・{len(data)} バイト・黄色の画素（1/10 に縮めて）{yellow} 個・顔の真ん中 {tuple(face_px[:3])}")
check(st == OK and (W, H) == (3840, 2160) and yellow > 200 and abs(face_px[0] - 0xf1) < 12, "4K の画像に、文字と人物が入った")
check(b"Exif" not in data[:65536] and b"GIMP" not in data[:65536], "書き出したファイルに、Exif も GIMP の名前も入れなかった")
img.delete()

print("3回目：同じ名前でもう 1 回")
st, name2, _ = run(person_file=face, line1="GIMPで", line2="サムネを作る", mode="write")
print(f"    {name} → {name2}・前のファイルは {len(data)} バイトのまま")
check(name2 == "サムネイル (2).jpg" and (dst / name).read_bytes() == data, "上書きせず、別の名前にした")

print("4回目：PNG で書き出す")
st, name3, lines = run(person_file=face, line1="GIMPで", line2="サムネを作る", mode="write", format="png", name="png版")
print("   ", lines[-1])
check(st == OK and name3 == "png版.png", "PNG でも書き出し、大きさの上限と比べた")

print("5回目：断る場面")
flat = person("flat.png", cut=False)
fake = src / "fake.png"
fake.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 100)
link = src / "link.png"
link.symlink_to(face)
cases = {
    "切り抜いていない写真": dict(person_file=flat),
    "中身が JPEG": dict(person_file=fake),
    "リンク": dict(person_file=link),
    "15 文字の行": dict(person_file=face, line1="あ" * 15),
    "色の書き方": dict(person_file=face, text_color="yellow"),
}
res = []
for label, props in cases.items():
    st, _n, lines = run(line1=props.pop("line1", "GIMPで"), mode="write", **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == ["png版.png", "サムネイル (2).jpg", "サムネイル.jpg"],
      "5 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    img = load(dst / "png版.png")
    img.scale(1280, 720)
    gimp_io.export_image(img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-thumbnail.png", "png")
    img.delete()
print("GPM-TEST-OK")
