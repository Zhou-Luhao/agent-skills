import copy
import datetime
import json
import pathlib
import unittest
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import aggregate
import insights

D = datetime.date
FIX = json.loads(
    (pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "daily_full.json").read_text())


def _daily():
    return aggregate.build_daily(FIX, D(2026, 11, 10))


def _previous_week():
    """The fixture's day copied onto the previous week, so 环比 has data."""
    previous = copy.deepcopy(FIX)
    for docs in previous.values():
        for doc in docs:
            if doc.get("day") == "2026-11-10":
                doc["day"] = "2026-11-04"
            if str(doc.get("timestamp", "")).startswith("2026-11-10"):
                doc["timestamp"] = doc["timestamp"].replace("2026-11-10", "2026-11-04")
    return previous


def _weekly():
    return aggregate.build_period(FIX, D(2026, 11, 9), D(2026, 11, 15),
                                  prev_docs=_previous_week(), today=D(2026, 11, 20))


class GradeTest(unittest.TestCase):
    def test_score_bands(self):
        self.assertEqual(insights.grade(92)["label"], "优秀")
        self.assertEqual(insights.grade(77)["tone"], insights.GOOD)
        self.assertEqual(insights.grade(65)["tone"], insights.WARN)
        self.assertEqual(insights.grade(40)["tone"], insights.BAD)
        self.assertEqual(insights.grade(None)["label"], "暂无数据")

    def test_efficiency_band_is_tighter(self):
        self.assertEqual(insights.efficiency_grade(89)["label"], "良好")
        self.assertEqual(insights.efficiency_grade(93)["label"], "优秀")

    def test_training_light(self):
        self.assertEqual(insights.training_light(92)["label"], "绿灯")
        self.assertEqual(insights.training_light(77)["label"], "黄灯")
        self.assertEqual(insights.training_light(50)["label"], "红灯")
        self.assertEqual(insights.training_light(None)["tone"], insights.NONE)


class NarrativeTest(unittest.TestCase):
    def test_sleep_verdict_on_fixture(self):
        verdict = insights.sleep_verdict(_daily())
        self.assertEqual(verdict["amount"]["label"], "充足")       # 7 小时
        self.assertEqual(verdict["quality"]["label"], "良好")     # 效率 89
        self.assertIn("入睡耗时", verdict["highlight"])             # 最高分 95
        self.assertIn("REM 睡眠", verdict["improve"])              # 最低分 70

    def test_short_sleep_is_flagged(self):
        docs = copy.deepcopy(FIX)
        docs["sleep"][0]["total_sleep_duration"] = 5 * 3600
        verdict = insights.sleep_verdict(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertEqual(verdict["amount"]["label"], "偏短")

    def test_activity_verdict(self):
        verdict = insights.activity_verdict(_daily())
        self.assertEqual(verdict["label"], "合理偏高")             # 中高强度 1 小时
        self.assertIn("步数 8432", verdict["text"])

    def test_long_sitting_is_flagged(self):
        docs = copy.deepcopy(FIX)
        docs["daily_activity"][0]["sedentary_time"] = 11 * 3600
        report = aggregate.build_daily(docs, D(2026, 11, 10))
        self.assertIn("久坐", insights.activity_verdict(report)["text"])
        verdict = insights.activity_verdict(report)
        self.assertEqual(verdict["label"], "活跃但久坐")          # 中高强度仍有 1 小时
        self.assertEqual(verdict["tone"], insights.WARN)
        self.assertTrue(any("久坐" in point for point in insights.attention_points(report)))

    def test_signals_follow_the_data(self):
        titles = [s["title"] for s in insights.signals(_daily())]
        self.assertIn("体温正常", titles)
        self.assertIn("血氧饱和度良好", titles)

    def test_low_blood_oxygen_is_stated_not_judged(self):
        """报告不下健康判断：血氧低于 95% 只陈述数值。"""
        docs = copy.deepcopy(FIX)
        docs["daily_spo2"][0]["spo2_percentage"]["average"] = 94.5
        signals = {s["title"]: s for s in insights.signals(aggregate.build_daily(docs, D(2026, 11, 10)))}
        self.assertNotIn("血氧饱和度偏低", signals)
        self.assertEqual(signals["血氧饱和度"]["tone"], insights.NONE)
        self.assertIn("94.5%", signals["血氧饱和度"]["text"])

    def test_summary_states_the_real_direction(self):
        """心率下降与 HRV 上升都是向好，但方向不能都写成「上升」。"""
        report = {"trend_metrics": [
            {"label": "最低心率", "status": "向好", "direction": "down", "current": 62},
            {"label": "心率变异性（HRV）", "status": "向好", "direction": "up", "current": 23},
            {"label": "准备度", "status": "需留意", "direction": "down", "current": 78},
            {"label": "血氧饱和度", "status": "稳定", "direction": "down", "current": 94.5},
        ]}
        text = insights.trend_summary(report)
        self.assertIn("心率变异性（HRV）上升", text)
        self.assertIn("最低心率回落", text)
        self.assertIn("准备度回落", text)
        self.assertNotIn("最低心率上升", text)
        self.assertNotIn("血氧饱和度", text)        # 稳定的指标不进总结
        self.assertIn("最低心率回落", insights.period_summary(report))

        docs = copy.deepcopy(FIX)
        docs["daily_readiness"][0]["temperature_deviation"] = 0.6
        docs["daily_readiness"][0]["contributors"]["recovery_index"] = 37
        docs["sleep"][0]["average_hrv"] = 30
        docs["sleep"].append({"id": "prev", "day": "2026-11-09", "type": "long_sleep",
                              "total_sleep_duration": 25000, "average_hrv": 45,
                              "lowest_heart_rate": 44})
        report = aggregate.build_daily(docs, D(2026, 11, 10))
        signals = {s["title"]: s for s in insights.signals(report)}
        self.assertEqual(signals["体温偏高"]["tone"], insights.WARN)
        self.assertIn("恢复指数偏低", signals["注意点（恢复指数偏低）"]["title"])
        self.assertEqual(signals["心血管负担偏高"]["tone"], insights.WARN)

    def test_actions_always_three_with_title_and_text(self):
        for item in insights.actions(_daily()):
            self.assertTrue(item["title"])
            self.assertTrue(item["text"])
        self.assertEqual(len(insights.actions(_daily())), 3)

    def test_exercise_advice_follows_the_light(self):
        advice = {item["name"]: item for item in insights.exercise_advice(_daily())}
        self.assertEqual(advice["高强度间歇"]["status"], "暂缓")       # 准备度 77 → 黄灯
        self.assertEqual(advice["Zone 2 有氧"]["status"], "推荐")

    def test_quote_and_focus_are_strings(self):
        self.assertTrue(insights.quote(_daily())["zh"])
        self.assertEqual(insights.focus_next(_daily()), ["睡眠时长", "恢复指数"])


class TrendCellTest(unittest.TestCase):
    def test_change_and_pct_formatting(self):
        cells = insights.trend_cells({"current": 92, "change": 6, "unit": "", "digits": 0,
                                      "vs_avg_pct": 8.0, "band": None})
        self.assertEqual(cells, {"change": "↑ 6", "vs_avg": "+8%"})

    def test_unit_and_band(self):
        cells = insights.trend_cells({"current": 46, "change": -2, "unit": "bpm", "digits": 0,
                                      "vs_avg_pct": None, "band": None})
        self.assertEqual(cells["change"], "↓ 2 bpm")
        temp = insights.trend_cells({"current": -0.02, "change": -0.15, "unit": "℃", "digits": 2,
                                     "vs_avg_pct": None, "band": "正常范围"})
        self.assertEqual(temp, {"change": "↓ 0.15 ℃", "vs_avg": "正常范围"})

    def test_missing_current_renders_dashes(self):
        self.assertEqual(insights.trend_cells({"current": None}),
                         {"change": "—", "vs_avg": "—"})


class PeriodNarrativeTest(unittest.TestCase):
    def test_period_summary_mentions_best_day_and_comparison(self):
        text = insights.period_summary(_weekly())
        self.assertIn("11-10", text)
        self.assertIn("较上期", text)

    def test_period_actions_three_items(self):
        self.assertEqual(len(insights.period_actions(_weekly())), 3)


if __name__ == "__main__":
    unittest.main()
