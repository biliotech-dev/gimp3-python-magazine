# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-24 処理の履歴）
import json, os, re, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, history, report

PROC = "plug-in-gpm-history"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
HIS = OUT / "history_rec"
HIS.mkdir()
PNG = OUT / "history_png"
PNG.mkdir()
TIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")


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
        return r.index(0), None, None, r.index(1)
    return r.index(0), list(r.index(1)), r.index(2), r.index(3)


def show(lines, skip_last=True):
    for t in (lines[:-1] if skip_last else lines):
        print("   ", TIME.sub("（時刻）", t))


def png_size(path):
    b = Path(path).read_bytes()[:24]
    return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")


def names():
    return sorted(p.name for p in HIS.iterdir())


flyer = Gimp.Image.new(900, 300, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(flyer, None, "背景", 0, 0, 900, 300, "#FFF8E1")
flyer.set_file(Gio.File.new_for_path(str(OUT / "work" / "flyer.xcf")))

print("1回目：いまの状態を記録する（番号 1）")
st, lines, name, seq = run(flyer, folder=HIS, note="チラシの下地")
show(lines)
check(st == OK and name == "flyer.history-0001.json" and seq == 1, "flyer.history-0001.json に記録した")
check(lines[-1] == history.NOTE_SCOPE, "最後に、取り消しの履歴は読まないと書いた")
text = (HIS / name).read_text(encoding="utf-8")
check(str(OUT) not in text and "work" not in text, "記録には画像のファイル名だけを書き、フォルダの場所は書かない")
check(len(flyer.get_layers()) == 1, "画像は変えていない")

print("2回目：帯を足して半分にしてから、設定とスナップショットも記録する（番号 2）")
gimp_io.add_rect_layer(flyer, None, "帯", 0, 220, 900, 80, "#D32F2F")
flyer.scale(450, 150)
st, lines, name, seq = run(flyer, folder=HIS, note="帯を足して半分に", settings="幅=450; 高さ=150", snapshot=True)
show(lines)
check(st == OK and seq == 2, "番号 2 で記録した")
check("前の記録から：大きさ 900x300 → 450x150px" in lines and "前の記録から：ふえたレイヤー：「帯」" in lines,
      "前の記録から、大きさとふえたレイヤーを出した")
check(png_size(HIS / "flyer.history-0002.png") == (450, 150), "スナップショットは見えている状態の 450x150px の PNG")
check(len(flyer.get_layers()) == 2, "スナップショットを作っても、画像のレイヤーはまとめていない")
rec2 = json.loads((HIS / name).read_text(encoding="utf-8"))
print("    記録の中身（いつ を除く）：", json.dumps({k: v for k, v in rec2.items() if k != "time"}, ensure_ascii=False))
check(rec2["snapshot"] is True, "記録には、スナップショットの場所ではなく「あり（true）」だけを書く")
shutil.copy2(HIS / "flyer.history-0002.png", PNG / "step02-history-snapshot.png")

print("3回目（失敗1）：番号 1 の記録を消してから、数えた数 + 1 で番号を決める")
(HIS / "flyer.history-0001.json").unlink()
before = digest_dir(HIS)
naive = history.next_seq_naive(HIS, "flyer")
print(f"    数えた数 + 1 → {history.record_name('flyer', naive)}（もうある：{(HIS / history.record_name('flyer', naive)).exists()}）")
check(naive == 2 and (HIS / "flyer.history-0002.json").exists(), "数えた数 + 1 だと、もうある番号 2 と重なる")
print(f"    いちばん大きい番号 + 1 → {history.record_name('flyer', history.next_seq(HIS, 'flyer'))}")
st, lines, name, seq = run(flyer, folder=HIS, note="文字を足す前")
check(st == OK and seq == 3, "ツールは番号 3 にした")
check(all(digest_dir(HIS)[k] == v for k, v in before.items()), "前の記録とスナップショットは、1 バイトも変わっていない")
try:
    history.create_exclusive(HIS, "flyer.history-0002.json")
    ok = False
except history.HistoryError as e:
    print("    同じ名前で作ろうとすると：", e)
    ok = True
check(ok, "同じ名前のファイルは作らずに止まる（排他的に作る）")

print("4回目（失敗2・攻撃側）：人からもらった記録や、書きかえられた記録を読む")
base = json.loads((HIS / "flyer.history-0003.json").read_text(encoding="utf-8"))
def put(seq, data=None, raw=None):
    d = dict(base, seq=seq) if data is None else data
    (HIS / history.record_name("flyer", seq)).write_text(raw if raw is not None else json.dumps(d, ensure_ascii=False), encoding="utf-8")
evil = dict(base, seq=4, snapshot="../secret.png")
put(4, evil)
print("    記録の snapshot：", json.dumps(evil["snapshot"]))
print("    書かれた場所をそのまま使うと：", history.snapshot_path_naive(HIS, evil).relative_to(OUT), "（履歴のフォルダの外）")
check(history.snapshot_path_naive(HIS, evil).parent != HIS.resolve(), "書かれた場所をそのまま使うと、フォルダの外を指す")
put(5, raw=json.dumps(dict(base, seq=5), ensure_ascii=False)[:-1] + ', "note": "あとから書いたメモ"}')
put(6, raw=json.dumps(dict(base, seq=6), ensure_ascii=False).replace('"dpi": 300.0', '"dpi": NaN'))
put(7, dict(base, seq=7, note="あ" * 30000))
outside = OUT / "history_outside.json"
outside.write_text(json.dumps(dict(base, seq=8)), encoding="utf-8")
os.symlink(outside, HIS / "flyer.history-0008.json")
put(9, dict(base, seq=2))
put(10, dict(base, seq=10, command="rm -rf ~"))
st, lines, name, count = run(flyer, folder=HIS, action="list")
show(lines)
check(st == OK and count == 2, "読めたのは、ツールが書いた 2 件（番号 2・3）だけ")
check(sum(t.startswith("飛ばした記録：") for t in lines) == 7, "おかしな記録 7 件は飛ばして、理由を出した")
check(any("0004.json：スナップショット" in t for t in lines), "スナップショットにパスを書いた記録は読まない")
st, lines, name, seq = run(flyer, folder=HIS, note="読めない記録のあと")
check(st == OK and seq == 11, "読めない記録の番号も使ったものとみなして、次は番号 11")

print("5回目（失敗3）：メモが = で始まる記録を、CSV に書き出す")
st, lines, name, seq = run(flyer, folder=HIS, note='=HYPERLINK("https://example.com","見る")')
cell = '=HYPERLINK("https://example.com","見る")'
print("    そのまま書いたセル：", history.csv_cell_naive(cell))
print("    ツールが書いたセル：  ", report.safe_cell(cell))
st, lines, name, count = run(flyer, folder=HIS, action="csv")
show(lines)
rows = read_report(HIS / name)
check(st == OK and name == "flyer.history.csv" and rows[0][0] == "番号" and len(rows) == 1 + count, "CSV に書き出した")
check(rows[-1][7] == "'" + cell, "= で始まるメモの先頭に ' をつけた")
st, lines, name2, count = run(flyer, folder=HIS, action="csv")
check(st == OK and name2 == "flyer.history (2).csv", "もう一度書き出すと「 (2)」がつき、前の CSV は上書きしない")

print("6回目：断るもの")
before = names()
st, l, n, err = run(flyer, note="1 行目\n2 行目")
check(st == ERR, f"フォルダを選ばないと断った（{err}）")
st, l, n, err = run(flyer, folder=HIS, note="1 行目\n2 行目")
check(st == ERR, f"改行のあるメモは断った（{err}）")
st, l, n, err = run(flyer, folder=HIS, settings="幅 = 450; 高さ")
check(st == ERR, f"「名前=値」でない設定は断った（{err}）")
st, l, n, err = run(flyer, folder=HIS, settings="幅=450; 幅=900")
check(st == ERR, f"同じ名前の設定は断った（{err}）")
link = OUT / "history_link"
os.symlink(HIS, link)
st, l, n, err = run(flyer, folder=link)
check(st == ERR, f"リンクのフォルダは断った（{err}）")
check(names() == before, "断ったときは、ファイルを作っていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
