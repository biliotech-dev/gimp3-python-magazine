# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-5 透かし）
import hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io

OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
F = FIXTURES / "step01"
src, dst = fresh_dirs("watermark")
base = src.parent
pdir = base / "presets"
pdir.mkdir()
shutil.copy2(F / "alpha.png", pdir / "logo.png")          # 300x500・透明あり
shutil.copy2(F / "bomb.png", pdir / "bomb.png")
os.symlink(F / "alpha.png", pdir / "link.png")


def preset(name, data):
    p = pdir / name
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def run_image(image, path):
    proc = Gimp.get_pdb().lookup_procedure("plug-in-gpm-watermark")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_property("preset-file", Gio.File.new_for_path(str(path)))
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def alpha_in(layer, rx, ry, rw, rh):
    """layer の、画像の (rx, ry, rw, rh) の中にある、透明でない画素の数。"""
    ok, ox, oy = layer.get_offsets()
    x1, y1 = max(rx, ox), max(ry, oy)
    x2, y2 = min(rx + rw, ox + layer.get_width()), min(ry + rh, oy + layer.get_height())
    if x2 <= x1 or y2 <= y1:
        return 0
    data = layer.get_buffer().get(Gegl.Rectangle.new(x1 - ox, y1 - oy, x2 - x1, y2 - y1), 1.0, "R'G'B'A u8",
                                  Gegl.AbyssPolicy.NONE)
    return sum(1 for a in bytes(data)[3::4] if a > 0)


def blank(w, h):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "下地", w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    l.fill(Gimp.FillType.WHITE)
    return img


corner = preset("corner.json", {"text": "© 2026 biliotech", "position": "bottom-right", "size": 4,
                                "opacity": 60, "margin": 3})
tile = preset("tile.json", {"text": "SAMPLE", "position": "tile", "size": 6, "opacity": 25, "gap": 150,
                            "output": {"format": "jpeg", "quality": 90, "suffix": "-wm"}})

print("1回目：右下に文字（開いている画像）")
img = load(F / "photo_gps.jpg")                              # 1200x800
photo = img.get_layers()[0]
before = hashlib.sha256(pixels(photo)).hexdigest()
st, group = run_image(img, corner)
check(st == OK, "実行が成功した")
kids = group.get_children()
t = kids[0]
ok, tx, ty = t.get_offsets()
print(f"    グループ：{group.get_name()}（不透明度 {group.get_opacity():.0f}%）／文字の位置 ({tx}, {ty})・大きさ {t.get_width()}x{t.get_height()}")
check(group.get_name() == "GPM 透かし" and round(group.get_opacity()) == 60, "「GPM 透かし」グループ（不透明度 60%）を足した")
check(t.is_text_layer() and t.get_text() == "© 2026 biliotech", "文字は、あとから直せる文字レイヤーのまま")
check(tx + t.get_width() == 1200 - 24 and ty + t.get_height() == 800 - 24, "右下の端から 24px（短い辺 800 の 3%）の位置")
check(hashlib.sha256(pixels(photo)).hexdigest() == before, "写真のレイヤーの画素は変わっていない")
img.remove_layer(group)
check(len(img.get_layers()) == 1, "グループを消すと、元のレイヤーだけに戻った")
img.delete()

print("2回目：大きさの違う画像に、同じプリセット（失敗談1）")
heights = {}
for w, h in ((1200, 800), (4000, 3000), (640, 480)):
    b = blank(w, h)
    st, g = run_image(b, corner)
    th = g.get_children()[0].get_height()
    heights[(w, h)] = th
    print(f"    {w}x{h}：文字の高さ {th}px（短い辺の {th / min(w, h) * 100:.1f}%）")
    b.delete()
ratios = [heights[k] / min(k) for k in heights]
check(max(ratios) - min(ratios) < 0.01, "短い辺に対する文字の高さの割合が、どの大きさでもほぼ同じ")
print(f"    もし 32px に決めていたら：4000x3000 では短い辺の {32 / 3000 * 100:.1f}%")

print("3回目：真ん中を正方形に切り取ったとき（失敗談2）")
crop = (200, 0, 800, 800)                                      # 1200x800 の真ん中の 800x800
for label, path in (("右下", corner), ("敷きつめ", tile)):
    b = load(F / "photo_gps.jpg")
    st, g = run_image(b, path)
    n = sum(alpha_in(k, *crop) for k in g.get_children())
    total = sum(alpha_in(k, 0, 0, 1200, 800) for k in g.get_children())
    print(f"    {label}：透かしの画素 {total} のうち、切り取ったあとに残るのは {n}（{n / total * 100:.0f}%）")
    if label == "右下":
        check(n < total * 0.3, "右下の透かしは、正方形に切り取ると 3 割も残らない（文字の途中で切れる）")
    else:
        kid = g.get_children()[0]
        check(kid.get_name() == "透かし（敷きつめ）" and (kid.get_width(), kid.get_height()) == (1200, 800),
              "敷きつめは、画像と同じ大きさのレイヤー1枚")
        check(n > total * 0.5, "敷きつめの透かしは、切り取っても半分以上が残る")
    b.delete()

print("4回目：ロゴと文字を左上に")
lt = preset("logo.json", {"text": "biliotech", "logo": "logo.png", "position": "top-left", "size": 10,
                          "opacity": 80, "margin": 2, "color": "#202020"})
b = load(F / "photo_gps.jpg")
st, g = run_image(b, lt)
check(st == OK, "ロゴつきが成功した")
layers = {k.get_name(): k for k in g.get_children()}
logo = layers["ロゴ"]
ok, lx, ly = logo.get_offsets()
print(f"    ロゴ：{logo.get_width()}x{logo.get_height()}・位置 ({lx}, {ly})")
check((logo.get_width(), logo.get_height()) == (48, 80), "ロゴは高さ 80px（短い辺の 10%）に、縦横の比を保って縮んだ（300x500 → 48x80）")
check(lx == 16, "左の端から 16px（2%）")
check(logo.has_alpha() and alpha_in(logo, 0, 0, 1200, 800) < 48 * 80, "ロゴの透明なところは、透明のまま")
b.delete()

print("5回目：フォルダにまとめて")
shutil.copy2(F / "photo_gps.jpg", src / "photo.jpg")
shutil.copy2(F / "portrait.png", src / "portrait.png")
shutil.copy2(F / "rotated.jpg", src / "rotated.jpg")
shutil.copy2(F / "portrait.png", src / ".hidden.png")
os.symlink("/etc/hostname", src / "link.png")
before_src = digest_dir(src)
st = run_proc("plug-in-gpm-watermark-folder", input_folder=src, output_folder=dst, preset_file=tile)
check(st == OK, "フォルダの処理が成功した")
check(digest_dir(src) == before_src, "入力のフォルダは1バイトも変わっていない")
rows = read_report(dst / "gpm-watermark-report.csv")
for r in rows:
    print("   ", r)
result = {r[0]: r for r in rows[1:]}
check(result["photo.jpg"][1:3] == ["OK", "photo-wm.jpg"] and result["rotated.jpg"][3] == "600x800",
      "名前に -wm をつけて書き出した。回転つきの写真は縦にしてから入れた")
check(result[".hidden.png"][1] == "飛ばした" and result["link.png"][1] == "飛ばした", "隠しファイルとリンクは、理由をつけて飛ばした")
out = load(dst / "photo-wm.jpg")
s = gimp_io.metadata_summary(out)
check(not s["gps"] and not s["camera"], "撮影場所・カメラが残っていない")
check(len(out.get_layers()) == 1, "書き出した画像は1枚にまとまっている")
out.delete()
st = run_proc("plug-in-gpm-watermark-folder", input_folder=src, output_folder=dst, preset_file=tile)
check((dst / "photo-wm (2).jpg").exists(), "もう一度動かしても上書きせず「(2)」をつけた")
inner = src / "out"
inner.mkdir()
st = run_proc("plug-in-gpm-watermark-folder", input_folder=src, output_folder=inner, preset_file=tile)
check(st == ERR and list(inner.iterdir()) == [], "保存先が入力の中なら、何もせずに止まった")
inner.rmdir()

print("5回目のつづき：ロゴとプリセットを、入力のフォルダに置いたとき")
src2, dst2 = fresh_dirs("watermark_logo_inside")
shutil.copy2(F / "photo_gps.jpg", src2 / "item.jpg")
shutil.copy2(F / "alpha.png", src2 / "logo.png")
shutil.copy2(F / "alpha.png", src2 / "logo-copy.png")      # 中身がロゴと同じ
inside = src2 / "shop.json"
inside.write_text(json.dumps({"text": "biliotech", "logo": "logo.png", "position": "top-left", "size": 10},
                             ensure_ascii=False), encoding="utf-8")
before_src2 = digest_dir(src2)
st = run_proc("plug-in-gpm-watermark-folder", input_folder=src2, output_folder=dst2, preset_file=inside)
check(st == OK, "入力のフォルダの中のプリセットでも、処理が成功した")
rows2 = read_report(dst2 / "gpm-watermark-report.csv")
for r in rows2:
    print("   ", r)
res2 = {r[0]: r for r in rows2[1:]}
check(res2["logo.png"][1] == "飛ばした" and "ロゴのファイル" in res2["logo.png"][2],
      "ロゴのファイルは、理由をつけて飛ばした")
check(res2["logo-copy.png"][1] == "飛ばした" and "中身が同じ" in res2["logo-copy.png"][2],
      "中身がロゴと同じファイルも、理由をつけて飛ばした")
check(res2["item.jpg"][1] == "OK" and sorted(x.name for x in dst2.iterdir()) == ["gpm-watermark-report.csv", "item-wm.jpg"],
      "写真だけに透かしを入れた（ロゴの書き出しはない）")
check(digest_dir(src2) == before_src2, "入力のフォルダは1バイトも変わっていない")

print("6回目：おかしなプリセット")
b = load(F / "photo_gps.jpg")
bad = {"知らない項目": {"text": "a", "position": "top", "opacty": 50},
       "外を指すロゴ": {"logo": "../logo.png", "position": "top"},
       "絶対パスのロゴ": {"logo": "/etc/passwd", "position": "top"},
       "リンクのロゴ": {"logo": "link.png", "position": "top"},
       "大きすぎるロゴ": {"logo": "bomb.png", "position": "top"},
       "向きを変える文字": {"text": "abc\u202edef", "position": "top"},
       "大きさ 0": {"text": "a", "position": "top", "size": 0},
       "文字もロゴもない": {"position": "top"},
       "敷きつめが多すぎる": {"text": "a", "position": "tile", "size": 1, "gap": 10}}
for label, data in bad.items():
    st, g = run_image(b, preset("bad.json", data))
    check(st == ERR, f"{label}は断った")
check(len(b.get_layers()) == 1, "断ったとき、作りかけのレイヤーを残していない")
b.delete()
print("GPM-TEST-OK")
