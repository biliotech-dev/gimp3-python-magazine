# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-5：オフライン署名メモ（HMAC-SHA256 見本）の正規化と検証を行う（課金や秘密鍵は埋め込まない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
from pathlib import Path
from typing import Dict, List, Optional

from . import safety, text
from . import selectai as S

MAX_JSON_BYTES = 16_000
NOTE = ("結果は目安です。このツールは課金処理・オンライン認証サーバーへの通信・秘密鍵の埋め込みを行いません。"
        "本番の配布物では秘密鍵をプログラムに入れず、オフライン署名（公開鍵だけで検証）を使ってください")


class OffSignError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部認証サーバーはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_plain_compare(expected: str, actual: str) -> bool:
    """失敗の見本：普通の == で比べる（タイミングの差や不正形式を見落としやすい）。"""
    return expected == actual


def refuse_online_check() -> None:
    raise OffSignError("オンラインの課金・ライセンスサーバーへ接続して照合する処理は行いません。手元ファイルの署名検証見本だけです")


def canonical_payload(data: Dict[str, object]) -> bytes:
    """署名対象の辞書をキー順固定・空白なしの JSON バイト列にそろえる。"""
    cleaned = {k: data[k] for k in sorted(data) if k != "sig"}
    return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def sign_sample_hmac(payload: Dict[str, object], verify_phrase: str) -> str:
    """手元の学習見本用：実行時に人が入力した短い確認語で HMAC-SHA256 を計算する（コードに鍵は持たない）。"""
    if not verify_phrase or len(verify_phrase) < 4:
        raise OffSignError("確認語は 4 文字以上で入力してください（コードに固定値は置きません）")
    raw = canonical_payload(payload)
    return hmac.new(verify_phrase.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def verify_sample_hmac(payload: Dict[str, object], verify_phrase: str, sig_hex: str) -> bool:
    expected = sign_sample_hmac(payload, verify_phrase)
    return hmac.compare_digest(expected, (sig_hex or "").strip().lower())


def load_license_file(lic_path) -> Dict[str, object]:
    if lic_path is None or str(lic_path).strip() == "":
        raise OffSignError("署名メモ JSON ファイルを選んでください")
    p = Path(lic_path)
    if p.is_symlink() or not p.is_file():
        raise OffSignError("署名メモ JSON は、リンクではない、ふつうのファイルを選んでください")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise OffSignError("リンクまたは開けないファイルは読みません") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_JSON_BYTES:
            raise OffSignError(f"ファイルが大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
        raw = f.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise OffSignError(f"ファイルが大きすぎます（{MAX_JSON_BYTES // 1000}KB まで）")
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise OffSignError(f"JSON の形が正しくありません: {e}") from e
    if not isinstance(obj, dict) or "holder" not in obj or "edition" not in obj or "sig" not in obj:
        raise OffSignError("holder・edition・sig の項目がそろった JSON にしてください")
    if "private_key" in obj or "secret" in obj:
        raise OffSignError("署名メモ JSON に秘密鍵や secret を含めないでください")
    text.check_user_text("所有者名", str(obj["holder"]), 60)
    text.check_user_text("版名", str(obj["edition"]), 40)
    return obj


def build_report_text(obj: Dict[str, object], matched: bool) -> str:
    status = "一致（手元見本の署名と合致）" if matched else "不一致（改ざんまたは確認語違い）"
    lines = [
        f"所有者（マスク済み確認）: {safety.safe_filename(str(obj['holder']), default='user')}",
        f"区分: {obj['edition']}",
        f"署名照合: {status}",
        "注意: 本番配布では非対称署名（クライアントには公開鍵のみ）を使い、秘密鍵はオフラインで厳重に保管してください。",
    ]
    return "\n".join(lines) + "\n"


def describe(obj: Dict[str, object], matched: bool) -> List[str]:
    mark = "一致" if matched else "不一致"
    return [
        f"署名検証：{obj['edition']}（結果：{mark}）",
        NOTE,
    ]
