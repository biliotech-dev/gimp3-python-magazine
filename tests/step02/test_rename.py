# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-9 一括リネーム）
import csv, hashlib, os, sys, unicodedata
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-rename"
src, dst = fresh_dirs("rename")
base = src.parent
F = FIXTURES / "step02" / "rename"
for name in ("IMG_0012.jpg", "IMG_0003.jpg", "IMG_0100.jpg", "scan.png"):
    shutil.copy2(F / name, src / name)
(src / "memo.txt").write_text("メモ")
shutil.copy2(F / "scan.png", src / ".hidden.png")
os.symlink("/etc/hostname", src / "link.jpg")


def digest_tree(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(folder).iterdir()) if p.is_file() and not p.is_symlink()}


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != Gimp.PDBStatusType.SUCCESS:
        return r.index(0), 0, False, [], r.index(1)
    return r.index(0), r.index(1), r.index(2), list(r.index(3) or []), None


def show(plan):
    for line in plan:
        print("   ", line)


before = digest_tree(src)

print("1回目：試し運転（最初の値のまま：{date}_{n:3}・名前の順）")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst)
show(plan)
check(st == Gimp.PDBStatusType.SUCCESS and n == 0, "試し運転が成功し、コピーは 0 件")
check(not ready, "撮影日のない scan.png があるので「そろっていない」")
check("scan.png → 作れない：撮影日の情報がありません" in plan, "scan.png は、撮影日がないと理由を出した")
check("IMG_0003.jpg → 2026-10-01_001.jpg（位置情報あり）" in plan, "位置情報のある写真に、印をつけた")
check(list(dst.iterdir()) == [], "試し運転では、保存先に何も書いていない")

print("2回目：そろっていないまま本番にすると、1 つもコピーしない")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst, dry_run=False)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, f"断った（{err}）")
check(list(dst.iterdir()) == [], "保存先は空のまま")

print("3回目：名前の順と撮影日の順（{n:2}_{name}）")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst, template="{n:2}_{name}")
show(plan)
check(plan[:4] == ["IMG_0003.jpg → 01_IMG_0003.jpg（位置情報あり）", "IMG_0012.jpg → 02_IMG_0012.jpg",
                   "IMG_0100.jpg → 03_IMG_0100.jpg", "scan.png → 04_scan.png"],
      "名前の順は、数字を数として並べた（0003・0012・0100）")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst, template="{n:2}_{name}", sort="date")
show(plan)
check(plan[:4] == ["IMG_0003.jpg → 01_IMG_0003.jpg（位置情報あり）", "IMG_0100.jpg → 02_IMG_0100.jpg",
                   "IMG_0012.jpg → 03_IMG_0012.jpg", "scan.png → 04_scan.png"],
      "撮影日の順は 10/1・10/2・10/3、撮影日のない scan.png は最後")
check(ready, "全部そろった")
check(any("memo.txt → 飛ばした" in p for p in plan) and any(".hidden.png → 飛ばした" in p for p in plan)
      and any("link.jpg → 飛ばした" in p for p in plan), "テキスト・隠しファイル・リンクは理由つきで飛ばした")

print("4回目：本番（撮影日の順）")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst, template="{n:2}_{name}", sort="date", dry_run=False)
check(st == Gimp.PDBStatusType.SUCCESS and n == 4, "4 件コピーした")
names = sorted(p.name for p in dst.iterdir())
print("    保存先：", names)
check(names == ["01_IMG_0003.jpg", "02_IMG_0100.jpg", "03_IMG_0012.jpg", "04_scan.png", "gpm-rename-report.csv"],
      "新しい名前のコピーと、結果の一覧ができた")
check(digest_tree(src) == before, "入力のフォルダは、名前も中身も変わっていない")
check(hashlib.sha256((dst / "01_IMG_0003.jpg").read_bytes()).hexdigest() == before["IMG_0003.jpg"],
      "中身はそのまま（位置情報も残る）")
with open(dst / "gpm-rename-report.csv", encoding="utf-8-sig") as f:
    rep = list(csv.reader(f))
check(rep[1] == ["IMG_0003.jpg", "OK", "01_IMG_0003.jpg", "あり（Exif）"], "一覧に、位置情報ありと書いた")

print("5回目：同じ保存先にもう一度（同じ名前がもうある）")
st, n, ready, plan, err = run(input_folder=src, output_folder=dst, template="{n:2}_{name}", sort="date", dry_run=False)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "断った")
check(len(list(dst.iterdir())) == 5, "1 つも足さず、上書きもしていない")

print("6回目：大文字・小文字だけ違う名前になる")
case_in = base / "case_in"
case_in.mkdir()
shutil.copy2(F / "IMG_0012.jpg", case_in / "a.jpg")
shutil.copy2(F / "IMG_0100.jpg", case_in / "A.JPG")
case_out = base / "case_out"
case_out.mkdir()
st, n, ready, plan, err = run(input_folder=case_in, output_folder=case_out, template="{name}")
show(plan)
check(not ready and sum("同じ名前" in p for p in plan) == 2, "a.jpg と A.jpg を同じ名前とみなして止めた")

print("7回目：商品コード（CSV）")
codes = base / "codes.csv"
codes.write_text("元のファイル,コード\nIMG_0003.jpg,TS-001\nIMG_0012.jpg,TS-002\nIMG_0100.jpg,MUG-010\nscan.png,=HYPERLINK(1)\n",
                 encoding="utf-8")
st, n, ready, plan, err = run(input_folder=src, output_folder=base / "case_out", template="{code}", codes_file=codes)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR and "コード" in err, f"式のようなコードは断った（{err}）")
codes.write_text("元のファイル,コード\nIMG_0003.jpg,TS-001\nIMG_0012.jpg,TS-002\nIMG_0100.jpg,MUG-010\n", encoding="utf-8")
st, n, ready, plan, err = run(input_folder=src, output_folder=base / "case_out", template="{code}_{n:2}",
                              codes_file=codes)
show(plan)
check("IMG_0100.jpg → MUG-010_03.jpg" in plan and "scan.png → 作れない：商品コードの CSV に、このファイルがありません" in plan,
      "コードをつけ、CSV にないファイルは理由を出した")

print("8回目：危ない名前・ひな形")
for label, t in [("フォルダの区切り", "../{n}"), ("Windows で使えない記号", "{n}:{date}"), ("知らない印", "{user}"),
                 ("見えない文字", "{n}\u202e")]:
    st, n, ready, plan, err = run(input_folder=src, output_folder=base / "case_out", template=t)
    bad = st == Gimp.PDBStatusType.EXECUTION_ERROR or (not ready and all("作れない" in p for p in plan[:4]))
    check(bad, f"{label}（{t!r}）は使わなかった")
check(not (base / "1").exists() and sorted(p.name for p in (base / "case_out").iterdir()) == [], "外にも中にも何も書いていない")
(src / "out").mkdir()
st, n, ready, plan, err = run(input_folder=src, output_folder=src / "out", template="{n}_{name}")
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, f"保存先が入力の中なら断った（{err}）")

print("9回目：XMP だけにある位置情報も見つける")
XF = FIXTURES / "step02" / "rename_xmp"
xin = base / "xmp_in"
xin.mkdir()
for name in ("IMG_0200.jpg", "IMG_0201.jpg", "map.png"):
    shutil.copy2(XF / name, xin / name)
shutil.copy2(F / "IMG_0003.jpg", xin / "IMG_0003.jpg")
xout = base / "xmp_out"
xout.mkdir()
st, n, ready, plan, err = run(input_folder=xin, output_folder=xout, template="{n:2}_{name}")
show(plan)
check("IMG_0200.jpg → 02_IMG_0200.jpg（位置情報あり）" in plan, "XMP だけに緯度・経度がある JPEG にも、印をつけた")
check("map.png → 04_map.png（位置情報あり）" in plan, "PNG の XMP（圧縮した iTXt）も見つけた")

print("10回目：位置情報を消してコピー（JPEG だけ）")
st, n, ready, plan, err = run(input_folder=xin, output_folder=xout, template="{n:2}_{name}", strip_location=True)
show(plan)
check(not ready and "map.png → 作れない：位置情報を消せるのは JPEG だけです（ほかの形式は 1-1 のツールで書き出してください）" in plan,
      "PNG は消せないので、計画の段階で止めた")
(xin / "map.png").unlink()
xbefore = digest_tree(xin)
st, n, ready, plan, err = run(input_folder=xin, output_folder=xout, template="{n:2}_{name}", strip_location=True,
                              dry_run=False)
show(plan)
check(st == Gimp.PDBStatusType.SUCCESS and n == 3, "3 件コピーした")
check(digest_tree(xin) == xbefore, "元のファイルは変わっていない（位置情報も残っている）")
from gpm_core import location
for name in ("01_IMG_0003.jpg", "02_IMG_0200.jpg", "03_IMG_0201.jpg"):
    data = (xout / name).read_bytes()
    check(not location.find_in_bytes(data) and b"Example City" not in data, f"{name}：Exif の GPS も XMP の緯度・経度・地名もない")
img, _ = gimp_io.open_checked(xout / "03_IMG_0201.jpg")
md = gimp_io.metadata_summary(img)
print("    GIMP で開いたときのメタデータ（あるもの）：", [k for k, v in md.items() if v])
check(not md["gps"] and not md["location_text"], "GIMP（exiv2）で読んでも、位置情報も地名もない")
check(md["datetime"], "撮影日時は残した（消すのは位置情報と、IPTC・サムネイル。作者・著作権の IPTC 欄も消える）")
img.delete()
with open(xout / "gpm-rename-report.csv", encoding="utf-8-sig") as f:
    rep = list(csv.reader(f))
check(rep[3] == ["IMG_0201.jpg", "OK", "03_IMG_0201.jpg", "あり（Exif・XMP）→ 消してコピー"], "一覧に、消したことを書いた")

print("11回目：保存先にある名前を、文字の組み立て方の違いも同じとみなす")
nin = base / "nfc_in"
nin.mkdir()
shutil.copy2(F / "IMG_0012.jpg", nin / "a.jpg")
nout = base / "nfc_out"
nout.mkdir()
(nout / unicodedata.normalize("NFD", "ガ1.JPG")).write_text("前からある")
st, n, ready, plan, err = run(input_folder=nin, output_folder=nout, template="ガ{n}")
show(plan)
check(not ready and any("同じ名前のファイルがもうあります" in p for p in plan), "NFD の「ガ1.JPG」と、NFC の「ガ1.jpg」を同じとみなした")

print("12回目：コピーの途中で失敗したら、この回で作ったファイルを消す")
fin = base / "fail_in"
fin.mkdir()
for i, name in enumerate(("IMG_0003.jpg", "IMG_0012.jpg", "IMG_0100.jpg")):
    shutil.copy2(F / name, fin / f"p{i + 1}.jpg")
os.chmod(fin / "p3.jpg", 0)              # 3 枚めだけ読めなくする
fout = base / "fail_out"
fout.mkdir()
(fout / "memo.txt").write_text("前からある")
st, n, ready, plan, err = run(input_folder=fin, output_folder=fout, template="{n}_{name}", dry_run=False)
os.chmod(fin / "p3.jpg", 0o644)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, f"断った（{err}）")
check(sorted(p.name for p in fout.iterdir()) == ["memo.txt"], "先にコピーした 2 つは消し、前からあるファイルは残した")

print("13回目：サムネイルの中の位置情報と、IPTC の地名も消す")
TF = FIXTURES / "step02" / "rename_thumb"
tin = base / "thumb_in"
tin.mkdir()
for name in ("IMG_0300.jpg", "IMG_0301.jpg"):
    shutil.copy2(TF / name, tin / name)
tout = base / "thumb_out"
tout.mkdir()
img, _ = gimp_io.open_checked(tin / "IMG_0300.jpg")
md = gimp_io.metadata_summary(img)
print("    元の IMG_0300.jpg を GIMP で開いたとき（あるもの）：", [k for k, v in md.items() if v])
check(md["thumbnail"] and md["iptc"] and md["location_text"] and not md["gps"],
      "元の写真：本体の Exif に GPS はないが、サムネイルと IPTC の地名がある")
img.delete()
st, n, ready, plan, err = run(input_folder=tin, output_folder=tout, template="{n:2}_{name}", strip_location=True)
show(plan)
check(ready and plan == ["IMG_0300.jpg → 01_IMG_0300.jpg（位置情報あり → 消してコピー）",
                         "IMG_0301.jpg → 02_IMG_0301.jpg（位置情報あり → 消してコピー）"],
      "サムネイルの中だけ・IPTC だけの位置情報にも印をつけた")
tbefore = digest_tree(tin)
st, n, ready, plan, err = run(input_folder=tin, output_folder=tout, template="{n:2}_{name}", strip_location=True,
                              dry_run=False)
check(st == Gimp.PDBStatusType.SUCCESS and n == 2 and digest_tree(tin) == tbefore, "2 件コピーし、元のファイルは変わっていない")
with open(tout / "gpm-rename-report.csv", encoding="utf-8-sig") as f:
    rep = list(csv.reader(f))
print("    一覧の位置情報の列：", [r[3] for r in rep[1:]])
for name in ("01_IMG_0300.jpg", "02_IMG_0301.jpg"):
    data = (tout / name).read_bytes()
    src_len = (tin / name[3:]).stat().st_size
    img, _ = gimp_io.open_checked(tout / name)
    md = gimp_io.metadata_summary(img)
    print(f"    {name}：{src_len} → {len(data)} バイト・GIMP で開いたとき（あるもの）：", [k for k, v in md.items() if v])
    check(img.get_width() == 64, f"{name}：GIMP で開ける JPEG のまま")
    check(not location.find_in_bytes(data) and b"Example City" not in data and b"Photoshop 3.0" not in data,
          f"{name}：サムネイルの中の GPS も、IPTC の地名もない")
    check(not md["thumbnail"] and not md["iptc"] and not md["location_text"] and not md["gps"],
          f"{name}：GIMP（exiv2）で読んでも、サムネイル・IPTC・地名・GPS がない")
    check(md["datetime"], f"{name}：撮影日時は残した")
    img.delete()

print("14回目：IPTC に作者・著作権・説明もある写真（XMP にも作者・著作権）")
RF = FIXTURES / "step02" / "rename_rights"
rin = base / "rights_in"
rin.mkdir()
shutil.copy2(RF / "IMG_0302.jpg", rin / "IMG_0302.jpg")
rout = base / "rights_out"
rout.mkdir()
src = (rin / "IMG_0302.jpg").read_bytes()
words = {"IPTC の作者": b"Example Author", "IPTC の著作権": b"(C) 2026 Example Rights",
         "IPTC の説明": b"Example caption", "XMP の作者": b"XMP Example Author",
         "XMP の著作権": b"XMP (C) 2026 Example Rights"}
print("    元のファイルにあるもの：", [k for k, w in words.items() if w in src])
st, n, ready, plan, err = run(input_folder=rin, output_folder=rout, template="{n:2}_{name}", strip_location=True,
                              dry_run=False)
data = (rout / "01_IMG_0302.jpg").read_bytes()
left = [k for k, w in words.items() if w in data.replace(b"XMP Example Author", b"").replace(b"XMP (C) 2026 Example Rights", b"")]
print("    コピーに残った IPTC：", left)
print("    コピーに残った XMP：", [k for k in ("XMP の作者", "XMP の著作権") if words[k] in data])
check(st == Gimp.PDBStatusType.SUCCESS and n == 1, "1 件コピーした")
check(left == [] and b"Photoshop 3.0" not in data, "IPTC は作者・著作権・説明も、区切りごと消えた")
check(words["XMP の作者"] in data and words["XMP の著作権"] in data, "XMP の作者・著作権は残った")
img, _ = gimp_io.open_checked(rout / "01_IMG_0302.jpg")
check(gimp_io.metadata_summary(img)["datetime"], "撮影日時は残した")
img.delete()
print("GPM-TEST-OK")
