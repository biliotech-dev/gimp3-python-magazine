# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-6 保存した Releases の JSON で更新を確かめる）。ネットにはつながない。自動入れ替えはしない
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
from gpm_core import updcheck as M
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


PROC = "plug-in-gpm-updcheck"
src, dst = fresh_dirs("updcheck")
REPO_NAME = "biliotech/gpm-sample"


def rel(tag, url_repo=REPO_NAME, draft=False, pre=False, assets=()):
    return {"tag_name": tag, "draft": draft, "prerelease": pre,
            "html_url": f"https://github.com/{url_repo}/releases/tag/{tag}",
            "assets": [{"name": a} for a in assets]}


good = src / "releases.json"
good.write_text(json.dumps([
    rel("v0.9.0", assets=["gpm-sample-0.9.0.zip"]),
    rel("v0.10.0", assets=["gpm-sample-0.10.0.zip", "SHA256SUMS.txt"]),
    rel("v0.11.0", pre=True),
    rel("v1.0.0", draft=True),
]), encoding="utf-8")
evil = src / "evil.json"
bad_list = json.loads(good.read_text(encoding="utf-8"))
bad_list[1]["html_url"] = "https://example.invalid/biliotech/gpm-sample/releases/tag/v0.10.0"
evil.write_text(json.dumps(bad_list), encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と保存済み JSON の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：版番号を文字列のまま比べる見本")
naive = M.naive_string_newer("0.9.0", "0.10.0")
print(f"    文字列で比べた結果：0.10.0 は 0.9.0 より新しい？ {naive}")
check(naive is False, "失敗見本は 0.10.0 を新しいと判定できなかった")

print("失敗 2：新しい版を自動でダウンロードして入れ替えようとした")
try:
    M.refuse_auto_update()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動ダウンロード" in msg, "自動の入れ替えはしないと断った")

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
st, n, lines = run(img, [layer], releases_file=good, repo=REPO_NAME, current_version="0.9.0", mode="preview")
show(lines)
check(st == OK and n == 0 and "0.9.0 → 0.10.0（新しい版があります・SHA256 の控えあり）" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは、試験版と下書きを外して 0.10.0 を示した")

print("2回目：確認メモを書く")
st, n, lines = run(img, [layer], releases_file=good, repo=REPO_NAME, current_version="0.9.0", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
rep_txt = (dst / "update-check.txt").read_text(encoding="utf-8")
check(st == OK and n == 1 and "新しい版があります" in rep_txt and "自動の入れ替えはしていません" in rep_txt
      and "数えなかった下書き・試験版: 2 件" in rep_txt,
      "確認メモを書き出した")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], releases_file=good, repo=REPO_NAME, current_version="v0.10.0", mode="write", output_folder=dst)
rep2_txt = (dst / "update-check (2).txt").read_text(encoding="utf-8")
check(st2 == OK and n2 == 1 and "いまの版が最新です" in rep2_txt, "最新のときも上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], releases_file=good, repo="someone/other", current_version="0.9.0", mode="preview")
print(f"    指定と違う配布元： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], releases_file=evil, repo=REPO_NAME, current_version="0.9.0", mode="preview")
print(f"    別のサイトを指す JSON： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], releases_file=good, repo=REPO_NAME, current_version="0.9.0", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-updcheck.png",
        "保存した Releases の JSON で更新を確かめる（ネットにはつながない）",
        "保存済みの JSON を読む",
        ['releases.json（手で保存）', '下書き・試験版は数えない', '配布元の URL を照合', 'ネットにはつながない'],
        "確認メモだけを書く",
        ['update-check.txt', '0.9.0 → 0.10.0', 'SHA256 の控えの有無', '自動の入れ替えはしない'],
    )
img.delete()
print("GPM-TEST-OK")
