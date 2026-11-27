# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""Excel の台帳（.xlsx か .csv）の商品コードと、画像のフォルダのファイル名を突き合わせる部品（core.check・core.io）。

- 外のライブラリ（openpyxl など）は入れない。.xlsx は ZIP の中の XML なので、zipfile と xml.etree だけで、
  いちばん左のシートの文字と数字だけを読む（T02）。式・書式・マクロは読まない
- 読む前に大きさを確かめる：ファイル 5MB・展開したあと合計 50MB・圧縮率 100 倍まで（ZIP 爆弾を断る）。
  XML は UTF-8 だけを読み、DOCTYPE があれば読まない（実体を使った攻撃を断る）。部品は 1,000 個まで（T03）
- 商品コードは NFKC（全角→半角）・前後の空白を外す・大文字にそろえてからくらべる。
  画像は「コード.jpg」「コード_2.jpg」（_ と 1〜2 けたの数字）を同じ商品とみなす
- 報告の CSV は、= + - @ で始まる値の頭に ' をつける（Excel で開いたときに式として動かさない）
- 画像は開かない。先頭を読んで幅と高さだけを見る（imageinfo）。ファイルは動かさない・名前を変えない（T05）
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

MODES = {"preview": "見るだけ（書き出さない）", "write": "報告の CSV を書き出す"}
MAX_LEDGER_BYTES = 5_000_000
MAX_UNZIPPED = 50_000_000
MAX_RATIO = 100
MAX_ROWS = 20_000
MAX_COLS = 200
MAX_FILES = 20_000
MAX_ENTRIES = 1_000
MAX_CODE = 64
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".bmp"}
REPORT = "ledger-check.csv"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
_SUFFIX = re.compile(r"^(.+?)_(\d{1,2})$")
_COL = re.compile(r"^([A-Z]{1,3})\d+$")
_ENC = re.compile(r"""\s*<\?xml[^>]*?\bencoding\s*=\s*["']([^"']*)["']""")


class LedgerError(ValueError):
    pass


class Cell(NamedTuple):
    text: str
    number: bool = False                 # Excel で数値として入っていた


class Code(NamedTuple):
    key: str                             # くらべるための形
    shown: str                           # 台帳に書いてあったまま（短くしたもの）
    row: int
    number: bool


class Result(NamedTuple):
    codes: List[Code]
    files: Dict[str, List[str]]          # くらべる形 → ファイル名
    missing: List[Code]                  # 台帳にあって、画像がない
    extra: List[str]                     # 画像があって、台帳にない
    dup: List[Code]                      # 台帳で 2 回目以降に出てきたコード
    bad: List[Tuple[int, str]]           # 使えないコード（行, 理由）
    hints: List[Tuple[Code, str]]        # 先頭の 0 が消えたかもしれない（コード, ファイル名）


# ---- 読む ----------------------------------------------------------------------

def utf8_xml_text(raw: bytes) -> str:
    """XML のバイト列を UTF-8 の文字にする。UTF-8 でないもの（UTF-16・UTF-32 など）は断る。

    Excel の部品は UTF-8。UTF-16 で書くと「<!DOCTYPE」が 1 文字ごとに 0 をはさんだバイト列になり、
    UTF-8 のバイト列を探すだけの検査をすり抜ける（Expat は UTF-16 も読むので、実体が展開される）。
    だから探す前に、UTF-8 として読めること・0 のバイトがないこと・宣言の encoding が UTF-8 かないことを確かめる。
    """
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LedgerError("台帳の中の XML が UTF-8 ではありません（UTF-16 など）。安全のため読みません") from None
    if "\x00" in txt:
        raise LedgerError("台帳の中の XML が UTF-8 ではありません（UTF-16 など）。安全のため読みません")
    m = _ENC.match(txt)
    if m and m.group(1).lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise LedgerError(f"台帳の中の XML の文字コードが {short(m.group(1))} です。UTF-8 だけを読みます")
    return txt


def _xml(z: zipfile.ZipFile, name: str) -> Optional[ET.Element]:
    try:
        raw = z.read(name)
    except KeyError:
        return None
    txt = utf8_xml_text(raw)
    if "<!DOCTYPE" in txt.upper() or "<!ENTITY" in txt.upper():
        raise LedgerError("台帳の中に DOCTYPE（実体の宣言）があります。安全のため読みません")
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        raise LedgerError(f"台帳の中の {name} が読めません") from None


def _number_text(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f.is_integer() and abs(f) < 1e15 else v


def naive_number_text(v: str) -> str:
    """失敗の見本：数値のセルを、そのまま Python の float の文字にする。"""
    return str(float(v))


def _col_index(ref: str) -> int:
    m = _COL.match(ref or "")
    if not m:
        return -1
    n = 0
    for ch in m.group(1):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data: bytes, naive_numbers: bool = False) -> List[List[Cell]]:
    """いちばん左のシートを、行ごとのセルの並びにする。"""
    if len(data) > MAX_LEDGER_BYTES:
        raise LedgerError(f"台帳のファイルが大きすぎます（{MAX_LEDGER_BYTES // 1_000_000}MB まで）")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise LedgerError("台帳が .xlsx（ZIP）の形ではありません") from None
    with z:
        if len(z.infolist()) > MAX_ENTRIES:
            raise LedgerError(f"台帳の中の部品が多すぎます（{MAX_ENTRIES:,} 個まで）")
        total = 0
        for info in z.infolist():
            if info.flag_bits & 0x1:
                raise LedgerError("パスワードのかかった台帳は読みません")
            total += info.file_size
            if info.file_size > MAX_RATIO * max(info.compress_size, 1) and info.file_size > 1_000_000:
                raise LedgerError(f"台帳の中に、圧縮率が {MAX_RATIO} 倍をこえる部品があります（ZIP 爆弾のおそれ）。読みません")
        if total > MAX_UNZIPPED:
            raise LedgerError(f"台帳を展開すると大きすぎます（{MAX_UNZIPPED // 1_000_000}MB まで）")
        wb = _xml(z, "xl/workbook.xml")
        rels = _xml(z, "xl/_rels/workbook.xml.rels")
        if wb is None or rels is None:
            raise LedgerError("台帳の中にシートの一覧がありません")
        first = wb.find("m:sheets/m:sheet", NS)
        if first is None:
            raise LedgerError("台帳にシートがありません")
        rid = first.get(f"{{{NS['r']}}}id")
        target = next((r.get("Target") for r in rels.findall("p:Relationship", NS) if r.get("Id") == rid), None)
        if not target:
            raise LedgerError("台帳のシートが見つかりません")
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        if ".." in path.split("/"):
            raise LedgerError("台帳のシートの場所がおかしいです")
        shared: List[str] = []
        ss = _xml(z, "xl/sharedStrings.xml")
        if ss is not None:
            for si in ss.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        sheet = _xml(z, path)
        if sheet is None:
            raise LedgerError("台帳のシートが読めません")
    rows: List[List[Cell]] = []
    for row in sheet.iterfind("m:sheetData/m:row", NS):
        if len(rows) >= MAX_ROWS + 1:
            raise LedgerError(f"台帳の行が多すぎます（{MAX_ROWS:,} 行まで）")
        cells: List[Cell] = []
        for c in row.findall("m:c", NS):
            i = _col_index(c.get("r", ""))
            i = len(cells) if i < 0 else i
            if i >= MAX_COLS:
                continue
            t, v = c.get("t", "n"), c.find("m:v", NS)
            if t == "s" and v is not None:
                try:
                    cell = Cell(shared[int(v.text)])
                except (ValueError, IndexError):
                    raise LedgerError("台帳の文字の番号がおかしいです") from None
            elif t == "inlineStr":
                cell = Cell("".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t")))
            elif v is None or v.text is None:
                cell = Cell("")
            elif t == "n":
                cell = Cell(naive_number_text(v.text) if naive_numbers else _number_text(v.text), True)
            else:
                cell = Cell(v.text)
            cells += [Cell("")] * (i - len(cells))
            cells.append(cell)
        rows.append(cells)
    return rows


def read_csv(data: bytes) -> List[List[Cell]]:
    """UTF-8 の CSV（先頭の BOM は外す）。Excel の「CSV UTF-8」で保存したもの。"""
    if len(data) > MAX_LEDGER_BYTES:
        raise LedgerError(f"台帳のファイルが大きすぎます（{MAX_LEDGER_BYTES // 1_000_000}MB まで）")
    try:
        txt = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LedgerError("CSV が UTF-8 ではありません。Excel で「CSV UTF-8」を選んで保存し直してください") from None
    rows = []
    for r in csv.reader(io.StringIO(txt, newline="")):
        if len(rows) >= MAX_ROWS + 1:
            raise LedgerError(f"台帳の行が多すぎます（{MAX_ROWS:,} 行まで）")
        rows.append([Cell(x) for x in r[:MAX_COLS]])
    return rows


def read_ledger(path) -> List[List[Cell]]:
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in (".xlsx", ".csv"):
        raise LedgerError("台帳は .xlsx か .csv です")
    if p.stat().st_size > MAX_LEDGER_BYTES:
        raise LedgerError(f"台帳のファイルが大きすぎます（{MAX_LEDGER_BYTES // 1_000_000}MB まで）")
    data = p.read_bytes()
    return read_xlsx(data) if ext == ".xlsx" else read_csv(data)


# ---- くらべる ------------------------------------------------------------------

def norm(s: str) -> str:
    """くらべるための形：NFKC（全角→半角、濁点をくっつける）・前後の空白を外す・大文字。"""
    return unicodedata.normalize("NFKC", s).strip().upper()


def naive_key(s: str) -> str:
    """失敗の見本：書いてあるまま。"""
    return s


def short(s: str, n: int = 40) -> str:
    s = "".join(c if unicodedata.category(c)[0] != "C" else "?" for c in s)
    return s if len(s) <= n else s[:n] + "…"


def code_problem(key: str) -> Optional[str]:
    if len(key) > MAX_CODE:
        return f"長すぎます（{MAX_CODE} 文字まで）"
    for c in key:
        if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"):
            return f"見えない文字や制御文字（U+{ord(c):04X}）が入っています"
        if c in '/\\:*?"<>|':
            return f"ファイル名に使えない文字「{c}」が入っています"
    return None


def codes_from(rows: Sequence[Sequence[Cell]], column: str, key=norm) -> Tuple[List[Code], List[Tuple[int, str]]]:
    """1 行目を見出しにして、column の列のコードを集める。空のセルは飛ばす。"""
    if not rows:
        raise LedgerError("台帳が空です")
    want = norm(column)
    head = [norm(c.text) for c in rows[0]]
    if want not in head:
        names = "・".join(short(c.text, 20) for c in rows[0] if c.text.strip())[:200]
        raise LedgerError(f"見出しに「{short(column, 20)}」の列がありません（ある列：{names or 'なし'}）")
    col = head.index(want)
    out, bad = [], []
    for n, r in enumerate(rows[1:], start=2):
        if col >= len(r) or not r[col].text.strip():
            continue
        k = key(r[col].text)
        why = code_problem(norm(r[col].text))
        if why:
            bad.append((n, why))
            continue
        out.append(Code(k, short(r[col].text), n, r[col].number))
    return out, bad


def image_key(name: str, key=norm, suffix: bool = True) -> str:
    stem = key(Path(name).stem)
    if suffix:
        m = _SUFFIX.match(stem)
        if m:
            return m.group(1)
    return stem


def list_images(folder) -> List[str]:
    """フォルダの直下の画像のファイル名（サブフォルダ・隠しファイル・シンボリックリンクは見ない）。"""
    out = []
    for p in sorted(Path(folder).iterdir()):
        if p.name.startswith(".") or p.is_symlink() or not p.is_file() or p.suffix.lower() not in IMAGE_EXT:
            continue
        out.append(p.name)
        if len(out) > MAX_FILES:
            raise LedgerError(f"画像が多すぎます（{MAX_FILES:,} 枚まで）")
    return out


def match(codes: Sequence[Code], files: Sequence[str], key=norm, suffix: bool = True,
          bad: Sequence[Tuple[int, str]] = ()) -> Result:
    by: Dict[str, List[str]] = {}
    for f in files:
        by.setdefault(image_key(f, key, suffix), []).append(f)
    seen, uniq, dup = set(), [], []
    for c in codes:
        if c.key in seen:
            dup.append(c)
        else:
            seen.add(c.key)
            uniq.append(c)
    missing = [c for c in uniq if c.key not in by]
    extra = sorted(f for k, fs in by.items() if k not in seen for f in fs)
    hints = []
    for c in missing:
        if c.number:
            for f in extra:
                k = image_key(f, key, suffix)
                if k != c.key and k.isdigit() and k.lstrip("0") == c.key:
                    hints.append((c, f))
    return Result(list(codes), by, missing, extra, dup, list(bad), hints)


def check_size(w: int, h: int, min_side: int) -> Optional[str]:
    if min_side and min(w, h) < min_side:
        return f"小さい（{w}×{h}。短い辺が {min_side} 画素より小さい）"
    return None


# ---- 報告 ----------------------------------------------------------------------

FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def cell_safe(s: str) -> str:
    """Excel で開いたときに式として動かないように、= + - @ （とタブ・改行、全角の ＝ ＋ － ＠）で始まる値の頭に ' をつける。
    頭に空白（全角の空白も）があって、そのあとに = などが来る値にもつける。値そのものは変えない。"""
    s = str(s)
    return "'" + s if s[:1] in FORMULA_START or s.lstrip()[:1] in FORMULA_START else s


def report_rows(res: Result, sizes: Dict[str, str]) -> List[List[str]]:
    rows = [["種類", "商品コード", "ファイル", "台帳の行", "メモ"]]
    for c in res.missing:
        hint = next((f for cc, f in res.hints if cc == c), "")
        rows.append(["欠け", c.shown, "", str(c.row), f"先頭の 0 が消えたかも：{hint}" if hint else ""])
    for f in res.extra:
        rows.append(["余り", "", f, "", ""])
    for c in res.dup:
        rows.append(["台帳で重複", c.shown, "", str(c.row), ""])
    for n, why in res.bad:
        rows.append(["使えないコード", "", "", str(n), why])
    for f, why in sorted(sizes.items()):
        rows.append(["画像の確認", "", f, "", why])
    return rows


def report_csv(rows: Sequence[Sequence[str]]) -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    for r in rows:
        w.writerow([cell_safe(x) for x in r])
    return "\ufeff" + buf.getvalue()             # Excel で文字化けしないように BOM をつける


def describe(res: Result, n_files: int, sizes: Dict[str, str]) -> List[str]:
    out = [f"台帳のコード {len(res.codes)} 件（重複 {len(res.dup)} 件）・画像 {n_files} 枚",
           f"欠け（台帳にあって画像がない）{len(res.missing)} 件・余り（画像があって台帳にない）{len(res.extra)} 枚"]
    out += [f"  欠け：{c.shown}（{c.row} 行目）" for c in res.missing[:20]]
    out += [f"  余り：{short(f)}" for f in res.extra[:20]]
    out += [f"  先頭の 0 が消えたかも：{c.shown}（{c.row} 行目）↔ {short(f)}" for c, f in res.hints[:20]]
    out += [f"  台帳で重複：{c.shown}（{c.row} 行目）" for c in res.dup[:20]]
    out += [f"  使えないコード：{n} 行目 {why}" for n, why in res.bad[:20]]
    out += [f"  画像の確認：{short(f)} {why}" for f, why in sorted(sizes.items())[:20]]
    return out
