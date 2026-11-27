# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-11 フォントと文字の置き換え）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-text-replace"
OK = Gimp.PDBStatusType.SUCCESS
RECIPES = REPO / "code" / "step01" / "gpm-text-replace" / "recipes"
SANS, NOTO, SERIF_B, SERIF_R = "Sans-serif", "Noto Sans CJK JP Regular", "Noto Serif CJK JP Bold", "Noto Serif CJK JP Regular"
for name in (SANS, NOTO, SERIF_B, SERIF_R):
    assert Gimp.Font.get_by_name(name) is not None, f"テストに使うフォント {name} が入っていません（fonts-noto-cjk）"
src, dst = fresh_dirs("text-replace")


def add_text(img, name, s, font, visible=True):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), 32, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_name(name)
    t.set_visible(visible)
    return t


img = Gimp.Image.new(800, 600, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 800, 600, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
add_text(img, "見出し", "2025年度 春期講習", SANS)
add_text(img, "日付", "2025/03/25", NOTO)
mix = add_text(img, "混在", "x", SANS)
mix.set_markup('<markup>普通<span font="Noto Serif CJK JP Bold">明朝</span>2025年度 &amp; A&lt;B</markup>')
add_text(img, "隠し", "2025年度", SANS, visible=False)
add_text(img, "鍵", "2025年度", SANS).set_lock_content(True)
add_text(img, "連鎖", "AB", SANS)
add_text(img, "大小", "Gimp GIMP gimp", SANS)
add_text(img, '=HYPERLINK("x")', "式のような名前", SANS)
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(src / "flyer.xcf")), None)
img.delete()
img = load(src / "flyer.xcf")


def layer(name):
    return [l for l, _ in gimp_io.walk_all_layers(img) if l.get_name() == name][0]


def state():
    return {l.get_name(): (l.get_font().get_name(), l.get_markup() or l.get_text())
            for l, _ in gimp_io.walk_all_layers(img) if l.is_text_layer()}


print("1回目：調べる")
before = state()
st = run_proc(PROC, image=img, mode="survey", output_folder=dst)
check(st == OK, "実行が成功した")
rows = read_report(dst / "gpm-text-replace-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
check(res["混在"][2] == "マークアップ" and SERIF_B in res["混在"][5], "マークアップの中の、一部のフォントも一覧に出た")
check(res["見出し"][3] == SANS and res["見出し"][4] == "あり", "フォントの名前と、GIMP に入っているかが出た")
check("隠し" not in res, "見えない文字レイヤーは、最初は調べない")
check("'=HYPERLINK" in "".join(rows[i][0] for i in range(len(rows))), "式のようなレイヤー名には ' をつけた")
check(state() == before, "調べるだけでは、何も変わらない")

print("2回目：Sans-serif → Noto Sans CJK JP Regular、2025年度 → 2026年度")
d2 = OUT / "text-replace" / "r2"
d2.mkdir()
st = run_proc(PROC, image=img, mode="replace", font_from=SANS, font_to=NOTO,
              find="2025年度", replace_with="2026年度", output_folder=d2)
check(st == OK, "実行が成功した")
rows = read_report(d2 / "gpm-text-replace-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
s = state()
check(s["見出し"] == (NOTO, "2026年度 春期講習"), "見出しは、フォントも文字も変わった")
check(s["日付"] == before["日付"], "日付（別のフォント・年度なし）は、そのまま")
print("    混在:", s["混在"])
check(s["混在"][0] == NOTO and "2026年度" in s["混在"][1], "マークアップの文字も置き換わり、もとのフォントも変わった")
check(f'font="{SERIF_B}"' in s["混在"][1] and "一部に別のフォント" in res["混在"][6],
      "一部に指定された明朝は残し、そのことを一覧に書いた")
check("&amp; A&lt;B" in s["混在"][1], "& と < は、エスケープしたまま残った")
check(s["隠し"] == before["隠し"], "見えない文字レイヤーは変えない")
check(s["鍵"] == before["鍵"] and res["鍵"][5] == "飛ばした", "中身に鍵のあるレイヤーは飛ばした")

print("3回目：レシピ（すべて → 明朝、A→B と B→C を同時に）")
rdir = OUT / "text-replace" / "recipes"
rdir.mkdir()
(rdir / "chain.json").write_text('{"version":1,"fonts":[{"from":"*","to":"%s"}],'
                                 '"replace":[{"find":"A","with":"B"},{"find":"B","with":"C"}]}' % SERIF_R,
                                 encoding="utf-8")
st = run_proc(PROC, image=img, mode="replace", recipe_file=rdir / "chain.json")
check(st == OK, "実行が成功した（一覧なし）")
s = state()
check(s["連鎖"][1] == "BC", "AB は BC になった（置き換えた結果を、さらに置き換えない）")
check(f'font="{SERIF_R}"' in s["混在"][1] and SERIF_B not in s["混在"][1], "「すべて」なら、一部のフォントも変わった")
check(s["混在"][1].count("&lt;") == 1, "置き換えた部分の < も、エスケープしたまま")

print("4回目：大文字と小文字を区別しない")
st = run_proc(PROC, image=img, mode="replace", find="gimp", replace_with="GIMP", match_case=False)
check(st == OK and state()["大小"][1] == "GIMP GIMP GIMP", "Gimp・GIMP・gimp の3つとも置き換えた")

print("5回目：見えないレイヤーも含める")
st = run_proc(PROC, image=img, mode="replace", find="2025年度", replace_with="2026年度", visible_only=False)
check(st == OK and state()["隠し"][1] == "2026年度", "見えないレイヤーも置き換えた")

print("6回目：例のレシピ")
st = run_proc(PROC, image=img, mode="replace", recipe_file=RECIPES / "example-2026.json")
check(st == OK, "例のレシピを読めた")

print("断る場面")
before = state()
bad = OUT / "text-replace" / "bad"
bad.mkdir()
cases = [
    (dict(font_to="Noto Sans CJK JP", find="春期"), "太さのないフォント名（Noto Sans CJK JP）"),
    (dict(font_to="No Such Font"), "入っていないフォント"),
    (dict(find="2026\u202e", replace_with="x"), "向きを変える見えない文字"),
    (dict(find="a\u0007", replace_with="x"), "制御文字（ベルの記号 U+0007）"),
    (dict(font_to='Evil" size="999', find="a"), "\" の入ったフォント名"),
    (dict(replace_with="x"), "探す文字のない置き換え"),
    (dict(), "何も書かない指定"),
    (dict(find="a", replace_with="b", recipe_file=RECIPES / "example-2026.json"), "レシピと画面の入力の両方"),
]
for props, why in cases:
    check(run_proc(PROC, image=img, mode="replace", output_folder=bad, **props) != OK, f"{why}は断った")
for name, body in {"regex.json": '{"version":1,"replace":[{"find":"a","with":"b","regex":true}]}',
                   "nan.json": '{"version":1,"replace":[],"match_case":NaN}',
                   "dup.json": '{"version":1,"replace":[{"find":"a","with":"b"},{"find":"a","with":"c"}]}',
                   "many.json": '{"version":1,"replace":[%s]}' % ",".join(
                       '{"find":"f%d","with":"x"}' % i for i in range(51))}.items():
    (rdir / name).write_text(body, encoding="utf-8")
    check(run_proc(PROC, image=img, mode="replace", recipe_file=rdir / name) != OK, f"おかしなレシピ（{name}）は断った")
check(run_proc(PROC, image=img, mode="survey") != OK, "保存先なしで調べるのは断った")
check(state() == before and list(bad.iterdir()) == [], "断ったときは、何も変えず、何も書いていない")
img.delete()
print("GPM-TEST-OK")
