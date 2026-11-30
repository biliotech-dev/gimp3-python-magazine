# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-5 髪・肌・服を選ぶ）。AI のモデルは使わない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, selectai as S, pngio
PROC = "plug-in-gpm-parts"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("parts")
NOTE = S.NOTE


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    if drawables:
        cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), 0, [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def show(lines):
    for l in lines:
        print("    " + l)


def solid(w, h, rgb):
    r, g, b = rgb
    return bytes([r, g, b, 255] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, 255))
    return bytes(px)


def make_img(w, h, data, name="見本"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", data)
    buf.flush()
    layer.update(0, 0, w, h)
    return img, layer


def layer_hash(layer):
    w, h = layer.get_width(), layer.get_height()
    return hashlib.sha256(bytes(layer.get_buffer().get(
        Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def sel_val(img, x, y):
    return Gimp.Selection.value(img, x, y)


def add_preview(dest, src_img, x, y, tw, th, name):
    tmp = Gimp.Image.new(src_img.get_width(), src_img.get_height(), Gimp.ImageBaseType.RGB)
    vis = Gimp.Layer.new_from_visible(src_img, tmp, name)
    tmp.insert_layer(vis, None, 0)
    tmp.scale(tw, th)
    copied = Gimp.Layer.new_from_visible(tmp, dest, name)
    dest.insert_layer(copied, None, 0)
    copied.set_offsets(x, y)
    tmp.delete()


def layer_image(layer):
    w, h = layer.get_width(), layer.get_height()
    im = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    ly = Gimp.Layer.new(im, "元", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    im.insert_layer(ly, None, 0)
    raw = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    buf = ly.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", raw)
    buf.flush()
    ly.update(0, 0, w, h)
    return im


def save_pair(img, layer, path, title, right_caption="選択を重ねた見本"):
    W, H = layer.get_width(), layer.get_height()
    scale = max(4, 400 // max(W, 1))
    tw, th = W * scale, H * scale
    left = layer_image(layer)
    work = img.duplicate()
    _ok, nonempty, *_rest = Gimp.Selection.bounds(work)
    if nonempty:
        ow, oh = work.get_width(), work.get_height()
        ov = Gimp.Layer.new(work, "印", ow, oh, Gimp.ImageType.RGBA_IMAGE, 50, Gimp.LayerMode.NORMAL)
        work.insert_layer(ov, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new("#E53935"))
            ov.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
    out_w, out_h = tw * 2 + 80, th + 130
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    add_preview(out, left, 20, 80, tw, th, "左")
    add_preview(out, work, 40 + tw, 80, tw, th, "右")
    cap1 = Gimp.TextLayer.new(out, "元の絵", font, 16.0, Gimp.Unit.pixel())
    cap2 = Gimp.TextLayer.new(out, right_caption, font, 16.0, Gimp.Unit.pixel())
    out.insert_layer(cap1, None, 0)
    out.insert_layer(cap2, None, 0)
    cap1.set_color(Gegl.Color.new("#444444"))
    cap2.set_color(Gegl.Color.new("#444444"))
    cap1.set_offsets(20, 80 + th + 8)
    cap2.set_offsets(40 + tw, 80 + th + 8)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()
    left.delete()
    work.delete()

W, H = 60, 80
data = solid(W, H, (200, 200, 200))
data = blit(data, W, H, 20, 5, 20, 16, (120, 70, 40))
data = blit(data, W, H, 22, 21, 16, 16, (210, 160, 130))
data = blit(data, W, H, 18, 37, 24, 30, (30, 60, 180))
img, layer = make_img(W, H, data)
before = layer_hash(layer)

print("0回目：環境設定と、髪・肌・服の色を分けた見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：人物を、部位を分けずに 1 枚のマスクにした")
person = S.naive_person_mask(data, W, H)
ps = S.parts_masks(data, W, H)
np, _ = S.counts(person, W, H)
nh, _ = S.counts(ps["hair"], W, H)
ns, _ = S.counts(ps["skin"], W, H)
nc, _ = S.counts(ps["clothes"], W, H)
print(f"    人物 1 枚：{np} 画素、髪 {nh}・肌 {ns}・服 {nc}")
check(np > nh + ns and ps["hair"][12 * W + 30] == 255 and ps["clothes"][12 * W + 30] == 0
      and ps["clothes"][50 * W + 30] == 255, "1 枚だと部位が分からず、色で分けると髪と服が別になる")

print("失敗 2：写真を、ネットの人物のサービスへ送ろうとした")
print("    このツールは、画像を外へ出さない。モデルも呼ばない")
src_text = Path(os.environ["GPM_REPO"], "code/step04/gpm-parts/gpm-parts.py").read_text(encoding="utf-8")
check("requests" not in src_text and "urllib" not in src_text and "socket" not in src_text,
      "プラグインに、ネットへ出すツールの読み込みはない")

print("失敗 3：人物のモデルを、その場で取ろうとした")
try:
    S.refuse_real_model("https://example.com/person.onnx")
    refused = False
    msg = ""
except S.SelectError as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    S.refuse_real_model(None)
    env_refused = False
    env_msg = ""
except S.SelectError as e:
    env_refused = True
    env_msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {env_msg}")
check(refused and "モデル" in msg and env_refused and "GPM_AI_ALLOW_REAL_CALLS" in env_msg,
      "モデルの URL も、本物の呼び出しを許す変数も、取らずに断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer])
show(lines)
_, nonempty, *_rest = Gimp.Selection.bounds(img)
check(st == OK and n == 0 and not nonempty and layer_hash(layer) == before
      and any(l.startswith("髪：") for l in lines) and any(l.startswith("肌：") for l in lines)
      and any(l.startswith("服：") for l in lines) and NOTE in lines,
      "見るだけでは、選択範囲も画素も変えず、3 つの部位の目安だけを出した")

print("2回目：髪を選択範囲にする")
st, n, lines = run(img, [layer], part="hair", mode="apply")
show(lines)
print(f"    髪：{sel_val(img, 30, 12)}、肌：{sel_val(img, 30, 28)}、服：{sel_val(img, 30, 50)}、背景：{sel_val(img, 5, 5)}")
check(st == OK and sel_val(img, 30, 12) > 200 and sel_val(img, 30, 28) < 40
      and sel_val(img, 30, 50) < 40 and sel_val(img, 5, 5) < 40 and layer_hash(layer) == before,
      "髪だけが残り、肌・服・背景は残らず、画素は変わっていない")

print("3回目：3 枚のマスクを書き出す")
st, n, lines = run(img, [layer], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
files = [dst / f"{k}-mask.png" for k in S.PARTS]
h0 = hashlib.sha256(files[0].read_bytes()).hexdigest() if files[0].is_file() else ""
st2, n2, _l2 = run(img, [layer], mode="write", output_folder=dst)
check(st == OK and n == 3 and all(p.is_file() and p.read_bytes().startswith(b"\x89PNG") for p in files)
      and (dst / "hair-mask (2).png").is_file() and hashlib.sha256(files[0].read_bytes()).hexdigest() == h0
      and layer_hash(layer) == before,
      "3 枚の PNG を書き、上書きせず、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
blank, bl = make_img(W, H, solid(W, H, (200, 200, 200)))
st, n, lines = run(blank, [bl], mode="preview")
print(f"    部位の色がない絵： {lines[0]}")
res.append(st != OK)
blank.delete()
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    run(img, [layer], part="hair", mode="apply")
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-parts.png",
              "髪・肌・服を選ぶ（色の目安・人物のモデルは使わない）")
img.delete()
print("GPM-TEST-OK")
