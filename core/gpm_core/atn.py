# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-1：Photoshop のアクションファイル（.atn）を読み、手順の一覧と、移せるものだけを JSON にする。

- 自作の読み取りだけ。外のライブラリは入れない。JavaScript にはしない（T02・T10）
- ファイルはリンクをたどらずに開き、2MB・深さ・文字列・手順の数に上限（T03）
- 開く・保存・書き出し・スクリプト・別のアクションの再生・パスの参照は、移さず「危険」と出す。中のパスは開かない（T04・T05・T07）
- 移せるのは、GIMP のあとから直せるフィルターに対応が付いている命令だけ。全部は移せない（T17）
- 結果は目安。報告と JSON は上書きせず、元の .atn は変えない
"""
from __future__ import annotations

import errno
import os
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import action as A
from .ledger import cell_safe, report_csv

VERSION = 16
MAX_BYTES = 2_000_000
MAX_ACTIONS = 80
MAX_COMMANDS = 200
MAX_ITEMS = 200
MAX_DEPTH = 8
MAX_STR = 400
MAX_RAW = 64 * 1024
REPORT = "atn-convert.csv"
MODES = {"preview": "見るだけ（書き出さない）", "write": "報告と、移せる手順の JSON を書き出す"}
NOTE = "結果は目安です。全部の手順が移せるとは限りません。移した JSON は、ステップ3-1 の「アクションを再生する」で、自分の目でも確かめてください"

# フィルターに移せる命令（CharID と StringID）
_FILTER = {
    "GsnB": "gaussianBlur", "gaussianBlur": "gaussianBlur",
    "Invr": "invert", "invert": "invert",
    "USM ": "unsharpMask", "unsharpMask": "unsharpMask",
}

# 画像の大きさや統合など。レシピ（フィルターの手順）には入れないが、名前は出す
_IMAGE = {
    "ImgS": "imageSize", "imageSize": "imageSize",
    "CnvS": "canvasSize", "canvasSize": "canvasSize",
    "FltI": "flattenImage", "flattenImage": "flattenImage",
    "CnvM": "convertMode", "convertMode": "convertMode",
}

# 開く・保存・脚本・ほかのアクションの再生など。移さず、中のパスも開かない
_DANGER = {
    "Opn ", "open", "save", "saveAs", "SvAs", "saveas", "Expr", "export", "exportAs",
    "print", "Prnt", "javaScript", "JavaScript", "javascript", "scriptsEvent",
    "AdobeScript", "doScript", "play", "PlAy", "Plc ", "placeEvent", "import", "Impr",
    "insertMenuItem", "modalJavaScript", "workflow", "batchPlay",
}


class AtnError(ValueError):
    pass


class Cmd(dict):
    """1 つの命令。kind は filter / image / danger / skip / unknown。"""


class Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.i = 0
        self.depth = 0

    def left(self) -> int:
        return len(self.d) - self.i

    def need(self, n: int) -> None:
        if n < 0 or self.i + n > len(self.d):
            raise AtnError("ファイルの形が途中で切れています。安全のため読みません")

    def raw(self, n: int) -> bytes:
        self.need(n)
        b = self.d[self.i:self.i + n]
        self.i += n
        return b

    def u8(self) -> int:
        return self.raw(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.raw(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.raw(4))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self.raw(4))[0]

    def f64(self) -> float:
        return struct.unpack(">d", self.raw(8))[0]

    def four(self) -> str:
        b = self.raw(4)
        return "".join(chr(c) if 32 <= c < 127 else "?" for c in b)

    def push(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise AtnError(f"入れ子が深すぎます（{MAX_DEPTH} 段まで）")

    def pop(self) -> None:
        self.depth -= 1


def _read_file_nofollow(path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not getattr(os, "O_NOFOLLOW", 0) and os.path.islink(path):
        raise AtnError("アクションのファイルにリンク（ショートカット）は使えません")
    try:
        fd = os.open(path, flags)
    except OSError as e:
        if e.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)) or os.path.islink(path):
            raise AtnError("アクションのファイルにリンク（ショートカット）は使えません") from None
        raise AtnError("アクションのファイルがないか、開けません") from None
    try:
        st = os.fstat(fd)
        import stat as _st
        if not _st.S_ISREG(st.st_mode):
            raise AtnError("アクションのファイルが、ふつうのファイルではありません")
        if st.st_size > MAX_BYTES:
            raise AtnError(f"アクションのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
        data = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        raise AtnError(f"アクションのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    if not data:
        raise AtnError("アクションのファイルが空です")
    return data


def ustr(r: Reader) -> str:
    n = r.u32()
    if n > MAX_STR + 1:
        raise AtnError("文字が長すぎます")
    raw = r.raw(n * 2)
    if len(raw) >= 2 and raw[-2:] == b"\x00\x00":
        raw = raw[:-2]
    try:
        return raw.decode("utf-16-be").replace("\x00", "")
    except UnicodeDecodeError:
        return raw.decode("utf-16-be", "replace").replace("\x00", "")


def bstr(r: Reader) -> str:
    n = r.u32()
    if n > MAX_STR:
        raise AtnError("文字が長すぎます")
    return r.raw(n).decode("latin-1", "replace")


def ident(r: Reader) -> str:
    n = r.u32()
    if n == 0:
        return r.four()
    if n > MAX_STR:
        raise AtnError("名前が長すぎます")
    return r.raw(n).decode("ascii", "replace")


def _item(r: Reader) -> Any:
    t = r.four()
    r.push()
    try:
        if t == "bool":
            return bool(r.u8())
        if t == "doub":
            return r.f64()
        if t == "long":
            return r.i32()
        if t == "comp":
            return struct.unpack(">q", r.raw(8))[0]
        if t == "TEXT":
            return ustr(r)
        if t == "UntF":
            return {"unit": r.four(), "value": r.f64()}
        if t == "enum":
            return {"type": ident(r), "value": ident(r)}
        if t in ("Objc", "GlbO"):
            return _object(r)
        if t == "VlLs":
            n = r.u32()
            if n > MAX_ITEMS:
                raise AtnError(f"リストの項目が多すぎます（{MAX_ITEMS} 個まで）")
            return [_item(r) for _ in range(n)]
        if t in ("type", "GlbC"):
            ustr(r)
            return {"class": ident(r)}
        if t == "obj ":
            n = r.u32()
            if n > MAX_ITEMS:
                raise AtnError(f"参照が多すぎます（{MAX_ITEMS} 個まで）")
            refs = []
            for _ in range(n):
                form = r.four()
                ustr(r)
                ident(r)
                if form == "Clss":
                    refs.append(form)
                elif form in ("Enmr",):
                    ident(r); ident(r); refs.append(form)
                elif form in ("Idnt", "indx", "rele"):
                    r.u32(); refs.append(form)
                elif form == "name":
                    ustr(r); refs.append(form)
                elif form == "prop":
                    ident(r); refs.append(form)
                else:
                    raise AtnError(f"知らない参照の形「{form}」があります。安全のため読みません")
            return refs
        if t == "alis":
            n = r.u32()
            if n > MAX_RAW:
                raise AtnError("パスの情報が大きすぎます")
            r.raw(n)
            return {"path": True, "kind": "alias"}
        if t == "Pth ":
            return {"path": True, "kind": "path", "text": _path(r)}
        if t == "tdta":
            n = r.u32()
            if n > MAX_RAW:
                raise AtnError("添付の情報が大きすぎます")
            r.raw(n)
            return {"raw": n}
        if t == "ObAr":
            n = r.u32()
            if n > MAX_ITEMS:
                raise AtnError("点の数が多すぎます")
            ustr(r); ident(r)
            keys = r.u32()
            for _ in range(keys):
                ident(r)
                if r.four() != "UnFl":
                    raise AtnError("点の並びの形が違います")
                r.four()
                m = r.u32()
                r.raw(8 * m)
            return {"points": n}
        raise AtnError(f"知らない項目の種類「{t}」があります。安全のため読みません")
    finally:
        r.pop()


def _path(r: Reader) -> str:
    """ファイルパス（中はリトルエンディアン）。文字だけ返し、開かない。"""
    n = r.u32()
    if n > MAX_RAW:
        raise AtnError("パスが長すぎます")
    body = r.raw(n)
    if body[0:4] in (b"utxt", b"txtu") and len(body) >= 12:
        # 署名の直後の長さと文字数は LE
        chars = struct.unpack_from("<I", body, 8)[0]
        chunk = body[12:12 + chars * 2]
        return chunk.decode("utf-16-le", "replace").replace("\x00", "")[:MAX_STR]
    return ""


def _object(r: Reader) -> Dict[str, Any]:
    ustr(r)
    cls = ident(r)
    n = r.u32()
    if n > MAX_ITEMS:
        raise AtnError(f"項目が多すぎます（{MAX_ITEMS} 個まで）")
    items = {}
    for _ in range(n):
        k = ident(r)
        items[k] = _item(r)
    return {"class": cls, "items": items}


def parse_bytes(data: bytes) -> Dict[str, Any]:
    if len(data) > MAX_BYTES:
        raise AtnError(f"アクションのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    r = Reader(data)
    ver = r.u32()
    if ver != VERSION:
        if ver < 1 or ver > 64:
            raise AtnError("アクションのファイルとして読めません（.atn の形ではありません）")
        raise AtnError(f"対応していない版です（{ver}。16 だけを読みます）")
    name = ustr(r)
    r.u8()
    n = r.u32()
    if n > MAX_ACTIONS:
        raise AtnError(f"アクションが多すぎます（{MAX_ACTIONS} 個まで）")
    actions = []
    for _ in range(n):
        r.u16(); r.u8(); r.u8(); r.u16()
        aname = ustr(r)
        r.u8()
        nc = r.u32()
        if nc > MAX_COMMANDS:
            raise AtnError(f"手順が多すぎます（{MAX_COMMANDS} 個まで）")
        cmds = []
        for _c in range(nc):
            r.u8(); enabled = bool(r.u8()); r.u8(); r.u8()
            kind = r.four()
            if kind == "long":
                ev = r.four()
            elif kind == "TEXT":
                ev = bstr(r)
            else:
                raise AtnError("命令の名前の形が違います")
            dict_name = bstr(r)
            has = r.i32()
            desc = None
            if has == -1:
                desc = _object(r)
            elif has != 0:
                raise AtnError("命令の付加情報の印が違います")
            cmds.append(Cmd(event=ev, title=dict_name or ev, enabled=enabled, desc=desc))
        actions.append({"name": aname, "commands": cmds})
    leftover = r.left()
    return {"name": name or "無題", "actions": actions, "leftover": leftover}


def read_atn(path) -> Dict[str, Any]:
    return parse_bytes(_read_file_nofollow(path))


def _num(desc: Optional[Dict[str, Any]], *keys) -> Optional[float]:
    if not desc:
        return None
    items = desc.get("items") or {}
    for k in keys:
        v = items.get(k)
        if isinstance(v, dict) and "value" in v:
            return float(v["value"])
        if isinstance(v, (int, float)):
            return float(v)
    return None


def _has_path(v: Any) -> bool:
    if isinstance(v, dict):
        if v.get("path") or v.get("kind") in ("path", "alias"):
            return True
        return any(_has_path(x) for x in v.values())
    if isinstance(v, list):
        return any(_has_path(x) for x in v)
    return False


def classify(cmd: Cmd) -> Cmd:
    ev = cmd["event"]
    out = Cmd(cmd)
    if ev in _DANGER or _has_path(cmd.get("desc")):
        out["kind"] = "danger"
        out["reason"] = "開く・保存・脚本・パスの参照は移しません（中の場所も開きません）"
        return out
    if ev in _FILTER:
        out["kind"] = "filter"
        out["mapped"] = _FILTER[ev]
        return out
    if ev in _IMAGE:
        out["kind"] = "image"
        out["reason"] = "画像の大きさや統合などは、フィルターの手順には入れません"
        return out
    if not cmd.get("enabled"):
        out["kind"] = "skip"
        out["reason"] = "オフの手順は飛ばします"
        return out
    out["kind"] = "unknown"
    out["reason"] = "この命令は、まだフィルターに対応していません"
    return out


def to_step(cmd: Cmd) -> Optional[Dict[str, Any]]:
    """移せるフィルターを、ステップ3-1 の手順の形にする。"""
    c = classify(cmd)
    if c.get("kind") != "filter":
        return None
    m = c["mapped"]
    desc = cmd.get("desc")
    if m == "gaussianBlur":
        rad = _num(desc, "Rds ", "radius") or 1.0
        # Photoshop の半径と GEGL の標準偏差は同じものではない。目安として同じ数字を入れる
        rad = min(max(float(rad), 0.0), 1000.0)
        return {"op": "gegl:gaussian-blur", "title": "ぼかし", "opacity": 1.0,
                "values": {"std-dev-x": round(rad, 6), "std-dev-y": round(rad, 6)}}
    if m == "invert":
        return {"op": "gegl:invert-gamma", "title": "色を反転", "opacity": 1.0, "values": {}}
    if m == "unsharpMask":
        amt = _num(desc, "Amnt", "amount") or 0.5
        rad = _num(desc, "Rds ", "radius") or 1.0
        return {"op": "gegl:unsharp-mask", "title": "アンシャープマスク", "opacity": 1.0,
                "values": {"scale": min(max(float(amt), 0.0), 10.0), "std-dev": min(max(float(rad), 0.0), 100.0)}}
    return None


def convert(doc: Dict[str, Any]) -> Dict[str, Any]:
    rows = []
    recipes = []
    for act in doc["actions"]:
        steps, marks = [], []
        for i, cmd in enumerate(act["commands"], 1):
            c = classify(cmd)
            step = to_step(cmd) if c.get("kind") == "filter" else None
            if step:
                steps.append(step)
            marks.append({"index": i, "name": cmd.get("title") or cmd["event"], "event": cmd["event"],
                          "kind": c["kind"], "reason": c.get("reason", "フィルターに移せる"), "step": step})
        recipe = None
        if steps:
            recipe = A.make_action(act["name"] or "atn", steps)
        rows.append({"name": act["name"], "marks": marks, "recipe": recipe})
        if recipe:
            recipes.append(recipe)
    return {"set": doc["name"], "rows": rows, "recipes": recipes, "leftover": doc.get("leftover", 0)}


def describe(conv: Dict[str, Any]) -> List[str]:
    n_cmd = sum(len(r["marks"]) for r in conv["rows"])
    n_ok = sum(1 for r in conv["rows"] for m in r["marks"] if m["kind"] == "filter")
    n_bad = sum(1 for r in conv["rows"] for m in r["marks"] if m["kind"] == "danger")
    out = [f"セット「{short(conv['set'])}」：アクション {len(conv['rows'])} 個・手順 {n_cmd} 個・移せる {n_ok} 個・移さない（危険） {n_bad} 個"]
    for r in conv["rows"]:
        out.append(f"・アクション「{short(r['name'])}」：手順 {len(r['marks'])} 個" +
                   (f" → JSON に {len(r['recipe']['steps'])} 個" if r["recipe"] else " → 移せるフィルターなし"))
        for m in r["marks"]:
            mark = {"filter": "○", "danger": "×", "image": "△", "unknown": "△", "skip": "－"}.get(m["kind"], "△")
            out.append(f"  {mark} {m['index']}. {short(m['name'])}（{short(m['event'], 30)}）：{m['reason']}")
    if conv.get("leftover"):
        out.append(f"△ ファイルの末尾に、使っていないバイトが {conv['leftover']} あります")
    out.append(NOTE)
    return out


def report_rows(conv: Dict[str, Any]) -> List[List[str]]:
    out = [["セット", "アクション", "順", "命令", "結果", "理由"]]
    for r in conv["rows"]:
        for m in r["marks"]:
            res = {"filter": "移せる", "danger": "移さない（危険）", "image": "移さない（画像の操作）",
                   "unknown": "移さない（未対応）", "skip": "飛ばす"}.get(m["kind"], "移さない")
            out.append([conv["set"], r["name"], str(m["index"]), f"{m['name']} ({m['event']})", res, m["reason"]])
    return out


def short(s: str, n: int = 40) -> str:
    s = "".join("?" if ord(c) < 32 or 0x7f <= ord(c) < 0xa0 or c in "\u202a\u202b\u202c\u202d\u202e" else c for c in (s or ""))
    return s if len(s) <= n else s[:n - 1] + "…"


# ---- テスト用：小さな .atn を組み立てる（本物の Photoshop は使わない）

def _w_ustr(s: str) -> bytes:
    body = (s or "").encode("utf-16-be") + b"\x00\x00"
    return struct.pack(">I", len(s) + 1) + body


def _w_bstr(s: str) -> bytes:
    b = (s or "").encode("ascii")
    return struct.pack(">I", len(b)) + b


def _w_id(s: str) -> bytes:
    if len(s) == 4:
        return struct.pack(">I", 0) + s.encode("ascii")
    b = s.encode("ascii")
    return struct.pack(">I", len(b)) + b


def _w_item(typ: str, val: bytes) -> bytes:
    return typ.encode("ascii") + val


def _w_obj(cls: str, items: Sequence[Tuple[str, str, bytes]]) -> bytes:
    out = _w_ustr("") + _w_id(cls) + struct.pack(">I", len(items))
    for k, typ, val in items:
        out += _w_id(k) + typ.encode("ascii") + val
    return out


def _w_cmd(event: str, title: str, desc: Optional[bytes], enabled: bool = True) -> bytes:
    ev = (b"long" + event.encode("ascii")) if len(event) == 4 else (b"TEXT" + _w_bstr(event))
    has = b"\xff\xff\xff\xff" + desc if desc is not None else b"\x00\x00\x00\x00"
    return bytes([1, 1 if enabled else 0, 0, 0]) + ev + _w_bstr(title) + has


def build_atn(set_name: str, actions: Sequence[Tuple[str, Sequence[bytes]]]) -> bytes:
    """((アクション名, [命令のバイト列]), ...) から、版 16 の .atn を作る。"""
    body = _w_ustr(set_name) + b"\x01" + struct.pack(">I", len(actions))
    for name, cmds in actions:
        body += struct.pack(">H", 0) + b"\x00\x00" + struct.pack(">H", 0)
        body += _w_ustr(name) + b"\x01" + struct.pack(">I", len(cmds)) + b"".join(cmds)
    return struct.pack(">I", VERSION) + body


def sample_bytes() -> bytes:
    """記事とテストで使う見本。ぼかし・反転は移せる。大きさは △。保存と脚本は ×。"""
    blur = _w_obj("GsnB", [("Rds ", "UntF", b"#Pxl" + struct.pack(">d", 6.0))])
    save = _w_obj("save", [("As  ", "TEXT", _w_ustr("../../../tmp/gpm-atn-should-not-exist.jpg"))])
    js = _w_obj("javaScript", [("jsCt", "TEXT", _w_ustr("app.system('touch /tmp/pwned');"))])
    size = _w_obj("ImgS", [("Wdth", "UntF", b"#Pxl" + struct.pack(">d", 1000.0)),
                           ("Hght", "UntF", b"#Pxl" + struct.pack(">d", 1000.0))])
    cmds = [
        _w_cmd("gaussianBlur", "Gaussian Blur", blur),
        _w_cmd("Invr", "Invert", None),
        _w_cmd("imageSize", "Image Size", size),
        _w_cmd("saveAs", "Save As", save),
        _w_cmd("javaScript", "JavaScript", js),
    ]
    return build_atn("塾の仕上げ", [("shiage-A", cmds)])


def naive_open_paths(desc: Any, opened: List[str]) -> None:
    """失敗の見本：命令の中のパスを、確認せずに開こうとする。"""
    if isinstance(desc, dict):
        if desc.get("path") and desc.get("text"):
            opened.append(desc["text"])
        if isinstance(desc.get("items"), dict):
            for v in desc["items"].values():
                naive_open_paths(v, opened)
        for v in desc.values():
            if v is not desc.get("items"):
                naive_open_paths(v, opened)
    elif isinstance(desc, list):
        for v in desc:
            naive_open_paths(v, opened)
    elif isinstance(desc, str) and ("/" in desc or "\\" in desc) and ".." in desc:
        opened.append(desc)


__all__ = ["AtnError", "MAX_BYTES", "REPORT", "MODES", "NOTE", "Cmd", "parse_bytes", "read_atn",
           "classify", "to_step", "convert", "describe", "report_rows", "report_csv", "cell_safe",
           "build_atn", "sample_bytes", "naive_open_paths", "short",
           "_w_cmd", "_w_obj", "_w_ustr"]
