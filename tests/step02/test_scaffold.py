# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-27 プラグインのひな形を作る）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, scaffold
PROC = "plug-in-gpm-scaffold"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
DST = OUT / "scaffold_out"
DST.mkdir()
def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, r.index(1)
    return r.index(0), list(r.index(1)), r.index(2), r.index(3)
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]
img = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "背景", 0, 0, 200, 100, "#FFFFFF")
n_layers = len(img.get_layers())
LABEL = 'Add "Frame"...'

print("1回目：試し運転（最初の値のまま、名前とメニューの名前だけ変える）")
st, lines, folder, count = run(plugin_id="frame-maker", menu_label=LABEL, kind="layer", label_ja="フレームを足す...")
for t in lines:
    print("   ", t)
check(st == OK and folder == "" and count == 6, "6 個のファイルの一覧を出した")
check(list(DST.iterdir()) == [], "試し運転では、何も作っていない")
check(len(img.get_layers()) == n_layers, "画像は変えていない")

print("2回目（失敗2）：メニューの名前を、そのまま「\"」で囲んで埋めこむ")
spec = scaffold.make_spec("frame-maker", LABEL, kind="layer")
naive = scaffold.render_plugin_naive(spec)
print("    埋めこんだ行：", [l for l in naive.splitlines() if l.startswith("MENU_LABEL")][0])
try:
    compile(naive, "frame-maker.py", "exec")
    broke = False
except SyntaxError as e:
    print("    Python として読むと：", type(e).__name__, f"（{e.lineno} 行目）")
    broke = True
check(broke, "「\"」が入ると、作ったコードが動かない")
evil = scaffold.Spec("frame-maker", 'x"; import os; os.system("echo pwned") #')
naive = scaffold.render_plugin_naive(evil)
print("    わざと書いた名前：", evil.label)
print("    埋めこんだ行：", [l for l in naive.splitlines() if l.startswith("MENU_LABEL")][0])
compile(naive, "frame-maker.py", "exec")
probs = scaffold.verify_source(naive, scaffold.expected_constants(evil))
print("    読み直すと：", "／".join(probs))
check(any("import" in p for p in probs), "名前に書いたコードが、そのまま動くコードになった")
good = scaffold.render_plugin(evil)
print("    このツールの行：", [l for l in good.splitlines() if l.startswith("MENU_LABEL")][0])
check(scaffold.verify_source(good, scaffold.expected_constants(evil)) == [], "repr() で入れると、ただの文字列のまま")

print("3回目：作る")
st, lines, folder, count = run(output_folder=DST, plugin_id="frame-maker", menu_label=LABEL, kind="layer",
                               label_ja="フレームを足す...", dry_run=False)
print("   ", lines[-2])
P = DST / folder
check(st == OK and folder == "frame-maker-project", "frame-maker-project を作った")
made = sorted(str(p.relative_to(P)) for p in P.rglob("*") if p.is_file())
print("    作ったファイル：", made)
check(len(made) == 6 and os.access(P / "frame-maker" / "frame-maker.py", os.X_OK), "6 個。本体には実行の許可")
src = (P / "frame-maker" / "frame-maker.py").read_text(encoding="utf-8")
print("   ", [l for l in src.splitlines() if l.startswith("MENU_PATH")][0])
check("MENU_PATH = '<Image>/Layer/My Tools'" in src, "新しいレイヤーを足すツールは「レイヤー」の下")
po = (P / "po" / "ja.po").read_text(encoding="utf-8")
print("   ", [l for l in po.splitlines() if l.startswith('msgid "Add')][0])
mo = scaffold.read_mo((P / "frame-maker" / "locale" / "ja" / "LC_MESSAGES" / "frame-maker.mo").read_bytes())
check(mo.get(LABEL) == "フレームを足す...", "翻訳のファイル（mo）に、日本語のメニューの名前が入った")

print("4回目（失敗3）：もう一度作る（作ったあとで、本体を書きかえておく）")
body = P / "frame-maker" / "frame-maker.py"
body.write_text(src.replace("# ここに処理を書きます", "# 自分で書いた処理（3 時間かかった）"), encoding="utf-8")
mine = sha(body)
side = OUT / "scaffold_naive"
side.mkdir()
scaffold.write_project_naive(side, spec, scaffold.plan(spec))
(side / "frame-maker-project" / "frame-maker" / "frame-maker.py").write_text("# 自分で書いた処理", encoding="utf-8")
scaffold.write_project_naive(side, spec, scaffold.plan(spec))
lost = "自分で書いた処理" not in (side / "frame-maker-project" / "frame-maker" / "frame-maker.py").read_text(encoding="utf-8")
print("    いつも同じフォルダに上書きすると、自分で書いた処理は：", "消えた" if lost else "残った")
check(lost, "上書きすると、自分で書いた処理が消える")
st, lines, folder, count = run(output_folder=DST, plugin_id="frame-maker", menu_label=LABEL, kind="layer", dry_run=False)
print("   ", lines[-2])
check(st == OK and folder == "frame-maker-project (2)", "新しいフォルダ「frame-maker-project (2)」に作った")
check(sha(body) == mine, "前のフォルダの、自分で書いた処理は 1 バイトも変わっていない")

print("5回目：断るもの")
before = sorted(p.name for p in DST.iterdir())
st, l, f, err = run(output_folder=DST, plugin_id="My_Tool", dry_run=False)
check(st == ERR and "my-tool" in err, f"使えない名前は断って、使える形を勧めた（{err}）")
st, l, f, err = run(output_folder=DST, plugin_id="gimp", dry_run=False)
check(st == ERR, f"GIMP の名前は使わない（{err}）")
st, l, f, err = run(output_folder=DST, plugin_id="con", dry_run=False)
check(st == ERR and "Windows" in err, f"Windows の予約名は使わない（{err}）")
st, l, f, err = run(output_folder=DST, menu_label="Add\nFrame", dry_run=False)
check(st == ERR, f"改行の入ったメニューの名前は断った（{err}）")
st, l, f, err = run(output_folder=DST, menu_label="Add\u202eFrame", dry_run=False)
check(st == ERR, f"文字の向きを変える見えない文字は断った（{err}）")
st, l, f, err = run(output_folder=DST, submenu="Filters/../GPM", dry_run=False)
check(st == ERR, f"メニューのまとまりの名前の「/」は断った（{err}）")
link = OUT / "scaffold_link"
os.symlink(DST, link)
st, l, f, err = run(output_folder=link, dry_run=False)
check(st == ERR, f"リンクのフォルダには作らない（{err}）")
st, l, f, err = run(dry_run=False)
check(st == ERR, f"作る場所を選んでいなければ断った（{err}）")
check(sorted(p.name for p in DST.iterdir()) == before, "断ったときは、何も作っていない")
check(len(img.get_layers()) == n_layers, "画像は最後まで変えていない")
print("GPM-TEST-OK")
