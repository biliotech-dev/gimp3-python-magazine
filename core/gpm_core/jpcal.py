# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""祝日入りの月のカレンダー（和暦も）の部品（core.platform）。

- 祝日は、国民の祝日に関する法律の決まり（日にち・第 n 月曜日・振替休日・国民の休日）と、
  2019〜2021 年の特別な決まりから、Python だけで計算する。外のライブラリ（jpholiday など）は入れない（T02）
- 春分の日・秋分の日は、国立天文台が前の年の 2 月に官報で公表する。計算の式で先の年を当てずに、
  内閣府の祝日の一覧（syukujitsu.csv）にある 2019〜2027 年だけを扱う
- 和暦は、令和が 2019 年 5 月 1 日から（元号を改める政令）。1 年目は「元年」
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Dict, List, Tuple

YEARS = (2019, 2027)
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
STARTS = {"sun": "日曜はじまり", "mon": "月曜はじまり"}
SPANS = {"month": "1 か月", "year": "1 年（12 か月）"}
ERAS = ((date(2019, 5, 1), 2018, "令和"), (date(1989, 1, 8), 1988, "平成"))
SPRING = {2019: 21, 2020: 20, 2021: 20, 2022: 21, 2023: 21, 2024: 20, 2025: 20, 2026: 20, 2027: 21}
AUTUMN = {2019: 23, 2020: 22, 2021: 23, 2022: 23, 2023: 23, 2024: 22, 2025: 23, 2026: 23, 2027: 23}
WEEK_NAMES = "月火水木金土日"                 # date.weekday() の 0〜6


class CalendarError(ValueError):
    pass


def check_year(y) -> int:
    if isinstance(y, bool) or not isinstance(y, int) or not YEARS[0] <= y <= YEARS[1]:
        raise CalendarError(f"年は {YEARS[0]}〜{YEARS[1]} です（内閣府の祝日の一覧がある年だけ。"
                            f"春分の日・秋分の日は、前の年の 2 月に官報で決まります）")
    return y


def check_month(m) -> int:
    if isinstance(m, bool) or not isinstance(m, int) or not 1 <= m <= 12:
        raise CalendarError("月は 1〜12 です")
    return m


def wareki(y: int, m: int, d: int = 1) -> str:
    """その日の和暦の年（例：令和8年、令和元年、平成31年）。"""
    day = date(y, m, d)
    for start, offset, name in ERAS:
        if day >= start:
            n = y - offset
            return f"{name}{'元' if n == 1 else n}年"
    raise CalendarError("平成より前の日は扱いません")


def naive_wareki(y: int) -> str:
    """失敗の見本：西暦から 2018 を引いて「令和」をつけた。"""
    return f"令和{y - 2018}年"


def nth_monday(y: int, m: int, n: int) -> date:
    first = date(y, m, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7 + 7 * (n - 1))


def _base(y: int) -> Dict[date, str]:
    h = {date(y, 1, 1): "元日", nth_monday(y, 1, 2): "成人の日", date(y, 2, 11): "建国記念の日",
         date(y, 3, SPRING[y]): "春分の日", date(y, 4, 29): "昭和の日", date(y, 5, 3): "憲法記念日",
         date(y, 5, 4): "みどりの日", date(y, 5, 5): "こどもの日", nth_monday(y, 7, 3): "海の日",
         date(y, 8, 11): "山の日", nth_monday(y, 9, 3): "敬老の日", date(y, 9, AUTUMN[y]): "秋分の日",
         nth_monday(y, 10, 2): "スポーツの日", date(y, 11, 3): "文化の日", date(y, 11, 23): "勤労感謝の日"}
    if y >= 2020:
        h[date(y, 2, 23)] = "天皇誕生日"
    if y == 2019:                                        # 体育の日のまま。即位の日・即位礼正殿の儀（祝日扱い）
        h[nth_monday(y, 10, 2)] = "体育の日"
        h[date(y, 5, 1)] = "即位の日"
        h[date(y, 10, 22)] = "即位礼正殿の儀"
    if y in (2020, 2021):                               # 東京オリンピック・パラリンピックの年の移動
        for d in (nth_monday(y, 7, 3), nth_monday(y, 10, 2), date(y, 8, 11)):
            del h[d]
        moved = {2020: ((7, 23), (7, 24), (8, 10)), 2021: ((7, 22), (7, 23), (8, 8))}[y]
        for (mm, dd), name in zip(moved, ("海の日", "スポーツの日", "山の日")):
            h[date(y, mm, dd)] = name
    return h


def holidays(y: int, substitute: bool = True) -> Dict[date, str]:
    """その年の祝日と休日。substitute=False は失敗の見本（振替休日・国民の休日を入れない）。"""
    h = _base(check_year(y))
    if not substitute:
        return dict(sorted(h.items()))
    base = set(h)
    for d in sorted(base):                               # 第 3 条第 2 項：日曜の祝日のあとの、最も近い祝日でない日
        if d.weekday() == 6:
            n = d + timedelta(days=1)
            while n in h:
                n += timedelta(days=1)
            h[n] = "振替休日"
    for d in sorted(base):                               # 第 3 条第 3 項：前の日と次の日が祝日の、祝日でない日
        n = d + timedelta(days=1)
        if n not in base and n + timedelta(days=1) in base and n not in h:
            h[n] = "国民の休日"
    return dict(sorted(h.items()))


def naive_holidays(y: int) -> Dict[date, str]:
    """失敗の見本：昔の決まった日のまま（成人の日 1/15・海の日 7/20・敬老の日 9/15・体育の日 10/10）。"""
    h = {date(y, 1, 1): "元日", date(y, 1, 15): "成人の日", date(y, 2, 11): "建国記念の日",
         date(y, 2, 23): "天皇誕生日", date(y, 3, 20): "春分の日", date(y, 4, 29): "昭和の日",
         date(y, 5, 3): "憲法記念日", date(y, 5, 4): "みどりの日", date(y, 5, 5): "こどもの日",
         date(y, 7, 20): "海の日", date(y, 8, 11): "山の日", date(y, 9, 15): "敬老の日",
         date(y, 9, 23): "秋分の日", date(y, 10, 10): "体育の日", date(y, 11, 3): "文化の日",
         date(y, 11, 23): "勤労感謝の日"}
    return dict(sorted(h.items()))


def weeks(y: int, m: int, start: str) -> List[List[int]]:
    """月の週ごとの日にち（その月でない所は 0）。"""
    if start not in STARTS:
        raise CalendarError("週のはじまりの選び方がちがいます")
    cal = calendar.Calendar(firstweekday=6 if start == "sun" else 0)
    return cal.monthdayscalendar(check_year(y), check_month(m))


def header_names(start: str) -> List[str]:
    order = [6, 0, 1, 2, 3, 4, 5] if start == "sun" else list(range(7))
    return [WEEK_NAMES[i] for i in order]


def months(y: int, m: int, span: str) -> List[Tuple[int, int]]:
    if span not in SPANS:
        raise CalendarError("作る長さの選び方がちがいます")
    check_year(y)
    return [(y, check_month(m))] if span == "month" else [(y, k) for k in range(1, 13)]


def title(y: int, m: int) -> str:
    """見出し。月のはじめと終わりで元号が変わるときは両方書く（2019 年 5 月は令和元年）。"""
    first, last = wareki(y, m, 1), wareki(y, m, calendar.monthrange(y, m)[1])
    era = first if first == last else f"{first}〜{last}"
    return f"{y}年（{era}）{m}月"


def file_name(y: int, m: int) -> str:
    return f"calendar-{y}-{m:02d}.png"


def describe(y: int, m: int) -> str:
    hs = [f"{d.day}日 {n}" for d, n in holidays(y).items() if d.month == m]
    return f"{title(y, m)}：祝日・休日 {len(hs)} 日" + (f"（{'・'.join(hs)}）" if hs else "")
