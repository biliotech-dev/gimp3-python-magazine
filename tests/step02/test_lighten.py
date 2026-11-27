# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-16 比較明合成）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, lighten

PROC = "plug-in-gpm-lighten"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "lighten"
PNG.mkdir()
LF = FIXTURES / "step02" / "lighten"


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 6)], None


def pixels(img):
    l = img.get_layers()[0]
    return bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0, "R'G'B' u8",
                                    Gegl.AbyssPolicy.NONE))


def digest(img):
    return hashlib.sha256(pixels(img)).hexdigest()


def px(img, x, y):
    l = img.get_layers()[0]
    return tuple(l.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def pieces(img, h=180):
    """空の部分（上から h 行）で、明るい画素（R・G・B が全部 200 以上）がつながったかたまりの数。"""
    b, w = pixels(img), img.get_width()
    on = {(x, y) for y in range(h) for x in range(w) if min(b[(y * w + x) * 3:(y * w + x) * 3 + 3]) >= 200}
    n = 0
    while on:
        n += 1
        todo = [on.pop()]
        while todo:
            x, y = todo.pop()
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in on:
                    on.remove(q)
                    todo.append(q)
    return n


def big(img, name):
    """記事の画像（2 倍に広げる。ぼかさない）。"""
    d = img.duplicate()
    Gimp.context_push()
    try:
        Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
        d.scale(img.get_width() * 2, img.get_height() * 2)
    finally:
        Gimp.context_pop()
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def show(lines):
    for t in lines:
        print("   ", t)


src, _ = fresh_dirs("lighten", [f"step02/lighten/stars/{n}" for n in
                                [f"f{i:02d}.png" for i in range(1, 11)] + ["portrait.png", "small.png", "memo.txt"]])
before = digest_dir(src)
exp_all, _ = gimp_io.open_checked(LF / "expected_all.png")
exp_clean, _ = gimp_io.open_checked(LF / "expected_clean.png")

print("1回目：試し運転（最初の値。調べるだけ）")
n_images = len(Gimp.get_images())
st, (res, used, lines, outs, skipped), err = run(input_folder=src)
show(lines)
check(st == OK and res is None and len(Gimp.get_images()) == n_images, "試し運転では、画像を作らない")
check(used == 10 and sorted(skipped) == ["memo.txt", "portrait.png", "small.png"], "10 枚を重ねる。3 つは理由をつけて飛ばした")
check(list(outs) == ["f06.png"], "f06.png が、ほかより明るいと知らせた")

print("2回目：そのまま合成する（f06.png も重ねる）")
st, (res, used, lines, outs, skipped), err = run(input_folder=src, dry_run=False)
show(lines[:2])
print(f"    空の画素（10, 150）：{px(res, 10, 150)}／f06.png の空：(60, 62, 74)")
check(digest(res) == digest(exp_all), "Pillow で計算した「明るいほう」（10 枚）と、画素がぴったり同じ")
check(px(res, 10, 150) == (60, 62, 74), "明るい 1 枚の空が、そのまま全体に残った（空が明るくなった）")
check(res.get_layers()[0].get_name() == "比較明合成（10 枚）" and len(res.get_layers()) == 1, "1 枚のレイヤーにまとまった")
md = gimp_io.metadata_summary(res)
check(not md["gps"], "1 枚め（f01.png）の位置情報は、できた画像についていない")
big(res, "step02-lighten-all.png")
res.delete()

print("3回目：明るすぎる写真を外して合成する")
st, (res, used, lines, outs, skipped), err = run(input_folder=src, dry_run=False, skip_bright=True)
show(lines[:2])
print(f"    空の画素（10, 150）：{px(res, 10, 150)}")
check(used == 9 and digest(res) == digest(exp_clean), "9 枚で、Pillow の計算（f06.png を除く）とぴったり同じ")
check(px(res, 10, 150) == (8, 10, 24) and px(res, 242, 201) == (200, 170, 60), "空は暗いまま。窓の明かりも残った")
clean = digest(res)
big(res, "step02-lighten-clean.png")
res.delete()

print("4回目：重ねる順番を変えても、結果は同じ")
rev = OUT / "lighten_rev"
rev.mkdir()
for i in range(1, 11):
    shutil.copy2(src / f"f{i:02d}.png", rev / f"z{11 - i:02d}.png")      # 名前の順が逆になる
st, (res, used, lines, outs, skipped), err = run(input_folder=rev, dry_run=False, skip_bright=True)
check(digest(res) == clean and list(outs) == ["z05.png"], "名前の順を逆にしても、画素はぴったり同じ（明るい写真は z05.png）")
res.delete()

print("5回目：星の線が点線になる（1 枚ごとの動きが大きい）")
st, (dot, used, lines, outs, skipped), err = run(input_folder=src, dry_run=False, skip_bright=True)
sm_dir, _ = fresh_dirs("lighten_smooth", [f"step02/lighten/smooth/s{i:02d}.png" for i in range(1, 11)])
st, (smooth, used2, lines2, outs2, skipped2), err = run(input_folder=sm_dir, dry_run=False)
a, b = pieces(dot), pieces(smooth)
print(f"    星の光のかたまりの数（空の部分）：1 枚ごとに 2.5 度動く星 {a}／0.5 度動く星 {b}")
check(a > 3 * b, "動きが大きいと、星の線がとぎれとぎれ（点線）になる。動きが小さいと、つながった線になる")
big(smooth, "step02-lighten-smooth.png")
dot.delete()
smooth.delete()

print("6回目：JPEG でも重ねられる")
jd, _ = fresh_dirs("lighten_jpg", [f"step02/lighten/jpg/j{i:02d}.jpg" for i in range(1, 4)])
st, (res, used, lines, outs, skipped), err = run(input_folder=jd, dry_run=False)
show(lines[:1])
check(st == OK and used == 3, "JPEG 3 枚を重ねた")
res.delete()

print("7回目：断るもの")
st, r, err = run(dry_run=False)
check(st == ERR, f"フォルダを選ばないと断った（{err}）")
one, _ = fresh_dirs("lighten_one", ["step02/lighten/stars/f01.png", "step02/lighten/stars/portrait.png",
                                    "step02/lighten/stars/memo.txt"])
st, r, err = run(input_folder=one, dry_run=False)
check(st == ERR, f"重ねられる写真が 1 枚なら断った（{err}）")
link = OUT / "lighten_link"
link.symlink_to(src)
st, r, err = run(input_folder=link, dry_run=False)
check(st == ERR, f"リンクのフォルダは読まない（{err}）")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(digest_dir(src) == before and sorted(p.name for p in src.iterdir()) == sorted(before),
      "元のファイルは変わらず、フォルダに何も書いていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
