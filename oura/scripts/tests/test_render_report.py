import datetime
import json
import pathlib
import unittest
from html.parser import HTMLParser
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import aggregate
import render

D = datetime.date
FIX = json.loads(
    (pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "daily_full.json").read_text())


def _daily():
    return aggregate.build_daily(FIX, D(2026, 11, 10))


def _weekly():
    return aggregate.build_period(FIX, D(2026, 11, 9), D(2026, 11, 15),
                                  prev_docs=FIX, today=D(2026, 11, 20))


def _weekly_with_previous():
    """The fixture's day copied onto last week, so 环比 has rows to print."""
    previous = json.loads(json.dumps(FIX))
    for docs in previous.values():
        for doc in docs:
            if doc.get("day") == "2026-11-10":
                doc["day"] = "2026-11-04"
            if str(doc.get("timestamp", "")).startswith("2026-11-10"):
                doc["timestamp"] = doc["timestamp"].replace("2026-11-10", "2026-11-04")
    return aggregate.build_period(FIX, D(2026, 11, 9), D(2026, 11, 15),
                                  prev_docs=previous, today=D(2026, 11, 20))


class NoExternalRefParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bad = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src", "xlink:href") and value and not value.startswith("#"):
                self.bad.append((tag, key, value))


class HtmlTest(unittest.TestCase):
    def test_doctype_and_inline_style(self):
        html = render.render_html(_daily())
        self.assertTrue(html.lstrip().startswith("<!doctype html>"))
        self.assertIn("<style>", html)
        self.assertIn('charset="utf-8"', html.lower())

    def test_no_external_references(self):
        for report in (_daily(), _weekly()):
            parser = NoExternalRefParser()
            parser.feed(render.render_html(report))
            self.assertEqual(parser.bad, [])

    def test_no_script_tag(self):
        self.assertNotIn("<script", render.render_html(_daily()))

    def test_scores_present(self):
        html = render.render_html(_daily())
        self.assertIn("82", html)
        self.assertIn("77", html)
        self.assertIn("90", html)

    def test_missing_domain_shows_placeholder(self):
        docs = {k: v for k, v in FIX.items() if k != "daily_spo2"}
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("无数据", html)

    def test_user_text_is_escaped(self):
        docs = json.loads(json.dumps(FIX))
        docs["workout"][0]["label"] = '<script>alert("x")</script>'
        docs["tag"][0]["text"] = '<img src=x onerror="alert(1)">'
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;", html)

    def test_pii_never_rendered(self):
        html = render.render_html(_daily())
        self.assertNotIn("agent@example.com", html)
        self.assertNotIn("biological_sex", html)

    def test_seconds_rendered_as_hours_minutes(self):
        html = render.render_html(_daily())
        self.assertIn("7 小时", html)

    def test_weekly_has_trend_and_comparison(self):
        html = render.render_html(_weekly())
        self.assertIn('aria-label="每日评分趋势"', html)
        self.assertIn("环比", html)

    def test_weekly_cards_labeled_as_mean(self):
        html = render.render_html(_weekly())
        self.assertIn("周期均值", html)

    def test_weekly_reports_averaged_steps_not_first_day(self):
        md = render.render_markdown(_weekly())
        self.assertIn("步数（日均）", md)

    def test_dark_dashboard_tokens(self):
        html = render.render_html(_daily())
        # 深色看板（参照 Oura 日报截图）：深海军蓝底 + 卡片面板 + 指标族配色
        self.assertIn("#04121d", html.lower())
        self.assertIn("#0b2233", html.lower())
        for tone in ("#4fd78b", "#b587ff", "#3d9be9"):
            self.assertIn(tone.lower(), html.lower())
        self.assertIn('class="card ', html)

    def test_daily_report_has_kpi_grid_and_sections(self):
        html = render.render_html(_daily())
        for section in ("今日总览", "关键生理指标", "睡眠分析", "睡眠分期", "睡眠评分细分",
                        "准备度构成", "身体信号解读", "昨日活动", "活动评分构成",
                        "近 7 天趋势", "今日建议与行动", "心率", "扩展指标", "数据说明"):
            self.assertIn(section, html)

    def test_daily_has_ring_gauges_sparklines_and_physio_deltas(self):
        html = render.render_html(_daily())
        self.assertIn('aria-label="准备度"', html)
        self.assertIn("近 7 天走势", html)
        self.assertIn("与昨天变化", html)
        for label in ("最低心率", "平均夜间心率", "心率变异性（HRV）", "体温偏差", "血氧饱和度", "呼吸频率"):
            self.assertIn(label, html)
        # fixture: readiness.temperature_deviation = 0.12
        self.assertIn("+0.12", html)

    def test_daily_physio_delta_uses_previous_day(self):
        docs = json.loads(json.dumps(FIX))
        docs["sleep"].append({"id": "sl-prev", "day": "2026-11-09", "type": "long_sleep",
                              "total_sleep_duration": 25000, "lowest_heart_rate": 50,
                              "average_hrv": 40})
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        # 最低心率 47 - 50 = -3（下降为好，绿色）；HRV 48 - 40 = +8
        self.assertIn("↓ 3 bpm", html)
        self.assertIn("↑ 8 ms", html)


    def test_blood_oxygen_delta_is_not_graded(self):
        """血氧的日间变化只标方向，不标好坏，与趋势表的「稳定」保持一致。"""
        docs = json.loads(json.dumps(FIX))
        docs["daily_spo2"].append({"id": "sp-09", "day": "2026-11-09",
                                   "spo2_percentage": {"average": 96.6}})
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        cell = html[html.index("<td>血氧饱和度</td><td class=\"v\">"):]
        self.assertIn('<span class="delta flat">↓ 0.2</span>', cell[:200])

    def test_raw_floats_are_formatted(self):
        """真实 API 会给出 6.7534980773 这类浮点数，不能原样打印。"""
        kv = render._kv("脉搏波速度", 6.7534980773, "m/s")
        self.assertIn("6.75<small>m/s</small>", kv)
        self.assertNotIn("6.7534", kv)
        self.assertIn(">51.3<", render.svg_hbars([("日间恢复", 51.3)]))

    def test_partial_week_chart_plots_only_elapsed_days(self):
        rep = aggregate.build_period(FIX, D(2026, 11, 9), D(2026, 11, 15),
                                     prev_docs=None, today=D(2026, 11, 11))
        html = render.render_html(rep)
        start = html.index('aria-label="每日评分趋势"')
        chart = html[start:html.index('class="legend"', start)]
        self.assertIn(">11-10</span>", chart)      # 已过的最后一天在图上
        self.assertNotIn(">11-15</span>", chart)   # 还没到来的日子不占图宽
        self.assertNotIn(">11-12</span>", chart)
        self.assertIn("<td>11-15</td>", html)      # 但报表里仍有位置
        self.assertIn("久坐时间（日均）", html)
        self.assertIn("8432", html[html.index("区间分布"):])   # 日均步数一行有值

    def test_score_axis_drops_below_50_when_the_data_does(self):
        """睡眠分数 49 不能落到纵轴下限之外。"""
        docs = json.loads(json.dumps(FIX))
        docs["daily_sleep"].append({"id": "ds-09", "day": "2026-11-09", "score": 49})
        rep = aggregate.build_period(docs, D(2026, 11, 9), D(2026, 11, 15),
                                     prev_docs=None, today=D(2026, 11, 20))
        html = render.render_html(rep)
        card = html[html.index('<span class="t">每日评分趋势</span>'):]
        ticks = card[card.index('class="yticks"'):card.index("<svg")]
        self.assertIn(">40</span>", ticks)      # 纵轴下限随数据下移到 40
        self.assertIn(">100</span>", ticks)
        self.assertIn('stroke-dasharray="5 5"', card[:card.index("</svg>")])  # 85 分线确实画了

    def test_no_english_echoes_emoji_or_middle_dots(self):
        """模板腔的痕迹：逐卡英文副标题、emoji 图标、中间点连接。"""
        import re
        html = render.render_html(_daily())
        self.assertNotIn('class="en"', html)
        self.assertNotIn("Readiness", html)
        self.assertFalse(re.findall("[\U0001F300-\U0001FAFF]", html))
        self.assertNotIn("·", html)

    def test_progress_rail_is_visible(self):
        """进度条底槽与卡片底的对比度至少 3:1，否则读不出填了多少。"""
        def luminance(hex_color):
            channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                      for c in channels]
            return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
        contrast = (luminance(render.TRACK) + 0.05) / (luminance(render.PANEL) + 0.05)
        self.assertGreaterEqual(contrast, 3.0)

    def test_good_is_not_coloured_and_attention_is_amber(self):
        """颜色只表示指标归属：同一个 78 分在环里和表里不再一个绿一个蓝。"""
        html = render.render_html(_weekly())
        self.assertIn('<td><span class="pill">77</span></td>', html)       # ≥70：中性
        self.assertIn(".tone-good{color:var(--ink)}", html)
        self.assertIn('<ol class="points warn">', render.render_html(_daily()))

    def test_small_delta_keeps_a_decimal(self):
        """+0.5 的变化不能四舍五入成「↑ 0」。"""
        self.assertIn("↑ 0.5", render._delta_html(48.5, 48.0, 0, "up"))
        self.assertIn("→ 0", render._delta_html(48.0, 48.0, 0, "up"))

    def test_training_light_and_three_actions(self):
        html = render.render_html(_daily())   # readiness 77 → 黄灯
        self.assertIn("黄灯", html)
        self.assertIn("今天只做 3 件事", html)
        self.assertIn("今日一句话", html)
        self.assertIn("明日重点关注", html)

    def test_weekly_keeps_the_extended_metrics(self):
        """旧版周报顶部的三个指标不能因为改版而消失。"""
        html = render.render_html(_weekly())
        md = render.render_markdown(_weekly())
        for label in ("呼吸紊乱指数", "心血管年龄", "脉搏波速度"):
            self.assertIn(label, html)
            self.assertIn(label, md)
        self.assertIn("2.1", html)    # 呼吸紊乱指数均值
        self.assertIn("6.4", html)    # 脉搏波速度均值
        # 日报里这三项仍只在「扩展指标」卡，不挤进关键生理指标表
        daily_html = render.render_html(_daily())
        self.assertNotIn("其他指标（周期均值）", daily_html)

    def test_weekly_uses_period_means_not_first_day_in_cards(self):
        html = render.render_html(_weekly())
        self.assertIn("平均准备度", html)
        self.assertIn("本期总览", html)
        self.assertIn("本期一句话", html)
        self.assertNotIn("今日总览", html)      # 周报不沿用日报的称呼
        self.assertIn("本期睡眠", html)
        self.assertIn("本期活动", html)
        self.assertIn("较上期变化", html)

    def test_score_delta_keeps_one_decimal(self):
        """分数是均值，差值是小数：-0.4 不能印成「↓ 0」，-4.8 不能印成「↓ 5」。"""
        self.assertIn("↓ 0.4", render._score_note(71, 71.4, "较上期"))
        self.assertIn("↓ 4.8", render._score_note(62.6, 67.4, "较上期"))
        self.assertIn("↑ 21", render._score_note(78, 57))       # 整数不补 .0
        self.assertIn("→ 0", render._score_note(64, 64))

    def test_gauge_card_centres_its_chart(self):
        """环卡只有一张图：它要在卡片剩余高度里居中，而不是贴住标题。"""
        for report in (_daily(), _weekly()):
            self.assertIn('class="card card-center"', render.render_html(report))

    def test_weekly_gauge_notes_show_the_fraction(self):
        report = _weekly_with_previous()
        report["comparison"]["deltas"] = {"readiness_score": -0.4,
                                         "sleep_score": -4.8,
                                         "activity_score": 19.4}
        html = render.render_html(report)
        self.assertIn("↓ 0.4", html)
        self.assertIn("↓ 4.8", html)
        self.assertIn("↑ 19.4", html)

    def test_kpi_delta_shown_when_previous_exists(self):
        docs = json.loads(json.dumps(FIX))
        docs["daily_sleep"].append({"id": "ds-prev", "day": "2026-11-09", "score": 70})
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("较前一日", html)
        self.assertIn("↑ 12", html)

    def test_weekly_lists_missing_days(self):
        html = render.render_html(_weekly())
        self.assertIn("无数据", html)
        self.assertIn("2026-11-09", html)

    def test_weekly_lays_out_summary_and_comparison_side_by_side(self):
        """周期汇总 / 周期环比并排，本期总结占整行三栏。"""
        html = render.render_html(_weekly())
        for title in ("周期汇总", "周期环比", "本期总结"):
            self.assertIn(title, html)
        self.assertNotIn("周期汇总与环比", html)      # 拆卡后不再有合并标题
        self.assertIn('class="g-summary3"', html)
        for column in ("本期状态", "较上期的显著变化", "下期建议"):
            self.assertIn(column, html)

    def test_comparison_table_carries_previous_and_current(self):
        html = render.render_html(_weekly_with_previous())
        self.assertIn("上期", html)
        self.assertIn("本期", html)
        self.assertIn("较上期", html)

    def test_period_summary_says_the_same_direction_as_the_table(self):
        """回归：两处对同一指标的结论必须同向。"""
        report = _weekly_with_previous()
        report["comparison"]["deltas"] = {"avg_hr": -5.5}
        report["summaries"]["avg_hr"]["std"] = 1.33
        html = render.render_html(report)
        self.assertIn("改善", html)
        self.assertIn("平均夜间心率", html)
        self.assertNotIn("平均夜间心率上升", html)
        self.assertNotIn("平均夜间心率回落", html)


class PartialDayTest(unittest.TestCase):
    """报告覆盖的当天还没过完时，「截至几点」必须写在受影响的数字旁边。"""

    def _in_progress(self):
        report = _weekly_with_previous()
        report["generated_at"] = "2026-11-12 10:43"
        return report

    def test_partial_day_detected_inside_the_period(self):
        self.assertEqual(render._partial_day(self._in_progress()), ("2026-11-12", "10:43"))

    def test_no_partial_day_when_every_day_is_over(self):
        report = _weekly_with_previous()
        report["generated_at"] = "2026-11-20 09:00"
        self.assertIsNone(render._partial_day(report))

    def test_html_annotates_the_running_day_wherever_it_counts(self):
        html = render.render_html(self._in_progress())
        self.assertIn("数据仅到 10:43", html)                        # 每日报表脚注
        self.assertIn("进行中：2026-11-12 数据截至 10:43", html)      # 数据覆盖
        self.assertIn("2026-11-12 数据截至 10:43，久坐与日均步数会偏低", html)

    def test_daily_report_carries_a_cutoff_chip(self):
        report = _daily()
        report["generated_at"] = "2026-11-10 09:15"
        self.assertIn("数据截至 <b>09:15</b>", render.render_html(report))

    def test_markdown_states_the_cutoff(self):
        self.assertIn("2026-11-12 数据截至 10:43", render.render_markdown(self._in_progress()))


class MarkdownTest(unittest.TestCase):
    def test_markdown_has_table_and_interpretation_slot(self):
        md = render.render_markdown(_daily())
        self.assertIn("|", md)
        self.assertIn("## 解读", md)
        self.assertIn("7 小时", md)

    def test_markdown_escapes_pipe_in_user_text(self):
        docs = json.loads(json.dumps(FIX))
        docs["tag"][0]["text"] = "a|b"
        md = render.render_markdown(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("a\\|b", md)

    def test_markdown_has_agent_append_marker(self):
        md = render.render_markdown(_daily())
        self.assertIn("<!-- AGENT-APPEND-BELOW -->", md)

    def test_markdown_score_delta_keeps_one_decimal(self):
        report = _weekly_with_previous()
        report["comparison"]["deltas"] = {"sleep_score": -4.8, "readiness_score": -0.4,
                                         "activity_score": 19.4}
        md = render.render_markdown(report)
        self.assertIn("↓ 4.8", md)
        self.assertIn("↓ 0.4", md)
        self.assertIn("↑ 19.4", md)

    def test_markdown_comparison_carries_the_previous_value(self):
        """光有 -4.8 看不出是从 67 掉的还是从 95 掉的。"""
        md = render.render_markdown(_weekly_with_previous())
        self.assertIn("（上期 ", md)


if __name__ == "__main__":
    unittest.main()

class PeriodMarkdownTest(unittest.TestCase):
    """C2/I7: 周报 MD 不得输出首日数值或内部 snake_case 键名。"""

    def test_weekly_markdown_has_no_day_one_sleep_rows(self):
        md = render.render_markdown(_weekly())
        self.assertNotIn("| 总睡眠 |", md)
        self.assertIn("平均睡眠时长", md)

    def test_weekly_markdown_uses_chinese_labels(self):
        md = render.render_markdown(_weekly())
        for internal in ("sleep_score", "readiness_score", "activity_score",
                         "resting_hr", "steps_avg", "sleep_duration_avg"):
            self.assertNotIn(internal, md)

    def test_daily_markdown_still_shows_single_day_sleep(self):
        md = render.render_markdown(_daily())
        self.assertIn("总睡眠", md)

    def test_weekly_summary_formats_durations(self):
        md = render.render_markdown(_weekly())
        self.assertNotIn("25200.0", md)
        self.assertIn("7 小时", md)

    def test_every_data_domain_appears_even_when_empty(self):
        """18 个数据域都要在报告里有位置，空则标注「无数据」而不是消失。"""
        html = render.render_html(_daily())
        for caption in ("锻炼", "会话", "标签", "增强标签", "设备", "休息模式"):
            self.assertIn(caption, html)

    def test_battery_is_rendered(self):
        html = render.render_html(_daily())
        self.assertIn("电量", html)
        self.assertIn("76", html)   # fixture 的最低电量

    def test_missing_domains_are_rendered(self):
        docs = {k: v for k, v in FIX.items() if k != "daily_spo2"}
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("缺失数据域", html)


class ChineseLabelsTest(unittest.TestCase):
    """评分构成与缺失数据域必须显示中文，API 原始键名不得进入产物。"""

    CONTRIB_ZH = (
        # sleep
        "深睡", "睡眠效率", "入睡耗时", "REM 睡眠", "安稳度", "睡眠时机", "总睡眠时长",
        # readiness
        "活动平衡", "体温", "HRV 平衡", "前日活动", "前夜睡眠", "恢复指数",
        "静息心率", "睡眠平衡", "睡眠规律性",
        # activity
        "达成每日目标", "每小时活动", "恢复时间", "保持活跃", "训练频率", "训练量",
    )
    CONTRIB_RAW = (
        "deep_sleep", "efficiency", "latency", "rem_sleep", "restfulness",
        "timing", "total_sleep", "activity_balance", "body_temperature",
        "hrv_balance", "previous_day_activity", "previous_night",
        "recovery_index", "resting_heart_rate", "sleep_balance",
        "sleep_regularity", "meet_daily_targets", "move_every_hour",
        "recovery_time", "stay_active", "training_frequency", "training_volume",
    )

    def test_contributors_render_chinese(self):
        html = render.render_html(_daily())
        for label in self.CONTRIB_ZH:
            self.assertIn(label, html)

    def test_contributor_raw_keys_absent(self):
        html = render.render_html(_daily())
        for raw in self.CONTRIB_RAW:
            self.assertNotIn(raw, html)

    def test_missing_domains_render_chinese(self):
        docs = {k: v for k, v in FIX.items()
                if k not in ("daily_spo2", "daily_stress", "daily_resilience",
                             "vO2_max", "sleep_time")}
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("缺失数据域（当日无数据）：血氧、压力、恢复力、最大摄氧量、就寝建议", html)
        for raw in ("spo2、", "stress、", "resilience", "vo2max", "sleep_time"):
            self.assertNotIn(raw, html)


class EnumValueLabelsTest(unittest.TestCase):
    """API 原始枚举值（状态/等级/类型/颜色等）也要显示中文。"""

    ZH_VALUES = (
        "理想",        # sleep_time.status = ideal
        "正常",        # daily_stress.day_summary = normal
        "稳健",        # daily_resilience.level = solid
        "冥想",        # session.type = meditation
        "良好",        # session.mood = good
        "中等",        # workout.intensity = moderate
        "传承系列",    # ring_configuration.design = heritage
        "银色",        # ring_configuration.color = silver
        "第三代",      # ring_configuration.hardware_type = gen3
    )
    RAW_VALUES = ("ideal", "solid", "meditation", "running", "moderate",
                  "heritage", "silver", "gen3")

    def test_fixture_enum_values_render_chinese(self):
        html = render.render_html(_daily())
        for label in self.ZH_VALUES:
            self.assertIn(label, html)

    def test_fixture_raw_enum_values_absent(self):
        # 只看值单元格：CSS 里本来就有 `1px solid`，裸子串匹配会误报。
        html = render.render_html(_daily())
        for raw in self.RAW_VALUES:
            self.assertNotIn(">%s<" % raw, html)

    def test_workout_activity_used_when_label_missing(self):
        import copy
        docs = copy.deepcopy(FIX)
        docs["workout"][0]["label"] = None
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("跑步", html)
        self.assertNotIn(">running<", html)

    def test_ring5_hardware_renders_chinese(self):
        import copy
        docs = copy.deepcopy(FIX)
        docs["ring_configuration"][0]["hardware_type"] = "or5"
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("第五代", html)
        self.assertNotIn(">or5<", html)

    def test_unknown_enum_value_falls_back_to_raw(self):
        import copy
        docs = copy.deepcopy(FIX)
        docs["daily_resilience"][0]["level"] = "mystery_level"
        html = render.render_html(aggregate.build_daily(docs, D(2026, 11, 10)))
        self.assertIn("mystery_level", html)


class ComparisonDeltaTest(unittest.TestCase):
    """环比里的时长差必须以「小时/分」呈现，不能把秒数当小数打印。"""

    def _weekly_with_delta(self):
        report = _weekly()
        report["comparison"] = {
            "note": "本期截至 2026-11-21（6 天），与上期同天数对比",
            "deltas": {"sleep_duration_avg": -1852.0, "sleep_score": -1.17},
        }
        return report

    def test_markdown_formats_duration_delta(self):
        md = render.render_markdown(self._weekly_with_delta())
        self.assertIn("-31 分", md)
        self.assertNotIn("-1852.00", md)
        self.assertIn("-1.17", md)

    def test_html_formats_duration_delta(self):
        html = render.render_html(self._weekly_with_delta())
        self.assertIn("-31 分", html)
        self.assertNotIn("-1852.00", html)


class SkillVersionTest(unittest.TestCase):
    """技能版本号：代码常量、SKILL.md 元数据、报告产物三处一致。"""

    def test_html_footer_shows_version(self):
        html = render.render_html(_daily())
        self.assertIn("oura skill v%s" % render.SKILL_VERSION, html)

    def test_markdown_shows_version(self):
        md = render.render_markdown(_daily())
        self.assertIn("v%s" % render.SKILL_VERSION, md)

    def test_skill_md_metadata_matches_code(self):
        path = pathlib.Path(__file__).resolve().parents[2] / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn('version: "%s"' % render.SKILL_VERSION, text)


class CredentialScanTest(unittest.TestCase):
    """M12: 规格要求「全产物」不得含凭据。"""

    SECRET = "s3cr3t-client-secret-value"

    def test_report_files_contain_no_credentials(self):
        import os
        import tempfile
        with patch_env():
            report = _daily()
            html = render.render_html(report)
            md = render.render_markdown(report)
        for blob in (html, md):
            self.assertNotIn(self.SECRET, blob)
            self.assertNotIn("agent@example.com", blob)
            self.assertNotIn("biological_sex", blob)


def patch_env():
    import contextlib
    import os

    @contextlib.contextmanager
    def _ctx():
        overrides = {"OURA_CLIENT_SECRET": CredentialScanTest.SECRET,
                     "OURA_CLIENT_ID": "cid-scan"}
        saved = {k: os.environ.get(k) for k in overrides}
        os.environ.update(overrides)
        try:
            yield
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    return _ctx()
