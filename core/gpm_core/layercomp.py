# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-16：レイヤーカンプ（GIMP がなくても動く部分）。

- 「カンプ」は、レイヤーごとの 表示・位置・不透明度 を名前をつけて覚えたもの（Photoshop のレイヤーカンプの代わり）
- 覚えたものは、画像のパラサイト（XCF に一緒に保存される小さなデータ）に JSON で入れる
- レイヤーは「タトゥー」（XCF に保存しても変わらない番号）で見分ける。レイヤーの ID は、開き直すと変わる
- 画像を複製すると、タトゥーは付け直される（入れかわる）ので、複製では「上から何番目か」で探す
- パラサイトは人からもらった XCF にも入っている。読むときは大きさ・形・値の範囲を全部確かめる（eval・pickle は使わない）
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Mapping, Tuple

from .safety import clean_text, has_hidden_chars

PARASITE = "gpm-layer-comps"
FORMAT = "gpm-layer-comps"
VERSION = 1
MAX_BYTES = 64 * 1024           # パラサイトの大きさ
MAX_COMPS = 30
MAX_LAYERS = 500                # 1 つのカンプで覚えるレイヤー
MAX_NAME = 60
MAX_POS = 100000                # 位置（画素）の絶対値
MAX_TATTOO = 2 ** 31 - 1
STATE_KEYS = ("name", "visible", "x", "y", "opacity")


class CompError(ValueError):
    pass


def _reject_constant(v):
    raise CompError(f"{v} は使えません")


def _no_dup_keys(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise CompError(f"「{k[:20]}」が 2 回書かれています")
        out[k] = v
    return out


def check_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise CompError("カンプの名前を書いてください")
    name = name.strip()
    if len(name) > MAX_NAME:
        raise CompError(f"カンプの名前が長すぎます（{MAX_NAME} 文字まで）")
    if has_hidden_chars(name):
        raise CompError("カンプの名前に、改行や文字の向きを変える文字などの、見えない文字は使えません")
    return name


def _int(v: Any, what: str, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise CompError(f"{what} は整数で書いてください")
    if len(str(abs(v))) > 12 or not lo <= v <= hi:
        raise CompError(f"{what} が範囲の外です（{lo}〜{hi}）")
    return v


def check_state(state: Any, where: str) -> Dict[str, Any]:
    if not isinstance(state, dict) or set(state) != set(STATE_KEYS):
        raise CompError(f"{where} の項目が違います（{'・'.join(STATE_KEYS)}）")
    if not isinstance(state["name"], str) or len(state["name"]) > 255:
        raise CompError(f"{where} のレイヤー名が違います")
    if has_hidden_chars(state["name"]):
        raise CompError(f"{where} のレイヤー名に、見えない文字（制御文字・文字の向きを変える文字など）が入っています")
    if not isinstance(state["visible"], bool):
        raise CompError(f"{where} の visible は true か false で書いてください")
    op = state["opacity"]
    if isinstance(op, bool) or not isinstance(op, (int, float)) or (isinstance(op, float) and not math.isfinite(op)) \
            or (isinstance(op, int) and len(str(abs(op))) > 12) or not 0 <= op <= 100:
        raise CompError(f"{where} の不透明度が範囲の外です（0〜100）")
    return {"name": state["name"], "visible": state["visible"],
            "x": _int(state["x"], f"{where} の x", -MAX_POS, MAX_POS),
            "y": _int(state["y"], f"{where} の y", -MAX_POS, MAX_POS), "opacity": float(op)}


def check(data: Any) -> Dict[str, Any]:
    """全部を確かめて、きれいにしたものを返す。1 か所でも違えば CompError。"""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise CompError("レイヤーカンプのデータではありません")
    if data.get("version") != VERSION or set(data) != {"format", "version", "comps"}:
        raise CompError("このツールの形と違います（版か項目）")
    comps = data["comps"]
    if not isinstance(comps, list) or len(comps) > MAX_COMPS:
        raise CompError(f"カンプは {MAX_COMPS} 個までです")
    out, seen = [], set()
    for i, c in enumerate(comps, 1):
        if not isinstance(c, dict) or set(c) != {"name", "layers"}:
            raise CompError(f"{i} 番目のカンプの項目が違います（name・layers）")
        name = check_name(c["name"])
        if name in seen:
            raise CompError(f"カンプ「{name}」が 2 つあります")
        seen.add(name)
        layers = c["layers"]
        if not isinstance(layers, dict) or not 0 < len(layers) <= MAX_LAYERS:
            raise CompError(f"カンプ「{name}」のレイヤーは 1〜{MAX_LAYERS} 枚にしてください")
        clean = {}
        for key, st in layers.items():
            if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", key) or int(key) > MAX_TATTOO:
                raise CompError(f"カンプ「{name}」のレイヤーの番号が違います（「07」のような先頭の 0 も不可）")
            clean[str(int(key))] = check_state(st, f"カンプ「{name}」の {key} 番")
        out.append({"name": name, "layers": clean})
    return {"format": FORMAT, "version": VERSION, "comps": out}


def empty() -> Dict[str, Any]:
    return {"format": FORMAT, "version": VERSION, "comps": []}


def check_size(n: int) -> None:
    """パラサイトの大きさを、中身をバイトに直す前に見る。"""
    if n > MAX_BYTES:
        raise CompError(f"カンプのデータが大きすぎます（上限 {MAX_BYTES // 1024}KB）")


def load_bytes(raw: bytes) -> Dict[str, Any]:
    """パラサイトの中身を読む。大きさを見てから、JSON として読み、全部を確かめる。"""
    check_size(len(raw))
    try:
        text = bytes(raw).decode("utf-8")
        data = json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_dup_keys)
    except UnicodeDecodeError:
        raise CompError("カンプのデータが UTF-8 ではありません") from None
    except json.JSONDecodeError as e:
        raise CompError(f"カンプのデータの JSON が壊れています（{e.lineno} 行目 {e.colno} 文字目）") from None
    except RecursionError:
        raise CompError("入れ子が深すぎます") from None
    except CompError:
        raise
    except ValueError:
        raise CompError("数が長すぎます") from None
    return check(data)


def dump_bytes(data: Mapping[str, Any]) -> bytes:
    raw = json.dumps(check(dict(data)), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise CompError(f"カンプが多すぎて、入りません（上限 {MAX_BYTES // 1024}KB）。いらないカンプを消してください")
    return raw


def put(data: Mapping[str, Any], name: str, layers: Mapping[int, Mapping[str, Any]]) -> Tuple[Dict[str, Any], bool]:
    """カンプを足す。同じ名前があれば入れかえる。戻り値：（新しいデータ, 入れかえたか）"""
    name = check_name(name)
    comp = {"name": name, "layers": {str(k): dict(v) for k, v in layers.items()}}
    comps = [c for c in data["comps"] if c["name"] != name]
    replaced = len(comps) != len(data["comps"])
    new = check({"format": FORMAT, "version": VERSION, "comps": comps + [comp]})
    return new, replaced


def find(data: Mapping[str, Any], name: str) -> Dict[str, Any]:
    for c in data["comps"]:
        if c["name"] == name.strip():
            return c
    names = "・".join(c["name"] for c in data["comps"]) or "なし"
    raise CompError(f"カンプ「{name.strip()}」がありません（いまあるもの：{names}）")


def plan(comp: Mapping[str, Any], current: Mapping[int, Mapping[str, Any]]) -> Tuple[List[Tuple[int, Dict[str, Any]]], List[str], int]:
    """どのレイヤーを、どう変えるか。

    current はいまのレイヤー（タトゥー → 状態）。
    戻り値：（[(タトゥー, 変える項目)], 見つからないレイヤーの名前, カンプにない（変えない）レイヤーの数）
    """
    changes, missing = [], []
    for key, want in comp["layers"].items():
        t = int(key)
        if t not in current:
            missing.append(want["name"])
            continue
        now = current[t]
        diff = {k: want[k] for k in ("visible", "x", "y", "opacity") if now.get(k) != want[k]}
        if diff:
            changes.append((t, diff))
    untouched = sum(1 for t in current if str(t) not in comp["layers"])
    return changes, missing, untouched


def verify(changes, before: Mapping[int, Mapping[str, Any]], after: Mapping[int, Mapping[str, Any]]):
    """かけたあとに読み直した状態と比べる。

    戻り値：（本当に変わったレイヤーのタトゥー, カンプのとおりにならなかったレイヤーの名前）
    GIMP 3.2.8 では、位置をロックしたレイヤーに set_offsets、表示をロックしたレイヤーに set_visible をしても、
    Python には例外が来ず、そのまま変わらなかった（審査での実測）。
    """
    real, stuck = [], []
    for t, diff in changes:
        now, b = after[t], before[t]
        ok = all((abs(now[k] - v) <= 0.01) if k == "opacity" else (now[k] == v) for k, v in diff.items())
        if not ok:
            stuck.append(b["name"])
        if any((abs(now[k] - b[k]) > 0.01) if k == "opacity" else (now[k] != b[k]) for k in diff):
            real.append(t)
    return real, stuck


def names(items: List[str], limit: int = 10) -> str:
    """名前を並べて出す。見えない文字・制御文字は「?」にして、多すぎるときは数で出す。"""
    shown = [clean_text(n)[:40] for n in items[:limit]]
    more = f" ほか {len(items) - limit} 枚" if len(items) > limit else ""
    return "・".join(shown) + more


def describe(comp: Mapping[str, Any]) -> str:
    shown = sum(1 for s in comp["layers"].values() if s["visible"])
    return f"{comp['name']}（レイヤー {len(comp['layers'])} 枚、見せる {shown} 枚）"
