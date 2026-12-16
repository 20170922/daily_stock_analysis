# -*- coding: utf-8 -*-
import unittest

from src.services.morning_plan.parser import (
    extract_name_code_map,
    extract_opening_checklist,
    _enrich_check_item,
)


SAMPLE = """
#### 明日开盘只核对 5 条
- 【9:25】大连热电（3板）竞价封单≥1.08亿 → 观望
- 【9:25】中恒电气高开>3% → 不接
| 时段 | 核对项 | 触发动作 |
|---|---|---|
| 9:25 | 昨涨停均值≥+1% | 追涨 |
### 热度榜
| 排名 | 个股 | 代码 |
| 1 | 常山北明 | 000158.SZ |
"""


class TestMorningPlanParser(unittest.TestCase):
    def test_extract_checklist(self):
        items = extract_opening_checklist(SAMPLE)
        self.assertGreaterEqual(len(items), 2)
        self.assertIn("大连热电", items[0].stock_names)
        self.assertEqual(items[0].seal_yi_min, 1.08)

    def test_name_code_map(self):
        m = extract_name_code_map(SAMPLE)
        self.assertEqual(m.get("常山北明"), "000158")

    def test_low_open_range(self):
        item = _enrich_check_item("【9:30】热榜低开-2%～0%放量 → 低吸", "9:30")
        self.assertEqual(item.pct_low_open_min, -2.0)
        self.assertEqual(item.pct_low_open_max, 0.0)


if __name__ == "__main__":
    unittest.main()