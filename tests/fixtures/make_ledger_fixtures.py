# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-62 のテスト用の .xlsx を、標準ライブラリだけで作る（Excel では作っていない。中身は Office Open XML の最小の形）
import io
import zipfile
from xml.sax.saxutils import escape

CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
      '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
      '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
      '</Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>')
WB = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
      '<sheets><sheet name="台帳" sheetId="1" r:id="rId1"/></sheets></workbook>')
WBRELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
          '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
          '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
          '</Relationships>')


def col(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx_bytes(rows, doctype=False, encoding="utf-8"):
    """rows：行ごとの値の並び。int・float は数値のセル、str は共有の文字のセルにする。
    encoding：シートの XML の文字コード（"utf-16" などで、UTF-8 でない部品の攻撃を作る）。"""
    shared, idx, out = [], {}, []
    for y, r in enumerate(rows, 1):
        cells = []
        for x, v in enumerate(r):
            ref = f"{col(x)}{y}"
            if v is None:
                continue
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                if v not in idx:
                    idx[v] = len(shared)
                    shared.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{idx[v]}</v></c>')
        out.append(f'<row r="{y}">{"".join(cells)}</row>')
    label = "UTF-8" if encoding == "utf-8" else encoding.upper()[:6]
    head = f'<?xml version="1.0" encoding="{label}" standalone="yes"?>'
    if doctype:
        head += '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
    sheet = (head + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(out)}</sheetData></worksheet>')
    sst = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared)}" uniqueCount="{len(shared)}">'
           + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared) + "</sst>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in (("[Content_Types].xml", CT), ("_rels/.rels", RELS), ("xl/workbook.xml", WB),
                           ("xl/_rels/workbook.xml.rels", WBRELS), ("xl/worksheets/sheet1.xml", sheet),
                           ("xl/sharedStrings.xml", sst)):
            enc = encoding if name.endswith("sheet1.xml") else "utf-8"
            z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), body.encode(enc),
                       compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def bomb_bytes(mb=60):
    """展開すると大きくなる .xlsx（同じ文字のくり返しの部品が 1 つ）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * (mb * 1_000_000))
    return buf.getvalue()


LEDGER = [["商品コード", "商品名", "価格"],
          ["AB-100", "手ぬぐい（麻の葉）", 1200],
          ["ＡＢ－１２３ ", "風呂敷（青海波）", 2400],
          [123, "てぬぐい（市松）", 1100],
          [4567, "扇子", 3000],
          ["CD-200", "巾着", 900],
          ["AB-100", "手ぬぐい（麻の葉）重複", 1200],
          ["EF-300", "", 500]]
IMAGES = ["AB-100.jpg", "ab-123.png", "AB-123_2.png", "00123.jpg", "4567.jpg", "XY-999.jpg", "=1+2.png", "EF-300.png"]
