# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-24：処理の履歴（いつ・何を・どの設定で）を記録する（GIMP なしで動く部分）。

- 1 回の記録を、1 つの JSON ファイルにする（「画像の名前.history-0001.json」）。前の記録は書きかえない
- 番号は、フォルダにある記録のいちばん大きい番号 + 1。数えた数 + 1 にはしない（消した番号と重なるため）
- ファイルは排他的に作る（open の "x"）。同じ名前があれば止まる。上書きしない
- 読むときは JSON だけ。NaN・同じ項目の2回書き・知らない項目・大きすぎるファイル・リンクを断る
  （eval・exec・pickle は使わない）。おかしなファイルは飛ばして、理由を知らせる
- スナップショット（見えている状態の PNG）は、記録には「あり・なし」だけを書く。
  ファイルの名前は記録の番号から作る。記録の中のパスは使わない（フォルダの外を開かせないため）
- 記録するのは画像のファイル名だけ。フォルダの場所（ユーザー名が入ることがある）は書かない
- 一覧の CSV は report.safe_cell を通す（表計算ソフトで式として動かさない）
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .report import write_report
from .safety import safe_filename, safe_join
from .strictjson import RecipeError, keys, load_json_text

KIND = "gpm-history"
VERSION = 1
MAX_RECORD_BYTES = 64 * 1024
MAX_RECORDS = 500
MAX_NOTE = 200
MAX_SETTINGS = 20
MAX_KEY = 40
MAX_VALUE = 200
MAX_LAYERS = 200
MAX_LAYER_NAME = 60
MAX_STEM = 60
FIELDS = ("kind", "version", "seq", "time", "image", "width", "height", "dpi", "layers", "note",
          "settings", "snapshot")
RE_KEY = re.compile(r"[^\s=;]{1,%d}" % MAX_KEY)
RE_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")
CSV_HEADER = ("番号", "いつ", "画像", "幅", "高さ", "解像度", "レイヤーの数", "メモ", "設定", "スナップショット")
NOTE_SCOPE = ("このツールが記録するのは、記録したときの画像の状態と、書いたメモ・設定だけです。"
              "GIMP の取り消しの履歴は読みません")


class HistoryError(ValueError):
    pass


def _one_line(where: str, s: Any, limit: int) -> str:
    if not isinstance(s, str) or len(s) > limit or any(ord(c) < 32 or c == "\x7f" for c in s):
        raise HistoryError(f"{where}は 1 行・{limit} 文字までです")
    return s


def stem_of(image_name: str) -> str:
    """記録のファイル名の頭。画像のファイル名から拡張子を外し、安全な名前にする。"""
    base = Path(image_name or "").name
    stem = base.rsplit(".", 1)[0] if "." in base.strip(".") else base
    return safe_filename(stem, "名前なし")[:MAX_STEM]


def record_name(stem: str, seq: int) -> str:
    return f"{stem}.history-{seq:04d}.json"


def snapshot_name(stem: str, seq: int) -> str:
    return f"{stem}.history-{seq:04d}.png"


def _name_re(stem: str):
    return re.compile(re.escape(stem) + r"\.history-(\d{4})\.json")


def parse_settings(text: str) -> List[List[str]]:
    """「名前=値; 名前=値」を読む。eval は使わない。名前に空白・=・; は使えない。"""
    _one_line("設定", text or "", MAX_SETTINGS * (MAX_KEY + MAX_VALUE + 2))
    out, seen = [], set()
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise HistoryError(f"設定は「名前=値」の形で書いてください（{part[:20]}）")
        k, v = (x.strip() for x in part.split("=", 1))
        if not RE_KEY.fullmatch(k):
            raise HistoryError(f"設定の名前は、空白と = ; のない {MAX_KEY} 文字までです（{k[:20]}）")
        if k in seen:
            raise HistoryError(f"設定の名前「{k}」が 2 回あります")
        _one_line("設定の値", v, MAX_VALUE)
        seen.add(k)
        out.append([k, v])
    if len(out) > MAX_SETTINGS:
        raise HistoryError(f"設定は {MAX_SETTINGS} 個までです")
    return out


def now_text(now: Optional[datetime] = None) -> str:
    """いつ。時差つきの ISO 8601（秒まで）。"""
    return (now or datetime.now()).astimezone().isoformat(timespec="seconds")


def make_record(seq: int, time: str, image: str, width: int, height: int, dpi: float,
                layers: List[str], note: str, settings: List[List[str]], snapshot: bool) -> Dict[str, Any]:
    names = [str(n)[:MAX_LAYER_NAME] for n in layers[:MAX_LAYERS]]
    rec = {"kind": KIND, "version": VERSION, "seq": seq, "time": time, "image": Path(image).name[:120],
           "width": width, "height": height, "dpi": round(float(dpi), 3), "layers": names,
           "note": note, "settings": settings, "snapshot": bool(snapshot)}
    return validate_record(rec)


def _int(where, v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise HistoryError(f"{where}は {lo}〜{hi} の整数です")
    return v


def validate_record(d: Any) -> Dict[str, Any]:
    """記録の形を確かめる。知らない項目・足りない項目・型の違いを断る。"""
    try:
        keys("記録", d, FIELDS)
    except RecipeError as e:
        raise HistoryError(str(e)) from None
    if d["kind"] != KIND or d["version"] != VERSION:
        raise HistoryError("このツールの履歴の記録ではありません（kind・version が違います）")
    _int("番号", d["seq"], 1, 9999)
    if not isinstance(d["time"], str) or not RE_TIME.fullmatch(d["time"]):
        raise HistoryError("いつ（time）は、時差つきの 2026-11-17T15:30:00+09:00 の形です")
    try:
        datetime.fromisoformat(d["time"])
    except ValueError:
        raise HistoryError("いつ（time）の日付がありえません") from None
    _one_line("画像の名前", d["image"], 120)
    if "/" in d["image"] or "\\" in d["image"]:
        raise HistoryError("画像の名前に、フォルダの区切りは書けません")
    _int("幅", d["width"], 1, 524288)
    _int("高さ", d["height"], 1, 524288)
    if isinstance(d["dpi"], bool) or not isinstance(d["dpi"], (int, float)) or not 0 < d["dpi"] <= 100000:
        raise HistoryError("解像度が正しくありません")
    if not isinstance(d["layers"], list) or len(d["layers"]) > MAX_LAYERS:
        raise HistoryError(f"レイヤーの名前は {MAX_LAYERS} 個までの並びです")
    for n in d["layers"]:
        if not isinstance(n, str) or len(n) > MAX_LAYER_NAME:
            raise HistoryError(f"レイヤーの名前は {MAX_LAYER_NAME} 文字までの文字です")
    _one_line("メモ", d["note"], MAX_NOTE)
    s = d["settings"]
    if not isinstance(s, list) or len(s) > MAX_SETTINGS:
        raise HistoryError(f"設定は {MAX_SETTINGS} 個までの並びです")
    seen = set()
    for kv in s:
        if (not isinstance(kv, list) or len(kv) != 2 or not isinstance(kv[0], str)
                or not RE_KEY.fullmatch(kv[0]) or kv[0] in seen):
            raise HistoryError("設定は [\"名前\", \"値\"] の並びで、名前は重ならないこと")
        _one_line("設定の値", kv[1], MAX_VALUE)
        seen.add(kv[0])
    if not isinstance(d["snapshot"], bool):
        raise HistoryError("スナップショット（snapshot）は true か false だけです（ファイルの場所は書けません）")
    return d


def load_record_text(text: str) -> Dict[str, Any]:
    try:
        data = load_json_text(text, MAX_RECORD_BYTES)
    except RecipeError as e:
        raise HistoryError(str(e).replace("レシピ", "記録")) from None
    return validate_record(data)


def scan(folder, stem: str) -> Tuple[List[Tuple[int, Path]], int]:
    """フォルダの直下から、この画像の記録の名前だけを拾う（番号, パス）。中の文字はまだ読まない。"""
    pat = _name_re(stem)
    found, seen = [], 0
    with os.scandir(folder) as it:
        for e in it:
            m = pat.fullmatch(e.name)
            if not m:
                continue
            seen += 1
            if seen > MAX_RECORDS:
                break
            found.append((int(m.group(1)), Path(e.path)))
    found.sort()
    return found, seen


def next_seq_naive(folder, stem: str) -> int:
    """失敗の見本：記録の数 + 1（使わない）。"""
    return len(scan(folder, stem)[0]) + 1


def next_seq(folder, stem: str) -> int:
    """いちばん大きい番号 + 1。読めない記録の番号も、使ったものとして飛ばす。"""
    found, seen = scan(folder, stem)
    if seen > MAX_RECORDS:
        raise HistoryError(f"この画像の記録が {MAX_RECORDS} を超えています。古い記録を別のフォルダに移してください")
    n = max((s for s, _ in found), default=0) + 1
    if n > 9999:
        raise HistoryError("記録の番号が 9999 を超えます。別のフォルダを使ってください")
    return n


def read_records(folder, stem: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """記録を読む。おかしなものは飛ばし、（ファイル名：理由）を返す。"""
    found, seen = scan(folder, stem)
    recs, problems = [], []
    if seen > MAX_RECORDS:
        problems.append(f"記録が {MAX_RECORDS} を超えています。はじめの {MAX_RECORDS} 個だけ読みました")
    for seq, p in found:
        try:
            if p.is_symlink() or not p.is_file():
                raise HistoryError("リンクやフォルダは読みません")
            if p.stat().st_size > MAX_RECORD_BYTES:
                raise HistoryError(f"記録が大きすぎます（上限 {MAX_RECORD_BYTES // 1024}KB）")
            rec = load_record_text(p.read_text(encoding="utf-8"))
            if rec["seq"] != seq:
                raise HistoryError(f"ファイル名の番号（{seq}）と、中の番号（{rec['seq']}）が違います")
            recs.append(rec)
        except (HistoryError, UnicodeDecodeError, OSError) as e:
            msg = str(e) if isinstance(e, HistoryError) else "読めませんでした（UTF-8 の文字ではありません）" \
                if isinstance(e, UnicodeDecodeError) else "読めませんでした"
            problems.append(f"{p.name}：{msg}")
    return recs, problems


def snapshot_path_naive(folder, rec: Dict[str, Any]) -> Path:
    """失敗の見本：記録に書かれた場所をそのまま使う（使わない）。"""
    return (Path(folder) / rec["snapshot"]).resolve()


def snapshot_path(folder, stem: str, rec: Dict[str, Any]) -> Optional[Path]:
    """スナップショットの場所は、記録の番号から作る。フォルダの外は指さない。"""
    if not rec["snapshot"]:
        return None
    return safe_join(folder, snapshot_name(stem, rec["seq"]))


def create_exclusive(folder, name: str) -> Path:
    """フォルダの直下に、空のファイルを排他的に作る。同じ名前があれば止める（上書きしない）。"""
    target = safe_join(folder, name)
    if target.parent != Path(folder).resolve() or target.name != name:
        raise HistoryError("記録はフォルダの直下にだけ書きます")
    try:
        with open(target, "xb"):
            pass
    except FileExistsError:
        raise HistoryError(f"同じ名前の記録があります。上書きしません：{name}") from None
    return target


def write_record(path: Path, rec: Dict[str, Any]) -> None:
    text = json.dumps(validate_record(rec), ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    if len(text.encode("utf-8")) > MAX_RECORD_BYTES:
        raise HistoryError("記録が大きすぎます")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def diff(prev: Optional[Dict[str, Any]], cur: Dict[str, Any]) -> List[str]:
    """前の記録から変わったところ。"""
    if prev is None:
        return ["はじめての記録です"]
    out = []
    if (prev["width"], prev["height"]) != (cur["width"], cur["height"]):
        out.append(f"大きさ {prev['width']}x{prev['height']} → {cur['width']}x{cur['height']}px")
    if prev["dpi"] != cur["dpi"]:
        out.append(f"解像度 {prev['dpi']:g} → {cur['dpi']:g}dpi")
    a, b = Counter(prev["layers"]), Counter(cur["layers"])
    plus, minus = sorted((b - a).elements()), sorted((a - b).elements())
    if plus:
        out.append("ふえたレイヤー：" + "・".join(f"「{n}」" for n in plus[:10]) + (" ほか" if len(plus) > 10 else ""))
    if minus:
        out.append("へったレイヤー：" + "・".join(f"「{n}」" for n in minus[:10]) + (" ほか" if len(minus) > 10 else ""))
    return out or ["大きさ・解像度・レイヤーの名前は、前の記録と同じです"]


def settings_text(s: List[List[str]]) -> str:
    return "; ".join(f"{k}={v}" for k, v in s)


def line(rec: Dict[str, Any]) -> str:
    t = rec["time"].replace("T", " ")
    parts = [f"{rec['seq']:04d}  {t}  {rec['width']}x{rec['height']}px・レイヤー {len(rec['layers'])} 枚"]
    if rec["note"]:
        parts.append(f"「{rec['note']}」")
    if rec["settings"]:
        parts.append(f"設定 {settings_text(rec['settings'])}")
    if rec["snapshot"]:
        parts.append("スナップショットあり")
    return "・".join(parts)


def csv_rows(recs: List[Dict[str, Any]]):
    for r in recs:
        yield [r["seq"], r["time"], r["image"], r["width"], r["height"], f"{r['dpi']:g}", len(r["layers"]),
               r["note"], settings_text(r["settings"]), "あり" if r["snapshot"] else "なし"]


def write_csv(path: Path, recs: List[Dict[str, Any]]) -> None:
    write_report(path, CSV_HEADER, csv_rows(recs))


def csv_cell_naive(value) -> str:
    """失敗の見本：そのまま書く（使わない）。"""
    return str(value)


def cleanup(paths) -> None:
    """この回で排他的に作ったファイルだけを消す（失敗したとき）。前からあるファイルは渡さないこと。"""
    for p in paths:
        try:
            if p is not None and Path(p).is_file() and not Path(p).is_symlink():
                Path(p).unlink()
        except OSError:
            pass
