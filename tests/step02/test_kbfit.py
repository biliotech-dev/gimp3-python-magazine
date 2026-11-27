# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-25 目標の容量に収めて書き出す）
import glob, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, kbfit

PROC = "plug-in-gpm-kbfit"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
DST = OUT / "kbfit_out"
DST.mkdir()
WORK = OUT / "kbfit_work"
WORK.mkdir()
PNG = OUT / "kbfit_png"
PNG.mkdir()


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
        return r.index(0), None, None, None, r.index(1)
    return r.index(0), list(r.index(1)), r.index(2), r.index(3), r.index(4)


def show(lines, n=2):
    for t in lines[:-n]:
        print("   ", t)


def photo(w=1200, h=750):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "写真", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    for op, props in (("gegl:plasma", {}), ("gegl:gaussian-blur", {"std-dev-x": 1.5, "std-dev-y": 1.5})):
        f = Gimp.DrawableFilter.new(l, op, "")
        for k, v in props.items():
            f.get_config().set_property(k, v)
        f.update()
        l.merge_filter(f)
    img.set_file(Gio.File.new_for_path(str(OUT / "work" / "photo.xcf")))
    return img


def sizer(img, fmt="jpeg"):
    def size_of(q):
        p = WORK / f"n{q:03d}.{fmt}"
        gimp_io.export_image(img, p, fmt, q)
        return p.stat().st_size
    return size_of


def crop2x(path, name):
    """書き出した画像の左上 200x120 を 2 倍にして、記事用に残す。"""
    im = load(path)
    im.crop(200, 120, 0, 0)
    im.scale(400, 240)
    gimp_io.export_image(im, PNG / name, "png")
    im.delete()


tmp_before = set(glob.glob(os.path.join(tempfile.gettempdir(), "gpm-kbfit-*")))
img = photo()

print("1回目：1200x750px の作り物の写真を、JPEG で 100KB 以下に（試し運転）")
st, lines, name, q, size = run(img, target_kb=100)
show(lines)
check(st == OK and size <= 100_000 and name == "", "100,000 バイト以下で、保存先には書いていない")
check(lines[-2] == kbfit.NOTE_UNIT and lines[-1] == kbfit.NOTE_LOOK, "最後に、KB の数え方と、目で見ることを書いた")
check(len(img.get_layers()) == 1, "元の画像は変えていない")
best = q

print("2回目（失敗1）：品質 100 から 5 ずつ下げて、最初に収まったところで止める")
nq, ntried = kbfit.search_naive(sizer(img), 100_000)
print("    試した品質とバイト：" + "・".join(f"{a}→{b:,}" for a, b in ntried))
print(f"    5 ずつ下げる：品質 {nq}（{len(ntried)} 回）／二分探索：品質 {best}（{len(lines[1].split('・'))} 回）"
      f"／1 ずつ下げると {100 - best + 1} 回")
check(nq < best, "5 ずつだと、収まるもっと高い品質を取りこぼす")

print("3回目（失敗2）：1KB＝1024 バイトで数えて、100KB に収める")
st, lines, name, q2, size2 = run(img, target_kb=100, kb_unit="1024")
show(lines)
print("    1KB＝1000 バイトで数えると：", kbfit.kb_text(size2))
check(st == OK and size2 <= 102_400, "1024 で数えれば 100KB 以下")
check(size2 > 100_000, "でも 100,000 バイトを超えている（1000 で数える出し先では、はみ出す）")

print("4回目：書き出す（1KB＝1000 バイト）。2 回書き出しても上書きしない")
st, lines, name, q3, size3 = run(img, target_kb=100, dry_run=False, output_folder=DST)
print("   ", lines[2])
check(st == OK and name == "photo-100KB.jpg" and (DST / name).stat().st_size == size3 <= 100_000, "photo-100KB.jpg に書いた")
st, lines, name2, q4, size4 = run(img, target_kb=100, dry_run=False, output_folder=DST)
check(st == OK and name2 == "photo-100KB (2).jpg", "2 回目は「 (2)」をつけ、前のファイルは残す")
meta = gimp_io.metadata_summary(load(DST / name))
check(not any(meta[k] for k in ("gps", "camera", "datetime", "owner_serial", "thumbnail", "xmp", "comment")),
      "書き出したファイルに、位置情報・カメラ・日時・サムネイル・XMP・コメントはない")

print("5回目（失敗3）：30KB に収める。品質をどこまでも下げると")
nq, ntried = kbfit.search_naive(sizer(img), 30_000)
print(f"    5 ずつ下げる（下限なし）：品質 {nq}・{ntried[-1][1]:,} バイト")
check(nq is not None and nq < 30, "下限がないと、品質 30 より下まで下げてしまう")
crop2x(WORK / f"n{nq:03d}.jpeg", "step02-kbfit-low.png")
st, lines, name, q5, size5 = run(img, target_kb=30)
show(lines)
check(st == OK and q5 == 0 and name == "", "下限の品質 50 でも収まらないので、何も書かない")
w = int(lines[2].split("幅を ")[1].split("px")[0])
small = img.duplicate()
small.scale(w, round(750 * w / 1200))
st, lines, name, q6, size6 = run(small, target_kb=30, dry_run=False, output_folder=DST)
print(f"    幅 {w}px に縮めた複製：", lines[0].split("：", 1)[1])
check(st == OK and q6 >= 50 and size6 <= 30_000, "目安の幅に縮めると、品質 50 以上で 30KB に収まった")
crop2x(DST / name, "step02-kbfit-small.png")
small.delete()

print("6回目：WebP でも探せる")
st, lines, name, q7, size7 = run(img, target_kb=20, format="webp")
print("   ", lines[0].split("：", 1)[1])
check(st == OK and size7 <= 20_000, "WebP で 20KB 以下")

print("7回目：断るもの")
before = digest_dir(DST)
st, *_, err = run(img, target_kb=100, dry_run=False)
check(st == ERR, f"書き出すフォルダがないと断った（{err}）")
link = OUT / "kbfit_link"
os.symlink(DST, link)
st, *_, err = run(img, target_kb=100, dry_run=False, output_folder=link)
check(st == ERR, f"リンクのフォルダは断った（{err}）")
hidden = photo(64, 64)
hidden.get_layers()[0].set_visible(False)
st, *_, err = run(hidden, target_kb=100)
check(st == ERR, f"見えているレイヤーがなければ断った（{err}）")
check(digest_dir(DST) == before, "断ったときは、ファイルを書いていない")
check(set(glob.glob(os.path.join(tempfile.gettempdir(), "gpm-kbfit-*"))) == tmp_before, "試しの書き出しの一時フォルダは残っていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
