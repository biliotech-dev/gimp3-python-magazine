# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-2 ローカル API の受付仕様と安全検査を作る）。常駐サーバーは立てない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import localapi as M
OK = Gimp.PDBStatusType.SUCCESS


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


def save_diagram(path, title, left_cap, left_lines, right_cap, right_lines):
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    pw, ph = 300, 170
    out_w = max(pw * 2 + 80, title_w + 80)
    out_h = ph + 140
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    for idx, (x, bg, bd, cap, ls) in enumerate([
        (20, "#EAF2FA", "#3B78B8", left_cap, left_lines),
        (40 + pw, "#EEF6EC", "#2E7D32", right_cap, right_lines),
    ]):
        gimp_io.add_rect_layer(out, None, f"box{idx}", x, 74, pw, ph, bd)
        gimp_io.add_rect_layer(out, None, f"in{idx}", x + 3, 77, pw - 6, ph - 6, bg)
        for li, text_line in enumerate(ls):
            tl = Gimp.TextLayer.new(out, text_line, font, 14.0, Gimp.Unit.pixel())
            out.insert_layer(tl, None, 0)
            tl.set_color(Gegl.Color.new("#1F2933"))
            tl.set_offsets(x + 14, 92 + li * 28)
        cl = Gimp.TextLayer.new(out, cap, font, 16.0, Gimp.Unit.pixel())
        out.insert_layer(cl, None, 0)
        cl.set_color(Gegl.Color.new("#444444"))
        cl.set_offsets(x, 74 + ph + 10)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()


PROC = "plug-in-gpm-localapi"
src, dst = fresh_dirs("localapi")
good_spec = src / "spec.json"
good_spec.write_text(json.dumps({
    "name": "thumb-worker",
    "bind_host": "127.0.0.1",
    "port": 8765,
    "action": "resize_preview",
    "max_items": 5,
}), encoding="utf-8")
bad_host = src / "bad_host.json"
bad_host.write_text(json.dumps({
    "bind_host": "0.0.0.0",
    "port": 8765,
    "action": "resize_preview",
}), encoding="utf-8")
bad_key = src / "bad_key.json"
bad_key.write_text(json.dumps({
    "bind_host": "127.0.0.1",
    "port": 8765,
    "action": "resize_preview",
    "api_key": "dummy-value",
}), encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と仕様 JSON")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：0.0.0.0 で待ち受けて LAN へ窓口をさらす見本")
print(f"    素朴な待ち受け：{M.naive_bind_all()}")
check("0.0.0.0" in M.naive_bind_all(), "失敗見本は 0.0.0.0 で全公開していた")

print("失敗 2：プラグインの中から常駐サーバーを立てようとした")
try:
    M.refuse_start_daemon()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("常駐起動しません" in msg, "プラグインからサーバーは常駐起動しないと断った")

print("失敗 3：許可の環境変数が立っていても断った")
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    try:
        M.refuse_real_model(None)
        msg = ""
    except Exception as e:
        msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {msg}")
check("GPM_AI_ALLOW_REAL_CALLS" in msg, "環境変数が立っていても断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], spec_file=good_spec, mode="preview")
show(lines)
check(st == OK and n == 0 and "127.0.0.1:8765" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは 127.0.0.1:8765 の検査結果だけを表示した")

print("2回目：検査メモを書く")
st, n, lines = run(img, [layer], spec_file=good_spec, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
plan_txt = (dst / "localapi-plan.txt").read_text(encoding="utf-8")
check(st == OK and n == 1 and "127.0.0.1:8765" in plan_txt and "止め方:" in plan_txt,
      "127.0.0.1 限定・停止手順付きの検査メモを書き出した")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], spec_file=good_spec, mode="write", output_folder=dst)
check(st2 == OK and n2 == 1 and (dst / "localapi-plan (2).txt").is_file(), "既存メモを上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], spec_file=bad_host, mode="preview")
print(f"    0.0.0.0 を指定： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], spec_file=bad_key, mode="preview")
print(f"    秘密を書いた JSON： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], spec_file=good_spec, mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-localapi.png",
        "ローカル API の受付仕様と安全検査を作る（常駐サーバーは立てない）",
        "受付仕様 JSON の検査",
        ["bind_host: 127.0.0.1", "0.0.0.0 は拒否", "action: resize_preview", "JSON 内の秘密文字列を拒否"],
        "検査メモ（サーバー非起動）",
        ["localapi-plan.txt", "上限 5 件・都度同意", "止め方 (Ctrl+C) を明記", "shlex.join で安全例示"],
    )
img.delete()
print("GPM-TEST-OK")
