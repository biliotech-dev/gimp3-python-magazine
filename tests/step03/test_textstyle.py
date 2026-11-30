# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-20 段落スタイル・文字スタイル）。AI ではない手元の操作だけ
import json, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import layerstyle, textstyle
PROC, PROC_SAVE = "plug-in-gpm-textstyle", "plug-in-gpm-textstyle-save"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "textstyle"
BASE.mkdir(parents=True)
SANS = Gimp.Font.get_by_name("Sans-serif")
if SANS is None or Gimp.Font.get_by_name("Sans-serif Bold") is None:
    skip("フォント Sans-serif がありません")
MARK = '<markup>ここは<span font="Serif Bold">大事</span>です</markup>'


def run(proc_name, image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(proc_name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def text_layer(img, name, s, parent=None, pos=0):
    t = Gimp.TextLayer.new(img, s, SANS, 20.0, Gimp.Unit.pixel())
    t.set_name(name)
    img.insert_layer(t, parent, pos)
    return t


def state(t):
    return (t.get_font().get_name(), round(t.get_font_size()[0], 2), layerstyle.linear_to_hex(tuple(t.get_color().get_rgba())[:3]),
            t.get_line_spacing(), t.get_justification().value_nick, t.get_markup())


def page():
    img = Gimp.Image.new(800, 600, Gimp.ImageBaseType.RGB)
    photo = Gimp.Layer.new(img, "写真", 800, 600, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(photo, None, 0)
    grp = Gimp.GroupLayer.new(img, "記事")
    img.insert_layer(grp, None, 0)
    L = {"見出し": text_layer(img, "見出し", "春の新作", grp), "本文1": text_layer(img, "本文1", "やわらかい色の服です", grp, 1),
         "本文2": text_layer(img, "本文2", "4月1日から")}
    L["強調"] = text_layer(img, "強調", "x")
    L["強調"].set_markup(MARK)
    L["ロゴ"] = text_layer(img, "ロゴ", "GPM SHOP")
    L["ロゴ"].set_lock_content(True)
    box = Gimp.GroupLayer.new(img, "固定の枠")
    img.insert_layer(box, None, 0)
    L["注意書き"] = text_layer(img, "注意書き", "※ 価格は税込みです", box)
    box.set_lock_content(True)
    L["キャプション"] = text_layer(img, "キャプション", "決まった大きさの箱に入れた、長めの説明の文です")
    L["キャプション"].resize(160, 30)
    return img, photo, L


print("800×600 の画像：写真・グループ「記事」（見出し・本文1）・本文2・強調（一部だけ書式を変えた文字）・ロゴ（中身をロック）・グループ「固定の枠」（中身をロック）の中の注意書き・キャプション（決まった大きさの箱）")
print("1回目：決まったスタイル「見出し」を、選んだ文字レイヤー 1 つに")
img, photo, L = page()
others = {k: state(t) for k, t in L.items() if k != "見出し"}
st, lines = run(PROC, img, [L["見出し"]], style="heading", target="selected")
for t in lines:
    print("   ", t)
print("    見出し：", state(L["見出し"])[:5])
check(st == OK and state(L["見出し"])[:5] == ("Sans-serif Bold", 48.0, "#222222", 0.0, "center"),
      "選んだ文字レイヤーが、スタイルどおりになった")
check(all(state(L[k]) == v for k, v in others.items()), "選んでいない文字レイヤーは変えていない")
paths = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{paths}")
check(paths == ["<Image>/Image/GPM"], "開いている画像を変えるツールなので、メニューは「画像」")

print("2回目：ファイルのスタイル（色と行間だけ）を、画像の中の全部の文字レイヤーに")
f = BASE / "accent.gpm-textstyle.json"
f.write_text(json.dumps({"format": "gpm-textstyle", "version": 1, "name": "あか字", "color": "#c0392b", "line_spacing": 6},
                        ensure_ascii=False), encoding="utf-8")
before = {k: state(t) for k, t in L.items()}
st, lines = run(PROC, img, [photo], style="file", style_file=f, target="all")
for t in lines:
    print("   ", t)
check(st == OK and lines[0].startswith("4 個"), "グループの中も含めて、4 個の文字レイヤーにかけた")
check(all(state(L[k])[2:4] == ("#c0392b", 6.0) for k in ("見出し", "本文1", "本文2", "キャプション")), "色と行間が、スタイルどおりになった")
check(state(L["見出し"])[:2] == before["見出し"][:2], "書いていない項目（フォント・大きさ）は変えていない")
check(state(L["強調"]) == before["強調"], "一部だけ書式を変えた文字は、飛ばして変えていない")
check(state(L["ロゴ"]) == before["ロゴ"], "中身をロックした文字は、飛ばして変えていない")
check(state(L["注意書き"]) == before["注意書き"] and not L["注意書き"].get_lock_content(),
      "ロックしたグループの中の文字（自分はロックなし）も、飛ばして変えていない")

print("3回目：大きさを変えるスタイルを、決まった大きさの箱の文字に")
st, lines = run(PROC, img, [L["本文2"], L["キャプション"]], style="heading", target="selected")
for t in lines:
    print("   ", t)
check(st == OK and "キャプション" in lines[-1] and "本文2" not in lines[-1], "箱の大きさが変わらなかったレイヤーだけ、確かめるように出した")
print(f"    キャプション：{L['キャプション'].get_width()}×{L['キャプション'].get_height()}・本文2：{L['本文2'].get_width()}×{L['本文2'].get_height()}")

print("4回目：スタイルを保存する")
out = BASE / "saved"
out.mkdir()
st, lines = run(PROC_SAVE, img, [L["見出し"]], style_name="見出し（赤）", output_folder=out)
print("   ", lines[0])
saved = textstyle.load_file(out / "見出し（赤）.gpm-textstyle.json")
print("    書いた中身：", json.dumps({k: saved[k] for k in ("font", "size_px", "color", "justify")}, ensure_ascii=False))
check(st == OK and saved["size_px"] == 48 and saved["color"] == "#c0392b", "見出しのスタイルを、読み直せる JSON に書いた")
st, lines = run(PROC_SAVE, img, [L["見出し"]], style_name="見出し（赤）", output_folder=out)
print("   ", lines[0])
check(st == OK and len(os.listdir(out)) == 2, "同じ名前でもう一度保存すると、別の名前にした（上書きしない）")
hi = Gimp.Image.new(800, 600, Gimp.ImageBaseType.RGB)
hi.set_resolution(300, 300)
pt = Gimp.TextLayer.new(hi, "12pt の文字", SANS, 12.0, Gimp.Unit.point())
hi.insert_layer(pt, None, 0)
st, lines = run(PROC_SAVE, hi, [pt], style_name="pt", output_folder=out)
print("   ", lines[1])
check(st == OK and "50px" in lines[1], "300dpi の 12pt は、50px に直して書いた")
st, lines = run(PROC, img, [L["本文1"]], style="file", style_file=out / "pt.gpm-textstyle.json", target="selected")
check(st == OK and round(L["本文1"].get_font_size()[0], 2) == 50.0 and L["本文1"].get_font_size()[1].get_factor() == 0,
      "読み直してかけると、72dpi の画像でも 50px（同じ大きさ）になった")
hi.delete()

print("5回目：断る場面")
before = {k: state(t) for k, t in L.items()}
bad = {
    "入っていないフォント": {"font": "No Such Font GPM"},
    "NaN の大きさ": None,
    "大きさ 5000": {"size_px": 5000},
    "知らない項目": {"evil": "x"},
    "色の書き方": {"color": "red; rm -rf /"},
}
for label, extra in bad.items():
    p = BASE / f"bad-{len(os.listdir(BASE))}.json"
    if extra is None:
        p.write_text('{"format": "gpm-textstyle", "version": 1, "name": "x", "size_px": NaN}', encoding="utf-8")
    else:
        p.write_text(json.dumps(dict({"format": "gpm-textstyle", "version": 1, "name": "x"}, **extra)), encoding="utf-8")
    st, lines = run(PROC, img, [L["本文2"]], style="file", style_file=p, target="selected")
    print(f"    {label}：", lines[0])
    check(st != OK, f"{label}は断った")
link = BASE / "link.json"
link.symlink_to(f)
st, lines = run(PROC, img, [L["本文2"]], style="file", style_file=link, target="selected")
print("    リンクのファイル：", lines[0])
check(st != OK, "リンクのファイルは断った")
st, lines = run(PROC, img, [photo], style="heading", target="selected")
print("    文字ではないレイヤー：", lines[0])
check(st != OK, "文字レイヤーがないときは断った")
st, lines = run(PROC_SAVE, img, [L["強調"]], style_name="x", output_folder=out)
print("    一部だけ書式を変えた文字から保存：", lines[0])
check(st != OK, "一部だけ書式を変えた文字からは、保存しなかった")
check({k: state(t) for k, t in L.items()} == before, "断ったときは、どの文字レイヤーも変えていない")
paths = list(Gimp.get_pdb().lookup_procedure(PROC_SAVE).get_menu_paths())
check(paths == ["<Image>/File/GPM"], "保存はファイルを書くので、メニューは「ファイル」")
img.delete()

print("6回目：何段もの入れ子のグループ（上のほうのグループだけロック）")
im = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
def group(name, parent=None):
    gr = Gimp.GroupLayer.new(im, name)
    im.insert_layer(gr, parent, 0)
    return gr
g1 = group("外枠")
g3 = group("中の段", group("内枠", g1))
deep = text_layer(im, "深い文字", "3 段の中", g3)
g4 = group("見本")
g5 = group("固定の段", g4)
mid = text_layer(im, "中の文字", "ロックした段の中", g5)
free = text_layer(im, "見本の文字", "ロックなし", g4)
g1.set_lock_content(True)
g5.set_lock_content(True)
print("    外枠（ロック）＞内枠＞中の段＞深い文字、見本＞固定の段（ロック）＞中の文字、見本＞見本の文字")
b6 = {t.get_name(): state(t) for t in (deep, mid, free)}
st, lines = run(PROC, im, [free], style="heading", target="all")
for t in lines:
    if not t.startswith("  "):
        print("   ", t)
check(st == OK and lines[0].startswith("1 個") and state(free) != b6["見本の文字"], "ロックのない「見本の文字」だけにかけた")
check(state(deep) == b6["深い文字"] and any("「深い文字」：グループ「外枠」" in t for t in lines),
      "3 段上の「外枠」のロックで、「深い文字」は飛ばして名前を出した")
check(state(mid) == b6["中の文字"] and any("「中の文字」：グループ「固定の段」" in t for t in lines),
      "途中の段「固定の段」のロックで、「中の文字」は飛ばして名前を出した")
st, lines = run(PROC, im, [deep, mid], style="heading", target="selected")
for t in lines:
    print("   ", t)
check(st == OK and lines[0].startswith("どの文字レイヤーも変えていません") and not any("かけました" in t for t in lines),
      "全部飛ばしたときは、「どの文字レイヤーも変えていません」と出した")
st, lines = run(PROC, im, [deep], style="heading", target="selected")
print("   ", lines[0])
check(st == OK and lines[0] == "どの文字レイヤーも変えていません（1 個を飛ばしました）",
      "1 個だけ選んで飛ばしたときは、「1 個を飛ばしました」と出した")
im.delete()

print("失敗 1：大きさを pt で持った")
for res in (72, 300):
    im = Gimp.Image.new(800, 600, Gimp.ImageBaseType.RGB)
    im.set_resolution(res, res)
    a = Gimp.TextLayer.new(im, "見出し テスト", SANS, 12.0, Gimp.Unit.point())
    b = Gimp.TextLayer.new(im, "見出し テスト", SANS, 12.0, Gimp.Unit.pixel())
    im.insert_layer(a, None, 0)
    im.insert_layer(b, None, 0)
    print(f"    {res}dpi の画像：12pt のレイヤー {a.get_width()}×{a.get_height()}・12px のレイヤー {b.get_width()}×{b.get_height()}")
    im.delete()

print("失敗 2：一部だけ書式を変えた文字に、フォントをかけた")
im = Gimp.Image.new(400, 200, Gimp.ImageBaseType.RGB)
t = text_layer(im, "強調", "x")
t.set_markup(MARK)
t.set_font(Gimp.Font.get_by_name("Monospace"))
print(f"    フォント：{t.get_font().get_name()}")
print(f"    中身：{t.get_markup()}")

print("失敗 3：中身をロックした文字に、大きさをかけた")
t = text_layer(im, "ロゴ", "GPM SHOP")
t.set_lock_content(True)
r = t.set_font_size(40.0, Gimp.Unit.pixel())
print(f"    ロック：{t.get_lock_content()}・結果：{r}・大きさ：{t.get_font_size()[0]:g}px")
im.delete()
print("GPM-TEST-OK")
