# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-45 フキダシと縦書きのセリフ）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import balloon, gimp_io
PROC = "plug-in-gpm-balloon"
OK = Gimp.PDBStatusType.SUCCESS
JP = "Noto Sans CJK JP Regular"


def run(image, **props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", image.get_selected_layers())
    for k, v in props.items():
        cfg.set_property(k, v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def page(w=800, h=600):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    img.set_resolution(72, 72)
    gimp_io.add_rect_layer(img, None, "絵", 0, 0, w, h, "#d8d8d8")
    img.set_selected_layers([img.get_layers()[0]])
    return img


def alpha(l):
    w, h = l.get_width(), l.get_height()
    return w, h, bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "A u8", Gegl.AbyssPolicy.NONE))


def ink(l):
    """文字レイヤーの、インクのある画素の画像の上の位置。"""
    w, h, a = alpha(l)
    _, ox, oy = l.get_offsets()
    return [(ox + i % w, oy + i // w) for i, v in enumerate(a) if v > 127]


def lum_at(img, x, y):
    d = img.duplicate()
    d.flatten()
    v = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))[0]
    d.delete()
    return v


print("1回目：800×600 の絵に「こんにちは／元気？」（文字 40px・楕円・しっぽ 左下）")
img = page()
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 50, 50)       # 作業中の選択範囲
st, lines = run(img, words="こんにちは／元気？", font=JP)
for t in lines:
    print("    " + t)
grp = img.get_layers()[0]
kids = grp.get_children()
txt, bl = kids[0], kids[1]
print(f"    レイヤー：{[l.get_name() for l in img.get_layers()]}・グループの中 {[l.get_name() for l in kids]}")
print(f"    セリフ：{txt.get_width()}×{txt.get_height()}px・左上 {txt.get_offsets()[1:]}・向き {txt.get_base_direction().value_nick}")
check(st == OK and grp.get_name() == "フキダシ：こんにちは元気？" and [l.get_name() for l in kids] == ["セリフ", "フキダシ"]
      and txt.get_base_direction() == Gimp.TextDirection.TTB_RTL_UPRIGHT and txt.get_height() > txt.get_width(),
      "いちばん上に「フキダシ：こんにちは元気？」のグループを足し、中に縦書きのセリフ（縦長）とフキダシを入れた")
pts = ink(txt)
mid = txt.get_offsets()[1] + txt.get_width() / 2
right = [p for p in pts if p[0] > mid]
left = [p for p in pts if p[0] <= mid]
print(f"    右の列の高さ {max(y for _, y in right) - min(y for _, y in right)}px（5 文字）・左の列 {max(y for _, y in left) - min(y for _, y in left)}px（3 文字）")
check(max(y for _, y in right) - min(y for _, y in right) > max(y for _, y in left) - min(y for _, y in left),
      "長い 1 行目「こんにちは」が右の列。右から左へ読む順になった")
b = balloon.balloon_box(400, 300, txt.get_width(), txt.get_height(), 40, "ellipse")
out = [p for p in pts if not balloon.inside_ellipse(p[0] + 0.5, p[1] + 0.5, b)]
print(f"    フキダシ {b.w}×{b.h}px・文字の画素 {len(pts)} 個のうち、楕円の外 {len(out)} 個")
c, e = lum_at(img, 400, b.y + 3), lum_at(img, 400, b.y)
print(f"    楕円の上の端の明るさ {e}（線）・3px 内側 {c}（地）・楕円の外 {lum_at(img, b.x - 5, 300)}")
check(len(out) == 0 and e < 60 and c > 240, "文字は全部楕円の中。フキダシは黒い線と白い地で描いた")
_, _, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
print(f"    終わったあとの選択範囲：{x1},{y1}〜{x2},{y2}・チャンネル {len(img.get_channels())} 本")
check((x1, y1, x2, y2) == (10, 10, 60, 60) and not img.get_channels(), "作業中の選択範囲を元にもどし、作業用のチャンネルを残さなかった")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"] and img.get_layers()[1].get_name() == "絵", "新しいレイヤーを足すツールなので、メニューは「レイヤー」。下の絵はそのまま")

print("2回目：英数字のまじったセリフ「OK!?」、角の丸い四角・しっぽ 右下")
heights = {}
for lt in ("upright", "sideways"):
    i2 = page()
    st, l2 = run(i2, words="OK!?", font=JP, letters=lt, shape="box", tail="down-right", **{"center-x": 300, "center-y": 200})
    for t in l2[:1] + l2[2:]:
        print(f"    {lt}：{t}")
    t2 = i2.get_layers()[0].get_children()[0]
    heights[lt] = (st, t2.get_height(), len(l2))
    if lt == "upright":
        bl2 = i2.get_layers()[0].get_children()[1]
        _, bx, by = bl2.get_offsets()
        print(f"    フキダシのレイヤー：左上 {bx},{by}・{bl2.get_width()}×{bl2.get_height()}px（しっぽの分、下と右に広い）")
        tip_ok = by + bl2.get_height() > 200 + t2.get_height() / 2 + 40 and bx + bl2.get_width() > 300 + t2.get_width() / 2 + 12
    i2.delete()
print(f"    セリフの高さ：立てる {heights['upright'][1]}px・横に寝かせる {heights['sideways'][1]}px")
check(heights["upright"][0] == OK and heights["upright"][1] > heights["sideways"][1] * 1.3 and heights["sideways"][2] == 3,
      "立てると英数字が 1 文字ずつ縦に並び、寝かせると短くなって注意を出した")
check(tip_ok, "しっぽは右下へのびた")
i3 = page(300, 200)
st, l3 = run(i3, words="とても長いセリフです／はみ出します", font=JP, size=60)
print("    " + l3[-1])
check(st == OK and "はみ出しています" in l3[-1], "小さな画像で、フキダシが外へはみ出すと注意を出した")
i3.delete()

print("3回目：断る場面")
i4 = page()
n = len(i4.get_layers())
res = []
for what, kw in (("空のセリフ", dict(words="／ ／")), ("9 行", dict(words="／".join("あいうえおかきくけ"))),
                 ("見えない文字", dict(words="こんにちは\u202e")), ("ない書体", dict(words="あ", font="No Such Font 123"))):
    st, l4 = run(i4, **kw)
    print(f"    {what}： {l4[0]}")
    res.append(st != OK)
check(all(res) and len(i4.get_layers()) == n and Gimp.Selection.is_empty(i4), "4 つとも断り、レイヤーも作業の選択範囲も残さなかった")
i4.delete()

print("失敗 1：GIMP の文字レイヤーを、そのまま作った")
i5 = page()
t5 = Gimp.TextLayer.new(i5, "こんにちは\n元気？", Gimp.Font.get_by_name(JP), 40, Gimp.Unit.pixel())
i5.insert_layer(t5, None, 0)
print(f"    向き {t5.get_base_direction().value_nick}・{t5.get_width()}×{t5.get_height()}px")
check(t5.get_base_direction() == Gimp.TextDirection.LTR and t5.get_width() > t5.get_height(), "最初の向きは横書き（左から右）で、横長になった")

print("失敗 2：置いたあとで、文字の向きを縦書きにした")
t5.set_offsets(100, 100)
before = t5.get_offsets()[1:]
t5.set_base_direction(Gimp.TextDirection.TTB_RTL_UPRIGHT)
after = t5.get_offsets()[1:]
print(f"    左上 {before} → {after}（幅 {t5.get_width()}px）")
check(after[0] < 0 and after[1] == 100, "縦書きにすると、もとの左の端（x=100）が右の端になるように左へ広がり、レイヤーが画像の外に出た")
i5.delete()

print("失敗 3：楕円を、文字の四角と同じ大きさにした")
same = balloon.Box(txt.get_offsets()[1], txt.get_offsets()[2], txt.get_width(), txt.get_height())
out3 = [p for p in pts if not balloon.inside_ellipse(p[0] + 0.5, p[1] + 0.5, same)]
print(f"    文字の画素 {len(pts)} 個のうち、楕円の外 {len(out3)} 個（四角の角の近くの文字）")
check(len(out3) > 0, "四角の角は楕円の外に出るので、角の近くの文字がフキダシからはみ出した")

print("記事の画像：灰色の絵に、フキダシを 2 つ（「こんにちは／元気？」と「OK!?」）")
run(img, words="OK!?", font=JP, size=36, shape="box", tail="down-right", **{"center-x": 150, "center-y": 160})
d = img.duplicate()
d.flatten()
d.scale(600, 450)
shots = OUT / "balloon_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(d, shots / "step03-balloon.png", "png")
d.delete()
check((shots / "step03-balloon.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-balloon.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-balloon.png")
img.delete()
print("GPM-TEST-OK")
