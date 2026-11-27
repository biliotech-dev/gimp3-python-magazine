# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-11 フリマ出品画像セット）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import flea, gimp_io

PROC = "plug-in-gpm-flea"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "flea"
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
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 6)], None


def srgb(img, x, y):
    layer = img.get_layers()[0]
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))[:3]


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def save(img, name):
    gimp_io.export_image(img, PNG / name, "png")


box, _ = gimp_io.open_checked(FIXTURES / "step02" / "flea" / "box.jpg")
before = (digest(box), box.get_width(), box.get_height(), len(box.get_layers()))
save(box, "step02-flea-before.png")

print("1回目：最初の値のまま（1080px・余白を足す・明るさ 0・選択範囲なし）")
st, (main, up, wb, wa, saved), err = run(box)
sq = flea.plan_square(1200, 900, 1080, "pad")
print("   ", flea.describe(sq, "pad"))
check(st == OK and (main.get_width(), main.get_height()) == (1080, 1080), "できあがりは 1080x1080")
check(up is None, "選択範囲がないので、傷のアップは作らない")
c = {"上の余白": srgb(main, 540, 60), "下の余白": srgb(main, 540, 1020), "箱の真ん中": srgb(main, 540, 540)}
for k, v in c.items():
    print(f"    {k}：{v}")
check(c["上の余白"] == c["下の余白"] == (255, 255, 255), "上と下に白い余白を足した")
check(sum(c["箱の真ん中"]) < 3 * 245, "箱の真ん中は、余白の白より少し暗い（箱と余白の境が見える）")
check(main.get_layers()[0].get_name().startswith("出品用（1080x1080・余白を足す"), "レイヤーの名前に設定が入る")
check(saved == [], "保存先を選んでいないので、書き出さない")
save(main, "step02-flea-main.png")

print("2回目：真ん中を切る")
st, (m2, _, _, _, _), err = run(box, fit="crop")
cq = flea.plan_square(1200, 900, 1080, "crop")
print("   ", flea.describe(cq, "crop"))
print(f"    左の端：{srgb(m2, 2, 540)}／上の端：{srgb(m2, 540, 2)}")
check(cq.cut_x == 150 and cq.cut_y == 0, "元の写真の左右 150px ずつが切れる")
check(srgb(m2, 2, 540) != (255, 255, 255), "左の端まで写真（余白はない）")
save(m2, "step02-flea-crop.png")

print("3回目：明るさを変えて、白く飛ぶところを数える（白い商品）")
notes = {}
for v in (5, 10, 15, 20, 50):
    st, (mv, _, wbv, wav, _), err = run(box, brightness=v)
    notes[v] = flea.clip_note(wbv, wav)
    print(f"    明るさ {v:>2}：{wbv:.1f}% → {wav:.1f}%（+{wav - wbv:.1f} ポイント）・知らせ{'あり' if notes[v] else 'なし'}")
    if v == 50:
        m3 = mv
print("   ", notes[50])
check(notes[50] is not None and notes[5] is None, "明るさ 50 は知らせ、明るさ 5 は知らせない")
check([v for v in notes if notes[v]] == [10, 15, 20, 50], "明るさ 10 からは、ふたの面（写真の約 6%）が飛んで 5 ポイントをこえ、知らせる")
check(srgb(m3, 540, 540) == (255, 255, 255), "明るさ 50 で、箱の真ん中が真っ白（255,255,255）になった")
save(m3, "step02-flea-bright50.png")

print("4回目：傷を選択範囲で囲んで、アップにする")
box.select_rectangle(Gimp.ChannelOps.REPLACE, 812, 372, 64, 40)
st, (m4, up4, _, _, _), err = run(box)
check(st == OK and up4 is not None, "傷のアップを作った")
ci = flea.plan_closeup(sq, (812, 372, 64, 40))
print(f"    窓：直径 {ci.d}px・左上 ({ci.ix}, {ci.iy})・元の写真の {ci.zoom * sq.scale:.1f} 倍")
mid = srgb(up4, ci.ix + ci.d // 2, ci.iy + ci.d // 2)
edge = srgb(up4, ci.ix + ci.ring // 2, ci.iy + ci.d // 2)
mark = srgb(up4, round(ci.cx + ci.mark_r - ci.ring / 2), round(ci.cy))
print(f"    窓の真ん中：{mid}／窓の左の縁：{edge}／元の場所の印：{mark}")
check(ci.ix < 540 and ci.iy > 540, "傷は右上なので、窓は左下の角に置いた")
check(sum(mid) < 3 * 170, "窓の真ん中に、こげ茶の傷が大きく写っている")
check(edge[0] > 180 and edge[1] < 90, "窓のまわりに赤い輪")
check(mark[0] > 180 and mark[1] < 90, "元の場所にも赤い丸い印")
check(srgb(up4, 540, 60) == srgb(main, 540, 60), "窓と印のほかは、1 枚めと同じ")
save(up4, "step02-flea-closeup.png")

print("5回目：アップにできない選び方")
box.select_rectangle(Gimp.ChannelOps.REPLACE, 60, 260, 1080, 440)
st, r, err = run(box)
check(st == ERR, f"箱全体を選ぶと断った（{err}）")
box.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 400, 40, 40)
st, r, err = run(box, fit="crop")
check(st == ERR, f"切れる側を選ぶと断った（{err}）")
st, r, err = run(box, closeup=False)
check(st == OK and r[1] is None, "「アップにする」を切れば、選択範囲があっても作らない")

print("6回目：フォルダに書き出す（メタデータなし・上書きしない）")
check(gimp_io.metadata_summary(box)["gps"], "元の写真には位置情報がある")
out = OUT / "flea_out"
out.mkdir()
box.select_rectangle(Gimp.ChannelOps.REPLACE, 812, 372, 64, 40)
st, r, err = run(box, output_folder=out)
print("    書き出し：", list(r[4]))
check(st == OK and list(r[4]) == ["box-1-main.jpg", "box-2-closeup.jpg"], "2 枚を書き出した")
st, r, err = run(box, output_folder=out)
print("    もう一度：", list(r[4]))
check(list(r[4]) == ["box-1-main (2).jpg", "box-2-closeup (2).jpg"], "同じ名前があれば (2) をつけ、上書きしない")
j, _ = gimp_io.open_checked(out / "box-1-main.jpg")
md = gimp_io.metadata_summary(j)
print("    書き出した JPEG のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check((j.get_width(), j.get_height()) == (1080, 1080), "書き出した JPEG は 1080x1080")
check(not any(md[k] for k in ("gps", "camera", "datetime", "owner_serial", "thumbnail", "xmp", "comment")),
      "書き出した JPEG に、位置情報・カメラ・撮影日時はない")
link = OUT / "flea_link"
link.symlink_to(out)
st, r, err = run(box, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")

print("7回目：断るもの")
for label, props in [("色の名前", {"background": "white"}), ("短い色", {"background": "#FFF"})]:
    st, r, err = run(box, **props)
    check(st == ERR, f"{label}は断った（{err}）")
big = Gimp.Image.new(8001, 10, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "x", 8001, 10, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
n_images = len(Gimp.get_images())
st, r, err = run(big)
check(st == ERR and len(Gimp.get_images()) == n_images, f"幅 8001px は断り、作りかけの画像を残していない（{err}）")
check((digest(box), box.get_width(), box.get_height(), len(box.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
