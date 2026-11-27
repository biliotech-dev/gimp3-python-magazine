# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""スプライトシート（テクスチャアトラス）の並べ方と JSON（core.platform の続き、ステップ3-57）。標準ライブラリだけで動く。

- 並べ方は「棚」のやり方：高いものから順に、左から右へ置き、はみ出したら次の段へ。同じ入力なら同じ結果
- JSON は PixiJS の Spritesheet の例と同じ形（frames・frame・spriteSourceSize・sourceSize・meta）
- 読み返すときも json.loads だけ。中身は validate() で形と数を確かめる（eval・pickle は使わない）
GIMP は使わない。AI も使わない。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
MAX_SIDES = {"2048": 2048, "4096": 4096, "8192": 8192}
PADDING = (0, 16, 2)              # スプライトのあいだとまわりの透明な余白（px）
MAX_FRAMES = 512
MAX_NAME = 100


class AtlasError(ValueError):
    pass


@dataclass(frozen=True)
class Sprite:
    name: str
    sw: int          # 元の大きさ（キャンバス）
    sh: int
    tx: int          # 切り出した所（元の中の位置と大きさ）
    ty: int
    tw: int
    th: int


@dataclass(frozen=True)
class Place:
    sprite: Sprite
    x: int           # アトラスの中の位置
    y: int


def check_names(names: Sequence[str]) -> None:
    if not names:
        raise AtlasError("見えているレイヤーがありません")
    if len(names) > MAX_FRAMES:
        raise AtlasError(f"レイヤーは {MAX_FRAMES} 枚までです（いまは {len(names)} 枚）")
    seen = {}
    for i, n in enumerate(names, 1):
        if not n.strip() or len(n) > MAX_NAME or any(not c.isprintable() for c in n):
            raise AtlasError(f"{i} 枚目のレイヤーの名前が使えません（空・{MAX_NAME} 文字より長い・見えない文字）")
        if n in seen:
            raise AtlasError(f"レイヤーの名前「{n}」が {seen[n]} 枚目と {i} 枚目で同じです。JSON では、あとのものが前のものを消します")
        seen[n] = i


def trim_box(alpha: bytes, w: int, h: int, trim: bool) -> Optional[Tuple[int, int, int, int]]:
    """アルファの並びから、切り出す四角（x, y, 幅, 高さ）。trim=False ならキャンバス全体。何もなければ None。"""
    if len(alpha) != w * h:
        raise AtlasError("画素の数が合いません")
    if not alpha.strip(b"\0"):
        return None
    if not trim:
        return 0, 0, w, h
    ys = [y for y in range(h) if alpha[y * w:(y + 1) * w].strip(b"\0")]
    x0, x1 = w, 0
    for y in ys:
        row = alpha[y * w:(y + 1) * w]
        x0 = min(x0, len(row) - len(row.lstrip(b"\0")))
        x1 = max(x1, len(row.rstrip(b"\0")))
    return x0, ys[0], x1 - x0, ys[-1] - ys[0] + 1


def next_pot(n: int) -> int:
    p = 1
    while p < n:
        p *= 2
    return p


def pack(sprites: Sequence[Sprite], padding: int, max_side: int, pot: bool = False) -> Tuple[List[Place], int, int]:
    """棚のやり方で並べる。幅は max_side まで。戻り値は（置き場所、アトラスの幅、高さ）。"""
    if isinstance(padding, bool) or not isinstance(padding, int) or not PADDING[0] <= padding <= PADDING[1]:
        raise AtlasError(f"余白は {PADDING[0]}〜{PADDING[1]}px です（いまは {padding!r}）")
    big = [s.name for s in sprites if s.tw + 2 * padding > max_side or s.th + 2 * padding > max_side]
    if big:
        raise AtlasError(f"{max_side}px に入らない絵があります：{'・'.join(big[:3])}")
    order = sorted(sprites, key=lambda s: (-s.th, -s.tw, s.name))
    places, x, y, shelf, width = [], padding, padding, 0, 0
    for s in order:
        if x + s.tw + padding > max_side:
            x, y, shelf = padding, y + shelf + padding, 0
        places.append(Place(s, x, y))
        x += s.tw + padding
        shelf = max(shelf, s.th)
        width = max(width, x)
    height = y + shelf + padding
    if pot:
        width, height = next_pot(width), next_pot(height)
    if height > max_side or width > max_side:
        raise AtlasError(f"{max_side}×{max_side}px に入りません（並べると {width}×{height}px）。余白を小さくするか、大きさを上げてください")
    by_name = {p.sprite.name: p for p in places}
    return [by_name[s.name] for s in sprites], width, height


def naive_json(places: Sequence[Place]) -> str:
    """失敗の見本：名前をそのまま辞書のキーにして、切り出した位置（spriteSourceSize）も書かない。"""
    frames = {}
    for p in places:
        frames[p.sprite.name] = {"frame": {"x": p.x, "y": p.y, "w": p.sprite.tw, "h": p.sprite.th}}
    return json.dumps({"frames": frames}, ensure_ascii=False)


def naive_concat(places: Sequence[Place]) -> str:
    """失敗の見本：JSON を、文字のつなぎ合わせで書いた（名前の「"」や「\\」をそのまま入れる）。"""
    rows = [f'"{p.sprite.name}": {{"frame": {{"x": {p.x}, "y": {p.y}, "w": {p.sprite.tw}, "h": {p.sprite.th}}}}}'
            for p in places]
    return '{"frames": {' + ", ".join(rows) + "}}"


def to_json(places: Sequence[Place], width: int, height: int, image_name: str, version: str) -> str:
    frames = {}
    for p in places:
        s = p.sprite
        frames[s.name] = {
            "frame": {"x": p.x, "y": p.y, "w": s.tw, "h": s.th},
            "rotated": False,
            "trimmed": (s.tx, s.ty, s.tw, s.th) != (0, 0, s.sw, s.sh),
            "spriteSourceSize": {"x": s.tx, "y": s.ty, "w": s.tw, "h": s.th},
            "sourceSize": {"w": s.sw, "h": s.sh},
        }
    meta = {"app": "GPM gpm-atlas", "version": version, "image": image_name, "format": "RGBA8888",
            "size": {"w": width, "h": height}, "scale": "1"}
    data = {"frames": frames, "meta": meta}
    validate(data)
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _int(v, lo, hi, where):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise AtlasError(f"{where} の数が正しくありません")
    return v


def validate(data) -> Dict[str, int]:
    """アトラスの JSON の形を確かめる（読み返すとき用）。frames の四角がアトラスの外に出ていないかも見る。"""
    if not isinstance(data, dict) or set(data) != {"frames", "meta"}:
        raise AtlasError("frames と meta だけの形ではありません")
    meta, frames = data["meta"], data["frames"]
    if not isinstance(meta, dict) or not isinstance(meta.get("size"), dict) or not isinstance(meta.get("image"), str):
        raise AtlasError("meta の形が正しくありません")
    if "/" in meta["image"] or "\\" in meta["image"] or meta["image"].startswith("."):
        raise AtlasError("meta の image は、同じフォルダのファイル名だけにしてください")
    W = _int(meta["size"].get("w"), 1, max(MAX_SIDES.values()), "meta.size.w")
    H = _int(meta["size"].get("h"), 1, max(MAX_SIDES.values()), "meta.size.h")
    if not isinstance(frames, dict) or not 1 <= len(frames) <= MAX_FRAMES:
        raise AtlasError("frames の数が正しくありません")
    for name, f in frames.items():
        if not isinstance(f, dict) or not isinstance(f.get("frame"), dict):
            raise AtlasError(f"{name[:30]} の形が正しくありません")
        r = f["frame"]
        x, y = _int(r.get("x"), 0, W, "frame.x"), _int(r.get("y"), 0, H, "frame.y")
        w, h = _int(r.get("w"), 1, W, "frame.w"), _int(r.get("h"), 1, H, "frame.h")
        if x + w > W or y + h > H:
            raise AtlasError(f"{name[:30]} の四角がアトラスの外に出ています")
        ss, src = f.get("spriteSourceSize"), f.get("sourceSize")
        if not isinstance(ss, dict) or not isinstance(src, dict):
            raise AtlasError(f"{name[:30]} に spriteSourceSize・sourceSize がありません")
        sw, sh = _int(src.get("w"), 1, 30000, "sourceSize.w"), _int(src.get("h"), 1, 30000, "sourceSize.h")
        if _int(ss.get("x"), 0, sw, "spriteSourceSize.x") + w > sw or _int(ss.get("y"), 0, sh, "spriteSourceSize.y") + h > sh:
            raise AtlasError(f"{name[:30]} の spriteSourceSize が元の大きさの外です")
    return {"frames": len(frames), "w": W, "h": H}


def load(text: str) -> Dict[str, int]:
    """JSON の文字だけを読む（json.loads）。大きすぎる文字は読まない。"""
    if len(text) > 5_000_000:
        raise AtlasError("JSON が大きすぎます（5MB まで）")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise AtlasError(f"JSON として読めません：{str(e)[:60]}") from None
    return validate(data)


def describe(places: Sequence[Place], width: int, height: int, padding: int, trim: bool) -> List[str]:
    used = sum(p.sprite.tw * p.sprite.th for p in places)
    out = [f"スプライト {len(places)} 枚・余白 {padding}px・透明な所を{'切り落とす' if trim else '切り落とさない'}"
           f" → アトラス {width}×{height}px（絵の面積 {used * 100 // (width * height)}%）"]
    for p in places:
        s = p.sprite
        out.append(f"{s.name}：({p.x}, {p.y}) {s.tw}×{s.th}・元 {s.sw}×{s.sh} の ({s.tx}, {s.ty}) から")
    return out
