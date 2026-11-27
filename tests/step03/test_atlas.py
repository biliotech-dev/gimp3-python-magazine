# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-57 スプライトシートと JSON）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, json, os, struct, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import atlas as A, gimp_io
PROC = "plug-in-gpm-atlas"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("atlas")
W0 = H0 = 64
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


def layer(img, name, color, *ellipses, rect=None, w=W0, h=H0):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    op = Gimp.ChannelOps.REPLACE
    if rect:
        img.select_rectangle(op, *rect)
        op = Gimp.ChannelOps.ADD
    for e in ellipses:
        img.select_ellipse(op, *e)
        op = Gimp.ChannelOps.ADD
    if rect or ellipses:
        Gimp.context_push()
        Gimp.context_set_foreground(Gegl.Color.new(color))
        l.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.context_pop()
    Gimp.Selection.none(img)
    return l


def pixels(img, x=0, y=0, w=None, h=None):
    lay = img.get_layers()[0]
    w, h = w or img.get_width(), h or img.get_height()
    return bytes(lay.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def artwork():
    """64×64 のキャンバスに、歩く 4 枚（体は同じ所、手の位置だけちがう）と、コイン。上から順に。"""
    img = Gimp.Image.new(W0, H0, Gimp.ImageBaseType.RGB)
    layer(img, "コイン", "#e9c46a", (24, 24, 16, 16))
    for i, hx in reversed(list(enumerate((6, 14, 44, 50), 1))):
        layer(img, f"歩く{i}", "#e76f51", (20, 20, 24, 36), (hx, 30, 10, 10))
    return img


def two_squares():
    img = Gimp.Image.new(32, 32, Gimp.ImageBaseType.RGB)
    layer(img, "青", "#0000ff", rect=(0, 0, 32, 32), w=32, h=32)
    layer(img, "赤", "#ff0000", rect=(0, 0, 32, 32), w=32, h=32)
    return img


def bleed(padding):
    """赤と青を、余白 padding で並べて書き出し、半分に縮めたときの、赤の右のふちの青の量。"""
    sq = two_squares()
    st, name, lines = run(sq, mode="write", padding=padding, name=f"にじみ{padding}")
    sq.delete()
    data = json.loads((dst / name.replace(".png", ".json")).read_text(encoding="utf-8"))
    r = data["frames"]["赤"]["frame"]
    im = load(dst / name)
    gimp_io.scale_to(im, im.get_width() // 2, im.get_height() // 2)
    x, y = (r["x"] + r["w"]) // 2 - 1, (r["y"] + r["h"] // 2) // 2
    px = pixels(im, x, y, 1, 1)
    im.delete()
    return r, px


art = artwork()
before = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, FMT, Gegl.AbyssPolicy.NONE))).hexdigest()
n0 = len(art.get_layers())

print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "Exif・XMP・IPTC・サムネイル・コメントを、5 つとも「書き出す」に決めた")

print("失敗 1：赤と青を余白 0px で詰めて並べ、半分に縮めて見た")
r0, px0 = bleed(0)
print(f"    余白 0px：赤 ({r0['x']}, {r0['y']}) {r0['w']}×{r0['h']}・縮めた赤の右のふちの画素 {tuple(px0)}")
check(px0[2] > 40, "赤のふちに、となりの青がにじんだ")

print("失敗 2：歩く 1〜4 を切り落とし、切り落とした位置を書かない JSON にした")
sprites = []
for name, lay in gimp_io.walk_layers(art, "top"):
    d = gimp_io.layer_to_image(art, lay, "canvas")
    sprites.append(A.Sprite(name, W0, H0, *A.trim_box(pixels(d)[3::4], W0, H0, True)))
    d.delete()
places, aw, ah = A.pack(sprites, 2, 4096)
naive = json.loads(A.naive_json(places))
print("    " + "・".join(f"{s.name} の切り落とした左上 ({s.tx}, {s.ty})" for s in sprites[:4]))
body = [20 - s.tx for s in sprites[:4]]          # 体の左のふち（キャンバスでは x＝20）
print(f"    JSON の四角だけで (0, 0) に置くと、体の左のふち x＝{' / '.join(map(str, body))}")
check(len(set(body)) > 1 and "spriteSourceSize" not in naive["frames"]["歩く1"], "コマごとに体の位置がずれる（アニメが左右にゆれる）")

print("失敗 3：JSON を文字のつなぎ合わせで書いた（レイヤーの名前に「\"」）")
quoted = artwork()
quoted.get_layers()[0].set_name('歩く"右"1')
qs = []
for name, lay in gimp_io.walk_layers(quoted, "top"):
    d = gimp_io.layer_to_image(quoted, lay, "canvas")
    qs.append(A.Sprite(name, W0, H0, *A.trim_box(pixels(d)[3::4], W0, H0, True)))
    d.delete()
text = A.naive_concat(A.pack(qs, 2, 4096)[0])
print("    " + text[:60] + "…")
try:
    json.loads(text)
    broke = ""
except ValueError as e:
    broke = str(e)
print(f"    json.loads：{broke}")
check(broke != "", "名前の「\"」で JSON が壊れ、読めなくなった")

print("1回目：見るだけ（余白 2px・透明な所を切り落とす・4096px まで）")
st, name, lines = run(art)
for l in lines:
    print("   ", l)
check(st == OK and name == "" and not any(p.suffix == ".json" and p.stem == "スプライト" for p in dst.iterdir()), "見るだけでは、何も書き出さなかった")

print("2回目：作って書き出す")
st, name, lines = run(art, mode="write")
for l in lines[-3:]:
    print("   ", l)
data = json.loads((dst / "スプライト.json").read_text(encoding="utf-8"))
print(f"    meta：image {data['meta']['image']}・size {data['meta']['size']}")
check(st == OK and name == "スプライト.png" and data["meta"]["image"] == name and A.validate(data)["frames"] == 5,
      "PNG と JSON を書き、JSON の image は PNG の名前")
f1 = data["frames"]["歩く1"]
print(f"    歩く1：frame {f1['frame']}・spriteSourceSize {f1['spriteSourceSize']}・sourceSize {f1['sourceSize']}")
check(all(v["sourceSize"] == {"w": 64, "h": 64} for v in data["frames"].values()), "spriteSourceSize と sourceSize を書いた")
atl = load(dst / name)
AW, AH = atl.get_width(), atl.get_height()
apx = pixels(atl)
atl.delete()
same = 0
for nm, lay in gimp_io.walk_layers(art, "top"):
    d = gimp_io.layer_to_image(art, lay, "canvas")
    ss = data["frames"][nm]["spriteSourceSize"]
    want = pixels(d, ss["x"], ss["y"], ss["w"], ss["h"])
    d.delete()
    fr = data["frames"][nm]["frame"]
    got = b"".join(apx[((fr["y"] + y) * AW + fr["x"]) * 4:((fr["y"] + y) * AW + fr["x"] + fr["w"]) * 4] for y in range(fr["h"]))
    same += got == want
print(f"    アトラス {AW}×{AH}・元のレイヤーと画素が同じスプライト {same} / 5")
check(same == 5, "5 枚とも、アトラスの中の画素が元のレイヤーと同じ")
lefts = []
for i in range(1, 5):                            # 元のキャンバスの y＝50 の行（体だけ）を、アトラスから読んで戻す
    fr, ss = data["frames"][f"歩く{i}"]["frame"], data["frames"][f"歩く{i}"]["spriteSourceSize"]
    ay = fr["y"] + 50 - ss["y"]
    row = apx[(ay * AW + fr["x"]) * 4 + 3:(ay * AW + fr["x"] + fr["w"]) * 4:4]
    lefts.append(next(k for k, a in enumerate(row) if a) + ss["x"])
print(f"    spriteSourceSize で元の位置に戻したときの、y＝50 の体の左のふち x＝{' / '.join(map(str, lefts))}")
check(len(set(lefts)) == 1, "元の位置に戻すと、4 コマとも体の位置がそろう")
boxes = [(v["frame"]["x"], v["frame"]["y"], v["frame"]["x"] + v["frame"]["w"], v["frame"]["y"] + v["frame"]["h"]) for v in data["frames"].values()]
gap = min(min(abs(a[0] - b[2]) if a[1] < b[3] and b[1] < a[3] else 99, abs(b[0] - a[2]) if a[1] < b[3] and b[1] < a[3] else 99,
              abs(a[1] - b[3]) if a[0] < b[2] and b[0] < a[2] else 99, abs(b[1] - a[3]) if a[0] < b[2] and b[0] < a[2] else 99)
          for i, a in enumerate(boxes) for b in boxes[i + 1:])
edge = min(min(a[0], a[1], AW - a[2], AH - a[3]) for a in boxes)
print(f"    スプライトのあいだ {gap}px 以上・ふちまで {edge}px 以上")
check(gap >= 2 and edge >= 2, "あいだとまわりに 2px 以上の透明な余白がある")
r2, px2 = bleed(2)
print(f"    余白 2px：縮めた赤の右のふちの画素 {tuple(px2)}")
check(px2[2] < 10, "余白 2px なら、縮めても赤のふちに青がまざらない")
raw = (dst / name).read_bytes()
kinds, i = [], 8
while i < len(raw):
    n, t = struct.unpack(">I4s", raw[i:i + 8])
    kinds.append(t.decode())
    i += 12 + n
print(f"    PNG の中の種類：{' '.join(sorted(set(kinds)))}")
check(not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"}, "環境設定が「書き出す」でも、PNG に Exif・XMP・文字の情報は入っていない")
v2 = hashlib.sha256(bytes(Gimp.Layer.new_from_visible(art, art, "x").get_buffer().get(
    Gegl.Rectangle.new(0, 0, W0, H0), 1.0, FMT, Gegl.AbyssPolicy.NONE))).hexdigest()
check(v2 == before and len(art.get_layers()) == n0, "開いている画像は変えていない")

print("3回目：切り落とさない・2 の累乗（見るだけ）")
st, _n, l3 = run(art, trim=False, power_of_two=True)
print("    " + l3[0])
size = l3[0].split("アトラス ")[1].split("px")[0]
w3, h3 = map(int, size.split("×"))
check(st == OK and w3 & (w3 - 1) == 0 and h3 & (h3 - 1) == 0 and all("64×64・元 64×64 の (0, 0) から" in l for l in l3[1:]),
      "縦横が 2 の累乗になり、5 枚とも 64×64 のまま並んだ")

print("4回目：同じ名前でもう 1 回")
st, name4, l4 = run(art, mode="write")
d4 = json.loads((dst / "スプライト (2).json").read_text(encoding="utf-8"))
print(f"    {name} → {name4}・JSON の image：{d4['meta']['image']}")
check(name4 == "スプライト (2).png" and d4["meta"]["image"] == name4, "上書きせず、JSON も新しい PNG を指した")

print("5回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
same_name = artwork()
same_name.get_layers()[2].set_name("歩く1")
print(f"    3 枚目のレイヤーの名前を「歩く1」にすると、GIMP がつけた名前：{same_name.get_layers()[2].get_name()}")
same_name.get_layers()[2].set_name("歩く\u202e3")
empty = artwork()
layer(empty, "からっぽ", "#000000")
wide = Gimp.Image.new(2100, 40, Gimp.ImageBaseType.RGB)
layer(wide, "長い帯", "#264653", rect=(0, 0, 2100, 40), w=2100, h=40)
res = []
for label, im, kw in (("見えない文字の入った名前", same_name, {}), ("からっぽのレイヤー", empty, {}),
                      ("2048px に入らない絵", wide, dict(max_size="2048")), ("余白 2px で 2048px に入らない枚数", None, None)):
    if im is None:
        many = Gimp.Image.new(1000, 1000, Gimp.ImageBaseType.RGB)
        for k in range(5):
            layer(many, f"大{k}", "#2a9d8f", rect=(0, 0, 1000, 1000), w=1000, h=1000)
        im, kw = many, dict(max_size="2048")
    st, _n, l5 = run(im, mode="write", **kw)
    print(f"    {label}： {l5[0]}")
    res.append(st != OK)
    im.delete()
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing, "4 つとも断り、何も書き出さなかった")

print("6回目：名前に「\"」のあるレイヤーを書き出す")
st, name7, l7 = run(quoted, mode="write", name="引用符")
d7 = json.loads((dst / "引用符.json").read_text(encoding="utf-8"))
print(f"    JSON のスプライトの名前：{' / '.join(d7['frames'])}")
check(st == OK and '歩く"右"1' in d7["frames"] and A.validate(d7)["frames"] == 5, "json.dumps で書いたので、「\"」のある名前も読み返せた")
quoted.delete()

print("7回目：名前に「../」を入れる")
st, name6, _ = run(art, mode="write", name="../外")
print(f"    ../外 → {name6}")
check(st == OK and (dst / name6).is_file() and not (dst.parent / "外.png").exists(), "保存先のフォルダの外には書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    p = load(dst / "スプライト.png")
    gimp_io.flatten_onto(p, "#d9d9d9")
    gimp_io.scale_to(p, p.get_width() * 4, p.get_height() * 4)
    gimp_io.export_image(p, save / "step03-atlas.png", "png")
    p.delete()
art.delete()
print("GPM-TEST-OK")
