# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""モールごとの画像ルールの目安チェック（core.check、ステップ3-50）。標準ライブラリだけで動く。

ルールは JSON の設定ファイルに書く（モールが決まりを変えたら、ファイルを直す）。
文字の量はマス目（10×10 なら 100 マス）で数え、枠は 4 辺の帯で、背景は端の画素で見る。
出すのは「目安」だけ。モールの判定のしかたとは同じではない。GIMP は使わない。
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import strictjson as SJ
from .mainimage import Edge

MAX_BYTES = 32 * 1024
MAX_MALLS = 20
BAND_SHARE = 0.6        # 1 本の線の、いちばん多い色の割合がこれ以上なら「そろった線」
SOLID_DEPTH = 0.25      # 帯がこれより奥まで続いたら、枠ではなく地（背景）と見る
SOLID_ALL4 = 0.10       # 4 辺とも同じ色の帯で、どれもこれより太ければ、枠ではなく地と見る
MODES = {"preview": "見るだけ（印をつけない）", "mark": "マス目と帯の印を足す"}
FRAMES = ("none", "any")
BACKGROUNDS = ("white", "white_or_photo", "any")
SIDES = ("上", "下", "左", "右")


class MallRuleError(ValueError):
    pass


@dataclass(frozen=True)
class Mall:
    key: str
    label: str
    checked: str
    source: str
    text_max_pct: Optional[int]
    grid: int
    frame: str
    background: str
    animation: bool
    min_long: Optional[int]
    max_long: Optional[int]
    recommend: Optional["Recommend"] = None


@dataclass(frozen=True)
class Recommend:
    """必須ではない「おすすめ」。外れても × にせず △ にする（目安の × の数に入れない）。"""
    min_side: int
    square: bool
    source: str


def naive_load(text: str) -> dict:
    """失敗 3 の読み方：Python の json のまま（同じ項目の 2 回書きは、黙って後の値になる）。"""
    return json.loads(text)


def _int(where: str, v, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise MallRuleError(f"{where} は整数で書いてください（{json.dumps(v, ensure_ascii=False)}）")
    if not lo <= v <= hi:
        raise MallRuleError(f"{where} は {lo}〜{hi} にしてください（{v}）")
    return v


def _str(where: str, v, limit: int) -> str:
    if not isinstance(v, str) or not v.strip():
        raise MallRuleError(f"{where} は文字で書いてください")
    if len(v) > limit or any(ord(c) < 32 or 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069 for c in v):
        raise MallRuleError(f"{where} が長すぎるか、使えない文字があります")
    return v


def _recommend(w: str, r) -> Recommend:
    SJ.keys(f"{w}の recommend", r, ["min_side", "source"], ["square"])
    src = _str(f"{w}の recommend の source", r["source"], 300)
    if not src.startswith("https://"):
        raise MallRuleError(f"{w}の recommend の source は https:// で始まる出典にしてください")
    return Recommend(_int(f"{w}の recommend の min_side", r["min_side"], 1, 30000),
                     SJ.boolean(f"{w}の recommend の square", r.get("square", False)), src)


def recommend_line(rec: Recommend, W: int, H: int) -> str:
    want = f"{'正方形で ' if rec.square else ''}{rec.min_side}×{rec.min_side}px 以上"
    ok = min(W, H) >= rec.min_side and (not rec.square or W == H)
    return f"{'○' if ok else '△'} おすすめ（必須ではない）：{want}・いまは {W}×{H}"


def parse_rules(text: str) -> Dict[str, Mall]:
    try:
        data = SJ.load_json_text(text, MAX_BYTES)
        SJ.keys("ファイル", data, ["version", "malls"])
        if data["version"] != 1:
            raise MallRuleError("version は 1 にしてください")
        malls = data["malls"]
        if not isinstance(malls, dict) or not malls:
            raise MallRuleError("malls に、モールを 1 つ以上書いてください")
        if len(malls) > MAX_MALLS:
            raise MallRuleError(f"モールは {MAX_MALLS} 個までです")
        out = {}
        for key, m in malls.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,29}", key):
                raise MallRuleError(f"モールの名前「{key[:30]}」は、小文字の英字で始まる英数字と「_」で書いてください")
            w = f"「{key}」"
            SJ.keys(w, m, ["label", "checked", "source"],
                    ["text_max_pct", "grid", "frame", "background", "animation", "min_long", "max_long", "recommend"])
            if not re.fullmatch(r"20\d\d-[01]\d-[0-3]\d", str(m["checked"])):
                raise MallRuleError(f"{w}の checked は 2026-11-19 の形で書いてください")
            src = _str(f"{w}の source", m["source"], 300)
            if not src.startswith("https://"):
                raise MallRuleError(f"{w}の source は https:// で始まる出典にしてください")
            frame = m.get("frame", "any")
            bg = m.get("background", "any")
            if frame not in FRAMES:
                raise MallRuleError(f"{w}の frame は {'・'.join(FRAMES)} のどれかです")
            if bg not in BACKGROUNDS:
                raise MallRuleError(f"{w}の background は {'・'.join(BACKGROUNDS)} のどれかです")
            tmax = m.get("text_max_pct")
            lo_long, hi_long = m.get("min_long"), m.get("max_long")
            mall = Mall(key, _str(f"{w}の label", m["label"], 40), m["checked"], src,
                        None if tmax is None else _int(f"{w}の text_max_pct", tmax, 0, 100),
                        _int(f"{w}の grid", m.get("grid", 10), 2, 20), frame, bg,
                        SJ.boolean(f"{w}の animation", m.get("animation", True)),
                        None if lo_long is None else _int(f"{w}の min_long", lo_long, 1, 30000),
                        None if hi_long is None else _int(f"{w}の max_long", hi_long, 1, 30000),
                        None if m.get("recommend") is None else _recommend(w, m["recommend"]))
            if mall.min_long and mall.max_long and mall.min_long > mall.max_long:
                raise MallRuleError(f"{w}の min_long が max_long より大きくなっています")
            out[key] = mall
        return out
    except SJ.RecipeError as e:
        raise MallRuleError(str(e).replace("レシピ", "ルールのファイル")) from None


def pick(malls: Dict[str, Mall], key: str) -> Mall:
    if key not in malls:
        raise MallRuleError(f"モール「{key[:30]}」はファイルにありません（{'・'.join(malls)}）")
    return malls[key]


def naive_text_pct(mask: bytes) -> float:
    """失敗 1 の測り方：文字の画素の数 ÷ 全部の画素。"""
    return 100 * (len(mask) - mask.count(0)) / len(mask)


def grid_cells(mask: bytes, w: int, h: int, n: int) -> List[Tuple[int, int]]:
    """n×n のマス目で、印（0 でない画素）が 1 つでもかかったマス (行, 列) の一覧。"""
    if len(mask) != w * h:
        raise MallRuleError("画素の数が合いません")
    xs = [w * i // n for i in range(n + 1)]
    hit = set()
    for y in range(h):
        row = mask[y * w:(y + 1) * w]
        if not row.strip(b"\0"):
            continue
        r = min(n - 1, y * n // h)
        for c in range(n):
            if (r, c) not in hit and row[xs[c]:xs[c + 1]].strip(b"\0"):
                hit.add((r, c))
    return sorted(hit)


def _q(px: bytes, i: int) -> Tuple[int, int, int]:
    return (px[i] >> 3, px[i + 1] >> 3, px[i + 2] >> 3)      # 少しの色のゆれ（JPEG など）はまとめる


def line_color(px: bytes) -> Tuple[Optional[Tuple[int, int, int]], float]:
    """1 本の線（RGBA）の、いちばん多い色（まとめた値）と、その割合。"""
    c = Counter(_q(px, i) for i in range(0, len(px), 4))
    color, k = c.most_common(1)[0]
    return color, k / (len(px) // 4)


def naive_frame(lines: Sequence[bytes]) -> List[str]:
    """失敗 2 の見方：端の 1 本の線に、白でない画素が半分以上あれば「枠」。"""
    out = []
    for side, px in zip(SIDES, lines):
        n = len(px) // 4
        if sum(1 for i in range(0, len(px), 4) if px[i:i + 3] != b"\xff\xff\xff") * 2 >= n:
            out.append(side)
    return out


def side_band(strips: Sequence[bytes], limit: int) -> Tuple[str, int, Optional[Tuple[int, int, int]]]:
    """端から内へ並べた線で、帯（そろった色の線の重なり）を探す。

    返すのは ("none" | "band" | "solid", 帯の太さ（線の本数）, 色)。白い帯は背景として "none"。
    """
    color, share = line_color(strips[0])
    if share < BAND_SHARE or color == (31, 31, 31):
        return "none", 0, None
    t = 1
    while t < len(strips):
        c, s = line_color(strips[t])
        if c != color or s < BAND_SHARE:
            break
        t += 1
    if t >= limit:
        return "solid", t, color
    return "band", t, color


def settle_bands(found, depths) -> Tuple[List[str], List[int]]:
    """side_band の結果 4 つ（上・下・左・右）をまとめる。

    4 辺とも同じ色の帯で、どれも辺の長さの 10% より太いときは、大きな商品を置いた単色の地と見て "solid" にする。
    """
    kinds = [k for k, _, _ in found]
    ts = [t for _, t, _ in found]
    colors = {c for _, _, c in found}
    if kinds == ["band"] * 4 and len(colors) == 1 and all(t >= d * SOLID_ALL4 for t, d in zip(ts, depths)):
        kinds = ["solid"] * 4
    return kinds, ts


def frame_kind(bands: Sequence[str]) -> str:
    """帯のある辺（上・下・左・右）から、楽天の言い方（4 辺・L 字・帯状）に近い名前をつける。"""
    on = [s for s, b in zip(SIDES, bands) if b == "band"]
    if not on:
        return ""
    if len(on) == 4:
        return "4 辺の枠"
    if len(on) == 2 and {"上", "下"} != set(on) and {"左", "右"} != set(on):
        return f"L 字（{'・'.join(on)}）"
    return f"帯状（{'・'.join(on)}）"


def judge(mall: Mall, W: int, H: int, cells: Optional[int], text_px: float, bands, band_t, edge: Edge,
          file_name: Optional[str], n_layers: int, s: int) -> Tuple[List[str], int]:
    out: List[str] = [f"{mall.label}（ルールのファイルで確かめた日 {mall.checked}）"]
    bad = 0
    n2 = mall.grid * mall.grid
    if mall.text_max_pct is not None:
        if cells is None:
            out.append("－ 文字の量：文字のレイヤーも選択範囲もないので、数えていません（画像に焼きこんだ文字は、選んでから測ってください）")
        else:
            p = round(cells * 100 / n2)
            mark = "○" if p <= mall.text_max_pct else "×"
            bad += mark == "×"
            out.append(f"{mark} 文字の量：{mall.grid}×{mall.grid} のマス目で {cells} マス（{p}%。{mall.text_max_pct}% 以下が目安）"
                       f"・画素で数えると {text_px:.1f}%")
    sides = [f"{side} {t * s}px" for side, b, t in zip(SIDES, bands, band_t) if b == "band"]
    kind = frame_kind(bands)
    if mall.frame == "none":
        if kind:
            bad += 1
            out.append(f"× 枠：{kind}。そろった色の帯（{'・'.join(sides)}）")
        else:
            out.append("○ 枠：端にそろった色の帯は見つかりませんでした")
    white = edge.white == edge.total
    solid = [side for side, b in zip(SIDES, bands) if b == "solid"]
    if mall.background != "any":
        if white:
            out.append("○ 背景：端の画素が全部純白（255,255,255）")
        elif solid:
            bad += 1
            out.append(f"× 背景：白ではない同じ色が、端から奥まで続いています（{'・'.join(solid)}）。単色の地かもしれません")
        elif mall.background == "white":
            bad += 1
            out.append(f"× 背景：端の画素の {round((edge.total - edge.white) * 100 / edge.total)}% が純白ではありません")
        else:
            out.append("△ 背景：純白ではないので、写真の背景かもしれません（グラデーションや、合成の自然さは目で確かめてください）")
    long = max(W, H)
    if mall.min_long and long < mall.min_long or mall.max_long and long > mall.max_long:
        bad += 1
        out.append(f"× 長辺 {long}px（{mall.min_long or 1}〜{mall.max_long or '上限なし'}px の外）")
    elif mall.min_long or mall.max_long:
        out.append(f"○ 長辺 {long}px")
    if mall.recommend is not None:
        out.append(recommend_line(mall.recommend, W, H))
    if not mall.animation:
        if file_name and file_name.lower().endswith(".gif") and n_layers > 1:
            bad += 1
            out.append(f"× アニメーション：レイヤーが {n_layers} 枚の GIF です（アニメーション GIF かもしれません）")
        else:
            out.append("○ アニメーション：レイヤーが何枚もある GIF ではありません")
    if s > 1:
        out.append(f"大きい画像なので、帯は 1/{s} に縮めて探しました")
    out.append(f"目安：× が {bad} 個" if bad else
               "目安：測った項目に × はありません（モールの判定とは同じではありません。画像全体を目で確かめてください）")
    return out, bad
