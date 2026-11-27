# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-59 祝日入りカレンダー）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import os, struct, sys
from datetime import date
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, jpcal as J
PROC = "plug-in-gpm-calendar"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("calendar")
FMT = "R'G'B'A u8"
W, H, MARGIN, GRID_TOP = 1600, 1200, 60, 260


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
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


def day_colors(path, y, m, start, days):
    """日にちの数字のあたり（セルの左上 70×56）の、赤・青・灰の画素の数。"""
    im = load(path)
    grid = J.weeks(y, m, start)
    cw, rh = (W - 2 * MARGIN) // 7, (H - GRID_TOP - MARGIN) // len(grid)
    out = {}
    for r, week in enumerate(grid):
        for c, d in enumerate(week):
            if d in days:
                x, top = MARGIN + c * cw + 14, GRID_TOP + r * rh + 8
                px = bytes(im.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, top, 70, 56), 1.0, FMT, Gegl.AbyssPolicy.NONE))
                n = {"赤": 0, "青": 0, "灰": 0}
                for i in range(0, len(px), 4):
                    p = px[i:i + 3]
                    if p[0] > 150 and p[1] < 110 and p[2] < 110:
                        n["赤"] += 1
                    elif p[2] > 120 and p[0] < 90:
                        n["青"] += 1
                    elif max(p) < 110 and max(p) - min(p) < 12:
                        n["灰"] += 1
                out[d] = n
    im.delete()
    return out


def chunks(path):
    raw, kinds, i = Path(path).read_bytes(), [], 8
    while i < len(raw):
        n, t = struct.unpack(">I4s", raw[i:i + 8])
        kinds.append(t.decode())
        i += 12 + n
    return sorted(set(kinds))


font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()) and font is not None, "メタデータを 5 つとも「書き出す」に決め、書体 Noto Sans CJK JP Bold がある")

print("失敗 1：祝日を、昔の決まった日のまま書いた（2026 年）")
naive, right = J.naive_holidays(2026), J.holidays(2026)
wrong = [f"{d.month}月{d.day}日 {n}" for d, n in naive.items() if right.get(d) != n]
print(f"    法律と合わない日：{'・'.join(wrong)}")
print(f"    法律どおり：{'・'.join(f'{d.month}月{d.day}日 {n}' for d, n in right.items() if n in ('成人の日', '海の日', '敬老の日', 'スポーツの日'))}")
check("1月15日 成人の日" in wrong and right[date(2026, 1, 12)] == "成人の日", "成人の日を 1 月 15 日にしていた（2026 年は 1 月 12 日）")

print("失敗 2：振替休日と国民の休日を入れなかった（2026 年）")
missing = sorted(set(right) - set(J.holidays(2026, substitute=False)))
print(f"    なくなった日：{'・'.join(f'{d.month}月{d.day}日（{J.WEEK_NAMES[d.weekday()]}）{right[d]}' for d in missing)}")
check(missing == [date(2026, 5, 6), date(2026, 9, 22)], "5 月 6 日と 9 月 22 日の休みが抜けた")

print("失敗 3：西暦から 2018 を引いて「令和」をつけた")
print(f"    2019年4月：{J.naive_wareki(2019)}（本当は {J.wareki(2019, 4, 1)}）")
print(f"    2019年5月：{J.naive_wareki(2019)}（本当は {J.wareki(2019, 5, 1)}）")
check(J.naive_wareki(2019) != J.wareki(2019, 4, 1), "令和になる前の 2019 年 4 月まで「令和1年」になった")

print("1回目：見るだけ（2026 年 9 月）")
st, n, lines = run(year=2026, month=9, output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")

print("2回目：作って書き出す（2026 年 9 月・日曜はじまり）")
st, n, lines = run(year=2026, month=9, output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
out = dst / "calendar-2026-09.png"
im = load(out)
size = (im.get_width(), im.get_height())
im.delete()
check(st == OK and n == 1 and size == (W, H), "calendar-2026-09.png を 1600×1200 で書いた")
cols = day_colors(out, 2026, 9, "sun", {20, 21, 22, 23, 24, 26})
for d in (20, 21, 22, 23, 24, 26):
    print(f"    {d}日（{J.WEEK_NAMES[date(2026, 9, d).weekday()]}）の数字：赤 {cols[d]['赤']}・青 {cols[d]['青']}・灰 {cols[d]['灰']}")
check(all(cols[d]["赤"] > 50 and cols[d]["灰"] == 0 for d in (20, 21, 22, 23)), "20〜23 日（日曜・敬老の日・国民の休日・秋分の日）の数字は赤")
check(cols[24]["赤"] == 0 and cols[24]["灰"] > 50 and cols[26]["青"] > 50, "24 日（木）は灰、26 日（土）は青")
kinds = chunks(out)
print(f"    PNG の中の種類：{' '.join(kinds)}")
check(not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"}, "環境設定が「書き出す」でも、PNG に Exif・XMP・文字の情報は入っていない")

print("3回目：2019 年の 12 か月（見るだけ）")
st, n, lines = run(year=2019, month=1, span="year", output_folder=dst)
show([l for l in lines if l.startswith(("2019年（平成31年）4月", "2019年（平成31年〜令和元年）", "2019年（令和元年）5月", "2019年（令和元年）10月"))])
check(any(l.startswith("2019年（平成31年）4月") and "30日 国民の休日" in l for l in lines), "4 月は平成31年で、30 日は国民の休日")
check(any(l.startswith("2019年（令和元年）5月") and "1日 即位の日" in l for l in lines), "5 月は令和元年で、1 日は即位の日")

print("4回目：2027 年の 12 か月・月曜はじまり（書き出す）")
st, n, lines = run(year=2027, month=1, span="year", week_start="mon", output_folder=dst, mode="write")
names = sorted(p.name for p in dst.iterdir() if p.name.startswith("calendar-2027"))
print(f"    {names[0]} 〜 {names[-1]}（{len(names)} 枚）")
check(st == OK and n == 12 and len(names) == 12, "12 枚を、月ごとの名前で書いた")

print("5回目：同じ月で、もう 1 回")
st, n, lines = run(year=2026, month=9, output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "calendar-2026-09 (2).png").exists(), "上書きせず、別の名前にした")

print("6回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("保存先を選ばずに書き出す", {"mode": "write"}),
                     ("ない書体", {"font": "存在しない書体", "output_folder": dst, "mode": "write"}),
                     ("書体の名前に見えない文字", {"font": "Noto\u202e Sans", "output_folder": dst, "mode": "write"})):
    st, n, lines = run(year=2026, month=9, **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing, "3 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    p = load(out)
    gimp_io.scale_to(p, 1200, 900)
    gimp_io.export_image(p, save / "step03-calendar.png", "png")
    p.delete()
print("GPM-TEST-OK")
