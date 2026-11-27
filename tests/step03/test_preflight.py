# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-17 入稿前チェック）。AI ではない手元の計算だけ
import os, sys, struct
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Babl
from gpm_core import gimp_io
PROC = "plug-in-gpm-preflight"
OK = Gimp.PDBStatusType.SUCCESS
CMYK = Path("/usr/share/color/icc/ghostscript/default_cmyk.icc")      # テスト用（Ghostscript に入っている SWOP のプロファイル）
SRGB = Path("/usr/share/color/icc/ghostscript/srgb.icc")
BASE = OUT / "pre"
BASE.mkdir(parents=True)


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
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def show(lines):
    for t in lines:
        print("   ", t)


def mark(lines, label):
    for t in lines:
        if t.startswith("  ") and t[4:].startswith(label + "："):
            return t[2]
    return None


def card(w, h, ppi, band, full_bleed=True):
    """はがきのつもりの絵：水色の背景・まん中に黒い四角。full_bleed=False なら、背景は仕上がりの中だけ（まわりは白）。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    img.set_resolution(ppi, ppi)
    gimp_io.add_rect_layer(img, None, "紙", 0, 0, w, h, "#FFFFFF")
    if full_bleed:
        gimp_io.add_rect_layer(img, None, "背景", 0, 0, w, h, "#A0D2F0")
    else:
        gimp_io.add_rect_layer(img, None, "背景", band, band, w - 2 * band, h - 2 * band, "#A0D2F0")
    gimp_io.add_rect_layer(img, None, "黒い帯", w // 4, h // 3, w // 2, h // 6, "#000000")
    return img


W, H = round(106 / 25.4 * 350), round(154 / 25.4 * 350)           # はがき 100×148mm ＋ 塗り足し 3mm
print(f"はがき（100×148mm）に塗り足し 3mm をつけて 350ppi で作った {W}×{H} の絵（水色の背景・まん中に黒い帯）")

print("1回目：ちゃんと作ったはがきを、CMYK のプロファイルつきで見る")
good = card(W, H, 350, 41)
n_images, n_layers = len(Gimp.get_images()), len(good.get_layers())
st, lines = run(good, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=300, cmyk_profile=CMYK)
show(lines)
check(st == OK and [mark(lines, k) for k in ("解像度", "大きさと塗り足し", "透明なところ", "塗り足しの帯", "総インキ量")] == ["○"] * 5,
      "解像度・大きさ・透明・塗り足しの帯・総インキ量は、どれも目安を満たした")
check(lines[-1].startswith("結果は目安です"), "最後に「目安」と書いた（合格とは言わない）")
check(len(Gimp.get_images()) == n_images and len(good.get_layers()) == n_layers, "開いている画像は変えず、複製も残していない")

print("2回目：半分の大きさ・72ppi・背景が仕上がりの中だけ、のはがきを、総インキ量の目安 280% で見る")
bad = card(W // 2, H // 2, 72, 20, full_bleed=False)
st, lines = run(bad, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=280, cmyk_profile=CMYK)
show(lines)
check(st == OK and mark(lines, "解像度") == "×" and mark(lines, "画像に書かれた解像度") == "△", "実際の解像度が足りない（×）、書かれた数字も違う（△）")
check(mark(lines, "塗り足しの帯") == "△", "塗り足しの帯が白いままなのを見つけた")
check(mark(lines, "総インキ量") == "×", "黒い帯の総インキ量が、目安 280% を超えた")

print("3回目：透明なところがあり、CMYK のプロファイルを選ばずに見る")
clear = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
clear.set_resolution(350, 350)
gimp_io.add_rect_layer(clear, None, "背景", 0, 0, W, H // 2, "#A0D2F0")
st, lines = run(clear, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=300)
show(lines)
check(st == OK and mark(lines, "透明なところ") == "×" and mark(lines, "総インキ量") == "－", "透明なところは ×、プロファイルなしの総インキ量は測らない（－）")
clear.delete()

print("4回目：断る場面")
st, lines = run(good, paper_size="hagaki", cmyk_profile=SRGB)
print("    RGB のプロファイル：", lines[0])
check(st != OK, "CMYK でないプロファイルは断った")
txt = BASE / "not-icc.icc"
txt.write_text("これは ICC ではありません", encoding="utf-8")
st, lines = run(good, paper_size="hagaki", cmyk_profile=txt)
print("    ICC でないファイル：", lines[0])
check(st != OK, "ICC でないファイルは断った")
huge = Gimp.Image.new(8000, 6000, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(huge, None, "小さい", 0, 0, 10, 10, "#000000")
st, lines = run(huge, paper_size="a3")
print("    8000×6000 の画像：", lines[0])
check(st != OK, "大きすぎる画像は、読む前に断った")
huge.delete()
hidden = card(200, 300, 350, 5)
for l in hidden.get_layers():
    l.set_visible(False)
st, lines = run(hidden, paper_size="hagaki")
print("    見えるレイヤーがない：", lines[0])
check(st != OK, "見えるレイヤーがなければ断った")
hidden.delete()

print("5回目：総インキ量が 300% を超えるプロファイル（テスト用にその場で作った、墨に置きかえないもの）で、目安 300% のまま見る")
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests", "step03"))
import cmyk_testprofile
heavy = Path(cmyk_testprofile.write(BASE / "gpm-test-cmyk.icc"))
n_images = len(Gimp.get_images())
st, lines = run(good, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=300, cmyk_profile=heavy)
show([t for t in lines if "総インキ量" in t or t.startswith("入稿前チェック")])
check(st == OK and mark(lines, "総インキ量") == "×", "目安 300% のままで、総インキ量の × が出た（黒い帯が 400%）")
check(len(Gimp.get_images()) == n_images and len(good.get_layers()) == n_layers, "× のときも、開いている画像は変えていない")

print("失敗 1：画像に書かれた解像度だけを見た")
tag72 = card(W, H, 72, 41)
_ok, xr, yr = tag72.get_resolution()
print(f"    書かれた解像度 {xr:.0f}ppi で印刷の大きさを出すと：{W / xr * 25.4:.1f}×{H / yr * 25.4:.1f}mm")
st, lines = run(tag72, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=300, cmyk_profile=CMYK)
show([t for t in lines if "解像度" in t])
tag72.delete()

print("失敗 2：CMYK のプロファイルを使わずに、総インキ量を出した")
fmt_rgb = Babl.format("R'G'B' u8")
prof = Gimp.ColorProfile.new_from_file(Gio.File.new_for_path(str(CMYK)))
with_icc = Babl.format_with_space("CMYK float", prof.get_space(Gimp.ColorRenderingIntent.RELATIVE_COLORIMETRIC))
naive = Babl.format("CMYK float")
for rgb in ((0, 0, 0), (160, 210, 240)):
    c = Gegl.Color.new("black")
    c.set_bytes(fmt_rgb, GLib.Bytes.new(bytes(rgb)))
    a = struct.unpack("<4f", bytes(c.get_bytes(naive).get_data()))
    b = struct.unpack("<4f", bytes(c.get_bytes(with_icc).get_data()))
    print(f"    {rgb}：プロファイルなし {' '.join(f'{v * 100:.0f}' for v in a)}（合計 {sum(a) * 100:.0f}%）・SWOP のプロファイル {' '.join(f'{v * 100:.0f}' for v in b)}（合計 {sum(b) * 100:.0f}%）")

print("失敗 3：キャンバスの大きさだけで、塗り足しを見た")
band_img = card(W, H, 350, 41, full_bleed=False)
print(f"    キャンバス：{band_img.get_width()}×{band_img.get_height()}（はがき＋塗り足し 3mm の 350ppi は {W}×{H}）")
st, lines = run(band_img, paper_size="hagaki", bleed_mm=3.0, min_ppi=350, tac_limit=300, cmyk_profile=CMYK)
show([t for t in lines if "大きさと塗り足し" in t or "塗り足しの帯" in t])
band_img.delete()
good.delete()
bad.delete()
print("GPM-TEST-OK")
