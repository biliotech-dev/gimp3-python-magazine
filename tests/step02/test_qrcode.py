# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-7 QRコード）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, qr
from gpm_core.annotate import contrast

PROC = "plug-in-gpm-qrcode"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
F = FIXTURES / "step01"
PNG = OUT / "qr"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if k == "logo_file":
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None
    return r.index(0), r.index(1), r.index(2)


def canvas(color="#FFFFFF", w=1200, h=800):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "背景", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return img


def srgb(layer, x, y):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def save_region(img, x, y, w, h, name):
    """見えている状態の (x, y, w, h) を PNG に書き出す（読み取りの確認は、GIMP の外の check_qr_decode.py で行う）。"""
    d = img.duplicate()
    d.flatten()
    d.crop(w, h, x, y)
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


print("1回目：最初の値（M・8px・右下・余白 3%）で、白い 1200x800 に置く")
img = canvas()
base = img.get_layers()[0]
before = hashlib.sha256(pixels(base)).hexdigest()
st, group, version = run(img, text="https://example.com/")
check(st == OK, "実行が成功した")
layer = group.get_children()[0]
ok, x, y = layer.get_offsets()
print(f"    {qr.describe(qr.encode('https://example.com/', 'M'))}")
print(f"    レイヤー：{layer.get_name()}／{layer.get_width()}x{layer.get_height()}・位置 ({x}, {y})")
check(version == 2 and layer.get_width() == (25 + 8) * 8, "型番 2（25x25）。余白 4 モジュールずつを入れて 264px")
check((x, y) == (1200 - 264 - 24, 800 - 264 - 24), "右下の端から 24px（短い辺 800 の 3%）")
check(layer.get_name() == "QR：https://example.com/", "入れた文字が、レイヤーの名前で読める")
check(srgb(layer, 31, 31) == (255, 255, 255) and srgb(layer, 32, 32) == (0, 0, 0),
      "余白（4 モジュール = 32px）は白、そのすぐ内側から模様が始まる")
check(hashlib.sha256(pixels(base)).hexdigest() == before, "背景のレイヤーの画素は変わっていない")
save_region(img, x, y, 264, 264, "qr-default.png")
img.delete()

print("2回目：会社の色（うすい青）で作ろうとしたとき（失敗談1）")
made = {}
for dark in ("#88AACC", "#5B9BD5", "#1F4E79"):
    img = canvas()
    st, group, version = run(img, text="https://example.com/", dark_color=dark)
    ratio = contrast(qr.hex_rgb(dark), (255, 255, 255))
    print(f"    {dark}：コントラスト比 {ratio:.1f} → {'作った' if st == OK else '断った'}")
    made[dark] = st == OK
    if dark == "#1F4E79" and st == OK:
        l = group.get_children()[0]
        ok, x, y = l.get_offsets()
        save_region(img, x, y, l.get_width(), l.get_height(), "qr-1F4E79.png")
    img.delete()
check(made == {"#88AACC": False, "#5B9BD5": False, "#1F4E79": True}, "目安の 4.5 より小さい 2 色は断り、濃い青は作った")
img = canvas()
st, *_ = run(img, text="https://example.com/", dark_color="#FFFFFF", light_color="#000000")
check(st == ERR and len(img.get_layers()) == 1, "白い模様に黒い背景（明暗が逆）は断った")
img.delete()

print("3回目：余白を切って、暗い写真の上に置いたとき（失敗談2）")
img = canvas("#333333", 600, 600)
st, group, version = run(img, text="https://example.com/", position="center", margin=0)
l = group.get_children()[0]
ok, x, y = l.get_offsets()
save_region(img, x, y, 264, 264, "qr-with-quiet.png")
q = 4 * 8
l.resize(264 - 2 * q, 264 - 2 * q, -q, -q)          # まわりの白い余白を切り落とす
ok, x2, y2 = l.get_offsets()
print(f"    余白を切ったあと：{l.get_width()}x{l.get_height()}・位置 ({x2}, {y2})")
check(l.get_width() == 200, "余白を切ると、模様だけの 200px になる")
save_region(img, x2 - q, y2 - q, 264, 264, "qr-no-quiet-dark.png")
img.delete()

print("4回目：真ん中にロゴ（失敗談3）")
img = canvas()
st, group, version = run(img, text="https://example.com/", position="center")      # M のまま
l = group.get_children()[0]
ok, x, y = l.get_offsets()
k = 7                                                # 25x25 の真ん中の 7x7 モジュール（8%）を隠す
gimp_io.add_rect_layer(img, group, "手で置いたロゴの代わり", x + (4 + 9) * 8, y + (4 + 9) * 8, k * 8, k * 8, "#FFFFFF")
print(f"    M のまま、真ん中の {k}x{k} モジュール（模様 25x25 の {k * k * 100 / 625:.0f}%）を白い四角で隠した")
check(version == 2, "M のまま（型番 2）で作った")
save_region(img, x, y, 264, 264, "qr-M-hidden-7.png")
img.delete()
img = canvas()
st, group, version = run(img, text="https://example.com/", logo_file=F / "alpha.png", logo_size=20, position="center")
check(st == OK, "ロゴつきが成功した")
layers = {k.get_name(): k for k in group.get_children()}
code = qr.encode("https://example.com/", "H")
s, k = qr.logo_box(code, 20)
logo = layers["ロゴ"]
ok, lx, ly = logo.get_offsets()
qrl = layers["QR：https://example.com/"]
ok, x, y = qrl.get_offsets()
print(f"    {qr.describe(code)}／ロゴの下の四角：{k}x{k} モジュール（模様 {code.size}x{code.size} の {k * k * 100 / code.size ** 2:.0f}%）")
print(f"    ロゴ：{logo.get_width()}x{logo.get_height()}・位置 ({lx - x}, {ly - y})（QR の左上から）")
check(version == 3, "ロゴありは誤り訂正 H になり、型番が 2 から 3 に上がった")
check(logo.get_height() == (k - 2) * 8 and logo.get_width() < logo.get_height(),
      "ロゴは、四角の内側（まわり 1 モジュールを残す）に、縦横の比を保って収めた")
check(srgb(qrl, (4 + s) * 8 + 2, (4 + s) * 8 + 2) == (255, 255, 255), "ロゴの下の四角は、背景の色")
save_region(img, x, y, qrl.get_width(), qrl.get_height(), "qr-logo-20.png")
img.delete()
img = canvas()
st, *_ = run(img, text="https://example.com/", logo_file=F / "alpha.png", logo_size=25, position="center")
ok, x, y = [c for c in img.get_layers()[0].get_children() if c.get_name().startswith("QR")][0].get_offsets()
save_region(img, x, y, (29 + 8) * 8, (29 + 8) * 8, "qr-logo-25.png")
check(st == OK, "ロゴ 25%（上限）も作れた")
img.delete()
img = canvas()
st, *_ = run(img, text="https://example.com/", logo_file=F / "bomb.png", position="center")
check(st == ERR and len(img.get_layers()) == 1, "大きすぎるロゴの画像は断り、作りかけを残していない")
img.delete()

print("5回目：間違った指定")
img = canvas()
bad = {"javascript: で始まる文字": {"text": "javascript:alert(1)"},
       "向きを変える文字": {"text": "https://example.com/\u202egpj.exe"},
       "長すぎる文字": {"text": "x" * 272},
       "画像より大きい QR": {"text": "https://example.com/", "module_size": 40}}
for label, props in bad.items():
    st, *_ = run(img, **props)
    check(st == ERR, f"{label}は断った")
check(len(img.get_layers()) == 1, "断ったとき、作りかけのグループを残していない")
img.delete()

if os.environ.get("GPM_SAVE_IMAGES"):              # 読み取りの確認や記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
