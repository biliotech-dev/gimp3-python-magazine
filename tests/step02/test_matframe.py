# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-15 額装プレビュー）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, matframe

PROC = "plug-in-gpm-matframe"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "matframe"
PNG.mkdir()
MAT, FRAME = (245, 243, 238), (43, 43, 43)
RED = (230, 20, 20)


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 5)], None


def flat(img):
    d = img.duplicate()
    d.flatten()
    return d


def px(img, x, y):
    l = img.get_layers()[0]
    return tuple(l.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def near(a, b, d=3):
    return max(abs(i - j) for i, j in zip(a, b)) <= d


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def small(img, name, width=1000):
    """記事の画像（縮めて保存）。"""
    d = flat(img)
    if d.get_width() > width:
        d.scale(width, round(img.get_height() * width / img.get_width()))
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def show(lines):
    for t in lines:
        print("   ", t)


photo, _ = gimp_io.open_checked(FIXTURES / "step02" / "matframe" / "photo.png")
pano, _ = gimp_io.open_checked(FIXTURES / "step02" / "matframe" / "pano.png")
tiny, _ = gimp_io.open_checked(FIXTURES / "step02" / "matframe" / "small.png")
before = (digest(photo), photo.get_width(), photo.get_height(), len(photo.get_layers()))
small(photo, "step02-matframe-photo.png", 600)

print("1回目：最初の値のまま（四つ切・向きは写真に合わせる・マット 40mm・重ねる幅 3mm）")
st, (res, lines, notes, saved), err = run(photo)
show(lines)
p = matframe.make_plan(3600, 2700)
e = matframe.edges_px(p, 1600)
print("    見本の大きさ：", (res.get_width(), res.get_height()), "／窓（左, 上, 右, 下）：", e["win"])
print("    レイヤー：", [l.get_name() for l in res.get_layers()])
check(st == OK and (res.get_width(), res.get_height()) == e["size"] == (1600, 1363), "長い辺 1600px の見本ができた")
check(p.landscape and round(p.print_w, 1) == 231.0 and round(p.print_h, 2) == 174.75,
      "横長の写真なので額も横。写真は 231.0x174.8mm で印刷する（窓より 3mm ずつ大きい）")
check(list(notes) == [] and saved == [], "知らせはない。保存先を選んでいないので、書き出さない")
f = flat(res)
cx, cy = (e["win"][0] + e["win"][2]) // 2, (e["win"][1] + e["win"][3]) // 2
inside = px(f, e["win"][0], cy)
print(f"    窓のいちばん左の画素：{inside}／マット：{px(f, e['mat'][0] + 10, cy)}／額：{px(f, 5, 5)}")
check(near(px(f, e["mat"][0] + 10, cy), MAT) and near(px(f, 5, 5), FRAME), "マットと額が、選んだ色で塗られている")
check(px(f, e["win"][0] - 1, cy) == (255, 255, 255), "窓のふちに、切り口の白い線がある")
check(not near(inside, RED, 40), "写真のふちの赤い線（40px）は、マットの下に隠れた")
f.delete()
check((digest(photo), photo.get_width(), photo.get_height(), len(photo.get_layers())) == before, "元の画像は変わっていない")
small(res, "step02-matframe-default.png")
res.delete()

print("2回目：重ねる幅を 0mm にする（窓を写真と同じ大きさにする）")
st, (res, lines, notes, saved), err = run(photo, overlap=0.0)
show(lines)
e0 = matframe.edges_px(matframe.make_plan(3600, 2700, overlap=0.0), 1600)
f = flat(res)
edge = px(f, e0["win"][0], (e0["win"][1] + e0["win"][3]) // 2)
print(f"    窓のいちばん左の画素：{edge}")
check(near(edge, RED, 40), "写真のふちの赤い線が、窓のきわに見えている（少しずれると、写真の外がのぞく）")
check(any("0mm" in t for t in notes), "重ねる幅が 0mm だと知らせた")
f.delete()
res.delete()

print("3回目：横長のパノラマ（3:1）を四つ切に入れる")
st, (res, lines, notes, saved), err = run(pano)
show(lines)
q = matframe.make_plan(2400, 800)
check(any("上下のマットが広く" in t for t in notes), "上下のマットが左右の 2 倍より広くなると知らせた")
small(res, "step02-matframe-pano.png")
res.delete()
st, (res, lines, notes, saved), err = run(pano, frame="custom", frame_width=500.0, frame_height=250.0)
show(lines[:1])
check(not any("マットが広く" in t for t in notes), "マットの外寸を 500x250mm（mm で入れる）にすると、マットの片寄りの知らせは消えた")
res.delete()

print("4回目：「四つ切」でも、写真と画用紙では大きさが違う")
for key, w, h in (("4giri", 0.0, 0.0), ("custom", 382.0, 542.0)):
    st, (res, lines, notes, saved), err = run(photo, frame=key, frame_width=w, frame_height=h)
    show(lines[:2])
    res.delete()
a = matframe.make_plan(3600, 2700, "4giri")
b = matframe.make_plan(3600, 2700, "custom", custom_w=382.0, custom_h=542.0)
check((a.frame_w, a.frame_h) == (305.0, 254.0) and (b.frame_w, b.frame_h) == (542.0, 382.0),
      "写真の四つ切は 254x305mm。画用紙の四つ切（382x542mm）は mm で入れる")

print("5回目：小さな写真（800x600）を四つ切に入れる")
st, (res, lines, notes, saved), err = run(tiny)
show(lines[1:])
check(any("88dpi" in t for t in notes), "88dpi で、目安の 300dpi より粗いと知らせた")
res.delete()

print("6回目：下のマットを広くする（上の 1.2 倍）")
st, (res, lines, notes, saved), err = run(photo, bottom=True)
show(lines[:1])
w = matframe.make_plan(3600, 2700, bottom=True)
top, bottom, left, right = w.mats
check(abs(bottom - 1.2 * top) < 1e-9 and abs(top - 40.0) < 1e-9, f"上 {top:.1f}mm・下 {bottom:.1f}mm（下は上の 1.2 倍）")
eb = matframe.edges_px(w, 1600)
t_px, b_px = eb["win"][1] - eb["mat"][1], eb["mat"][3] - eb["win"][3]
l_px, r_px = eb["win"][0] - eb["mat"][0], eb["mat"][2] - eb["win"][2]
mat_w, mat_h = eb["mat"][2] - eb["mat"][0], eb["mat"][3] - eb["mat"][1]
print(f"    見本の px：上 {t_px}・下 {b_px}・左 {l_px}・右 {r_px}（マット {mat_w}x{mat_h}）")
check(l_px + (eb["win"][2] - eb["win"][0]) + r_px == mat_w and t_px + (eb["win"][3] - eb["win"][1]) + b_px == mat_h,
      "マットの幅と窓を px で足すと、マットの外寸の px とぴったり同じ")
small(res, "step02-matframe-bottom.png")
res.delete()

print("7回目：フォルダに書き出す（メタデータなし・上書きしない）")
check(gimp_io.metadata_summary(photo)["gps"], "元の画像には位置情報がある")
out = OUT / "matframe_out"
out.mkdir()
st, r, err = run(photo, output_folder=out)
r[0].delete()
st, r2, err = run(photo, output_folder=out)
r2[0].delete()
print("    書き出し：", list(r[3]), list(r2[3]))
check(list(r[3]) == ["photo-frame.png"] and list(r2[3]) == ["photo-frame (2).png"], "2 回目は「 (2)」をつけた（上書きしない）")
s1, _ = gimp_io.open_checked(out / "photo-frame.png")
md = gimp_io.metadata_summary(s1)
print("    書き出した PNG のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check((s1.get_width(), s1.get_height()) == (1600, 1363) and not md["gps"], "1600x1363。位置情報は入っていない")
s1.delete()
link = OUT / "matframe_link"
link.symlink_to(out)
st, r, err = run(photo, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")

print("8回目：断るもの")
n_images = len(Gimp.get_images())
st, r, err = run(photo, frame="6giri", mat=120.0)
check(st == ERR, f"窓が開けられないほど広いマットは断った（{err}）")
st, r, err = run(photo, frame="custom")
check(st == ERR, f"mm で入れるのに、大きさが 0 なら断った（{err}）")
st, r, err = run(photo, mat_color="white")
check(st == ERR, f"色の名前は断った（{err}）")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(sorted(x.name for x in out.iterdir()) == ["photo-frame (2).png", "photo-frame.png"], "断ったときは、何も書いていない")
check((digest(photo), photo.get_width(), photo.get_height(), len(photo.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
