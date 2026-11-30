# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-6：保存済みの GitHub Releases の JSON を読み、新しい版があるかを確かめる（ネットにはつながない。ダウンロードも自動入れ替えもしない。GIMP なしで動く）。"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import text
from . import selectai as S

MAX_JSON_BYTES = 256_000
MAX_RELEASES = 50
MAX_ASSETS = 30
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
VERSION_RE = re.compile(r"^v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
SUM_NAMES = ("SHA256SUMS", "SHA256SUMS.txt", "sha256sums.txt")
NOTE = ("結果は目安です。このツールはネットにつながず、保存済みの JSON を読むだけです。"
        "ダウンロードや自動の入れ替えはしません。新しい版は配布元のページで中身と SHA256 を確かめてから、自分で入れてください")


class UpdCheckError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_string_newer(current: str, latest: str) -> bool:
    """失敗の見本：版番号を文字列のまま比べる（"0.10.0" が "0.9.0" より古いと判定してしまう）。"""
    return latest > current


def refuse_auto_update() -> None:
    raise UpdCheckError("新しい版の自動ダウンロードや入れ替えはしません。配布元のページで中身と SHA256 を確かめてから、自分で入れてください")


def parse_version(v: str) -> Tuple[int, int, int]:
    m = VERSION_RE.match((v or "").strip())
    if not m:
        raise UpdCheckError(f"版番号は 1.2.3 の形（先頭の v は可）で入れてください: {text.preview(str(v), 20)}")
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def check_repo(repo: str) -> str:
    text.check_user_text("配布元のリポジトリ", repo, 140)
    if not REPO_RE.match(repo):
        raise UpdCheckError("配布元のリポジトリは「持ち主/リポジトリ名」の形で入れてください")
    return repo


def load_releases_file(json_path) -> List[Dict[str, object]]:
    if json_path is None or str(json_path).strip() == "":
        raise UpdCheckError("保存済みの Releases の JSON ファイルを選んでください")
    p = Path(json_path)
    if p.is_symlink() or not p.is_file():
        raise UpdCheckError("JSON は、リンクではない、ふつうのファイルを選んでください")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise UpdCheckError("リンクまたは開けないファイルは読みません") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_JSON_BYTES:
            raise UpdCheckError(f"ファイルが大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
        raw = f.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise UpdCheckError(f"ファイルが大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise UpdCheckError(f"JSON の形が正しくありません: {e}") from e
    if not isinstance(data, list) or not data:
        raise UpdCheckError("Releases の JSON は、版の一覧（配列）にしてください")
    if len(data) > MAX_RELEASES:
        raise UpdCheckError(f"版の一覧は {MAX_RELEASES} 件までにしてください")
    return data


def pick_latest(data: List[Dict[str, object]], repo: str) -> Dict[str, object]:
    """下書きと試験版を外し、配布元が一致する版のうち、いちばん新しいものを選ぶ。"""
    repo = check_repo(repo)
    prefix = f"https://github.com/{repo}/releases/"
    best = None
    skipped = 0
    for rel in data:
        if not isinstance(rel, dict):
            raise UpdCheckError("版の一覧の中に、形の違う項目があります")
        if rel.get("draft") or rel.get("prerelease"):
            skipped += 1
            continue
        url = str(rel.get("html_url", ""))
        if not url.startswith(prefix):
            raise UpdCheckError("配布元のページが、指定したリポジトリ以外を指しています。この JSON は使いません")
        ver = parse_version(str(rel.get("tag_name", "")))
        assets = rel.get("assets") or []
        if not isinstance(assets, list) or len(assets) > MAX_ASSETS:
            raise UpdCheckError(f"添付ファイルの一覧は {MAX_ASSETS} 件までにしてください")
        names = []
        for a in assets:
            if not isinstance(a, dict):
                raise UpdCheckError("添付ファイルの項目の形が違います")
            names.append(text.check_user_text("添付ファイル名", str(a.get("name", "")), 120))
        if best is None or ver > best["version"]:
            best = {"version": ver, "tag": str(rel["tag_name"]), "url": url, "assets": names}
    if best is None:
        raise UpdCheckError("正式な版が見つかりません（下書きと試験版は数えません）")
    best["skipped"] = skipped
    best["has_sums"] = any(n in SUM_NAMES for n in best["assets"])
    return best


def compare(current: str, latest: Dict[str, object]) -> Dict[str, object]:
    cur = parse_version(current)
    newer = latest["version"] > cur
    return {"current": ".".join(map(str, cur)), "latest": ".".join(map(str, latest["version"])),
            "newer": newer, "url": latest["url"], "has_sums": latest["has_sums"],
            "skipped": latest["skipped"], "assets": latest["assets"]}


def build_report_text(res: Dict[str, object], repo: str) -> str:
    state = "新しい版があります" if res["newer"] else "いまの版が最新です"
    lines = [
        f"配布元: {repo}",
        f"いまの版: {res['current']}",
        f"見つかった最新の正式版: {res['latest']}（{state}）",
        f"配布元のページ: {res['url']}",
        f"SHA256 の控え: {'あり' if res['has_sums'] else 'なし（入れる前に作者へ確かめる）'}",
        f"数えなかった下書き・試験版: {res['skipped']} 件",
        "注意: この結果は保存した時点の JSON にもとづく目安です。ダウンロードや自動の入れ替えはしていません。",
    ]
    return "\n".join(lines) + "\n"


def describe(res: Dict[str, object]) -> List[str]:
    state = "新しい版があります" if res["newer"] else "いまの版が最新です"
    sums = "SHA256 の控えあり" if res["has_sums"] else "SHA256 の控えなし"
    return [f"更新の確認：{res['current']} → {res['latest']}（{state}・{sums}）", NOTE]
