# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-30 タイムラプス）。AI ではない手元の操作だけ
# 動画にするところは ffmpeg を使う。ffmpeg がなければ飛ばす
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, GObject, Gegl, Gio
from gpm_core import gimp_io, imageinfo, videoio
PROC_SNAP, PROC_EXPORT = "plug-in-gpm-timelapse-snap", "plug-in-gpm-timelapse-export"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "timelapse"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
if not FF or not FP:
    skip("ffmpeg がありません")


def ff(*args, cwd=None):
    return subprocess.run([FF, "-hide_banner", "-nostdin", "-v", "error", *args], cwd=cwd, capture_output=True, text=True)


def run(name, image, **props):
    proc = Gimp.get_pdb().lookup_procedure(name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def stream(path):
    r = subprocess.run(videoio.stream_args(FP, Path(path)), capture_output=True, text=True)
    return videoio.parse_stream(r.stdout)


def frames_rgb(path, w, h):
    """動画の全フレームを RGB のバイト列で（確かめ用）。"""
    r = subprocess.run([FF, "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:"],
                       capture_output=True)
    n = w * h * 3
    return [r.stdout[i:i + n] for i in range(0, len(r.stdout), n)]


def blue_width(frame, w, y):
    """y の行で、青い画素の左はしから右はしまでの幅。"""
    xs = [x for x in range(w) if frame[(y * w + x) * 3 + 2] > 150 and frame[(y * w + x) * 3] < 100]
    return (max(xs) - min(xs) + 1) if xs else 0


def rect(img, name, color, x, y, w, h):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    l.set_offsets(x, y)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return l


def temp_dirs():
    return {p.name for p in Path(tempfile.gettempdir()).glob("gpm-timelapse-*")}


print("1回目：描きながら 5 回記録する（poster 100%.xcf、160×90。4 回目の前に、横 80 に切りぬいた）")
img = Gimp.Image.new(160, 90, Gimp.ImageBaseType.RGB)
rect(img, "紙", "#ffffff", 0, 0, 160, 90)
XCF = BASE / "poster 100%.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(XCF)), None)
steps = [("白い紙", None), ("赤い四角", ("#e74c3c", 10, 10, 40, 40)), ("青い四角（30×30）", ("#2060e0", 100, 30, 30, 30)),
         ("右の 80×90 に切りぬく", "crop"), ("緑の帯", ("#2ecc71", 5, 70, 70, 12))]
got = []
for label, s in steps:
    if s == "crop":
        img.crop(80, 90, 80, 0)
    elif s:
        rect(img, label, *s)
    n_layers = len(img.get_layers())
    st, lines = run(PROC_SNAP, img)
    got.append(st == OK and len(img.get_layers()) == n_layers)
    print(f"    {label}： {lines[0]}")
FOLDER = BASE / "poster 100%-timelapse"
names = sorted(p.name for p in FOLDER.iterdir())
print(f"    記録のフォルダ：{FOLDER.name}　{names}")
check(all(got) and names == ["0001.png", "0002.png", "0003.png", "0004.png", "0005.png"],
      "XCF の横のフォルダに 0001〜0005。元の画像のレイヤーは変えていない")
menus = [list(Gimp.get_pdb().lookup_procedure(p).get_menu_paths()) for p in (PROC_SNAP, PROC_EXPORT)]
print(f"    メニューの場所：{menus}")
check(menus == [["<Image>/File/GPM"], ["<Image>/File/GPM"]], "記録するツールも書き出すツールも「ファイル」")
sig = list(GObject.signal_list_names(Gimp.Image))
print(f"    GIMP の画像（Gimp.Image）が、変わったことをプラグインに知らせるしくみ（シグナル）：{sig}")
check(sig == [], "絵が変わるたびに呼ばれるしくみはない。記録は手で押す")
probe = Gimp.Image.new(32, 32, Gimp.ImageBaseType.RGB)
rect(probe, "紙", "#ffffff", 0, 0, 32, 32)
probe.clean_all()
dirty = [probe.is_dirty()]
rect(probe, "1 回目", "#ff0000", 0, 0, 8, 8)
dirty.append(probe.is_dirty())
rect(probe, "2 回目", "#0000ff", 8, 8, 8, 8)
dirty.append(probe.is_dirty())
probe.delete()
print(f"    分かるのは is_dirty だけ：保存したのと同じ状態（clean_all）{dirty[0]}・1 回描く {dirty[1]}・もう 1 回描く {dirty[2]}")
print(f"    プラグインを開いたままにするしくみ（Gimp.PlugIn.persistent_enable）：{'ある' if hasattr(Gimp.PlugIn, 'persistent_enable') else 'ない'}")
check(dirty == [False, True, True] and hasattr(Gimp.PlugIn, "persistent_enable"),
      "is_dirty は 1 回目から True のまま。常駐はできるが、変化は自分で見に行くしかない")

print("2回目：3 枚目の記録を消してから、もう 1 回記録する")
(FOLDER / "0003.png").unlink()
st, lines = run(PROC_SNAP, img)
print("    " + lines[0])
names = sorted(p.name for p in FOLDER.iterdir())
print(f"    記録のフォルダ：{names}")
check(st == OK and names == ["0001.png", "0002.png", "0004.png", "0005.png", "0006.png"],
      "消した 0003 は使わず、いちばん大きい番号の次の 0006 にした")
big = Gimp.Image.new(4000, 3000, Gimp.ImageBaseType.RGB)
rect(big, "紙", "#ffffff", 0, 0, 4000, 3000)
big.set_file(Gio.File.new_for_path(str(BASE / "big.xcf")))
st, lines = run(PROC_SNAP, big)
print("    4000×3000 の画像： " + lines[0])
check(st == OK and "1920×1440" in lines[0], "大きい画像は、長い辺 1920 に縮めて記録した")
big.delete()

print("3回目：動画に書き出す（既定の「見るだけ」→ MP4 を 2 回）")
before = temp_dirs()
st, lines = run(PROC_EXPORT, img)
for t in lines:
    print("    " + t)
check(st == OK and "まだ書き出していません" in lines[0] and not list(BASE.glob("*.mp4")), "見るだけのときは、書き出していない")
st, lines = run(PROC_EXPORT, img, preview=False)
st2, lines2 = run(PROC_EXPORT, img, preview=False)
print("    " + lines[0])
print("    " + lines2[0])
got = sorted(p.name for p in BASE.glob("*.mp4"))
s = stream(BASE / "poster 100%-timelapse.mp4")
print(f"    できたファイル：{got}")
print(f"    poster 100%-timelapse.mp4：{s}")
check(st == st2 == OK and got == ["poster 100%-timelapse (2).mp4", "poster 100%-timelapse.mp4"] and temp_dirs() == before,
      "2 回目は上書きせず「(2)」にした。一時フォルダは消した")
check((s["width"], s["height"]) == (160, 90) and s["frames"] == 9 and s["duration"] == 1.8,
      "160×90、記録 5 枚＝200ms×4＋最後の 1000ms（5 フレーム）で 9 フレーム、1.8 秒")
fr = frames_rgb(BASE / "poster 100%-timelapse.mp4", 160, 90)
w4 = blue_width(fr[3], 160, 45)
left = fr[3][(45 * 160 + 5) * 3:(45 * 160 + 5) * 3 + 3]
print(f"    4 枚目（切りぬいたあと）：青い四角の幅 {w4} 画素、左はしの色 #{left.hex()}")
check(28 <= w4 <= 32 and min(left) > 230, "切りぬいた記録は、伸ばさずに真ん中に置いた（左右は白）")

print("4回目：断る場面")
cases = []
new = Gimp.Image.new(64, 48, Gimp.ImageBaseType.RGB)
rect(new, "紙", "#ffffff", 0, 0, 64, 48)
st, lines = run(PROC_SNAP, new)
print(f"    保存していない画像で記録： {lines[0]}")
cases.append(st != OK)
(BASE / "elsewhere").mkdir()
os.symlink(BASE / "elsewhere", BASE / "link-timelapse")
new.set_file(Gio.File.new_for_path(str(BASE / "link.xcf")))
st, lines = run(PROC_SNAP, new)
print(f"    記録のフォルダがリンク： {lines[0]}")
cases.append(st != OK and not list((BASE / "elsewhere").iterdir()))
new.set_file(Gio.File.new_for_path(str(BASE / "one.xcf")))
run(PROC_SNAP, new)
st, lines = run(PROC_EXPORT, new, preview=False)
print(f"    記録が 1 枚だけ： {lines[0]}")
cases.append(st != OK)
st, lines = run(PROC_EXPORT, img, preview=False, ffmpeg="/bin/sh")
print(f"    ffmpeg の場所に別のプログラム： {lines[0]}")
cases.append(st != OK)
new.delete()
check(all(cases) and temp_dirs() == before, "4 つとも断った（リンク先にも書いていない）")
(BASE / "private" / "tmp").mkdir(parents=True)
os.symlink(BASE / "private" / "tmp", BASE / "tmp")
new = Gimp.Image.new(64, 48, Gimp.ImageBaseType.RGB)
rect(new, "紙", "#ffffff", 0, 0, 64, 48)
new.set_file(Gio.File.new_for_path(str(BASE / "tmp" / "p.xcf")))
st, lines = run(PROC_SNAP, new)
print("    上のフォルダがリンク（Mac の /tmp → /private/tmp の形。tmp/p.xcf）： " + lines[0])
print("    " + lines[-1].replace(str(BASE), "（テストのフォルダ）"))
made = sorted(p.name for p in (BASE / "private" / "tmp" / "p-timelapse").iterdir())
print(f"    private/tmp/p-timelapse の中：{made}")
new.delete()
check(st == OK and made == ["0001.png"], "選んだ場所より上のリンクは、本当の場所に直して記録した")

PLAIN = BASE / "plain"
PLAIN.mkdir()
print("失敗 1：記録のフォルダを、そのまま ffmpeg の番号の形（%04d.png）で渡した")
r = ff("-framerate", "5", "-i", f"{FOLDER.name}/%04d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(PLAIN / "a.mp4"),
       cwd=BASE)
last = [l for l in r.stderr.splitlines() if l.strip()]
print(f"    フォルダの名前：{FOLDER.name}")
print(f"    終了コード：{r.returncode}・{last[-1] if last else ''}")
check(r.returncode != 0 and not (PLAIN / "a.mp4").exists(), "名前の「%」を番号の形と読まれて、記録が 1 枚も見つからなかった")

print("失敗 2：「%」のないフォルダにコピーして渡した（3 枚目を消した抜けがある）")
GAP = PLAIN / "gap"
GAP.mkdir()
for p in sorted(FOLDER.glob("*.png")):
    shutil.copyfile(p, GAP / p.name)
r = ff("-framerate", "5", "-i", "%04d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", "out.mp4", cwd=GAP)
sg = stream(GAP / "out.mp4")
print(f"    フォルダの中：{sorted(p.name for p in GAP.glob('*.png'))}")
print(f"    終了コード：{r.returncode}・できた動画のフレーム：{sg['frames']} 枚")
check(r.returncode == 0 and sg["frames"] == 2, "エラーなしで、抜けの前の 2 枚だけの動画になった")

print("失敗 3：抜けのない番号に並べ直して渡した（3 枚目から大きさがちがう）")
SEQ = PLAIN / "seq"
SEQ.mkdir()
for i, p in enumerate(sorted(FOLDER.glob("*.png")), 1):
    shutil.copyfile(p, SEQ / f"{i:04d}.png")
r = ff("-framerate", "5", "-i", "%04d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", "out.mp4", cwd=SEQ)
ss = stream(SEQ / "out.mp4")
nf = frames_rgb(SEQ / "out.mp4", ss["width"], ss["height"])
nw4 = blue_width(nf[2], ss["width"], 45)
sz = [imageinfo.read_image_info(p) for p in sorted(SEQ.glob("*.png"))]
print(f"    記録の大きさ：{['%d×%d' % (i.width, i.height) for i in sz]}")
print(f"    終了コード：{r.returncode}・動画：{ss['width']}×{ss['height']}、{ss['frames']} フレーム")
print(f"    3 枚目（切りぬいたあと）の青い四角の幅：{nw4} 画素（元は 30 画素）")
check(r.returncode == 0 and nw4 >= 55, "エラーなしで、切りぬいたあとの記録が横に 2 倍に伸びた")

print("記事の画像：上はこのツールの動画、下はそのまま ffmpeg に渡した動画（失敗 3）の、どちらも 1〜4 枚目")
sheet = Gimp.Image.new(4 * 170 + 10, 2 * 130 + 20, Gimp.ImageBaseType.RGB)
rect(sheet, "紙", "#eeeeee", 0, 0, sheet.get_width(), sheet.get_height())
shots = OUT / "timelapse_photo"
shots.mkdir(exist_ok=True)
for row, (src, idxs, label) in enumerate(((BASE / "poster 100%-timelapse.mp4", (0, 1, 2, 3), "このツール"),
                                          (SEQ / "out.mp4", (0, 1, 2, 3), "ffmpeg に直接"))):
    tmp = shots / f"row{row}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    ff("-i", str(src), "%06d.png", cwd=tmp)
    for col, idx in enumerate(idxs):
        l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, sheet, Gio.File.new_for_path(str(tmp / f"{idx + 1:06d}.png")))
        sheet.insert_layer(l, None, 0)
        l.set_offsets(10 + col * 170, 10 + row * 135)
        t = Gimp.TextLayer.new(sheet, f"{label} {idx + 1} 枚目", Gimp.Font.get_by_name("Sans-serif"), 14.0, Gimp.Unit.pixel())
        sheet.insert_layer(t, None, 0)
        t.set_color(Gegl.Color.new("#222222"))
        t.set_offsets(12 + col * 170, 104 + row * 135)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-timelapse.png", "png")
d.delete()
check((shots / "step03-timelapse.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-timelapse.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-timelapse.png")
sheet.delete()
img.delete()
print("GPM-TEST-OK")
