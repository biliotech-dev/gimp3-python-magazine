# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-10 おしゃれスクショ）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, shotframe

PROC = "plug-in-gpm-shotframe"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "shotframe"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), r.index(1), None


def flat(res):
    d = res.duplicate()
    d.flatten()
    return d


def srgb(img, x, y):
    layer = img.get_layers()[0]
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def near(a, b, tol=3):
    return all(abs(int(p) - int(q)) <= tol for p, q in zip(a, b))


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def save(res, name):
    d = flat(res)
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


app, _ = gimp_io.open_checked(FIXTURES / "step02" / "shot" / "app.png")
before = (digest(app), app.get_width(), app.get_height(), len(app.get_layers()))

print("1回目：最初の値のまま（3 つの丸・明るい帯・余白 64・角 12・影 24）")
st, res, err = run(app)
check(st == OK, "成功した")
p = shotframe.make_plan(640, 400)
print("   ", shotframe.describe(p, "dots"))
check((res.get_width(), res.get_height()) == (p.width, p.height) == (768, 556), "できあがりは 768x556")
names = [l.get_name() for l in res.get_layers()]
print("    レイヤー：", names)
check(names == ["スクショ", "窓の枠（明るい）", "影", "背景"], "背景・影・枠・スクショは別々のレイヤー")
check(res.get_layers()[0].get_mask() is not None, "スクショの下の角は、マスクで丸めた（画素は消していない）")
f = flat(res)
c = {"左上": srgb(f, 0, 0), "右下": srgb(f, p.width - 1, p.height - 1),
     "帯": srgb(f, p.x + p.win_w // 2, p.y + p.bar // 2),
     "赤い丸": srgb(f, p.dots[0][0] + p.dots[0][2] // 2, p.dots[0][1] + p.dots[0][2] // 2),
     "窓の左上の角": srgb(f, p.x, p.y), "窓の左下の角": srgb(f, p.x, p.y + p.win_h - 1),
     "スクショの中": srgb(f, p.x + 300, p.y + p.bar + 200), "元の(300,200)": srgb(app, 300, 200),
     "窓のすぐ下": srgb(f, p.x + p.win_w // 2, p.y + p.win_h + 4)}
for k, v in c.items():
    print(f"    {k}：{v}")
check(near(c["左上"], rgb("#6EA8FE")) and near(c["右下"], rgb("#B197FC")), "背景は左上から右下へのグラデーション")
check(near(c["帯"], rgb("#F3F3F3"), 1), "上の帯は明るい灰色")
check(near(c["赤い丸"], rgb("#FF5F57"), 6), "丸は赤から並んだ")
check(sum(c["窓の左上の角"]) < sum(c["帯"]) - 60, "窓の左上の角は丸めてあり、帯の色ではない")
check(not near(c["窓の左下の角"], (236, 238, 241), 10), "窓の左下の角も丸めてあり、スクショの左の欄の色ではない")
check(c["スクショの中"] == c["元の(300,200)"], "スクショの中は、元の画素のまま")
f.delete()
save(res, "step02-shotframe-after.png")

print("2回目：影なしと比べる")
st, res0, err = run(app, shadow=0)
f0, f1 = flat(res0), flat(res)
y = p.y + p.win_h + 4
check([l.get_name() for l in res0.get_layers()] == ["スクショ", "窓の枠（明るい）", "背景"], "影なしでは、影のレイヤーを作らない")
p0 = shotframe.make_plan(640, 400, shadow=0)
a, b = srgb(f1, p.x + p.win_w // 2, y), srgb(f0, p0.x + p0.win_w // 2, p0.y + p0.win_h + 4)
print(f"    窓のすぐ下：影あり {a}／影なし {b}")
check(sum(b) - sum(a) > 30, "影ありは、窓のすぐ下が暗い")
far = srgb(f1, 4, p.height // 2)
check(sum(far) > sum(a), "影は窓のまわりだけ（遠くの背景は暗くない）")
f0.delete(); f1.delete()

print("3回目：比率（足して合わせる。切り取らない）")
for ratio, (rw, rh) in [("1:1", (1, 1)), ("4:5", (4, 5)), ("16:9", (16, 9))]:
    st, r, err = run(app, ratio=ratio)
    W, H = r.get_width(), r.get_height()
    print(f"    {ratio}：{W}x{H}")
    check(st == OK and abs(W * rh - H * rw) < max(rw, rh) and W >= 768 and H >= 556, f"{ratio} は {W}x{H}（余白を足した）")
    if ratio == "1:1":
        save(r, "step02-shotframe-square.png")

print("4回目：枠なし・暗い帯・単色の背景")
st, r, err = run(app, frame="none", color1="#222831", color2="#222831")
check([l.get_name() for l in r.get_layers()] == ["スクショ", "影", "背景"], "枠なしでは、枠のレイヤーを作らない")
pn = shotframe.make_plan(640, 400, frame="none")
fr = flat(r)
check(srgb(fr, 0, 0) == srgb(fr, r.get_width() - 1, r.get_height() - 1) == (34, 40, 49), "同じ 2 色なら単色")
check(srgb(fr, pn.x + 300, pn.y + 200) == srgb(app, 300, 200), "帯がないので、スクショは窓の一番上から")
fr.delete()
st, r, err = run(app, theme="dark")
fd = flat(r)
check(near(srgb(fd, p.x + p.win_w // 2, p.y + p.bar // 2), rgb("#2B2B2B"), 1), "暗い帯は #2B2B2B")
fd.delete()

print("5回目：位置情報つきの写真で（メタデータを持ちこまない）")
photo, _ = gimp_io.open_checked(FIXTURES / "step01" / "photo_gps.jpg")
check(gimp_io.metadata_summary(photo)["gps"], "元の写真には位置情報がある")
st, r, err = run(photo, padding=16)
md = gimp_io.metadata_summary(r)
print("    できた画像のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check(st == OK and not any(md[k] for k in ("gps", "camera", "datetime", "owner_serial", "thumbnail", "xmp", "comment")),
      "できた画像には、位置情報・カメラ・撮影日時がない（残るのは、GIMP が新しい画像につける大きさなどの欄だけ）")

print("6回目：断るもの")
for label, props in [("色の名前", {"color1": "red"}), ("短い色", {"color2": "#12345"}),
                     ("式のような色", {"color1": "=1+1"})]:
    st, r, err = run(app, **props)
    check(st == ERR, f"{label}は断った（{err}）")
big = Gimp.Image.new(8001, 10, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "x", 8001, 10, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
st, r, err = run(big)
check(st == ERR, f"幅 8001px のスクショは断った（{err}）")
hidden = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
hl = Gimp.Layer.new(hidden, "x", 100, 100, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
hidden.insert_layer(hl, None, 0)
hl.set_visible(False)
n_images = len(Gimp.get_images())
st, r, err = run(hidden)
check(st == ERR and len(Gimp.get_images()) == n_images, "見えているレイヤーがない画像は断り、作りかけの画像を残していない")
check((digest(app), app.get_width(), app.get_height(), len(app.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
