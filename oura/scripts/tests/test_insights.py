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
    """本期总结 reads the comparison table, never the trailing-window trend."""

    def _report(self, summaries, deltas, prevs=None):
        return {"summaries": summaries,
                "comparison": {"deltas": deltas, "prevs": prevs or {}}}

    def test_summary_ignores_trend_metrics(self):
        """回归：旧实现读 trend_metrics（周期内最后两天之差），于是同一页出现
        「最低心率上升」和「最低心率 -5.2」两个相反结论。"""
        report = {
            "trend_metrics": [{"key": "lowest_hr", "label": "最低心率", "current": 66,
                               "change": 3, "direction": "up", "status": "需留意"}],
            "summaries": {"resting_hr": {"mean": 62.6, "std": 1.85}},
            "comparison": {"deltas": {"resting_hr": -5.2}, "prevs": {"resting_hr": 67.8}},
        }
        summary = insights.period_summary(report)
        self.assertNotIn("上升", summary["lead"])
        self.assertNotIn("回落", summary["lead"])
        self.assertEqual([move["key"] for move in summary["moves"]], ["resting_hr"])
        self.assertEqual(summary["moves"][0]["tone"], insights.GOOD)    # 心率下降是向好

    def test_noise_deltas_are_stated_but_not_graded(self):
        report = self._report(
            {"readiness_score": {"mean": 71, "std": 8.02},
             "activity_score": {"mean": 67.8, "std": 3.25}},
            {"readiness_score": -0.4, "activity_score": 19.4})
        summary = insights.period_summary(report)
        self.assertEqual([move["key"] for move in summary["moves"]], ["activity_score"])
        self.assertEqual(summary["hidden"], 1)
        self.assertEqual(insights.delta_tone("readiness_score", -0.4, 8.02), insights.NONE)
        self.assertEqual(insights.delta_tone("readiness_score", -20.4, 8.02), insights.WARN)

    def test_ungraded_metrics_never_get_a_verdict(self):
        """体温偏差、血氧、呼吸频率只给数值，不判好坏。"""
        report = self._report({"temperature_deviation": {"mean": 0.04, "std": 0.24}},
                              {"temperature_deviation": -0.6})
        self.assertEqual(insights.period_summary(report)["moves"], [])
        self.assertEqual(insights.delta_tone("temperature_deviation", -0.6, 0.24), insights.NONE)

    def test_moves_are_capped_per_direction(self):
        improving = ["sleep_score", "readiness_score", "activity_score", "efficiency"]
        also_improving = ["resting_hr", "avg_hr", "bdi"]     # 这些是「降了才好」
        summaries = {key: {"mean": 50, "std": 1} for key in improving + also_improving}
        deltas = {key: 5 for key in improving}
        deltas.update({key: -5 for key in also_improving})
        moves, hidden = insights.period_moves(self._report(summaries, deltas))
        self.assertEqual(len([m for m in moves if m["tone"] == insights.GOOD]), 2)
        self.assertEqual(len([m for m in moves if m["tone"] == insights.WARN]), 0)
        self.assertEqual(hidden, 5)                          # 5 项够显著但没位置

    def test_lead_states_the_weak_spot(self):
        lead = insights.period_lead({"summaries": {
            "sleep_duration_avg": {"mean": 5 * 3600 + 23 * 60, "std": 600},
            "sedentary_avg": {"mean": 9 * 3600 + 47 * 60, "std": 600},
            "readiness_score": {"mean": 71, "std": 5}}})
        self.assertIn("5 小时 23 分", lead)
        self.assertIn("7 小时", lead)

    def test_lead_when_everything_is_in_range(self):
        lead = insights.period_lead({"summaries": {
            "sleep_duration_avg": {"mean": 8 * 3600, "std": 600},
            "sedentary_avg": {"mean": 5 * 3600, "std": 600},
            "readiness_score": {"mean": 82, "std": 5}}})
        self.assertIn("目标区间", lead)

    def test_actions_no_longer_restate_the_table(self):
        """表格里已有的均值，文字不再抄一遍。"""
        texts = "".join(item["text"] for item in insights.period_actions(_weekly()))
        self.assertNotIn("本期日均", texts)
        self.assertNotIn("本期平均", texts)

    def test_readiness_nudge_does_not_contradict_improving_activity(self):
        report = {"summaries": {"readiness_score": {"mean": 71, "std": 5},
                                "sleep_duration_avg": {"mean": 7 * 3600, "std": 600},
                                "sedentary_avg": {"mean": 5 * 3600, "std": 600}},
                  "events_summary": {"workout": {"count": 2}}}
        texts = {item["title"]: item["text"] for item in insights.period_actions(report)}
        self.assertIn("不要加大训练量", texts["优先恢复"])
        self.assertNotIn("降低训练量", texts["优先恢复"])

    def test_period_actions_three_items(self):
        self.assertEqual(len(insights.period_actions(_weekly())), 3)


if __name__ == "__main__":
    unittest.main()
