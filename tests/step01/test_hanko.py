# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-12 はんこ風の画像）
import math, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io

PROC = "plug-in-gpm-hanko"
OK = Gimp.PDBStatusType.SUCCESS
FONT = "Noto Serif CJK JP Bold"
assert Gimp.Font.get_by_name(FONT) is not None, f"テストに使うフォント {FONT} が入っていません（fonts-noto-cjk）"
src, dst = fresh_dirs("hanko", ["step01/photo_gps.jpg"])
photo = load(src / "photo_gps.jpg")          # 開いている画像が変わらないことを見るため


def alpha_map(path):
    e = load(path)
    w, h = e.get_width(), e.get_height()
    layer = e.get_layers()[0]
    data = layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    e.delete()
    return w, h, data


def pixel(data, w, x, y):
    i = (y * w + x) * 4
    return tuple(data[i:i + 4])


def png_chunks(path):
    import struct
    b, pos, out = path.read_bytes(), 8, []
    while pos < len(b):
        n, kind = struct.unpack(">I4s", b[pos:pos + 8])
        out.append(kind.decode("latin-1"))
        pos += 12 + n
    return out


n_images = len(Gimp.get_images())
print("0回目：作った画像を、呼んだ側で受け取る")
proc = Gimp.get_pdb().lookup_procedure(PROC)
cfg = proc.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("stamp-text", "見本")
cfg.set_property("font", FONT)
result = proc.run(cfg)
made = result.index(1)
print("    受け取った画像:", made.get_width(), "x", made.get_height(), made.get_layers()[0].get_name())
check(result.index(0) == OK and made.get_layers()[0].get_name() == "はんこ：見本", "作った画像を、戻り値で受け取れた")
made.delete()
print("1回目：「済」・丸・360px")
st = run_proc(PROC, stamp_text="済", font=FONT, shape="circle", size=360, output_folder=dst)
check(st == OK, "実行が成功した")
out = dst / "hanko-済.png"
check(out.exists(), "hanko-済.png を書き出した")
w, h, data = alpha_map(out)
check((w, h) == (360, 360), "大きさは 360x360")
check(pixel(data, w, 3, 3)[3] == 0, "角は透明")
ring = pixel(data, w, 180, 18)
print("    枠の色:", ring)
check(ring[3] == 255 and abs(ring[0] - 0xC5) < 4 and abs(ring[1] - 0x3D) < 4, "枠は #C53D43")
# 色のついた画素は、枠の輪か、文字を置く四角の中だけにある
m, border = 7, 22
inner = 360 - 2 * m
r_out, r_in = inner / 2, inner / 2 - border
pad = max(2, round(inner * 0.04))
side = math.floor((inner - 2 * border - 2 * pad) / math.sqrt(2))
off = m + (inner - side) // 2
stray, xs, ys = 0, [], []
for y in range(h):
    for x in range(w):
        if data[(y * w + x) * 4 + 3] < 128:
            continue
        d = math.hypot(x + 0.5 - 180, y + 0.5 - 180)
        if r_in - 2 <= d <= r_out + 2:
            continue
        if off - 2 <= x <= off + side + 2 and off - 2 <= y <= off + side + 2:
            xs.append(x); ys.append(y)
            continue
        stray += 1
print(f"    文字を置く四角: {off},{off} 一辺 {side}px／文字の範囲: {min(xs)},{min(ys)}〜{max(xs)},{max(ys)}")
check(stray == 0, "枠と文字の四角の外に、色のついた画素がない")
check(max(max(xs) - min(xs), max(ys) - min(ys)) + 1 >= side * 0.9, "文字は、四角いっぱい（9割以上）に広がっている")
check("eXIf" not in png_chunks(out) and "tEXt" not in png_chunks(out), "PNG に EXIF・文字の情報がない")
check(len(Gimp.get_images()) == n_images + 1, "新しい画像が1つできた")
check((photo.get_width(), photo.get_height()) == (1200, 800) and len(photo.get_layers()) == 1,
      "開いている画像は変わっていない")

print("2回目：同じ指定をもう一度")
run_proc(PROC, stamp_text="済", font=FONT, output_folder=dst)
check((dst / "hanko-済 (2).png").exists(), "上書きせず「(2)」をつけた")

print("3回目：4文字（一鬱一一）・四角")
d3 = OUT / "hanko" / "four"
d3.mkdir()
run_proc(PROC, stamp_text="一鬱一一", font=FONT, shape="square", size=400, output_folder=d3)
w, h, data = alpha_map(d3 / "hanko-一鬱一一.png")
corner = pixel(data, w, 15, 15)
check(corner[3] == 255, "四角なら、角にも枠がある")


def ink(x0, y0, x1, y1):
    return sum(1 for y in range(y0, y1) for x in range(x0, x1) if data[(y * w + x) * 4 + 3] >= 128)


q = {"右上": ink(200, 40, 360, 200), "右下": ink(200, 200, 360, 360),
     "左上": ink(40, 40, 200, 200), "左下": ink(40, 200, 200, 360)}
print("    色のついた画素の数:", q)
check(max(q, key=q.get) == "右下", "2文字目（鬱）は右下：右の列の上から読む順に並んだ")

print("4回目：かすれ")
d4 = OUT / "hanko" / "rough"
d4.mkdir()
for seed in (1, 1, 2):
    run_proc(PROC, stamp_text="済", font=FONT, roughness=4, seed=seed, output_folder=d4)
a = alpha_map(d4 / "hanko-済.png")[2]
b = alpha_map(d4 / "hanko-済 (2).png")[2]
c = alpha_map(d4 / "hanko-済 (3).png")[2]
plain = alpha_map(out)[2]
check(a == b, "同じ番号なら、同じかすれ")
check(a != c and a != plain, "番号を変えると違うかすれ。かすれなしとも違う")

print("5回目：保存先なし")
n_before = len(Gimp.get_images())
st = run_proc(PROC, stamp_text="確認", font=FONT)
check(st == OK and len(Gimp.get_images()) == n_before + 1, "書き出さずに、新しい画像だけを作った")

print("断る場面")
bad = OUT / "hanko" / "bad"
bad.mkdir()
n_before = len(Gimp.get_images())
for props, why in [(dict(stamp_text="か\u3099"), "濁点が別の部品になった「が」"),
                   (dict(stamp_text="確認済印鑑"), "5文字"),
                   (dict(stamp_text="\u202e済"), "向きを変える見えない文字"),
                   (dict(stamp_text="済 印"), "空白"),
                   (dict(stamp_text=""), "空の文字"),
                   (dict(stamp_text="済", color="red"), "#RRGGBB でない色"),
                   (dict(stamp_text="済", font="Noto Serif CJK JP"), "太さのないフォント名"),
                   (dict(stamp_text="済", font='Serif"><b>'), "記号の入ったフォント名")]:
    p = dict(font=FONT, output_folder=bad)
    p.update(props)
    check(run_proc(PROC, **p) != OK, f"{why}は断った")
check(list(bad.iterdir()) == [] and len(Gimp.get_images()) == n_before, "断ったときは、何も書かず、画像も残さない")
for im in Gimp.get_images():            # テストで作った画像を片づける
    im.delete()
print("GPM-TEST-OK")
