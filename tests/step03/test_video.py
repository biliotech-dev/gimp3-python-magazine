# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-29 動画をレイヤーで開く・レイヤーを動画に書き出す）。AI ではない手元の操作だけ
# 動画は、テストの中で ffmpeg の試験用の絵（testsrc）から作る。ffmpeg がなければ飛ばす
import os, shutil, socket, subprocess, sys, tempfile, threading
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, videoio
PROC_OPEN, PROC_EXPORT = "plug-in-gpm-video-open", "plug-in-gpm-video-export"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "video"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
if not FF or not FP:
    skip("ffmpeg がありません")


def ff(*args, cwd=None):
    return subprocess.run([FF, "-hide_banner", "-nostdin", "-v", "error", *args], cwd=cwd, capture_output=True, text=True)


def make_clip(path, size, seconds, rate=30):
    r = ff("-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}", "-t", str(seconds),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(path))
    assert r.returncode == 0, r.stderr


def run_open(path, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC_OPEN)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("video", Gio.File.new_for_path(str(path)))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


def run_export(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC_EXPORT)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def stream(path):
    r = subprocess.run(videoio.stream_args(FP, Path(path)), capture_output=True, text=True)
    return videoio.parse_stream(r.stdout)


def temp_dirs():
    return {p.name for p in Path(tempfile.gettempdir()).glob("gpm-video-*")}


def color_layer(img, name, color, w, h):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return l


print("1回目：3 秒の動画（clip.mp4、160×90、30 fps）。既定の「見るだけ」")
CLIP = BASE / "clip.mp4"
make_clip(CLIP, "160x90", 3)
st, lines, img = run_open(CLIP, start=0.5, length=1.0, fps=10.0)
for t in lines:
    print("    " + t)
check(st == OK and "まだ開いていません" in lines[0] and img is None, "見るだけのときは、画像を開いていない")
check("10 枚" in lines[2] and "1 枚 100ms" in lines[2], "0.5 秒から 1 秒を 1 秒に 10 枚で：10 枚、1 枚 100ms")
menus = [list(Gimp.get_pdb().lookup_procedure(p).get_menu_paths()) for p in (PROC_OPEN, PROC_EXPORT)]
print(f"    メニューの場所：{menus}")
check(menus == [["<Image>/File/GPM"], ["<Image>/File/GPM"]], "開くツールも書き出すツールも「ファイル」")

print("2回目：開く")
before = temp_dirs()
st, lines, img = run_open(CLIP, start=0.5, length=1.0, fps=10.0, preview=False)
print("    " + lines[0])
names = [l.get_name() for l in reversed(img.get_layers())]
print(f"    レイヤー（1 枚目から）：{names[:3]} … {names[-1]}")
check(st == OK and len(names) == 10 and names[0] == "フレーム 001 (100ms)" and names[-1] == "フレーム 010 (100ms)",
      "10 枚のレイヤー。いちばん下が 1 枚目、名前に (100ms)")
check((img.get_width(), img.get_height()) == (160, 90) and temp_dirs() == before, "大きさは動画と同じ。一時フォルダは消した")

print("3回目：開いた画像を MP4 と WebM に書き出し、ffprobe で読み直す")
st, lines = run_export(img, output_folder=BASE)
print("    " + lines[0])
print("    " + lines[1])
check(st == OK and "まだ書き出していません" in lines[0] and not list(BASE.glob("*.webm")), "見るだけのときは、書き出していない")
st, lines = run_export(img, output_folder=BASE, preview=False)
st2, lines2 = run_export(img, output_folder=BASE, preview=False)
st3, lines3 = run_export(img, output_folder=BASE, preview=False, format="webm")
for t in (lines[0], lines2[0], lines3[0]):
    print("    " + t)
got = sorted(p.name for p in BASE.glob("video*"))
s1, s3 = stream(BASE / "video.mp4"), stream(BASE / "video.webm")
print(f"    できたファイル：{got}")
print(f"    video.mp4：{s1}")
print(f"    video.webm：{s3}")
check(st == st2 == st3 == OK and got == ["video (2).mp4", "video.mp4", "video.webm"], "2 回目は上書きせず「(2)」にした")
check(s1["frames"] == 10 and s1["fps"] == 10 and s1["duration"] == 1.0 and (s1["width"], s1["height"]) == (160, 90)
      and s3["frames"] == 10, "10 フレーム、10 fps、1 秒、160×90（WebM も 10 フレーム）")

print("4回目：フレームごとに時間がちがう 3 枚（500・100・1000ms）、101×75（奇数の大きさ）")
odd = Gimp.Image.new(101, 75, Gimp.ImageBaseType.RGB)
for n, c in (("赤 (500ms)", "#e74c3c"), ("緑 (100ms)", "#2ecc71"), ("青 (1000ms)", "#3498db")):
    color_layer(odd, n, c, 101, 75)
odd.set_file(Gio.File.new_for_path(str(BASE / "odd.xcf")))
st, lines = run_export(odd, output_folder=BASE, preview=False)
for t in lines[:2]:
    print("    " + t)
s = stream(BASE / "odd.mp4")
print(f"    odd.mp4：{s}")
check(st == OK and (s["width"], s["height"]) == (102, 76) and s["frames"] == 16 and s["duration"] == 1.6,
      "102×76 にそろえ、1 フレーム 100ms で 5＋1＋10＝16 フレーム、1.6 秒")
odd.delete()

print("5回目：断る場面")
secret = BASE / "secret.png"
red = Gimp.Image.new(64, 48, Gimp.ImageBaseType.RGB)
color_layer(red, "秘密", "#ff00ff", 64, 48)
gimp_io.export_image(red, secret, "png")
red.delete()
concat = BASE / "present.mp4"
concat.write_text("ffconcat version 1.0\nfile secret.png\n", encoding="utf-8")
fake = BASE / "fake.mp4"
fake.write_text("これは動画ではありません", encoding="utf-8")
LONG = BASE / "long.mp4"
make_clip(LONG, "64x48", 60)
(BASE / "clip-link.mp4").symlink_to(CLIP)
(BASE / "dl").mkdir()
(BASE / "linkdir").symlink_to(BASE / "dl")
shutil.copyfile(CLIP, BASE / "dl" / "clip.mp4")
hits = []
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(5)
srv.settimeout(0.2)
port = srv.getsockname()[1]
stop = threading.Event()


def listen():
    while not stop.is_set():
        try:
            c, _ = srv.accept()
            hits.append(1)
            c.close()
        except OSError:
            pass


th = threading.Thread(target=listen, daemon=True)
th.start()
net = BASE / "net.mp4"
net.write_text(f"ffconcat version 1.0\nfile http://127.0.0.1:{port}/a.png\n", encoding="utf-8")
hls = BASE / "hls.mp4"
hls.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1.0,\nhttp://127.0.0.1:{port}/seg.ts\n#EXT-X-ENDLIST\n",
               encoding="utf-8")
cases = [("中身が concat の台本の present.mp4", concat, {}), ("中身が文字の fake.mp4", fake, {}),
         ("60 秒の long.mp4 を最後まで 1 秒に 30 枚", LONG, {"length": 0.0, "fps": 30.0}),
         ("リンクの clip-link.mp4", BASE / "clip-link.mp4", {}),
         ("ネットの場所を書いた台本の net.mp4", net, {}),
         ("ネットの場所を書いた HLS の hls.mp4", hls, {}),
         ("ffmpeg の場所に別のプログラム", CLIP, {"ffmpeg": "/bin/sh"})]
bad = []
for label, p, kw in cases:
    st, lines, img2 = run_open(p, preview=False, **kw)
    print(f"    {label}： {lines[0]}")
    bad.append(st != OK and img2 is None)
for p in (net, hls):                                   # 守りなしの呼び方でも、つなぎに行くか
    ff("-i", p.name, "-frames:v", "1", "-y", "net_naive.png", cwd=BASE)
stop.set()
th.join()
srv.close()
print(f"    127.0.0.1 へのつなぎ（このツールと、守りなしの ffmpeg の両方で）：{len(hits)} 回")
check(all(bad) and temp_dirs() == before, "7 つとも、取り出す前に断った（一時フォルダも残っていない）")
check(not hits, "ネットの場所を書いたファイルでも、ネットにはつながなかった")
st, lines, img2 = run_open(BASE / "linkdir" / "clip.mp4")
print("    上のフォルダがリンクの linkdir/clip.mp4（Mac の /tmp や Dropbox の形）： " + lines[1])
print("    " + lines[-1].replace(str(BASE), "（テストのフォルダ）"))
check(st == OK and "本当の場所" in lines[-1] and lines[-1].endswith("（上のフォルダのリンクを解きました）"),
      "選んだファイルより上のリンクは断らず、本当の場所に直して読む")
r = subprocess.run(videoio.probe_args(FP, concat), capture_output=True, text=True)
print(f"    このツールの ffprobe の引数で present.mp4 を調べる：終了コード {r.returncode}・"
      f"{'Format not on whitelist' if 'not on whitelist' in r.stderr else r.stderr[:60]}")
check(r.returncode != 0 and "not on whitelist" in r.stderr, "形式を調べる段階で、concat の台本を開かなかった（clip.mp4 は 2回目で開けた）")

print("失敗 1：拡張子が .mp4 なら動画だと決めて、そのまま ffmpeg に渡した")
r = ff("-i", "present.mp4", "-frames:v", "1", "-y", "naive.png", cwd=BASE)
probe = subprocess.run([FP, "-v", "error", "-show_entries", "format=format_name", "-of", "csv=p=0", "present.mp4"],
                       cwd=BASE, capture_output=True, text=True).stdout.strip()
print(f"    present.mp4 の中身：{concat.read_text(encoding='utf-8').splitlines()}")
print(f"    ffprobe が読んだ形式：{probe}・ffmpeg の終了コード：{r.returncode}")
same = (BASE / "naive.png").exists() and r.returncode == 0


def color_of(png):
    nimg = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(png)))
    px = bytes(nimg.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(10, 10, 1, 1), 1.0, "R'G'B'A u8",
                                                      Gegl.AbyssPolicy.NONE))
    nimg.delete()
    return px[:3].hex()


px = color_of(BASE / "naive.png")
print(f"    取り出した 1 枚目の色：#{px}（同じフォルダの secret.png は #ff00ff）")
(BASE / "sub").mkdir()
for name, color in (("sub/secret2.png", "#00ff00"), ("IMG_0001.png", "#0000ff"), ("写真.png", "#ffff00")):
    im = Gimp.Image.new(64, 48, Gimp.ImageBaseType.RGB)
    color_layer(im, "絵", color, 64, 48)
    gimp_io.export_image(im, BASE / name, "png")
    im.delete()
    (BASE / "other.mp4").write_text(f"ffconcat version 1.0\nfile {name}\n", encoding="utf-8")
    (BASE / "other.png").unlink(missing_ok=True)
    r2 = ff("-i", "other.mp4", "-frames:v", "1", "-y", "other.png", cwd=BASE)
    got = f"#{color_of(BASE / 'other.png')} が出た" if r2.returncode == 0 and (BASE / "other.png").exists() else \
        f"断った（{'Unsafe file name' if 'Unsafe file name' in r2.stderr else r2.stderr.strip()[-40:]}）"
    print(f"    台本に「file {name}」（{color}）： {got}")
st, lines, _ = run_open(concat, preview=False)
print(f"    このツール： {lines[0]}")
check(same and px == "ff00ff" and st != OK, "そのままだと同じフォルダの secret.png の絵が出た。このツールは形式を調べて断った")

print("失敗 2：奇数の大きさのまま、MP4（H.264）に書き出した")
work = BASE / "odd_naive"
work.mkdir()
ff("-f", "lavfi", "-i", "color=c=red:size=101x75", "-frames:v", "3", "%06d.png", cwd=work)
r = ff("-framerate", "10", "-i", "%06d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", "out.mp4", cwd=work)
err = [l for l in r.stderr.splitlines() if "divisible" in l]
print(f"    終了コード：{r.returncode}・{err[0].split('] ')[-1] if err else r.stderr[:80]}")
print(f"    out.mp4 ができたか：{(work / 'out.mp4').exists() and (work / 'out.mp4').stat().st_size > 0}")
check(r.returncode != 0 and err, "H.264（yuv420p）は幅と高さが偶数でないと書けない。このツールは 102×76 にそろえた（4回目）")

print("失敗 3：取り出す枚数を決めずに、全部取り出した")
work = BASE / "all_naive"
work.mkdir()
r = ff("-i", str(LONG), "%06d.png", cwd=work)
n = len(list(work.glob("*.png")))
print(f"    60 秒の動画から：{n} 枚の PNG（64×48 でこの数。1920×1080 なら 1 枚 約 8MB のレイヤーが {n} 枚）")
st, lines, _ = run_open(LONG, length=0.0, fps=30.0, preview=False)
print(f"    このツール： {lines[0]}")
check(n == 1800 and st != OK and "1800 枚" in lines[0], "そのままだと 1800 枚。このツールは、取り出す前に数えて断った")
shutil.rmtree(work)

print("記事の画像：上は開いたレイヤーの 1・4・7・10 枚目、下は書き出した video.mp4 をこのツールで開き直した同じフレーム")
st, lines, back = run_open(BASE / "video.mp4", start=0.0, length=0.0, fps=10.0, preview=False)
top = list(reversed(img.get_layers()))
bottom = list(reversed(back.get_layers()))
sheet = Gimp.Image.new(4 * 170 + 10, 2 * 130 + 20, Gimp.ImageBaseType.RGB)
paper = color_layer(sheet, "紙", "#eeeeee", sheet.get_width(), sheet.get_height())
for row, (src, label) in enumerate(((top, "開いた"), (bottom, "書き出した MP4"))):
    for col, idx in enumerate((0, 3, 6, 9)):
        c = Gimp.Layer.new_from_drawable(src[idx], sheet)
        sheet.insert_layer(c, None, 0)
        c.set_offsets(10 + col * 170, 10 + row * 135)
        t = Gimp.TextLayer.new(sheet, f"{label} {idx + 1} 枚目", Gimp.Font.get_by_name("Sans-serif"), 14.0, Gimp.Unit.pixel())
        sheet.insert_layer(t, None, 0)
        t.set_color(Gegl.Color.new("#222222"))
        t.set_offsets(12 + col * 170, 104 + row * 135)
shots = OUT / "video_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-video.png", "png")
d.delete()
check(st == OK and len(bottom) == 10 and (shots / "step03-video.png").exists(), "書き出した MP4 を開き直すと、10 枚に戻った")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-video.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-video.png")
sheet.delete()
back.delete()
img.delete()
print("GPM-TEST-OK")
