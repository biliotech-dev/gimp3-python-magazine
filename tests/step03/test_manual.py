# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-47 手順書）
import os, re, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, manual as M

PROC = "plug-in-gpm-manual"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("manual")
base = src.parent


def screen(path, w, h, color, mark):
    """スクリーンショットの代わり：灰色の窓に色のボタン（mark の位置）。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "窓", 0, 0, w, h, "#eeeeee")
    gimp_io.add_rect_layer(img, None, "上の帯", 0, 0, w, h // 12, "#4a6fa5")
    gimp_io.add_rect_layer(img, None, "ボタン", mark[0] - w // 20, mark[1] - h // 30, w // 10, h // 15, color)
    img.flatten()
    gimp_io.export_image(img, path, "png")
    img.delete()


screen(src / "1.png", 800, 500, "#2e7d32", (100, 120))
screen(src / "2.png", 800, 500, "#f9a825", (400, 250))
screen(src / "10.png", 2560, 1600, "#6a1b9a", (2300, 1400))
steps = base / "steps.txt"
steps.write_text("# 写真を書き出す手順\n1.png | 「ファイル」メニューを開く\n2.png | 「書き出す」を選ぶ\n"
                 "10.png@2300,1400 | <img src=x onerror=alert(1)> と出ても [ここ](javascript:alert(1)) は押さない\n",
                 encoding="utf-8")
before = digest_dir(src)
print("手順のファイル（steps.txt）")
for line in steps.read_text(encoding="utf-8").splitlines():
    print("   ", line)


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), "", [r.index(1).message if isinstance(r.index(1), GLib.Error) else str(r.index(1))]
    return OK, r.index(1), list(r.index(2) or [])


def show(lines):
    for line in lines:
        print("   ", line)


def red_box(img, x0, y0, x1, y1):
    """赤い丸（番号の丸の色）の画素の、横の幅と縦の高さ。get_rgba() は直線の値なので、赤は 0.5 より上で見る。"""
    layer = img.get_layers()[0]
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = layer.get_pixel(x, y).get_rgba()
            if c[0] > 0.5 and c[1] < 0.1 and c[2] < 0.1:
                xs.append(x)
                ys.append(y)
    return (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1) if xs else (0, 0)


print("失敗 1：画像の名前の順に並べた")
names = sorted(p.name for p in src.iterdir())
print(f"    名前の順：{names}")
check(names == ["1.png", "10.png", "2.png"], "文字の順にすると 10.png が 2.png より先になり、手順 2 と手順 3 が入れかわった")

print("失敗 2：説明を、そのまま Markdown に書いた")
st = M.parse_steps(steps.read_text(encoding="utf-8"))
naive = M.md_naive("手順書", st, M.image_names(3))
line = [l for l in naive.splitlines() if "img src" in l][0]
print(f"    {line}")
check("<img src=x onerror=alert(1)>" in line and "](javascript:alert(1))" in line,
      "説明の中の <img …> が HTML のまま、[ここ](javascript:…) がリンクのまま入った")

print("失敗 3：番号の丸を、どの画像でも 32px にした")
img = load(src / "10.png")
d = 32
lay = Gimp.Layer.new(img, "丸", img.get_width(), img.get_height(), Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(lay, None, 0)
img.select_ellipse(Gimp.ChannelOps.REPLACE, 40, 40, d, d)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#d0021b"))
lay.edit_fill(Gimp.FillType.FOREGROUND)
Gimp.context_pop()
Gimp.Selection.none(img)
img.flatten()
x, y, pw, ph = M.page_layout(2560, 1600)
gimp_io.scale_to(img, pw, ph)
bw, bh = red_box(img, 0, 0, 60, 60)
mm = bw / M.PAGE_DPI * 25.4
print(f"    2560×1600 の画像を、ページの幅 {pw}px に縮めると、丸は {bw}×{bh}px（150dpi で {mm:.1f}mm）")
check(0 < bw < 16 and mm < 3, "大きな画面のスクリーンショットでは、丸が 3mm より小さくなった")
img.delete()

print("1回目：見るだけ（最初の値）")
common = dict(input_folder=src, steps_file=steps, output_folder=dst, title="写真の書き出し")
r, folder, plan = run(**common)
show(plan)
check(r == OK and folder == "" and list(dst.iterdir()) == [], "成功し、保存先には何も書いていない")
check(plan[0] == "1. 1.png（800×500 → 800×500）：「ファイル」メニューを開く"
      and plan[2].startswith("3. 10.png（2560×1600 → 1200×750・丸 2300,1400）"),
      "手順のファイルの順（1・2・10）で、大きな画像は長い辺 1200px に縮める予定")

print("2回目：書き出す")
r, folder, plan = run(mode="write", **common)
show(plan[-5:])
out = dst / folder
files = sorted(p.name for p in out.iterdir())
print(f"    {folder}/：{files}")
check(r == OK and folder == "写真の書き出し" and files == ["manual.md", "manual.pdf", "step-01.png", "step-02.png", "step-03.png"],
      "題名のフォルダを作り、手順の画像 3 枚・PDF・Markdown を書いた")
check(digest_dir(src) == before, "元のスクリーンショットは変わっていない")
s3 = load(out / "step-03.png")
bw3, bh3 = red_box(s3, 1000, 550, 1200, 750)
print(f"    step-03.png：{s3.get_width()}×{s3.get_height()}px・丸 {bw3}×{bh3}px（指定 2300,1400 → 1078,656 のあたり）")
check(s3.get_width() == 1200 and 56 <= bw3 <= 62 and 56 <= bh3 <= 62, "大きな画像でも、丸は短い辺の 8%（60px）")
s3.delete()
s1 = load(out / "step-01.png")
bw1, _ = red_box(s1, 0, 0, 90, 90)
print(f"    step-01.png：{s1.get_width()}×{s1.get_height()}px・左上の丸 {bw1}px")
check(38 <= bw1 <= 42, "指定のない手順は、左上に丸（短い辺 500px の 8% ＝ 40px）")
s1.delete()
pdf = (out / "manual.pdf").read_bytes()
pdf_img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(out / "manual.pdf")))
pages = len(pdf_img.get_layers())                  # GIMP で PDF を開くと、1 ページが 1 枚のレイヤーになる
print(f"    manual.pdf：{len(pdf)} バイト・GIMP で開くと {pdf_img.get_width()}×{pdf_img.get_height()}px・{pages} ページ")
check(pdf.startswith(b"%PDF") and pages == 3, "PDF は 1 手順 1 ページで 3 ページ")
md = (out / "manual.md").read_text(encoding="utf-8")
md_line = [l for l in md.splitlines() if "img src" in l][0]
print(f"    manual.md：{md_line}")
check("&lt;img src=x onerror=alert\\(1\\)&gt;" in md_line and "\\[ここ\\]\\(javascript:alert\\(1\\)\\)" in md_line
      and "<img" not in md, "Markdown の説明は、HTML にもリンクにもならない形で書いた")
check(md.splitlines()[0] == "# 写真の書き出し" and "![手順 3](step-03.png)" in md, "見出しと画像のリンクは、ツールが決めた名前だけ")

print("3回目：もう一度書き出す")
r, folder2, plan = run(mode="write", **common)
print(f"    作ったフォルダ：{folder2}・前のフォルダのファイル {len(list(out.iterdir()))} 個")
check(r == OK and folder2 == "写真の書き出し (2)" and len(list(out.iterdir())) == 5, "前のフォルダは上書きせず、「写真の書き出し (2)」を作った")

print("4回目：断る場面")
bad = base / "bad.txt"
cases = (("ない画像", "3.png | x\n"), ("フォルダの外", "../1.png | x\n"), ("形がちがう行", "1.png 説明だけ\n"),
         ("丸が画像の外", "1.png@900,10 | x\n"), ("見えない文字", "1.png | x\u202e\n"))
res = []
for what, body in cases:
    bad.write_text(body, encoding="utf-8")
    r, f, msg = run(input_folder=src, steps_file=bad, output_folder=dst, title="t", mode="write")
    print(f"    {what}： {msg[0]}")
    res.append(r != OK)
r, f, msg = run(input_folder=src, steps_file=steps, output_folder=src, title="t")
print(f"    同じフォルダ： {msg[0]}")
res.append(r != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == ["写真の書き出し", "写真の書き出し (2)"],
      "6 つとも断り、保存先に何も足さなかった")

print("5回目：縦長の画面（553×1200）と 200 文字の説明（2 ページ目）")
src5, dst5 = base / "in5", base / "out5"
src5.mkdir()
dst5.mkdir()
shutil.copy2(src / "1.png", src5 / "1.png")
screen(src5 / "tall.png", 553, 1200, "#2e7d32", (276, 1100))
cap = "新しい成績のソフトでは、最初に学年と組を選んでから、いちばん上の「成績を入れる」を押します。名前の一覧が出たら、点数の欄に数字だけを入れて、最後に右下の「保存」を押してください。保存を押さずにほかの画面へ移ると、入れた点数は消えます。迷ったときは、入れる前に画面を写真に撮っておくと、あとで事務の先生に聞くときに役に立ちます。わからない言葉は、そのままにせず、すぐに職員室で聞いてください。お願いね。"
steps5 = base / "steps5.txt"
steps5.write_text(f"1.png | 「ファイル」メニューを開く\ntall.png | {cap}\n", encoding="utf-8")
print(f"    説明の文字の数：{len(cap)}")
r, folder5, plan = run(input_folder=src5, steps_file=steps5, output_folder=dst5, title="縦長", mode="write")
fit = [l for l in plan if l.startswith("手順 2 の説明")]
show(fit)
m = re.search(r"(\d+)px の字で (\d+)px（枠 (\d+)〜(\d+)px", fit[0])
size5, need5, top5, bottom5 = (int(v) for v in m.groups())
check(r == OK and len(cap) == 200 and bottom5 <= M.PAGE[1] - M.MARGIN and need5 <= M.DESC_H,
      "縦長の画面でも、説明の枠はページの下の余白より上に入り、200 文字が枠の高さに入った")
p5 = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(dst5 / folder5 / "manual.pdf")))
k = p5.get_height() / M.PAGE[1]
for l in p5.get_layers():
    if l.get_name() != "2":
        p5.remove_layer(l)
lay = p5.get_layers()[0]
p5.select_color(Gimp.ChannelOps.REPLACE, lay, Gegl.Color.new("#ffffff"))
Gimp.Selection.invert(p5)
_, ne, _, iy1, _, iy2 = Gimp.Selection.bounds(p5)
ink_bottom = round(iy2 / k)
print(f"    PDF の 2 ページ目：ページ {p5.get_width()}×{p5.get_height()}px で読んだ字や絵のいちばん下 {iy2}px → 150dpi のページで {ink_bottom}px")
check(ne and abs(ink_bottom - (top5 + need5)) <= 6 and ink_bottom < bottom5 - 4,
      "PDF の 2 ページ目でも、説明の最後の行まで枠の中に描かれ、下が切れていない")
Gimp.Selection.none(p5)
p5.flatten()
p5.scale(620, 877)
shots5 = OUT / "manual_tall"
shots5.mkdir()
gimp_io.export_image(p5, shots5 / "step03-manual-tall.png", "png")
p5.delete()

print("記事の画像：PDF の 3 ページ目と同じページ")
for l in pdf_img.get_layers():
    print(f"    レイヤー：{l.get_name()}")
layers = pdf_img.get_layers()
for l in layers[1:]:
    pdf_img.remove_layer(l)
pdf_img.flatten()
pdf_img.scale(620, 877)
shots = OUT / "manual_img"
shots.mkdir()
gimp_io.export_image(pdf_img, shots / "step03-manual.png", "png")
pdf_img.delete()
check((shots / "step03-manual.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-manual.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-manual.png")
    shutil.copy2(shots5 / "step03-manual-tall.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-manual-tall.png")
print("GPM-TEST-OK")
