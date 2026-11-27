# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import jpcal as J  # noqa: E402

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "step03" / "syukujitsu_2019_2027.csv"
SAME = {"振替休日": "休日", "国民の休日": "休日", "即位の日": "休日（祝日扱い）",
        "即位礼正殿の儀": "休日（祝日扱い）", "体育の日": "体育の日（スポーツの日）"}


def official():
    out = {}
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        d, name = line.split(",")
        y, m, dd = map(int, d.split("/"))
        out.setdefault(y, {})[date(y, m, dd)] = name
    return out


class JpcalTest(unittest.TestCase):
    def test_same_as_cabinet_office(self):
        off = official()
        self.assertEqual(sorted(off), list(range(2019, 2028)))
        for y, days in off.items():
            mine = {d: SAME.get(n, n) for d, n in J.holidays(y).items()}
            self.assertEqual(mine, days, y)

    def test_failures(self):
        self.assertEqual(J.naive_holidays(2026)[date(2026, 1, 15)], "成人の日")
        self.assertEqual(J.holidays(2026)[date(2026, 1, 12)], "成人の日")
        self.assertNotIn(date(2026, 5, 6), J.holidays(2026, substitute=False))
        self.assertEqual(J.holidays(2026)[date(2026, 5, 6)], "振替休日")
        self.assertEqual(J.holidays(2026)[date(2026, 9, 22)], "国民の休日")
        self.assertEqual(J.naive_wareki(2019), "令和1年")
        self.assertEqual([J.wareki(2019, 4, 30), J.wareki(2019, 5, 1), J.wareki(2026, 1, 1)], ["平成31年", "令和元年", "令和8年"])
        self.assertEqual(J.title(2019, 4), "2019年（平成31年）4月")
        self.assertEqual(J.title(2026, 9), "2026年（令和8年）9月")

    def test_grid_and_checks(self):
        w = J.weeks(2026, 9, "sun")
        self.assertEqual(w[0][:3], [0, 0, 1])
        self.assertEqual(J.weeks(2026, 9, "mon")[0][:2], [0, 1])
        self.assertEqual(J.header_names("sun")[0], "日")
        self.assertEqual(len(J.months(2026, 1, "year")), 12)
        self.assertEqual(J.file_name(2026, 9), "calendar-2026-09.png")
        for bad in ((2018, 1), (2028, 1), (True, 1), (2026, 0), (2026, 13), ("2026", 1)):
            with self.assertRaises(J.CalendarError):
                J.months(bad[0], bad[1], "month")
        for f, a in ((J.weeks, (2026, 1, "sat")), (J.months, (2026, 1, "week"))):
            with self.assertRaises(J.CalendarError):
                f(*a)
        self.assertIn("22日 国民の休日", J.describe(2026, 9))


if __name__ == "__main__":
    unittest.main()
