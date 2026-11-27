# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-16 レイヤーカンプ）。AI ではない手元の計算だけ
import os, sys, json
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, layercomp as C
SAVE, APPLY, DELETE, EXPORT = ("plug-in-gpm-layercomp-save", "plug-in-gpm-layercomp-apply",
                               "plug-in-gpm-layercomp-delete", "plug-in-gpm-layercomp-export")
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "comp"
DST = BASE / "out"
DST.mkdir(parents=True)


def run(name, image, **props):
    proc = Gimp.get_pdb().lookup_procedure(name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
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


def rgb_at(img, x, y):
    lay = img.get_layers()[0]
    ox, oy = lay.get_offsets()[1:]
    return tuple(lay.get_buffer().get(Gegl.Rectangle.new(x - ox, y - oy, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def save_xcf(image, path):
    proc = Gimp.get_pdb().lookup_procedure("gimp-xcf-save")
    cfg = proc.create_config()
    for k, v in (("run-mode", Gimp.RunMode.NONINTERACTIVE), ("image", image), ("file", Gio.File.new_for_path(str(path)))):
        cfg.set_property(k, v)
    return proc.run(cfg).index(0) == OK


def by_name(image):
    return {l.get_name(): l for l, _s in gimp_io.walk_all_layers(image)}


def state(image):
    L = by_name(image)
    return (L["ボタン：赤"].get_visible(), L["ボタン：青"].get_visible(), L["見出し"].get_offsets()[2], round(L["見出し"].get_opacity()))


img = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "背景", 0, 0, 300, 200, "#808080")
grp = Gimp.GroupLayer.new(img, "ボタン")
img.insert_layer(grp, None, 0)
red = gimp_io.add_rect_layer(img, grp, "ボタン：赤", 200, 140, 80, 40, "#DC2828")
blue = gimp_io.add_rect_layer(img, grp, "ボタン：青", 200, 140, 80, 40, "#2840DC")
head = gimp_io.add_rect_layer(img, None, "見出し", 20, 20, 200, 40, "#F0C800")
print("300×200 のバナー（背景・見出し・ボタンのグループに赤と青）。案A は赤いボタンで見出しが上、案B は青いボタンで見出しが下")

print("1回目：カンプを覚える")
blue.set_visible(False)
st, lines = run(SAVE, img, comp_name="案A")
show(lines[:1])
red.set_visible(False)
blue.set_visible(True)
head.set_offsets(20, 120)
head.set_opacity(50.0)
st, lines = run(SAVE, img, comp_name="案B")
show(lines)
check(st == OK and [c["name"] for c in C.load_bytes(bytes(v & 0xFF for v in img.get_parasite(C.PARASITE).get_data()))["comps"]] == ["案A", "案B"],
      "2 つのカンプを、画像のパラサイトに入れた")
flags = img.get_parasite(C.PARASITE).get_flags()
check(flags & Gimp.PARASITE_PERSISTENT, "パラサイトは「XCF に保存する」印つき")

print("2回目：案A に切りかえる")
st, lines = run(APPLY, img, comp_name="案A")
show(lines)
print(f"    赤 {state(img)[0]}・青 {state(img)[1]}・見出しの縦の位置 {state(img)[2]}・不透明度 {state(img)[3]}")
check(st == OK and state(img) == (True, False, 20, 100), "赤いボタンが見えて、見出しが上に戻った")

print("3回目：カンプを書き出す")
n_layers = len(gimp_io.walk_all_layers(img))
st, lines = run(EXPORT, img, output_folder=DST)
show(lines)
outs = sorted(p.name for p in DST.iterdir())
check(st == OK and outs == ["案A.png", "案B.png"], "カンプの名前で 2 枚書き出した")
cols = {}
for n in outs:
    im = load(DST / n)
    cols[n] = (rgb_at(im, 240, 160), rgb_at(im, 100, 40), rgb_at(im, 100, 140))
    im.delete()
for n, v in cols.items():
    print(f"    {n}：ボタン {v[0]}・上の見出しの場所 {v[1]}・下の見出しの場所 {v[2]}")
check(cols["案A.png"][0] == (220, 40, 40) and cols["案B.png"][0] == (40, 64, 220), "ボタンの色が、カンプのとおり")
check(cols["案A.png"][1] == (240, 200, 0) and cols["案A.png"][2] == (128, 128, 128)
      and cols["案B.png"][1] == (128, 128, 128) and cols["案B.png"][2] != (128, 128, 128), "見出しの位置も、カンプのとおり（案B は半透明）")
check(state(img) == (True, False, 20, 100) and len(gimp_io.walk_all_layers(img)) == n_layers,
      "開いている画像は、案A のまま変えていない")
st, lines = run(EXPORT, img, output_folder=DST)
check(st == OK and (DST / "案A (2).png").exists(), "もう一度書き出すと、上書きしないで別の名前にした")

print("4回目：XCF に保存して、開き直す")
xcf = BASE / "banner.xcf"
check(save_xcf(img, xcf), "XCF に保存した")
re_img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(xcf)))
st, lines = run(APPLY, re_img, comp_name="案B")
show(lines)
check(st == OK and state(re_img) == (False, True, 120, 50), "開き直しても、カンプが残っていて、案B に切りかえられた")
re_img.delete()

print("5回目：レイヤーを足したり消したりしてから切りかえる")
work = img.duplicate()
L = by_name(work)
st, lines = run(SAVE, work, comp_name="案A")         # 複製で覚え直す（複製はタトゥーが変わるため）
gimp_io.add_rect_layer(work, None, "あとで足した帯", 0, 90, 300, 20, "#FFFFFF")
work.remove_layer(by_name(work)["見出し"])
st, lines = run(APPLY, work, comp_name="案A")
show(lines)
check(st == OK and any("見つからないレイヤー：見出し" in t for t in lines) and any("足したレイヤー 1 枚" in t for t in lines),
      "消したレイヤーと、あとで足したレイヤーを知らせた")
work.delete()

print("5回目のつづき：ロックしたレイヤーに切りかえる")
work = img.duplicate()
st, lines = run(SAVE, work, comp_name="ロックの前")        # 赤 見える・青 見えない・見出し 20,20
L = by_name(work)
L["見出し"].set_offsets(20, 120)
L["ボタン：青"].set_visible(True)
L["見出し"].set_lock_position(True)
L["ボタン：青"].set_lock_visibility(True)
st, lines = run(APPLY, work, comp_name="ロックの前")
show(lines)
L = by_name(work)
print(f"    見出しの位置 {L['見出し'].get_offsets()[1]},{L['見出し'].get_offsets()[2]}・青 {L['ボタン：青'].get_visible()}")
check(st == OK and any("変えられなかったレイヤー：" in t and "見出し" in t and "ボタン：青" in t for t in lines)
      and "変えたレイヤー 0 枚" in lines[0], "ロックで変わらなかった 2 枚を名前で知らせ、変えた数に入れなかった")
for p_ in list(DST.iterdir()):
    p_.unlink()
st, lines = run(EXPORT, work, output_folder=DST)
show(lines)
check(st == OK and any(t.startswith("  △ ロックの前") for t in lines), "書き出しでも、カンプのとおりにならなかったものに △ をつけた")
work.delete()

print("6回目：断る場面")
st, lines = run(APPLY, img, comp_name="案C")
print("    ない名前：", lines[0])
check(st != OK, "ない名前は断った")
st, lines = run(SAVE, img, comp_name="  ")
print("    空の名前：", lines[0])
check(st != OK, "空の名前は断った")
bad = img.duplicate()
traps = [("NaN の入ったデータ", b'{"format":"gpm-layer-comps","version":1,"comps":[{"name":"x","layers":{"2":{"name":"a","visible":true,"x":0,"y":0,"opacity":NaN}}}]}'),
         ("位置が 1000 万のデータ", b'{"format":"gpm-layer-comps","version":1,"comps":[{"name":"x","layers":{"2":{"name":"a","visible":true,"x":10000000,"y":0,"opacity":100}}}]}'),
         ("知らない項目のあるデータ", b'{"format":"gpm-layer-comps","version":1,"comps":[],"run":"rm -rf ~"}'),
         ("70KB のデータ", b'{"format":"gpm-layer-comps","version":1,"comps":[]}' + b" " * 70000)]
before = state(bad)
for label, raw in traps:
    bad.attach_parasite(Gimp.Parasite.new(C.PARASITE, Gimp.PARASITE_PERSISTENT, list(raw)))
    st, lines = run(APPLY, bad, comp_name="x")
    print(f"    {label}：", lines[0])
    check(st != OK, f"{label}は、読む前に断った")
check(state(bad) == before, "断ったときは、どのレイヤーも変えていない")
bad.delete()
empty = Gimp.Image.new(50, 50, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(empty, None, "背景", 0, 0, 50, 50, "#808080")
st, lines = run(EXPORT, empty, output_folder=DST)
print("    カンプのない画像：", lines[0])
check(st != OK, "カンプがなければ断った")
empty.delete()
st, lines = run(DELETE, img, comp_name="案B")
show(lines)
check(st == OK and [c["name"] for c in C.load_bytes(bytes(v & 0xFF for v in img.get_parasite(C.PARASITE).get_data()))["comps"]] == ["案A"], "案B を消した")

print("失敗 1：レイヤーの ID でカンプを覚えた")
ids = {n: l.get_id() for n, l in by_name(img).items()}
re_img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(xcf)))
re_ids = {n: l.get_id() for n, l in by_name(re_img).items()}
print("    保存の前の ID：" + "・".join(f"{n} {ids[n]}" for n in ("ボタン：赤", "ボタン：青", "見出し")))
print("    開き直したあとの ID：" + "・".join(f"{n} {re_ids[n]}" for n in ("ボタン：赤", "ボタン：青", "見出し")))
tat = {n: l.get_tattoo() for n, l in by_name(img).items()}
re_tat = {n: l.get_tattoo() for n, l in by_name(re_img).items()}
print("    タトゥー（前 → あと）：" + "・".join(f"{n} {tat[n]}→{re_tat[n]}" for n in ("ボタン：赤", "ボタン：青", "見出し")))
re_img.delete()

print("失敗 2：パラサイトの入れ方をまちがえた")
tmp = Gimp.Image.new(50, 50, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(tmp, None, "背景", 0, 0, 50, 50, "#808080")
try:
    Gimp.Parasite.new("gpm-list", Gimp.PARASITE_PERSISTENT, list("案A".encode("utf-8")))
    said = "入った"
except Exception as e:
    said = f"エラー（{e}）"
print(f"    日本語の JSON を、数の list にして入れる：{said}")
tmp.attach_parasite(Gimp.Parasite.new("gpm-no-flag", 0, b"{}"))
tmp.attach_parasite(Gimp.Parasite.new("gpm-persistent", Gimp.PARASITE_PERSISTENT, b"{}"))
print(f"    保存の前：{'・'.join(sorted(n for n in tmp.get_parasite_list() if n.startswith('gpm')))}")
save_xcf(tmp, BASE / "flag.xcf")
tmp.delete()
tmp = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(BASE / "flag.xcf")))
print(f"    開き直したあと：{'・'.join(sorted(n for n in tmp.get_parasite_list() if n.startswith('gpm')))}")
tmp.delete()

print("失敗 3：画像の複製に、タトゥーでカンプをかけた")
comp = C.find(C.load_bytes(bytes(v & 0xFF for v in img.get_parasite(C.PARASITE).get_data())), "案A")
dup = img.duplicate()
d_tat = {n: l.get_tattoo() for n, l in by_name(dup).items()}
print("    タトゥー（元 → 複製）：" + "・".join(f"{n} {tat[n]}→{d_tat[n]}" for n in ("ボタン：赤", "ボタン：青", "見出し")))
for l, _s in gimp_io.walk_all_layers(dup):
    want = comp["layers"].get(str(l.get_tattoo()))
    if want and not l.is_group():
        l.set_visible(want["visible"])
        l.set_offsets(want["x"], want["y"])
D = by_name(dup)
print(f"    複製：赤 {D['ボタン：赤'].get_visible()}・青 {D['ボタン：青'].get_visible()}・見出しの位置 {D['見出し'].get_offsets()[1]},{D['見出し'].get_offsets()[2]}（案A は 赤 True・青 False・見出し 20,20）")
dup.delete()
img.delete()
print("GPM-TEST-OK")
