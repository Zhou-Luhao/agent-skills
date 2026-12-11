"""Rendering: escaping helpers, inline SVG charts, HTML dashboard and Markdown.

Charts are generated as strings so a report stays a single self-contained file:
no chart library, no CDN, no <script>. Every dynamic value that reaches the
output — including SVG text nodes and attribute values — goes through ``esc``.

Visual language (modelled on the Oura daily dashboard the user supplied as a
reference): deep navy page, rounded panel cards, one colour per metric family,
ring gauges and sparklines for the headline scores, and tone-coloured verdicts
(green = good, amber = pay attention, red = low).

Numbers are never computed here: they come from ``aggregate.py`` (metrics) and
``insights.py`` (rule-based narrative). This module only formats and lays them
out.
"""
from __future__ import annotations

import html
import math
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence, Tuple

import insights
from aggregate import SUMMARY_LABELS, TREND_DAYS
from fmt import fmt_duration, fmt_duration_short, fmt_number, fmt_percent, fmt_signed

# Skill version, kept in sync with SKILL.md `metadata.version` (a test enforces
# the two never drift). Reports print it so a saved file can be traced back to
# the code that produced it.
SKILL_VERSION = "1.2.1"

# Dark dashboard palette.
BG = "#04121d"
PANEL = "#0b2233"
PANEL_2 = "#10304a"
# The rail of every progress bar and the card border are deliberately light
# enough to see against the panel (rail >= 3:1): a 1.4:1 track made "how much
# is filled" unreadable.
TRACK = "#566f85"
BORDER = "#2f5878"
INK = "#f2f6fa"
MUTED = "#93a9bc"
GREEN = "#4fd78b"
YELLOW = "#ffd166"
PURPLE = "#b587ff"
BLUE = "#3d9be9"
CYAN = "#4ed9fa"
RED = "#ff5e77"
ORANGE = "#ff963d"

# Kept for callers that predate the palette above.
SLEEP = PURPLE
READINESS = GREEN
ACTIVITY = BLUE
HR = RED
SPO2 = CYAN
CARDIO = YELLOW

TONE_COLORS = {"good": GREEN, "warn": ORANGE, "bad": RED, "none": MUTED}

# Hypnogram stages: 1=deep, 2=light, 3=REM, 4=awake.
PHASE_COLORS = {
    "1": "#3b82f6",
    "2": "#5ec8f8",
    "3": "#a78bfa",
    "4": "#f5a524",
}
PHASE_LABELS = {"1": "深睡", "2": "浅睡", "3": "REM", "4": "清醒"}
PHASE_LANES = {"1": 0, "2": 1, "3": 2, "4": 3}
LANE_LABELS = ["深睡", "浅睡", "REM", "清醒"]
PHASE_KEYS = ["deep", "light", "rem", "awake"]
UNKNOWN_PHASE_COLOR = "#2a3244"

DURATION_SUMMARY_KEYS = {"sleep_duration_avg", "sedentary_avg", "active_time_avg"}

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def esc(value: object) -> str:
    """Escape any value for HTML/SVG text and attribute context."""
    return html.escape(str(value), quote=True)


def render_label(key: str) -> str:
    """Human-facing label for an internal summary key."""
    return SUMMARY_LABELS.get(key, key)


# Chinese labels for the API contributor keys (sleep / readiness / activity).
# The report is Chinese; raw snake_case contributor names are an implementation
# detail, same discipline as SUMMARY_LABELS. Unknown keys fall back to the raw
# name so a future API addition never crashes the render.
CONTRIBUTOR_LABELS = {
    # sleep
    "deep_sleep": "深睡",
    "efficiency": "睡眠效率",
    "latency": "入睡耗时",
    "rem_sleep": "REM 睡眠",
    "restfulness": "安稳度",
    "timing": "睡眠时机",
    "total_sleep": "总睡眠时长",
    # readiness
    "activity_balance": "活动平衡",
    "body_temperature": "体温",
    "hrv_balance": "HRV 平衡",
    "previous_day_activity": "前日活动",
    "previous_night": "前夜睡眠",
    "recovery_index": "恢复指数",
    "resting_heart_rate": "静息心率",
    "sleep_balance": "睡眠平衡",
    "sleep_regularity": "睡眠规律性",
    # resilience
    "sleep_recovery": "睡眠恢复",
    "daytime_recovery": "日间恢复",
    "stress": "压力",
    # activity
    "meet_daily_targets": "达成每日目标",
    "move_every_hour": "每小时活动",
    "recovery_time": "恢复时间",
    "stay_active": "保持活跃",
    "training_frequency": "训练频率",
    "training_volume": "训练量",
}

# Chinese labels for the internal domain keys in Report["missing_domains"].
DOMAIN_LABELS = {
    "sleep": "睡眠评分",
    "readiness": "准备度",
    "activity": "活动评分",
    "spo2": "血氧",
    "stress": "压力",
    "resilience": "恢复力",
    "cardio_age": "心血管年龄",
    "vo2max": "最大摄氧量",
    "sleep_time": "就寝建议",
    "sleep_detail": "睡眠明细",
}


def contributor_label(key: str) -> str:
    """Human-facing label for an API contributor key."""
    return CONTRIBUTOR_LABELS.get(key, key)


def domain_label(key: str) -> str:
    """Human-facing label for an internal missing-domain key."""
    return DOMAIN_LABELS.get(key, key)


# Chinese labels for API *values* (status / level / type / colour / ...).
# These are values, not keys: without a mapping the report shows raw API
# vocabulary such as "bad_sleep_quality" or "stealth_black". Unknown values fall
# back to the raw string, so a new API enum never crashes the render.
STRESS_SUMMARY_LABELS = {
    "restored": "已恢复",
    "normal": "正常",
    "stressful": "压力偏高",
}

RESILIENCE_LEVEL_LABELS = {
    "limited": "有限",
    "adequate": "尚可",
    "solid": "稳健",
    "strong": "强",
    "exceptional": "极佳",
}

SLEEP_TIME_STATUS_LABELS = {
    "optimal_found": "已找到最佳时段",
    "only_recommended_found": "仅有推荐时段",
    "bad_sleep_quality": "睡眠质量欠佳",
    "not_enough_nights": "夜间数据不足",
    "not_enough_recent_nights": "近期夜间数据不足",
    # Values seen in older exports / fixtures.
    "optimal": "最佳",
    "ideal": "理想",
    "improve": "建议改善",
}

WORKOUT_INTENSITY_LABELS = {
    "easy": "轻松",
    "moderate": "中等",
    "hard": "高强度",
}

SESSION_TYPE_LABELS = {
    "breathing": "呼吸练习",
    "meditation": "冥想",
    "nap": "小睡",
    "relaxation": "放松",
    "rest": "休息",
    "body_status": "身体状态",
}

SESSION_MOOD_LABELS = {
    "bad": "差",
    "worse": "较差",
    "same": "一般",
    "good": "良好",
    "great": "很好",
}

RING_DESIGN_LABELS = {
    "heritage": "传承系列",
    "horizon": "地平线系列",
    "balance": "平衡系列",
    "balance_diamond": "平衡钻石系列",
    "ceramic": "陶瓷系列",
}

RING_COLOR_LABELS = {
    "brushed_silver": "拉丝银",
    "glossy_black": "亮黑",
    "glossy_gold": "亮金",
    "glossy_white": "亮白",
    "gucci": "古驰联名",
    "matt_gold": "哑光金",
    "rose": "玫瑰金",
    "silver": "银色",
    "stealth_black": "隐形黑",
    "titanium": "钛色",
    "titanium_and_gold": "钛金双色",
    "cloud": "云白",
    "petal": "花瓣粉",
    "midnight": "午夜蓝",
    "tide": "潮汐蓝",
    "black": "黑色",
    "gold": "金色",
    "rose_gold": "玫瑰金",
}

RING_HARDWARE_LABELS = {
    "gen1": "第一代",
    "gen2": "第二代",
    "gen2m": "第二代 M",
    "gen3": "第三代",
    "gen4": "第四代",
    "or5": "第五代",
}

# Oura's workout vocabulary is long and open-ended; map the common tags and let
# anything else fall through to the raw name.
WORKOUT_ACTIVITY_LABELS = {
    "walking": "步行",
    "running": "跑步",
    "cycling": "骑行",
    "swimming": "游泳",
    "strength_training": "力量训练",
    "traditional_strength_training": "传统力量训练",
    "yoga": "瑜伽",
    "pilates": "普拉提",
    "stretching": "拉伸",
    "flexibility": "柔韧训练",
    "mobility": "灵活性训练",
    "hiit": "高强度间歇训练",
    "high_intensity_interval_training": "高强度间歇训练",
    "crossfit": "综合体能",
    "functional_training": "功能性训练",
    "core_training": "核心训练",
    "boxing": "拳击",
    "kickboxing": "踢拳",
    "martial_arts": "武术",
    "tennis": "网球",
    "table_tennis": "乒乓球",
    "badminton": "羽毛球",
    "squash": "壁球",
    "golf": "高尔夫",
    "basketball": "篮球",
    "soccer": "足球",
    "football": "橄榄球",
    "baseball": "棒球",
    "softball": "垒球",
    "volleyball": "排球",
    "cricket": "板球",
    "hockey": "冰球",
    "rowing": "划船",
    "kayaking": "皮划艇",
    "canoeing": "独木舟",
    "paddleboarding": "桨板",
    "sailing": "帆船",
    "surfing": "冲浪",
    "scuba_diving": "水肺潜水",
    "snorkeling": "浮潜",
    "water_polo": "水球",
    "swimming_open_water": "公开水域游泳",
    "skiing": "滑雪",
    "snowboarding": "单板滑雪",
    "cross_country_skiing": "越野滑雪",
    "downhill_skiing": "高山滑雪",
    "snowshoeing": "雪鞋行走",
    "climbing": "攀岩",
    "hiking": "徒步",
    "dancing": "舞蹈",
    "elliptical": "椭圆机",
    "skating": "滑冰",
    "skating_sports": "滑冰运动",
    "horse_riding": "骑马",
    "gymnastics": "体操",
    "breathwork": "呼吸训练",
    "meditation": "冥想",
    "mind_and_body": "身心练习",
    "massage": "按摩",
    "physiotherapy": "理疗",
    "sauna": "桑拿",
    "housework": "家务",
    "gardening": "园艺",
    "fishing": "钓鱼",
    "hunting": "狩猎",
    "archery": "射箭",
    "bowling": "保龄球",
    "billiards": "台球",
    "esports": "电子竞技",
    "commute": "通勤",
    "stroller_walking": "推车散步",
    "wheelchair": "轮椅",
    "workout": "锻炼",
    "other": "其他",
}


def enum_label(mapping: Dict[str, str], value: object) -> object:
    """Translate an API enum value; unknown/missing values pass through."""
    if value is None:
        return None
    return mapping.get(str(value), value)


def fmt_trim(value: object, digits: int = 2) -> str:
    """Fixed decimals with trailing zeros removed: 77.0 -> 77, 13.70 -> 13.7."""
    if value is None:
        return "—"
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    text = ("%." + str(digits) + "f") % number
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def summary_value(key: str, value: object) -> str:
    """Format a summary number for display: durations are seconds internally."""
    if value is None:
        return "—"
    if key in DURATION_SUMMARY_KEYS:
        return fmt_duration(value)
    if key == "steps_avg":
        return fmt_number(value)
    return fmt_trim(value)


def delta_value(key: str, value: object) -> str:
    """Signed comparison delta; duration keys stay in hours/minutes, not seconds."""
    if value is None:
        return "—"
    if key in DURATION_SUMMARY_KEYS:
        total_minutes = int(round(float(value) / 60.0))
        sign = "+" if total_minutes > 0 else ("-" if total_minutes < 0 else "")
        hours, minutes = divmod(abs(total_minutes), 60)
        if hours and minutes:
            text = "%d 小时 %d 分" % (hours, minutes)
        elif hours:
            text = "%d 小时" % hours
        else:
            text = "%d 分" % minutes
        return "%s%s" % (sign, text)
    try:
        return ("%+.2f" % float(value)).rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return "—"

def score_tone(value: object) -> str:
    """Colour band for a 0-100 score."""
    try:
        score = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return MUTED
    if score >= 85:
        return GREEN
    if score >= 70:
        return BLUE
    if score >= 60:
        return YELLOW
    return RED


def _svg_open(width: int, height: int, label: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
        'viewBox="0 0 %d %d" role="img" aria-label="%s" '
        'style="display:block;width:100%%;height:auto">'
        % (width, height, width, height, esc(label))
    )


def _grid(parts: List[str], width: int, height: int,
          pad_left: int, pad_right: int, pad_top: int, pad_bottom: int) -> None:
    plot_h = height - pad_top - pad_bottom
    for row in range(4):
        y = pad_top + plot_h * row / 3.0
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
                     % (pad_left, y, width - pad_right, y, BORDER))


# Chart labels live in HTML, never inside the <svg>: an SVG scales its text
# with its width, so a 9-unit label drawn in a 760-unit plot shrank to ~3px
# when the plot was squeezed into a narrow column (and grew oversized when it
# was stretched). Ticks are positioned with percentages instead.

LINE_HEIGHT = 200
LINE_PAD_TOP = 6
LINE_PAD_BOTTOM = 6


def _sample_positions(count: int, limit: int = 6) -> List[int]:
    """Indices to label on an x axis: evenly spaced, always the first and last."""
    if count <= 0:
        return []
    if count <= limit:
        return list(range(count))
    step = (count - 1) / float(limit - 1)
    picked = sorted({int(round(step * i)) for i in range(limit)})
    if picked[-1] != count - 1:
        picked.append(count - 1)
    return picked


def _xaxis(labels: Sequence[Tuple[str, float]]) -> str:
    """Tick labels on their 0-1 position. The first and last are aligned to
    the plot edge instead of centred, so neither is clipped by the container."""
    cells = []
    for text, position in labels:
        align = ""
        if position <= 0.001:
            align = ";transform:none"
        elif position >= 0.999:
            align = ";transform:translateX(-100%)"
        cells.append('<span style="left:%.2f%%%s">%s</span>' % (position * 100.0, align, esc(text)))
    return '<div class="xticks">%s</div>' % "".join(cells)


def _chart_frame(svg: str, y_labels: Sequence[Tuple[str, float]],
                 x_labels: Sequence[Tuple[str, float]]) -> str:
    y_html = "".join('<span style="top:%.2f%%">%s</span>' % (position * 100.0, esc(text))
                     for text, position in y_labels)
    return ('<div class="chart"><div class="yticks">%s</div><div>%s%s</div></div>'
            % (y_html, svg, _xaxis(x_labels)))


def _axis_range(values: Sequence[float], floor_cap: float = 50.0,
                ceiling: float = 100.0) -> Tuple[float, float]:
    """Score axis that never clips: the floor drops below 50 when the data does."""
    if not values:
        return floor_cap, ceiling
    low = min(values)
    high = max(values)
    y_min = min(floor_cap, math.floor((low - 5.0) / 10.0) * 10.0)
    y_max = max(ceiling, math.ceil((high + 5.0) / 10.0) * 10.0)
    return y_min, y_max


def _axis_ticks(y_min: float, y_max: float) -> List[float]:
    step = 10.0 if (y_max - y_min) <= 70 else 20.0
    ticks = []
    value = y_min
    while value <= y_max + 0.001:
        ticks.append(value)
        value += step
    return ticks


# ------------------------------------------------------------------ SVG charts


def svg_ring(value: object, max_value: float = 100.0, size: int = 112, stroke: int = 10,
             color: str = GREEN, center: Optional[str] = None, sub: Optional[str] = None,
             label: str = "环形仪表") -> str:
    """270° ring gauge; the value arc grows clockwise from the bottom-left."""
    radius = (size - stroke) / 2.0
    circumference = 2 * math.pi * radius
    middle = size / 2.0
    sweep = circumference * 0.75
    share = 0.0
    if value is not None:
        try:
            share = max(0.0, min(1.0, float(value) / float(max_value)))  # type: ignore[arg-type]
        except (TypeError, ValueError, ZeroDivisionError):
            share = 0.0
    parts = [_svg_open(size, size, label)]
    parts.append(
        '<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="%d" '
        'stroke-linecap="round" stroke-dasharray="%.2f %.2f" transform="rotate(135 %.1f %.1f)"/>'
        % (middle, middle, radius, TRACK, stroke, sweep, circumference, middle, middle))
    if share > 0:
        parts.append(
            '<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="%d" '
            'stroke-linecap="round" stroke-dasharray="%.2f %.2f" '
            'transform="rotate(135 %.1f %.1f)"/>'
            % (middle, middle, radius, color, stroke, sweep * share, circumference, middle, middle))
    if center is not None:
        parts.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="%d" '
                     'font-weight="700" fill="%s">%s</text>'
                     % (middle, middle + size * 0.06, int(size * 0.27), INK, esc(center)))
    if sub:
        parts.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="%d" fill="%s">%s</text>'
                     % (middle, middle + size * 0.27, max(11, int(size * 0.12)), MUTED, esc(sub)))
    parts.append("</svg>")
    return "".join(parts)


def svg_sparkline(values: Sequence[Optional[float]], width: int = 150, height: int = 36,
                  color: str = BLUE, label: str = "近期走势") -> str:
    """Tiny line chart with a dot per day; missing days leave a gap."""
    parts = [_svg_open(width, height, label)]
    points = [(index, float(v)) for index, v in enumerate(values) if v is not None]
    if not points:
        parts.append('<line x1="2" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-dasharray="3 3"/>'
                     % (height // 2, width - 2, height // 2, TRACK))
        parts.append("</svg>")
        return "".join(parts)
    pad = 4.0
    slots = max(len(values), 2)
    xs = {index: pad + (width - 2 * pad) * index / (slots - 1.0) for index, _ in points}
    lows = [v for _, v in points]
    low, high = min(lows), max(lows)
    span = (high - low) or 1.0
    ys = {index: pad + (height - 2 * pad) * (1 - (v - low) / span) for index, v in points}
    coords = " ".join("%.1f,%.1f" % (xs[index], ys[index]) for index, _ in points)
    parts.append('<polygon points="%s %.1f,%.1f %.1f,%.1f" fill="%s" opacity="0.14"/>'
                 % (coords, xs[points[-1][0]], height - 1, xs[points[0][0]], height - 1, color))
    segments: List[List[int]] = []
    last = None
    for index, _ in points:
        if last is None or index != last + 1:
            segments.append([])
        segments[-1].append(index)
        last = index
    for run in segments:
        run_coords = " ".join("%.1f,%.1f" % (xs[index], ys[index]) for index in run)
        parts.append('<polyline fill="none" stroke="%s" stroke-width="1.6" '
                     'stroke-linejoin="round" stroke-linecap="round" points="%s"/>' % (color, run_coords))
    for index, _ in points:
        parts.append('<circle cx="%.1f" cy="%.1f" r="2" fill="%s"/>' % (xs[index], ys[index], color))
    parts.append("</svg>")
    return "".join(parts)


def svg_donut(segments: Sequence[Tuple[str, float, str]], size: int = 150, stroke: int = 22,
              center: Optional[str] = None, sub: Optional[str] = None,
              label: str = "占比") -> str:
    """Donut of proportional segments (label, value, colour)."""
    radius = (size - stroke) / 2.0
    circumference = 2 * math.pi * radius
    middle = size / 2.0
    total = sum(max(0.0, float(value or 0)) for _label, value, _color in segments)
    parts = [_svg_open(size, size, label)]
    if total <= 0:
        parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="%d"/>'
                     % (middle, middle, radius, TRACK, stroke))
    offset = 0.0
    for _label, value, color in segments:
        value = max(0.0, float(value or 0))
        if not value:
            continue
        dash = circumference * value / total
        parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="%d" '
                     'stroke-dasharray="%.2f %.2f" stroke-dashoffset="%.2f" '
                     'transform="rotate(-90 %.1f %.1f)"/>'
                     % (middle, middle, radius, color, stroke, dash, circumference - dash, -offset,
                        middle, middle))
        offset += dash
    if center is not None:
        parts.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="%d" font-weight="700" '
                     'fill="%s">%s</text>' % (middle, middle + 2, int(size * 0.17), INK, esc(center)))
    if sub:
        parts.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="%d" fill="%s">%s</text>'
                     % (middle, middle + size * 0.17, max(10, int(size * 0.1)), MUTED, esc(sub)))
    parts.append("</svg>")
    return "".join(parts)


def svg_multiline(rows: Sequence[dict], series: Sequence[Tuple[str, str, str]],
                  width: int = 760, height: int = 220, y_min: Optional[float] = None,
                  y_max: Optional[float] = None, threshold: Optional[float] = 85.0,
                  label: str = "每日评分趋势") -> str:
    """Multi-series line chart (plot only; axis labels are HTML, see chart_trend).

    The y axis adapts to the data — a fixed 50-100 scale put a sleep score of
    49 on the wrong side of the bottom gridline — and the 85 「优秀线」 the
    legend promises is actually drawn.
    """
    parts = [_svg_open(width, height, label)]
    pad_top, pad_bottom = 6, 6
    plot_w = width - 8.0
    plot_h = height - pad_top - pad_bottom
    values = [float(row[key]) for row in rows for _name, key, _color in series
              if row.get(key) is not None]
    if y_min is None or y_max is None:
        low, high = _axis_range(values)
        y_min = low if y_min is None else y_min
        y_max = high if y_max is None else y_max
    if y_max <= y_min:
        y_max = y_min + 1.0
    span = y_max - y_min

    def y_of(value: float) -> float:
        return pad_top + plot_h * (1 - (value - y_min) / span)

    for tick in _axis_ticks(y_min, y_max):
        y = y_of(tick)
        parts.append('<line x1="4" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
                     % (y, width - 4, y, BORDER))
    if threshold is not None and y_min <= threshold <= y_max:
        parts.append('<line x1="4" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1" '
                     'stroke-dasharray="5 5" opacity="0.7"/>'
                     % (y_of(threshold), width - 4, y_of(threshold), MUTED))

    count = len(rows)
    if not count:
        parts.append("</svg>")
        return "".join(parts)

    def x_of(index: int) -> float:
        if count == 1:
            return 4 + plot_w / 2.0
        return 4 + plot_w * index / (count - 1.0)

    for _name, key, color in series:
        points = [(index, float(row[key])) for index, row in enumerate(rows)
                  if row.get(key) is not None]
        if not points:
            continue
        coords = " ".join("%.1f,%.1f" % (x_of(index), y_of(value)) for index, value in points)
        parts.append('<polyline fill="none" stroke="%s" stroke-width="1.8" stroke-linejoin="round" '
                     'stroke-linecap="round" points="%s"/>' % (color, coords))
        for index, value in points:
            parts.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="%s"/>' % (x_of(index), y_of(value), color))
    parts.append("</svg>")
    return "".join(parts)




def chart_trend(rows: Sequence[dict], series: Sequence[Tuple[str, str, str]],
                label: str = "每日评分趋势") -> str:
    """Score lines with an adaptive y axis and HTML ticks."""
    values = [float(row[key]) for row in rows for _name, key, _color in series
              if row.get(key) is not None]
    y_min, y_max = _axis_range(values)
    if y_max <= y_min:
        y_max = y_min + 1.0
    svg = svg_multiline(rows, series, y_min=y_min, y_max=y_max, label=label)
    height, pad_top, pad_bottom = 220, 6, 6          # keep in step with svg_multiline
    plot_h = height - pad_top - pad_bottom
    y_labels = [(fmt_number(tick), (pad_top + plot_h * (1 - (tick - y_min) / (y_max - y_min))) / height)
                for tick in _axis_ticks(y_min, y_max)]
    count = len(rows)
    x_labels = [(str(rows[index].get("day", ""))[5:],
                 index / float(count - 1) if count > 1 else 0.5)
                for index in _sample_positions(count)]
    return _chart_frame(svg, y_labels, x_labels)


def chart_stacked_days(rows: Sequence[dict]) -> str:
    """Per-day sleep structure with the day labels in HTML."""
    count = len(rows)
    if not count:
        return _na()
    x_labels = [(str(rows[index].get("day", ""))[5:],
                 index / float(count - 1) if count > 1 else 0.5)
                for index in _sample_positions(count, limit=8)]
    return '<div>%s%s</div>' % (svg_stacked_day_columns(rows), _xaxis(x_labels))


def svg_stacked_phases(phases: str, width: int = 760, height: int = 10) -> str:
    """Compact hypnogram strip: one rect per 5-minute phase character."""
    parts = [_svg_open(width, height, "睡眠分期")]
    text = str(phases or "")
    if not text:
        parts.append('<text x="0" y="8" font-size="10" fill="%s">无分期数据</text>' % MUTED)
        parts.append("</svg>")
        return "".join(parts)
    step = width / float(len(text))
    for index, char in enumerate(text):
        color = PHASE_COLORS.get(char, UNKNOWN_PHASE_COLOR)
        parts.append('<rect x="%.2f" y="0" width="%.2f" height="%d" fill="%s"/>'
                     % (index * step, step + 0.4, height, color))
    parts.append("</svg>")
    return "".join(parts)


def svg_phase_legend() -> str:
    items = "".join(
        '<span class="sw"><i style="background:%s"></i>%s</span>'
        % (PHASE_COLORS[key], PHASE_LABELS[key]) for key in ("1", "2", "3", "4"))
    return '<div class="legend">%s</div>' % items


def _minutes_since_midnight(stamp: object) -> Optional[int]:
    from aggregate import _local_tz, _parse_iso
    moment = _parse_iso(stamp)
    if moment is None:
        return None
    local = moment.astimezone(_local_tz())
    return local.hour * 60 + local.minute


def svg_hypnogram_lanes(phases: str, bedtime_start: object, step_minutes: int = 5,
                        width: int = 760, height: int = 160, label: str = "睡眠分期") -> str:
    """Lane hypnogram (plot only; lane names and clock ticks are HTML).

    Returns an empty string when there is nothing to draw: the caller decides
    what a night without hypnogram data should say.
    """
    text = str(phases or "")
    start = _minutes_since_midnight(bedtime_start)
    if not text or start is None:
        return ""
    lane_h = height / 4.0
    total_minutes = len(text) * step_minutes
    parts = [_svg_open(width, height, label)]
    for lane in range(4):
        y = lane * lane_h
        parts.append('<rect x="0" y="%.1f" width="%d" height="%.1f" fill="%s" rx="4"/>'
                     % (y + 2, width, lane_h - 4, PANEL_2))

    def x_at(minute: float) -> float:
        return width * (minute / float(total_minutes)) if total_minutes else 0.0

    index = 0
    while index < len(text):
        char = text[index]
        if char not in PHASE_LANES:
            index += 1
            continue
        run_end = index
        while run_end < len(text) and text[run_end] == char:
            run_end += 1
        x1 = x_at(index * step_minutes)
        x2 = x_at(run_end * step_minutes)
        y = PHASE_LANES[char] * lane_h
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="6"/>'
                     % (x1, y + 6, max(2.0, x2 - x1 - 1.0), lane_h - 12, PHASE_COLORS[char]))
        index = run_end
    parts.append("</svg>")
    return "".join(parts)


def hypnogram_chart(main: dict) -> str:
    """The night's sleep architecture: the one chart that is unique every day."""
    phases = str(main.get("phases") or "")
    svg = svg_hypnogram_lanes(phases, main.get("bedtime_start"))
    if not svg:
        return _na("暂无睡眠分期数据")
    start = _minutes_since_midnight(main.get("bedtime_start")) or 0
    total = len(phases) * 5
    ticks = []
    for step in range(5):
        clock = (start + int(total * step / 4.0)) % (24 * 60)
        ticks.append(("%02d:%02d" % (clock // 60, clock % 60), step / 4.0))
    lanes = "".join("<span>%s</span>" % esc(name) for name in LANE_LABELS)
    return ('<div class="hypnogram"><div class="lanes">%s</div><div>%s</div>'
            '<div></div><div>%s</div></div>' % (lanes, svg, _xaxis(ticks)))



def svg_stage_columns(stages: Sequence[Tuple[str, float]], width: int = 360,
                      height: int = 190) -> str:
    """Sleep-stage composition as one stacked column."""
    parts = [_svg_open(width, height, "睡眠结构")]
    total = sum(max(0.0, float(v or 0)) for _k, v in stages) or 1.0
    bar_w = width - 28.0
    y, plot_h = 6.0, height - 16
    color_map = dict(zip([label for label in ("深睡", "浅睡", "REM", "清醒")],
                         [PHASE_COLORS[k] for k in ("1", "2", "3", "4")]))
    for label, value in stages:
        share = max(0.0, float(value or 0)) / total
        seg_h = plot_h * share
        parts.append('<rect x="14" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>'
                     % (y, bar_w, max(0.0, seg_h - 1), color_map.get(label, UNKNOWN_PHASE_COLOR)))
        if seg_h > 18:
            parts.append('<text x="22" y="%.1f" font-size="10" fill="#ffffff">%s %s</text>'
                         % (y + seg_h / 2 + 3.5, esc(label), esc(fmt_duration(value))))
        y += seg_h
    parts.append("</svg>")
    return "".join(parts)


def svg_stacked_day_columns(rows: Sequence[dict], width: int = 760,
                            height: int = 200) -> str:
    """Per-day stacked sleep-stage columns (plot only; day labels are HTML)."""
    parts = [_svg_open(width, height, "睡眠结构")]
    pad_left, pad_right, pad_top, pad_bottom = 4, 4, 6, 6
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    for row in range(1, 3):
        y = pad_top + plot_h * row / 2.0
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
                     % (pad_left, y, width - pad_right, y, BORDER))

    series = [(label, key, PHASE_COLORS[phase])
              for label, key, phase in zip(LANE_LABELS, PHASE_KEYS, ("1", "2", "3", "4"))]
    totals = [sum(float(r.get(key) or 0) for _l, key, _c in series) for r in rows]
    high = max(totals + [1.0])
    slot = plot_w / float(len(rows) or 1)
    bar_w = max(3.0, min(44.0, slot * 0.42))

    for index, row in enumerate(rows):
        x = pad_left + slot * index + (slot - bar_w) / 2.0
        y = pad_top + plot_h
        for _label, key, color in series:
            value = float(row.get(key) or 0)
            seg_h = plot_h * (value / high)
            y -= seg_h
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>'
                         % (x, y, bar_w, max(0.0, seg_h - 0.8), color))
    parts.append("</svg>")
    return "".join(parts)



def svg_line(points: Sequence[Tuple[str, float]], width: int = 760, height: int = LINE_HEIGHT,
             label: str = "趋势", color: str = HR) -> str:
    """Single-series line chart (plot only; axis labels are HTML, see chart_line)."""
    parts = [_svg_open(width, height, label)]
    plot_h = height - LINE_PAD_TOP - LINE_PAD_BOTTOM
    for row in range(1, 3):
        y = LINE_PAD_TOP + plot_h * row / 2.0
        parts.append('<line x1="4" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
                     % (y, width - 4, y, BORDER))
    values = [(str(name), float(value)) for name, value in points]
    if not values:
        parts.append("</svg>")
        return "".join(parts)

    low = min(v for _n, v in values)
    high = max(v for _n, v in values)
    span = (high - low) or 1.0
    xs = ([4 + (width - 8) / 2.0] if len(values) == 1 else
          [4 + (width - 8) * i / float(len(values) - 1) for i in range(len(values))])
    ys = [LINE_PAD_TOP + plot_h * (1 - (v - low) / span) for _n, v in values]
    coords = " ".join("%.1f,%.1f" % (x, y) for x, y in zip(xs, ys))
    parts.append('<polyline fill="none" stroke="%s" stroke-width="1.6" '
                 'stroke-linejoin="round" stroke-linecap="round" points="%s"/>' % (color, coords))
    parts.append("</svg>")
    return "".join(parts)


def chart_line(curve: Sequence[Tuple[str, float]], color: str = HR, label: str = "心率") -> str:
    """Heart-rate curve with HTML axis labels (highest and lowest bpm, clock)."""
    values = [float(value) for _stamp, value in curve]
    if not values:
        return _na()
    count = len(curve)
    x_labels = [(curve[index][0], index / float(count - 1) if count > 1 else 0.5)
                for index in _sample_positions(count)]
    y_labels = [(fmt_number(max(values), 1) + " bpm", LINE_PAD_TOP / float(LINE_HEIGHT)),
                (fmt_number(min(values), 1) + " bpm",
                 (LINE_HEIGHT - LINE_PAD_BOTTOM) / float(LINE_HEIGHT))]
    return _chart_frame(svg_line(curve, label=label, color=color), y_labels, x_labels)



def svg_bars(values: Sequence[Tuple[str, float]], width: int = 760, height: int = 200,
             label: str = "柱状图", color: str = ACTIVITY) -> str:
    """Vertical bars, scaled to the largest value."""
    parts = [_svg_open(width, height, label)]
    pad_left, pad_right, pad_top, pad_bottom = 32, 10, 12, 24
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    _grid(parts, width, height, pad_left, pad_right, pad_top, pad_bottom)

    series = [(str(name), float(value)) for name, value in values]
    if not series:
        parts.append('<text x="%d" y="%d" font-size="11" fill="%s">无数据</text>'
                     % (pad_left, pad_top + plot_h / 2, MUTED))
        parts.append("</svg>")
        return "".join(parts)

    high = max(v for _n, v in series) or 1.0
    slot = plot_w / float(len(series))
    bar_w = max(3.0, slot * 0.42)
    for index, (_name, value) in enumerate(series):
        bar_h = plot_h * (value / high)
        x = pad_left + slot * index + (slot - bar_w) / 2.0
        y = pad_top + plot_h - bar_h
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2" '
                     'opacity="0.9"/>' % (x, y, bar_w, bar_h, color))
    step = max(1, len(series) // 8)
    for index in range(0, len(series), step):
        parts.append('<text x="%.1f" y="%d" font-size="9" fill="%s" text-anchor="middle">%s</text>'
                     % (pad_left + slot * index + slot / 2.0, height - 6, MUTED,
                        esc(series[index][0][-5:])))
    parts.append("</svg>")
    return "".join(parts)


def svg_gantt(bars: Sequence[Tuple[str, int, int]], width: int = 760, height: int = 130,
              label: str = "睡眠时段") -> str:
    """Horizontal gantt of sleep windows (plot only; clock ticks are HTML)."""
    parts = [_svg_open(width, height, label)]
    for tick in range(0, 25, 4):
        x = width * tick / 24.0
        parts.append('<line x1="%.1f" y1="0" x2="%.1f" y2="%d" stroke="%s" stroke-width="1"/>'
                     % (x, x, height, BORDER))
    if bars:
        row_h = height / float(len(bars))
        for index, (_day, start_minute, end_minute) in enumerate(bars):
            y = index * row_h
            box_h = row_h - 4
            if end_minute >= start_minute:
                segments = [(start_minute, end_minute)]
            else:
                # Sleep that crosses midnight: draw it as two pieces so the bar
                # never runs off the right edge of a 0-24h axis.
                segments = [(start_minute, 1440), (0, end_minute)]
            for seg_start, seg_end in segments:
                x1 = width * (seg_start / 1440.0)
                x2 = width * (seg_end / 1440.0)
                parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" '
                             'rx="3" opacity="0.9"/>'
                             % (x1, y + 1, max(2.0, x2 - x1), box_h, SLEEP))
    parts.append("</svg>")
    return "".join(parts)


def chart_gantt(bars: Sequence[Tuple[str, int, int]]) -> str:
    ticks = [("%02d:00" % tick, tick / 24.0) for tick in range(0, 25, 4)]
    return '<div>%s%s</div>' % (svg_gantt(bars), _xaxis(ticks))



def svg_hbars(items: Sequence[Tuple[str, float]], color: Optional[str] = None) -> str:
    """Contributor bars in the card's family colour; below 70 they turn amber.

    Colour says which family the bars belong to. Only the amber flags a value,
    so a reader never has to guess whether green means 「准备度」 or 「好」.
    """
    if not items:
        return ""
    rows = []
    for name, value in items:
        try:
            pct = max(0.0, min(100.0, float(value)))
        except (TypeError, ValueError):
            continue
        fill = ORANGE if pct < 70 else (color or score_tone(pct))
        rows.append(
            '<div class="hbar"><span class="lbl">%s</span>'
            '<span class="rail"><i style="width:%.1f%%;background:%s"></i></span>'
            '<span class="num">%s</span></div>'
            % (esc(name), pct, fill, esc(fmt_trim(value))))
    return '<div class="hbars">%s</div>' % "".join(rows)



# ------------------------------------------------------------------ HTML shell

STYLE = """
:root{
--bg:__BG__;--panel:__PANEL__;--panel2:__PANEL_2__;--track:__TRACK__;--border:__BORDER__;
--ink:__INK__;--muted:__MUTED__;--green:__GREEN__;--yellow:__YELLOW__;--purple:__PURPLE__;
--blue:__BLUE__;--cyan:__CYAN__;--red:__RED__;--orange:__ORANGE__;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",
  "Hiragino Sans GB","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1280px;margin:0 auto;padding:28px 22px 40px}
.grid{display:grid;gap:16px;margin-bottom:16px}
/* The gauges card holds three rings and nothing else, so this row is sized to
   what the rings can fill: at 1.25fr : 1fr they stopped halfway down the card
   (~130px of dead space) while the physio table spread three short columns
   across its whole width (~300px of empty middle). Wider gauges + a narrower
   table close both gaps at once. */
.g-gauges{grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)}
.g-pair{grid-template-columns:minmax(0,1fr) minmax(0,1.5fr)}
.g-activity-pair{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
.g-activity{grid-template-columns:minmax(0,3fr) minmax(0,3.6fr) minmax(0,2.2fr)}
.g-two{grid-template-columns:repeat(2,minmax(0,1fr))}
/* 本期总结 reads as three answers side by side: where it stands, what moved,
   what to do. 1 : 1.4 : 1 keeps the middle column wide enough for a delta. */
.g-summary3{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr) minmax(0,1fr);
  gap:26px}
.moves{list-style:none;margin:6px 0 0;padding:0;font-size:13.5px;line-height:1.95}
.moves li{margin:0 0 2px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:16px;
  padding:18px 20px;min-width:0}
/* A card whose body is a single chart fills the row height, so the chart
   centres in the space the taller neighbour leaves instead of hugging the
   title and leaving a gap at the bottom. */
.card.card-center{display:flex;flex-direction:column}
.card.card-center>.gauges{flex:1}
.card-title{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:0 0 14px;
  font-size:18px;font-weight:700;color:var(--ink);line-height:1.3}
.card-title .t{white-space:nowrap}
.card-title .aside{margin-left:auto;font-size:13px;font-weight:600;color:var(--ink)}
.card-title .dot{width:10px;height:10px;border-radius:3px;display:inline-block;flex:none}
.sub-title{font-size:13.5px;font-weight:700;color:var(--ink);margin:14px 0 8px}
.sub-title:first-child{margin-top:0}
.muted{color:var(--muted)}
/* Colour names a metric family; only amber and red judge a value. */
.tone-good{color:var(--ink)}.tone-warn{color:var(--orange)}.tone-bad{color:var(--red)}
.tone-none{color:var(--muted)}
.mark{width:20px;height:20px;border-radius:50%;display:inline-flex;align-items:center;
  justify-content:center;font-size:12px;font-weight:800;color:#04121d;flex:none}
.mark.ok{background:var(--ink)}.mark.warn{background:var(--orange)}
.mark.bad{background:var(--red)}
.mark.none{background:transparent;border:1.5px solid var(--muted);color:var(--muted)}
/* header: the date and today's state, not the report's name */
.hero{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:28px;align-items:center;
  padding:8px 6px 20px}
.hero h1{margin:0 0 10px;font-size:clamp(26px,3.2vw,38px);line-height:1.15;font-weight:800;
  letter-spacing:.01em}
.hero .badge{display:inline-block;margin-left:10px;padding:2px 10px;border-radius:999px;
  border:1px solid var(--yellow);color:var(--yellow);font-size:12.5px;font-weight:600;
  vertical-align:middle}
.hero .lead{margin:0;font-size:clamp(16px,1.5vw,19px);line-height:1.65;max-width:34em}
.hero .meta{margin-top:12px;font-size:12.5px;color:var(--muted)}
.hero-score{text-align:right}
.hero-score .n{font-size:clamp(56px,7vw,84px);line-height:1;font-weight:800;
  font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.hero-score .n span{font-size:16px;font-weight:600;color:var(--muted);margin-left:4px;
  letter-spacing:0}
.hero-score .grade{margin-top:6px;font-size:15px;font-weight:700}
/* gauges */
.gauges{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.gauge{text-align:center;padding:0 10px;border-right:1px solid var(--border);
  display:flex;flex-direction:column;justify-content:center}
.gauge:last-child{border-right:0}
.gauge .name{margin-top:10px;font-size:14px;font-weight:700;color:var(--ink)}
.gauge .spark{margin:10px auto 0;max-width:180px}
.gauge .grade{font-size:14px;font-weight:700;margin-top:8px}
.gauge .gnote{font-size:12px;color:var(--muted);margin-top:2px}
/* metric tables */
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;padding:8px 8px;border-bottom:1px solid var(--border);white-space:nowrap}
th{font-size:11.5px;letter-spacing:.04em;color:var(--muted);font-weight:600}
td.v,th.v{text-align:right;font-weight:700;color:var(--ink);font-variant-numeric:tabular-nums}
td.v small,th small{font-size:11px;font-weight:500;color:var(--muted);margin-left:3px}
td.d,th.d{text-align:right;width:92px;font-variant-numeric:tabular-nums}
tbody tr:last-child td{border-bottom:0}
tbody tr:hover{background:var(--panel2)}
.metrics td{padding:7px 8px}
.metrics.dense td{padding:4px 8px}
.metrics tr.group td{color:var(--muted);font-size:12px;font-weight:600;
  padding-top:12px;border-bottom:0}
.delta{display:inline-block;font-weight:700}
.delta.good{color:var(--ink)}.delta.bad{color:var(--orange)}.delta.flat{color:var(--muted)}
.pill{display:inline-block;min-width:34px;text-align:center;border-radius:6px;
  padding:1px 8px;font-weight:700;font-size:12.5px;background:var(--panel2);color:var(--ink)}
.pill.low{background:var(--orange);color:#04121d}
.na{color:var(--muted);font-size:13px;margin:6px 0}
/* key-value lists */
.kv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 18px}
.kv .item{display:flex;justify-content:space-between;gap:10px;padding:3px 0;
  border-bottom:1px dashed var(--border)}
.kv .item .k{color:var(--muted);white-space:nowrap}
.kv .item .v{font-weight:700;font-variant-numeric:tabular-nums;text-align:right}
.kv .item .v small{font-size:11px;font-weight:500;color:var(--muted);margin-left:3px}
.kv-1{grid-template-columns:1fr}
.bignums{display:flex;flex-wrap:wrap;gap:6px 26px;margin-bottom:6px}
.bignums .b .n{font-size:26px;font-weight:800;line-height:1.15;font-variant-numeric:tabular-nums}
.bignums .b .n small{font-size:12px;font-weight:600;color:var(--muted);margin-left:3px}
.bignums .b .l{font-size:12px;color:var(--muted)}
/* charts: every label is HTML, so text never scales with the plot */
.chart{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:stretch;gap:0 10px}
.chart svg,.hypnogram svg{display:block;width:100%;height:auto}
.yticks{position:relative;min-width:36px;font-size:11.5px;color:var(--muted);
  font-variant-numeric:tabular-nums}
.yticks span{position:absolute;right:0;transform:translateY(-50%);white-space:nowrap}
.xticks{position:relative;height:20px;margin-top:4px;font-size:11.5px;color:var(--muted);
  font-variant-numeric:tabular-nums}
.xticks span{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap}
.hypnogram{display:grid;grid-template-columns:56px minmax(0,1fr);grid-template-rows:auto auto;
  align-items:stretch;gap:0 10px}
.hypnogram .lanes{display:grid;grid-template-rows:repeat(4,1fr);font-size:12.5px;
  font-weight:700;color:var(--muted)}
.hypnogram .lanes span{display:flex;align-items:center}
/* sleep */
.sleep-grid{display:grid;grid-template-columns:auto minmax(0,1fr) minmax(0,1.5fr);gap:12px 28px;
  align-items:center}
.sleep-grid .eff{text-align:center}
.sleep-grid .eff .grade{font-size:14px;font-weight:700;margin-top:2px}
.stage-bar{display:flex;height:14px;border-radius:7px;overflow:hidden;border:1px solid var(--track);
  margin:8px 0 10px}
.stage-bar i{display:block;height:100%}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12.5px;color:var(--muted);margin-top:8px}
.sw{display:inline-flex;align-items:center;gap:6px}
.sw i{width:10px;height:10px;border-radius:3px;display:inline-block}
.sw b{color:var(--ink)}
.two-col{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.period-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr);gap:12px 28px;
  align-items:start}
.verdict{display:grid;gap:8px;font-size:13.5px}
.verdict .row{display:grid;grid-template-columns:auto 1fr;gap:8px;align-items:start}
.verdict .row.bare{grid-template-columns:1fr}
.verdict .lab{color:var(--muted)}
.verdict .val{font-weight:700}
.hbars{display:grid;gap:8px}
.hbar{display:grid;grid-template-columns:112px 1fr 40px;align-items:center;gap:10px;font-size:12.5px}
.hbar .lbl{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rail{height:10px;background:transparent;border:1px solid var(--track);border-radius:6px;
  overflow:hidden}
.hbar .rail{height:8px;border-radius:5px}
.rail i{display:block;height:100%}
.hbar .num{text-align:right;color:var(--ink);font-weight:700;font-variant-numeric:tabular-nums}
/* signals */
.signals{display:grid;gap:12px}
.signal{display:grid;grid-template-columns:auto 1fr;gap:10px;align-items:start}
.signal .t{font-size:14.5px;font-weight:700}
.signal .x{font-size:13px;color:var(--muted);margin-top:2px;line-height:1.6}
/* trend table */
.trend td.s{text-align:right;font-weight:700}
/* labelled bars */
.track-row{display:grid;grid-template-columns:132px 1fr 70px;gap:10px;align-items:center;
  font-size:13px;margin:8px 0}
.track-row .k{color:var(--muted)}
.track-row .v{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
.verdict-big{font-size:26px;font-weight:800;margin:4px 0 8px}
/* advice: one block that does not look like the cards around it */
.advice-card{background:var(--panel2);border-radius:24px}
.advice-card .card-title{font-size:20px}
.advice{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,3.2fr) minmax(0,1.4fr);gap:16px;
  align-items:start}
.light{text-align:center}
.light svg,.eff svg,.gauge svg{max-width:150px;margin-left:auto;margin-right:auto}
.gauge svg{max-width:164px}
.light .sub{font-size:13px;color:var(--muted);margin-top:4px}
.exercises{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}
.exercise{background:var(--panel);border:1px solid var(--border);border-radius:12px;
  padding:12px 10px;text-align:center;font-size:12.5px;line-height:1.55}
.exercise .n{font-size:14px;font-weight:700}
.exercise .s{font-weight:800;margin:4px 0 8px}
.exercise .d{color:var(--muted)}
.steps3{display:grid;gap:12px}
.step3{display:grid;grid-template-columns:28px 1fr;gap:10px;align-items:start}
.step3 .badge{width:26px;height:26px;border-radius:50%;border:1.5px solid var(--muted);
  display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:13px;
  color:var(--ink)}
.step3 .t{font-weight:700}
.step3 .x{font-size:13px;color:var(--muted)}
/* footer cards */
.quote{display:grid;grid-template-columns:auto 1fr;gap:14px;align-items:start}
.quote .glyph{font-size:56px;line-height:.9;font-weight:800;color:var(--muted);font-family:Georgia,
  "Songti SC",serif}
.quote .k{font-size:12.5px;color:var(--muted)}
.quote .zh{font-size:17px;font-weight:700;color:var(--ink);line-height:1.6;margin-top:2px}
.quote .en{font-size:12.5px;color:var(--muted);margin-top:4px}
ol.points{margin:6px 0 0;padding-left:20px;font-size:13.5px;line-height:1.9}
ol.points li{font-weight:700}
ol.points.warn li{color:var(--orange)}
ol.points li .muted{font-weight:400}
ul.docs{margin:6px 0 0;padding-left:18px;font-size:12.5px;color:var(--muted);line-height:1.9}
.note{border-left:3px solid var(--yellow);background:var(--panel2);border-radius:8px;
  padding:10px 14px;margin:8px 0 12px;font-size:13px;color:var(--ink)}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 16px}
.chip{font-size:12px;color:var(--muted);background:var(--panel);
  border:1px solid var(--border);border-radius:999px;padding:3px 11px;display:inline-flex;
  align-items:center;gap:6px}
.chip b{color:var(--ink);font-weight:600}
.stack{display:grid;gap:14px}
footer{margin-top:22px;padding-top:14px;border-top:1px solid var(--border);
  font-size:11.5px;color:var(--muted);display:flex;justify-content:space-between;
  gap:14px;flex-wrap:wrap}
/* Three tiers: below 1200 only the three-up rows give way (a 5-column
   trend table and five exercise cards do not fit a third of 1024px); below
   860 every row is single-column; below 640 the rings stack. */
@media (max-width:1200px){
  .g-activity,.advice{grid-template-columns:1fr}
  .advice .exercises{grid-template-columns:repeat(3,minmax(0,1fr))}
  .two-col.stack-md{grid-template-columns:1fr}
}
@media (max-width:860px){
  .g-gauges,.g-pair,.g-activity-pair,.g-two,.g-summary3,.sleep-grid,.two-col,.period-grid{
    grid-template-columns:1fr}
  .gauge{padding-bottom:10px}
}
@media (max-width:640px){
  .hero{grid-template-columns:1fr;gap:12px}
  .hero-score{text-align:left}
  .gauges{gap:4px}
  .gauge{padding:0 4px}
  .advice .exercises{grid-template-columns:1fr}
}
@media print{body{background:#fff;color:#111}
  .card,.exercise,.advice-card{border-color:#ccc;background:#fff;break-inside:avoid}
  .hero h1,.card-title,.kv .item .v,.tone-good{color:#111}@page{size:A4 landscape;margin:12mm}}
"""
for _token, _value in (("__BG__", BG), ("__PANEL__", PANEL), ("__PANEL_2__", PANEL_2),
                       ("__TRACK__", TRACK), ("__BORDER__", BORDER), ("__INK__", INK),
                       ("__MUTED__", MUTED), ("__GREEN__", GREEN), ("__YELLOW__", YELLOW),
                       ("__PURPLE__", PURPLE), ("__BLUE__", BLUE), ("__CYAN__", CYAN),
                       ("__RED__", RED), ("__ORANGE__", ORANGE)):
    STYLE = STYLE.replace(_token, _value)


# ------------------------------------------------------------------ helpers


def _tone(tone: str) -> str:
    """CSS class for a verdict tone; the training light's colours map onto it."""
    tone = {"green": "good", "yellow": "warn", "red": "bad"}.get(tone or "", tone or "none")
    return "tone-" + tone


def _card(title: str, body: str, color: str = GREEN, aside: str = "",
          extra: str = "") -> str:
    """One panel. The dot names the metric family; nothing else decorates it."""
    aside_html = '<span class="aside">%s</span>' % aside if aside else ""
    return ('<section class="card %s"><h2 class="card-title"><i class="dot" style="background:%s"></i>'
            '<span class="t">%s</span>%s</h2>%s</section>'
            % (extra, color, esc(title), aside_html, body))



def _kv(label: str, value: object, unit: str = "") -> str:
    if isinstance(value, float):
        value = fmt_trim(value)       # never print 6.7534980773…
    shown = "—" if value is None else esc(value)
    suffix = "<small>%s</small>" % esc(unit) if unit else ""
    return ('<div class="item"><span class="k">%s</span><span class="v">%s%s</span></div>'
            % (esc(label), shown, suffix))


def _kv_list(items: Sequence[str], single: bool = False) -> str:
    return '<div class="kv%s">%s</div>' % (" kv-1" if single else "", "".join(items))


def _bignum(value: object, label: str, unit: str = "", digits: int = 0) -> str:
    if isinstance(value, str):
        shown = value
    else:
        shown = "—" if value is None else fmt_number(value, digits)
    suffix = "<small>%s</small>" % esc(unit) if unit else ""
    return '<div class="b"><div class="n">%s%s</div><div class="l">%s</div></div>' % (
        esc(shown), suffix, esc(label))


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]],
           numeric_from: int = 1, extra: str = "") -> str:
    head = "".join('<th%s>%s</th>' % (' class="v"' if index >= numeric_from else "", esc(name))
                   for index, name in enumerate(headers))
    body = []
    for row in rows:
        cells = "".join('<td%s>%s</td>' % (' class="v"' if index >= numeric_from else "", cell)
                        for index, cell in enumerate(row))
        body.append("<tr>%s</tr>" % cells)
    return ("<table class=\"%s\"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
            % (extra, head, "".join(body)))


def _score_pill(value: object) -> str:
    """A score in a table: neutral, amber once it drops below 70."""
    if value is None:
        return '<span class="na">—</span>'
    try:
        low = float(value) < 70  # type: ignore[arg-type]
    except (TypeError, ValueError):
        low = False
    return '<span class="pill%s">%s</span>' % (" low" if low else "", esc(fmt_number(value)))



def _na(text: str = "无数据") -> str:
    return '<p class="na">%s</p>' % esc(text)


def _delta_html(current: object, previous: object, digits: int, favourable: Optional[str],
                unit: str = "") -> str:
    """「与昨天变化」cell: arrow + absolute change, tinted by whether it is good."""
    try:
        delta = float(current) - float(previous)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return '<span class="delta flat">—</span>'
    if abs(delta) < (0.5 / (10 ** digits)):
        return '<span class="delta flat">→ 0%s</span>' % unit
    arrow = "↑" if delta > 0 else "↓"
    if favourable is None:
        tone = "flat"
    else:
        improved = (delta > 0) == (favourable == "up")
        tone = "good" if improved else "bad"
    shown = fmt_number(abs(delta), digits)
    if shown == "0":
        # A change of +0.5 must not read as 「↑ 0」: add a digit when rounding
        # would erase the very change the arrow announces.
        shown = fmt_number(abs(delta), digits + 1)
    return '<span class="delta %s">%s %s%s</span>' % (tone, arrow, shown, unit)


def _score_note(current: object, previous: object, label: str = "较前一日") -> str:
    """「较前一日 / 较上期」under a score ring.

    Scores are averaged, so their deltas are fractions far more often than not:
    at whole numbers a -0.4 prints as 「↓ 0」 and a -4.8 as 「↓ 5」, both of which
    hide the very movement the arrow announces. One decimal, trailing zero
    dropped (21 stays 21, 4.8 stays 4.8).
    """
    try:
        delta = float(current) - float(previous)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    return '<span class="delta %s">%s %s</span> <span class="muted">%s</span>' % (
        "good" if delta > 0 else ("bad" if delta < 0 else "flat"),
        "↑" if delta > 0 else ("↓" if delta < 0 else "→"), fmt_trim(abs(delta), 1), esc(label))


def _clock(stamp: object) -> str:
    text = str(stamp or "")
    return esc(text[11:16]) if len(text) >= 16 else "—"


def _date_cn(text: object) -> str:
    try:
        day = date.fromisoformat(str(text))
    except (TypeError, ValueError):
        return esc(text)
    return "%d年%d月%d日 %s" % (day.year, day.month, day.day, WEEKDAYS[day.weekday()])



def _generated_stamp(report: dict) -> str:
    """The moment the report was made, ``YYYY-MM-DD HH:MM`` in local time."""
    stamp = report.get("generated_at")
    if stamp:
        return str(stamp)[:16].replace("T", " ")
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _generated_at(report: dict) -> str:
    return esc(_generated_stamp(report))


def _partial_day(report: dict) -> Optional[Tuple[str, str]]:
    """``(day, HH:MM)`` when the report was generated on a day it covers.

    That day is still running: its steps, sitting time and activity are only as
    long as the clock, so any mean built from it understates them. Returns None
    when every day in the report is already over.
    """
    stamp = _generated_stamp(report)
    day, _, clock = stamp.partition(" ")
    start, end = report.get("start"), report.get("end")
    if len(day) != 10 or len(clock) < 5 or not start or not end:
        return None
    if not (str(start) <= day <= str(end)):
        return None
    return day, clock[:5]


def _trend_values(report: dict, key: str) -> List[Optional[float]]:
    return [row.get(key) for row in (report.get("trend") or [])]


# ------------------------------------------------------------------- sections


def _hero(report: dict) -> str:
    """The header leads with the day and its state; the report's own name,
    which never changes, is a line of meta text."""
    period = report.get("period", "daily")
    names = {"daily": "Oura 每日身体状态报告", "weekly": "Oura 健康周报",
             "monthly": "Oura 健康月报"}
    start, end = report.get("start"), report.get("end")
    heading = _date_cn(start) if start == end else "%s — %s" % (start, end)
    badge = ""
    if report.get("is_partial"):
        badge = '<span class="badge">周期未结束，已过 %s 天</span>' % esc(report.get("elapsed_days"))
    readiness = ((report.get("scores") or {}).get("readiness") or {}).get("value")
    grade = insights.grade(readiness)
    score_label = "准备度" if period == "daily" else "平均准备度"
    meta = "%s，数据来自 Oura Ring，更新于 %s" % (
        names.get(period, names["daily"]), _generated_at(report))
    score = "—" if readiness is None else fmt_number(readiness)
    return (
        '<header class="hero"><div><h1>%s%s</h1>'
        '<p class="lead">%s</p><div class="meta">%s</div></div>'
        '<div class="hero-score"><div class="n" style="color:%s">%s<span>/100</span></div>'
        '<div class="grade">%s，%s</div></div></header>'
        % (esc(heading), badge, esc(insights.headline(report)), esc(meta),
           GREEN if readiness is not None else MUTED, esc(score), esc(score_label), esc(grade["label"])))



def _gauge(name: str, value: object, unit: str, max_value: float, color: str,
           spark: Sequence[Optional[float]], grade: dict, note: str = "") -> str:
    center = "—" if value is None else fmt_number(value)
    ring = svg_ring(value, max_value=max_value, color=color, center=center, sub=unit, label=name)
    return ('<div class="gauge">%s<div class="name">%s</div>'
            '<div class="spark">%s</div><div class="grade %s">%s</div>'
            '<div class="gnote">%s</div></div>'
            % (ring, esc(name), svg_sparkline(spark, color=color,
                                              label="%s近 %d 天走势" % (name, TREND_DAYS)),
               _tone(grade["tone"]), esc(grade["label"]), note))



def _gauges_card(report: dict) -> str:
    """Three score rings. Readiness is repeated from the header on purpose —
    here it sits beside sleep and activity so the three can be compared."""
    scores = report.get("scores") or {}
    readiness_v = (scores.get("readiness") or {}).get("value")
    sleep_v = (scores.get("sleep") or {}).get("value")
    activity = scores.get("activity") or {}
    activity_v = activity.get("value")
    is_daily = report.get("period") == "daily"
    previous = (report.get("previous") or {}).get("scores") or {}
    if is_daily:
        blank = '<span class="muted">—</span>'
        notes = [_score_note(readiness_v, previous.get("readiness")) or blank,
                 _score_note(sleep_v, previous.get("sleep")) or blank,
                 _score_note(activity_v, previous.get("activity")) or blank]
    else:
        deltas = ((report.get("comparison") or {}).get("deltas") or {})

        def vs_previous(key: str, current: object) -> str:
            if key in deltas and current is not None:
                return _score_note(current, float(current) - float(deltas[key]), "较上期")
            return '<span class="muted">周期均值</span>'
        notes = [vs_previous("readiness_score", readiness_v), vs_previous("sleep_score", sleep_v),
                 vs_previous("activity_score", activity_v)]
    gauges = [
        _gauge("准备度", readiness_v, "/100", 100.0, GREEN, _trend_values(report, "readiness"),
               insights.grade(readiness_v), notes[0]),
        _gauge("睡眠", sleep_v, "/100", 100.0, PURPLE, _trend_values(report, "sleep"),
               insights.grade(sleep_v), notes[1]),
        _gauge("活动", activity_v, "/100", 100.0, BLUE, _trend_values(report, "activity"),
               insights.grade(activity_v), notes[2]),
    ]
    return _card("今日总览" if is_daily else "本期总览",
                 '<div class="gauges">%s</div>' % "".join(gauges), color=GREEN,
                 extra="card-center")



# The six physio metrics of the reference dashboard: (label, current key path,
# unit, decimals, favourable direction). ``None`` = the change is stated but
# not graded.
PHYSIO_METRICS = (
    ("最低心率", "lowest_hr", "bpm", 0, "down"),
    ("平均夜间心率", "avg_hr", "bpm", 1, "down"),
    ("心率变异性（HRV）", "hrv", "ms", 0, "up"),
    ("体温偏差", "temperature_deviation", "℃", 2, None),
    # SpO2 is stated with its direction but not graded (same rule as the
    # trend table): tenths of a percent are night-to-night noise.
    ("血氧饱和度", "spo2", "%", 1, None),
    ("呼吸频率", "breath", "/min", 1, None),
)


def _physio_values(report: dict) -> Dict[str, object]:
    main = report.get("sleep_main") or {}
    readiness = (report.get("scores") or {}).get("readiness") or {}
    return {
        "lowest_hr": main.get("lowest_hr"),
        "avg_hr": main.get("avg_hr"),
        "hrv": main.get("hrv"),
        "temperature_deviation": readiness.get("temperature_deviation"),
        "spo2": (report.get("spo2") or {}).get("average"),
        "breath": main.get("breath"),
    }


# summary key that holds the period mean of each physio metric
PHYSIO_SUMMARY_KEYS = {
    "lowest_hr": "resting_hr", "avg_hr": "avg_hr", "hrv": "hrv",
    "temperature_deviation": "temperature_deviation", "spo2": "spo2_avg", "breath": "breath",
    "bdi": "bdi", "vascular_age": "vascular_age",
    "pulse_wave_velocity": "pulse_wave_velocity",
}

# The period report has no 扩展指标 card, so the three metrics that card shows
# for a single day are appended to its key-metrics table as period means.
PERIOD_EXTRA_METRICS = (
    ("呼吸紊乱指数", "bdi", "", 1),
    ("心血管年龄", "vascular_age", "岁", 0),
    ("脉搏波速度", "pulse_wave_velocity", "m/s", 1),
)


def _physio_card(report: dict) -> str:
    is_daily = report.get("period") == "daily"
    if is_daily:
        current = _physio_values(report)
        current.update({
            "bdi": (report.get("spo2") or {}).get("bdi"),
            "vascular_age": (report.get("cardio_age") or {}).get("vascular_age"),
            "pulse_wave_velocity": (report.get("cardio_age") or {}).get("pulse_wave_velocity"),
        })
        previous = (report.get("previous") or {}).get("metrics") or {}
        heading = "与昨天变化"
    else:
        summaries = report.get("summaries") or {}
        current = {key: (summaries.get(name) or {}).get("mean")
                   for key, name in PHYSIO_SUMMARY_KEYS.items()}
        deltas = ((report.get("comparison") or {}).get("deltas") or {})
        previous = {}
        for key, name in PHYSIO_SUMMARY_KEYS.items():
            if name in deltas and current.get(key) is not None:
                previous[key] = float(current[key]) - float(deltas[name])
        heading = "较上期变化"

    def row(label: str, key: str, unit: str, digits: int,
            favourable: Optional[str]) -> str:
        value = current.get(key)
        shown = "—" if value is None else (
            fmt_signed(value, digits) if key == "temperature_deviation"
            else fmt_number(value, digits))
        return ('<tr><td>%s</td><td class="v">%s<small>%s</small></td><td class="d">%s</td></tr>'
                % (esc(label), esc(shown), esc(unit),
                   _delta_html(value, previous.get(key), digits, favourable)))

    rows = [row(label, key, unit, digits, favourable)
            for label, key, unit, digits, favourable in PHYSIO_METRICS]
    # The same three extras sit under the six in both reports; the extended
    # card therefore no longer repeats them.
    rows.append('<tr class="group"><td colspan="3">%s</td></tr>'
                % ("其他指标" if is_daily else "其他指标（周期均值）"))
    rows.extend(row(label, key, unit, digits, None)
                for label, key, unit, digits in PERIOD_EXTRA_METRICS)
    table_class = "metrics dense"
    return _card("关键生理指标",
                 '<table class="%s"><thead><tr><th>指标</th><th class="v">数值</th>'
                 '<th class="d">%s</th></tr></thead><tbody>%s</tbody></table>'
                 % (table_class, esc(heading), "".join(rows)), color=CYAN)


def _stage_bar(main: dict) -> str:
    """Proportional stage bar over time in bed, with a legend in durations."""
    total = sum(float(main.get(key) or 0) for key in PHASE_KEYS)
    if not total:
        return _na("暂无睡眠阶段数据")
    pieces = "".join(
        '<i style="width:%.2f%%;background:%s"></i>'
        % (100.0 * float(main.get(key) or 0) / total, PHASE_COLORS[phase])
        for key, phase in zip(PHASE_KEYS, ("1", "2", "3", "4")))
    # All four shares use time in bed, so the legend adds up to the bar above
    # it (a mixed denominator read as 17 + 60 + 24 + 9).
    legend = []
    for label, key, phase in zip(LANE_LABELS, PHASE_KEYS, ("1", "2", "3", "4")):
        share = float(main.get(key) or 0) / total
        legend.append('<span class="sw"><i style="background:%s"></i>%s <b>%s</b>（%s%%）</span>'
                      % (PHASE_COLORS[phase], esc(label), esc(fmt_duration(main.get(key))),
                         esc(fmt_number(share * 100))))
    return ('<div class="stage-bar">%s</div><div class="legend">%s</div>'
            '<div class="muted" style="font-size:12px;margin-top:2px">占比以卧床时间为准</div>'
            % (pieces, "".join(legend)))



def _mark_class(tone: object) -> str:
    return {"good": "ok", "warn": "warn", "bad": "bad"}.get(str(tone or ""), "none")


def _verdict_row(label: str, text: str, tone: Optional[str] = None,
                 detail: str = "") -> str:
    """One line of 「我的判断」. A verdict gets ✓ or !; a plain fact gets no mark."""
    if tone is None:
        return ('<div class="row bare"><span><span class="lab">%s：</span>%s</span></div>'
                % (esc(label), esc(text)))
    mark = "✓" if tone == "good" else "!"
    return ('<div class="row"><span class="mark %s">%s</span><span>'
            '<span class="lab">%s：</span><span class="val %s">%s</span> '
            '<span class="muted">%s</span></span></div>'
            % (_mark_class(tone), mark, esc(label), _tone(tone or "none"), esc(text), esc(detail)))


def _sleep_card(report: dict) -> str:
    """Sleep gets the full row: its hypnogram is the report's signature chart."""
    main = report.get("sleep_main")
    if not main:
        return _card("睡眠分析", _na("当晚没有可用的睡眠记录"), color=PURPLE)
    facts = [
        _kv("就寝时间", _clock(main.get("bedtime_start"))),
        _kv("起床时间", _clock(main.get("bedtime_end"))),
        _kv("卧床时间", fmt_duration_short(main.get("time_in_bed"))),
        _kv("实际睡眠", fmt_duration_short(main.get("total_sleep_duration"))),
        _kv("清醒时间", fmt_duration_short(main.get("awake"))),
        _kv("入睡耗时", fmt_duration_short(main.get("latency"))),
    ]
    efficiency = main.get("efficiency")
    eff_grade = insights.efficiency_grade(efficiency)
    eff = ('<div class="eff">%s<div class="grade %s">%s</div></div>'
           % (svg_ring(efficiency, color=PURPLE,
                       center="—" if efficiency is None else "%s%%" % fmt_number(efficiency),
                       label="睡眠效率"), _tone(eff_grade["tone"]), esc(eff_grade["label"])))
    top = ('<div class="sleep-grid"><div><div class="sub-title">睡眠效率</div>%s</div>'
           '<div><div class="sub-title">睡眠时间线</div>%s</div>'
           '<div><div class="sub-title">睡眠阶段分布</div>%s</div></div>'
           % (eff, _kv_list(facts, single=True), _stage_bar(main)))
    contributors = ((report.get("scores") or {}).get("sleep") or {}).get("contributors") or {}
    breakdown = svg_hbars([(contributor_label(name), value)
                           for name, value in contributors.items()], PURPLE) \
        or _na("暂无睡眠评分构成")
    verdict = insights.sleep_verdict(report) or {}
    rows = []
    for key, label in (("amount", "睡眠量"), ("quality", "睡眠质量")):
        item = verdict.get(key) or {}
        rows.append(_verdict_row(label, item.get("label", "—"), item.get("tone"),
                                 item.get("text", "")))
    rows.append(_verdict_row("核心亮点", verdict.get("highlight", "")))
    rows.append(_verdict_row("可优化", verdict.get("improve", ""), "warn"))
    optimal = (report.get("sleep_time") or {}).get("optimal_bedtime") or {}
    if optimal.get("start_offset") is not None and optimal.get("end_offset") is not None:
        rows.append(_verdict_row(
            "建议就寝", "%02d:%02d–%02d:%02d"
            % (int(optimal["start_offset"]) // 60 % 24, int(optimal["start_offset"]) % 60,
               int(optimal["end_offset"]) // 60 % 24, int(optimal["end_offset"]) % 60)))
    middle = ('<div class="two-col" style="margin-top:18px"><div>'
              '<div class="sub-title">睡眠评分细分</div>%s</div>'
              '<div><div class="sub-title">我的判断</div><div class="verdict">%s</div></div></div>'
              % (breakdown, "".join(rows)))
    hypnogram = ('<div class="sub-title" style="margin-top:18px">睡眠分期</div>'
                 '<div class="muted" style="font-size:12.5px;margin:-4px 0 8px">每段 5 分钟，横轴为实际时间</div>'
                 '%s' % hypnogram_chart(main))
    extra = []
    naps = report.get("naps") or []
    if naps:
        rows = [["小睡（%s）" % esc(n.get("type") or ""), esc(fmt_duration(n.get("duration")))]
                for n in naps]
        extra.append('<div><div class="sub-title">小睡</div>%s</div>'
                     % _table(["类型", "时长"], rows))
    rest_rows = [[esc(p.get("start_day")), esc(p.get("end_day") or "进行中")]
                 for p in (report.get("rest_mode") or [])]
    extra.append('<div><div class="sub-title">休息模式</div>%s</div>'
                 % (_table(["起始日", "结束日"], rest_rows) if rest_rows else _na()))
    return _card("睡眠分析",
                 top + middle + hypnogram + '<div class="two-col" style="margin-top:18px">%s</div>'
                 % "".join(extra), color=PURPLE)



def _readiness_parts_card(report: dict) -> str:
    """What makes up the readiness score. The score itself is already in the
    header and the overview, so this card carries the contributors only."""
    readiness = (report.get("scores") or {}).get("readiness") or {}
    value = readiness.get("value")
    contributors = readiness.get("contributors") or {}
    items = [(contributor_label(name), val) for name, val in contributors.items()]
    lead = ""
    if value is not None and items:
        lead = ('<p class="muted" style="margin:0 0 12px">准备度 %s 分，由下面 %d 项共同决定，'
                '低于 70 的用橙色标出。</p>' % (esc(fmt_number(value)), len(items)))
    return _card("准备度构成", lead + (svg_hbars(items, GREEN) or _na()), color=GREEN)



def _signals_card(report: dict) -> str:
    items = []
    for signal in insights.signals(report):
        tone = signal.get("tone", "none")
        mark = "✓" if tone == "good" else ("!" if tone in ("warn", "bad") else "·")
        items.append('<div class="signal"><span class="mark %s">%s</span><div>'
                     '<div class="t %s">%s</div><div class="x">%s</div></div></div>'
                     % (_mark_class(tone), mark, _tone(tone),
                        esc(signal.get("title", "")), esc(signal.get("text", ""))))
    return _card("身体信号解读", '<div class="signals">%s</div>' % "".join(items), color=GREEN)



def _activity_card(report: dict) -> str:
    activity = (report.get("scores") or {}).get("activity") or {}
    score = activity.get("value")
    steps = activity.get("steps")
    goal_pct = None
    target = activity.get("target_meters")
    distance = activity.get("equivalent_walking_distance")
    if target and distance is not None:
        goal_pct = float(distance) / float(target) * 100.0
    sedentary = activity.get("sedentary_time")
    active = activity.get("active_time")
    sitting_long = (sedentary or 0) >= 8 * 3600
    rows = [
        '<tr><td>活动评分</td><td class="v">%s<small>/100</small></td><td class="d"></td></tr>'
        % esc(fmt_number(score)),
        # Oura's target is a distance in metres; naming it 「步数目标」 would
        # be a different number from the one shown in the app.
        '<tr><td>步数</td><td class="v">%s<small>步</small></td><td class="d">%s</td></tr>'
        % (esc(fmt_number(steps)),
           ('<span class="muted">活动目标 %s%%</span>' % esc(fmt_number(goal_pct)))
           if goal_pct is not None else ""),
        '<tr><td>活动热量</td><td class="v">%s<small>kcal</small></td><td class="d">%s</td></tr>'
        % (esc(fmt_number(activity.get("active_calories"))),
           ('<span class="muted">总消耗 %s</span>' % esc(fmt_number(activity.get("total_calories"))))
           if activity.get("total_calories") is not None else ""),
        '<tr><td>中高强度活动</td><td class="v">%s</td><td class="d"></td></tr>' % esc(fmt_duration_short(active)),
        '<tr><td>久坐时间</td><td class="v %s">%s</td><td class="d"></td></tr>'
        % (_tone("warn" if sitting_long else "good"), esc(fmt_duration_short(sedentary))),
    ]
    sedentary_bar = ""
    if sedentary is not None:
        share = min(100.0, float(sedentary) / (16 * 3600) * 100.0)
        sedentary_bar = ('<div class="track-row"><span class="k">久坐占清醒时间</span>'
                         '<span class="rail"><i style="width:%.1f%%;background:%s"></i></span>'
                         '<span class="v">%d%%</span></div>'
                         % (share, ORANGE if sitting_long else BLUE, int(round(share))))
    top = '<table class="metrics"><tbody>%s</tbody></table>%s' % ("".join(rows), sedentary_bar)
    verdict = insights.activity_verdict(report)
    verdict_html = ('<div><div class="sub-title">活动负荷判断</div>'
                    '<div class="verdict-big %s">%s</div>'
                    '<p class="muted" style="margin:0">%s</p></div>'
                    % (_tone(verdict["tone"]), esc(verdict["label"]), esc(verdict["text"])))
    contributors = activity.get("contributors") or {}
    breakdown = svg_hbars([(contributor_label(name), value)
                           for name, value in contributors.items()], BLUE)
    bottom = ('<div class="two-col">%s<div><div class="sub-title">活动评分构成</div>%s</div></div>'
              % (verdict_html, breakdown or _na()))
    return _card("昨日活动", top + bottom, color=BLUE)



def _trend_card(report: dict) -> str:
    trend = report.get("trend") or []
    if not trend:
        return _card("近 %d 天趋势" % TREND_DAYS, _na(), color=CYAN)
    last = str(trend[-1].get("day", ""))[5:]
    rows = []
    for metric in (report.get("trend_metrics") or []):
        cells = insights.trend_cells(metric)
        tone = {"向好": "good", "需留意": "warn"}.get(metric.get("status"), "none")
        rows.append('<tr><td>%s</td><td class="s %s">%s</td><td>'
                    '<div style="width:96px">%s</div></td>'
                    '<td class="s %s">%s</td><td class="s %s">%s</td></tr>'
                    % (esc(metric["label"]), _tone(tone), esc(cells["change"]),
                       svg_sparkline(metric.get("values") or [], width=96, height=30, color=CYAN,
                                     label="%s近 %d 天走势" % (metric["label"], TREND_DAYS)),
                       _tone(tone), esc(cells["vs_avg"]), _tone(tone), esc(metric.get("status", ""))))
    table = ('<table class="metrics trend"><thead><tr><th>趋势</th><th class="v">变化</th>'
             '<th>走势</th><th class="v">较 7 日均值</th><th class="v">状态</th></tr></thead>'
             '<tbody>%s</tbody></table>' % "".join(rows))
    return _card("近 %d 天趋势" % TREND_DAYS, table, color=CYAN, aside="截至 %s" % esc(last))



def _summary_card(report: dict, period: bool = False) -> str:
    if period:
        title = "本期总结"
        summary = insights.period_summary(report)
        moves = "".join(
            '<li><span class="%s">%s</span> %s %s</li>'
            % (_tone(move["tone"]), "改善" if move["tone"] == insights.GOOD else "需留意",
               esc(render_label(move["key"])), esc(delta_value(move["key"], move["delta"])))
            for move in summary["moves"]) \
            or '<li class="muted">本期没有超出正常波动范围的变化。</li>'
        hidden = summary["hidden"]
        note = ('<p class="muted" style="margin:8px 0 0">其余 %d 项变化在正常波动范围内（小于 1 倍标准差）。</p>' % hidden) \
            if hidden > 0 else ""
        actions = "".join(
            "<li>%s <span class=\"muted\">%s</span></li>" % (esc(item["title"]), esc(item["text"]))
            for item in insights.period_actions(report))
        partial = _partial_day(report)
        caveat = ('<p class="muted" style="margin:8px 0 0">%s 数据截至 %s，久坐与日均步数会偏低。</p>'
                  % (esc(partial[0]), esc(partial[1]))) if partial else ""
        body = ('<div class="g-summary3">'
                '<div><div class="sub-title">本期状态</div><p class="lead-text">%s</p>%s</div>'
                '<div><div class="sub-title">较上期的显著变化</div>'
                '<ul class="moves">%s</ul>%s</div>'
                '<div><div class="sub-title">下期建议</div><ol class="points">%s</ol></div>'
                '</div>' % (esc(summary["lead"]), caveat, moves, note, actions))
        aside = ("未完结 · 已过 %d 天" % (report.get("elapsed_days") or 0)) \
            if report.get("is_partial") else ""
        return _card(title, body, color=YELLOW, aside=aside)
    title = "趋势总结"
    body = '<p style="margin:0 0 10px">%s</p>' % esc(insights.trend_summary(report))
    body += '<div class="sub-title">需要注意</div><ol class="points warn">%s</ol>' % "".join(
        "<li>%s</li>" % esc(point) for point in insights.attention_points(report))
    return _card(title, body, color=YELLOW)



def _advice_card(report: dict) -> str:
    """The one block that is meant to be acted on, so it is the one block
    that does not look like the cards around it."""
    readiness = ((report.get("scores") or {}).get("readiness") or {}).get("value")
    light = insights.training_light(readiness)
    color = {"green": GREEN, "yellow": YELLOW, "red": RED}.get(light["tone"], MUTED)
    known = light["tone"] in ("green", "yellow", "red")
    ring = svg_ring(100 if known else None, color=color,
                    center=light["label"] if known else "—", size=130, stroke=12, label="训练灯号")
    left = ('<div class="light">%s<div class="verdict-big" style="color:%s">%s</div>'
            '<div class="sub">%s</div></div>'
            % (ring, color, esc(light["title"]), esc(light["text"])))
    exercises = "".join(
        '<div class="exercise"><div class="n">%s</div><div class="s %s">%s</div><div class="d">%s</div></div>'
        % (esc(item["name"]), _tone(item["tone"]), esc(item["status"]),
           "<br>".join(esc(line) for line in item["lines"]))
        for item in insights.exercise_advice(report))
    middle = ('<div><div class="sub-title">运动建议</div>'
              '<div class="exercises">%s</div></div>' % exercises)
    steps3 = "".join(
        '<div class="step3"><span class="badge">%d</span><div><div class="t">%s</div>'
        '<div class="x">%s</div></div></div>' % (index, esc(item["title"]), esc(item["text"]))
        for index, item in enumerate(insights.actions(report), start=1))
    right = ('<div><div class="sub-title">今天只做 3 件事</div>'
             '<div class="steps3">%s</div></div>' % steps3)
    return ('<section class="card advice-card"><h2 class="card-title">'
            '<i class="dot" style="background:%s"></i><span class="t">今日建议与行动</span></h2>'
            '<div class="advice">%s%s%s</div></section>' % (color, left, middle, right))



def _heartrate_card(report: dict) -> str:
    """The curve gets the whole card: squeezed into half a width its axis
    labels were unreadable."""
    timeseries = (report.get("timeseries") or {}).get("heartrate") or {}
    curve = timeseries.get("curve") or []
    if not curve:
        return _card("心率", _na(), color=RED)
    facts = "".join([
        _bignum(timeseries["min"][0] if timeseries.get("min") else None, "最低", "bpm"),
        _bignum(timeseries["avg"][0] if timeseries.get("avg") else None, "平均", "bpm", 1),
        _bignum(timeseries["max"][0] if timeseries.get("max") else None, "最高", "bpm"),
    ])
    return _card("心率", '<div class="bignums">%s</div>%s'
                 % (facts, chart_line(curve, color=RED, label="全天心率曲线")), color=RED)



def _bar_row(label: str, value: object, scale: float, color: str) -> str:
    """Labelled progress bar for a duration measured against ``scale`` seconds."""
    if value is None:
        return '<div class="track-row"><span class="k">%s</span><span class="track"></span>' \
               '<span class="v">—</span></div>' % esc(label)
    return ('<div class="track-row"><span class="k">%s</span><span class="rail">'
            '<i style="width:%.1f%%;background:%s"></i></span><span class="v">%s</span></div>'
            % (esc(label), 100.0 * float(value) / scale, color, esc(fmt_duration_short(value))))


def _stress_block(report: dict) -> str:
    stress = report.get("stress") or {}
    if not stress:
        return _kv_list([_kv("当日压力总结", None)])
    high, recovery = stress.get("stress_high"), stress.get("recovery_high")
    scale = max(float(high or 0), float(recovery or 0), 3600.0)
    return _kv_list([
        _kv("当日压力总结", enum_label(STRESS_SUMMARY_LABELS, stress.get("day_summary"))),
    ]) + _bar_row("高压力时段", high, scale, ORANGE) + _bar_row("高恢复时段", recovery, scale, GREEN)


def _extended_card(report: dict) -> str:
    resilience = report.get("resilience") or {}
    vo2 = report.get("vo2max") or {}
    sleep_time = report.get("sleep_time") or {}
    items = [
        _kv("恢复力", enum_label(RESILIENCE_LEVEL_LABELS, resilience.get("level"))),
        _kv("VO2max", vo2.get("vo2_max")),
        _kv("就寝建议", enum_label(SLEEP_TIME_STATUS_LABELS, sleep_time.get("status"))),
    ]
    contributors = resilience.get("contributors") or {}
    bars = svg_hbars([(contributor_label(name), value)
                      for name, value in contributors.items()], CYAN)
    body = ('<div class="two-col stack-md"><div><div class="sub-title">压力与恢复</div>%s</div>'
            '<div><div class="sub-title">其他指标</div>%s</div></div>'
            % (_stress_block(report), _kv_list(items)))
    if bars:
        body += '<div class="sub-title">恢复力构成</div>%s' % bars
    return _card("扩展指标", body, color=YELLOW)



def _events_card(report: dict) -> str:
    """Every event domain gets a slot: an empty domain says so, never vanishes."""
    events = report.get("events") or {}
    parts = []

    workouts = events.get("workout") or []
    if workouts:
        from aggregate import _duration_between
        rows = [[esc(w.get("label") or enum_label(WORKOUT_ACTIVITY_LABELS, w.get("activity"))),
                 esc(enum_label(WORKOUT_INTENSITY_LABELS, w.get("intensity"))),
                 esc(fmt_number(w.get("calories"))),
                 esc(fmt_duration(_duration_between(w.get("start_datetime"), w.get("end_datetime"))))]
                for w in workouts]
        body = _table(["标签", "强度", "千卡", "时长"], rows)
    else:
        body = _na()
    parts.append(('<div class="sub-title">锻炼</div>' + body).replace('<table class="">', '<table class="metrics">'))

    sessions = events.get("session") or []
    if sessions:
        rows = [[esc(enum_label(SESSION_TYPE_LABELS, s.get("type"))),
                 esc(enum_label(SESSION_MOOD_LABELS, s.get("mood")))] for s in sessions]
        body = _table(["类型", "心情"], rows, numeric_from=99)
    else:
        body = _na()
    parts.append('<div class="sub-title">会话</div>' + body)

    tags = events.get("tag") or []
    if tags:
        rows = [[esc(t.get("text")), esc(str(t.get("timestamp") or "")[11:16])] for t in tags]
        body = _table(["内容", "时间"], rows, numeric_from=99)
    else:
        body = _na()
    parts.append('<div class="sub-title">标签</div>' + body)

    enhanced = events.get("enhanced_tag") or []
    if enhanced:
        rows = [[esc(t.get("custom_name") or t.get("tag_type_code")),
                 esc(t.get("comment")), esc(t.get("start_day"))] for t in enhanced]
        body = _table(["名称", "备注", "起始日"], rows, numeric_from=99)
    else:
        body = _na()
    parts.append('<div class="sub-title">增强标签</div>' + body)

    missing_domains = report.get("missing_domains") or []
    if missing_domains:
        parts.append('<p class="na">缺失数据域（当日无数据）：%s</p>'
                     % esc("、".join(domain_label(d) for d in missing_domains)))
    return _card("活动与记录", '<div class="stack">%s</div>' % "".join(parts), color=BLUE)


def _device_card(report: dict) -> str:
    """Ring battery and configuration: the two hardware domains."""
    battery = (report.get("timeseries") or {}).get("battery") or {}
    device = report.get("device") or {}
    levels = battery.get("level") or []
    items = [
        _kv("最低电量", fmt_number(battery.get("lowest")) if battery.get("lowest") is not None else None, "%"),
        _kv("采样次数", len(levels) if levels else None),
        _kv("型号", enum_label(RING_DESIGN_LABELS, device.get("design"))),
        _kv("颜色", enum_label(RING_COLOR_LABELS, device.get("color"))),
        _kv("尺寸", device.get("size"), "号"),
        _kv("硬件", enum_label(RING_HARDWARE_LABELS, device.get("hardware_type"))),
    ]
    return _card("设备", _kv_list(items), color=MUTED)


def _footer_cards(report: dict) -> str:
    is_daily = report.get("period") == "daily"
    quote = insights.quote(report) if is_daily else insights.period_quote(report)
    label = "今日一句话" if is_daily else "本期一句话"
    left = ('<section class="card"><div class="quote"><span class="glyph">“</span><div>'
            '<div class="k">%s</div><div class="zh">%s</div></div></div></section>'
            % (esc(label), esc(quote["zh"])))
    if not is_daily:
        return left
    focus = "、".join(insights.focus_next(report))
    right = ('<section class="card"><div class="k" style="font-size:12.5px;color:var(--muted)">'
             '明日重点关注</div><div class="zh" style="font-size:17px;font-weight:700;'
             'margin-top:2px">%s</div></section>' % esc(focus))
    return left + right



def _chips(report: dict) -> str:
    chips = []
    context = report.get("context") or {}
    if context.get("age") is not None:
        chips.append("年龄 <b>%s</b>" % esc(context["age"]))
    if context.get("height") is not None:
        chips.append("身高 <b>%s</b> cm" % esc(context["height"]))
    if context.get("weight") is not None:
        chips.append("体重 <b>%s</b> kg" % esc(context["weight"]))
    device = report.get("device") or {}
    if device.get("design"):
        chips.append("Oura <b>%s</b>，%s 号"
                     % (esc(enum_label(RING_DESIGN_LABELS, device.get("design"))),
                        esc(device.get("size") or "—")))
    if report.get("missing_days"):
        chips.append("缺失 <b>%d</b> 天" % len(report["missing_days"]))
    if report.get("period", "daily") == "daily":
        partial = _partial_day(report)
        if partial:
            chips.append("数据截至 <b>%s</b>" % esc(partial[1]))
    if not chips:
        return ""
    return '<div class="chips">%s</div>' % "".join('<span class="chip">%s</span>' % c for c in chips)


# ------------------------------------------------------------ period sections


def _period_sleep_card(report: dict) -> str:
    """The period's sleep, given the full row so nothing beside it is left
    half empty."""
    summaries = report.get("summaries") or {}
    totals = report.get("stage_totals") or {}

    def mean(key: str):
        return (summaries.get(key) or {}).get("mean")

    numbers = "".join([
        _bignum(fmt_duration(mean("sleep_duration_avg")), "平均睡眠时长"),
        _bignum(mean("efficiency"), "平均睡眠效率", "%"),
        _bignum(mean("hrv"), "平均 HRV", "ms"),
        _bignum(mean("avg_hr"), "平均夜间心率", "bpm", 1),
    ])
    stage_sum = sum(float(totals.get(key) or 0) for key in ("deep", "light", "rem"))
    segments = [(label, float(totals.get(key) or 0), PHASE_COLORS[phase])
                for label, key, phase in zip(LANE_LABELS, PHASE_KEYS, ("1", "2", "3", "4"))]
    legend = "".join(
        '<span class="sw"><i style="background:%s"></i>%s <b>%s</b>（%s%%）</span>'
        % (color, esc(label), esc(fmt_duration(value)),
           esc(fmt_number(100.0 * value / stage_sum if stage_sum else 0)))
        for label, value, color in segments[:3])
    legend += '<span class="sw"><i style="background:%s"></i>清醒 <b>%s</b></span>' % (
        segments[3][2], esc(fmt_duration(segments[3][1])))
    donut = svg_donut(segments[:3], center=fmt_number(mean("efficiency")), sub="睡眠效率",
                      label="本期睡眠阶段占比")
    trend = report.get("trend") or []
    gantt_rows = []
    for row in trend:
        start = _minutes_since_midnight(row.get("bedtime_start"))
        end = _minutes_since_midnight(row.get("bedtime_end"))
        if start is None or end is None:
            continue
        gantt_rows.append((str(row.get("day", "")), start, end))
    right = ('<div class="sub-title">按日睡眠结构</div>%s' % chart_stacked_days(trend))
    if gantt_rows:
        right += '<div class="sub-title">睡眠时间分布</div>%s' % chart_gantt(gantt_rows)
    body = ('<div class="period-grid"><div><div class="bignums">%s</div>'
            '<div class="sub-title">睡眠阶段占比</div>'
            '<div style="display:grid;grid-template-columns:auto minmax(0,1fr);gap:16px;align-items:center">'
            '%s<div class="legend" style="margin:0;flex-direction:column;align-items:flex-start">%s</div>'
            '</div></div><div>%s</div></div>' % (numbers, donut, legend, right))
    return _card("本期睡眠", body, color=PURPLE)



def _period_activity_card(report: dict) -> str:
    summaries = report.get("summaries") or {}
    totals = report.get("period_totals") or {}
    mean = lambda key: (summaries.get(key) or {}).get("mean")  # noqa: E731
    workout = ((report.get("events_summary") or {}).get("workout") or {})
    numbers = "".join([
        _bignum(totals.get("steps"), "总步数", "步"),
        _bignum(mean("steps_avg"), "日均步数", "步"),
        _bignum(fmt_duration_short(mean("active_time_avg")), "中高强度（日均）"),
        _bignum(fmt_duration_short(mean("sedentary_avg")), "久坐（日均）"),
        _bignum(workout.get("count"), "锻炼次数", "次"),
        _bignum(workout.get("total_calories"), "锻炼消耗", "kcal"),
    ])
    rows = []
    for label, key in (("活动分数", "activity_score"), ("日均步数", "steps_avg"),
                       ("中高强度活动（日均）", "active_time_avg"), ("久坐时间（日均）", "sedentary_avg")):
        summary = summaries.get(key) or {}

        def cell(value: object) -> str:
            if key in DURATION_SUMMARY_KEYS:
                return esc(fmt_duration_short(value))
            return esc(fmt_number(value) if key == "steps_avg" else fmt_trim(value))
        rows.append([esc(label), cell(summary.get("min")), cell(summary.get("max")),
                     cell(summary.get("mean"))])
    table = _table(["指标", "最低", "最高", "平均"], rows, numeric_from=99, extra="metrics")
    return _card("本期活动", '<div class="bignums">%s</div><div class="sub-title">区间分布</div>%s'
                 % (numbers, table), color=BLUE)


def _period_stress_card(report: dict) -> str:
    summary = report.get("stress_summary") or {}
    counts = summary.get("summaries") or {}
    if not summary.get("days"):
        return _card("本期压力", _na(), color=ORANGE)
    parts = []
    for key, label in (("stressful", "压力偏高"), ("normal", "正常"), ("restored", "已恢复")):
        if counts.get(key):
            parts.append("%s %d 天" % (label, counts[key]))
    high, recovery = summary.get("stress_high_avg"), summary.get("recovery_high_avg")
    scale = max(float(high or 0), float(recovery or 0), 3600.0)

    body = '<div class="verdict-big tone-good">%s</div><div class="muted">压力总结分布（%d 天）</div>' % (
        esc(" · ".join(parts) or "暂无总结"), summary.get("days", 0))
    body += _bar_row("高压力时段（日均）", high, scale, ORANGE)
    body += _bar_row("高恢复时段（日均）", recovery, scale, GREEN)
    return _card("本期压力", body, color=ORANGE)


def _period_trend_card(report: dict) -> str:
    trend = report.get("trend") or []
    # Days that have not happened yet get a row in the table (with dashes) but
    # no empty third of the chart: plot only the days the period has lived.
    pending = set(report.get("pending_days") or [])
    plotted = [row for row in trend if row.get("day") not in pending] or trend
    series = [("准备度", "readiness", GREEN), ("睡眠", "sleep", CYAN),
              ("活动", "activity", PURPLE)]
    chart = chart_trend(plotted, series)
    legend = ('<div class="legend"><span class="sw"><i style="background:%s"></i>准备度</span>'
              '<span class="sw"><i style="background:%s"></i>睡眠</span>'
              '<span class="sw"><i style="background:%s"></i>活动</span>'
              '<span class="sw"><i style="background:%s;opacity:.7"></i>85 分线</span></div>'
              % (GREEN, CYAN, PURPLE, MUTED))
    first_last = []
    for label, key, color in series:
        values = [row.get(key) for row in plotted if row.get(key) is not None]
        if values:
            span = (fmt_number(values[0]) if len(values) == 1
                    else "%s→%s" % (fmt_number(values[0]), fmt_number(values[-1])))
            first_last.append('<span style="color:%s">%s %s</span>' % (color, label, span))
    caption = '<div class="muted" style="display:flex;gap:14px;flex-wrap:wrap;margin-top:6px">%s</div>' \
        % "".join(first_last)
    rows = []
    for row in trend:
        rows.append([
            esc(str(row.get("day", ""))[5:]),
            _score_pill(row.get("sleep")),
            esc(fmt_duration_short(row.get("sleep_duration"))) if row.get("sleep_duration") else "—",
            esc(fmt_duration_short(row.get("deep"))) if row.get("deep") else "—",
            esc(fmt_duration_short(row.get("rem"))) if row.get("rem") else "—",
            ("%s%%" % esc(fmt_number(row.get("efficiency")))) if row.get("efficiency") is not None else "—",
            _score_pill(row.get("readiness")),
            _score_pill(row.get("activity")),
            esc(fmt_number(row.get("steps"))) if row.get("steps") is not None else "—",
            esc(fmt_duration_short(row.get("sedentary_time"))) if row.get("sedentary_time") is not None else "—",
            esc(fmt_number(row.get("lowest_hr"))) if row.get("lowest_hr") is not None else "—",
            esc(fmt_number(row.get("hrv"))) if row.get("hrv") is not None else "—",
            (esc(fmt_signed(row.get("temperature_deviation"), 2))) if row.get("temperature_deviation") is not None else "—",
            (esc(fmt_number(row.get("spo2"), 1))) if row.get("spo2") is not None else "—",
        ])
    table = _table(["日期", "睡眠", "时长", "深睡", "REM", "效率", "准备度", "活动", "步数",
                    "久坐", "最低心率", "HRV", "体温偏差", "血氧"], rows, numeric_from=99)
    partial = _partial_day(report)
    caveat = ('<p class="na">%s 当天尚未结束，数据仅到 %s，步数与久坐只统计到此刻。</p>'
              % (esc(partial[0]), esc(partial[1]))) if partial else ""
    return _card("每日评分趋势", chart + legend + caption
                 + '<div class="sub-title">每日报表</div><div style="overflow-x:auto">%s</div>%s'
                 % (table, caveat),
                 color=GREEN)



def _period_summary_card(report: dict) -> str:
    summaries = report.get("summaries") or {}
    rows = [[esc(render_label(name)),
             esc(summary_value(name, summary.get("mean"))),
             esc(summary_value(name, summary.get("min"))),
             esc(summary_value(name, summary.get("max"))),
             esc(summary_value(name, summary.get("std"))),
             esc(summary.get("n"))] for name, summary in summaries.items()]
    body = _table(["指标", "均值", "最低", "最高", "标准差", "天数"], rows)
    best_worst = report.get("best_worst") or {}
    items = []
    if best_worst.get("best"):
        items.append(_kv("最佳睡眠日", best_worst["best"]["day"],
                         "%s 分" % fmt_number(best_worst["best"]["value"])))
    if best_worst.get("worst"):
        items.append(_kv("最差睡眠日", best_worst["worst"]["day"],
                         "%s 分" % fmt_number(best_worst["worst"]["value"])))
    if items:
        body += '<div class="sub-title">最佳与最差</div>%s' % _kv_list(items)
    missing = report.get("missing_days") or []
    pending = report.get("pending_days") or []
    partial = _partial_day(report)
    if missing or pending or partial:
        notes = []
        if partial:
            notes.append('<p class="na">进行中：%s 数据截至 %s（半天，已计入均值）</p>'
                         % (esc(partial[0]), esc(partial[1])))
        if missing:
            notes.append('<p class="na">无数据日期：%s（未计入统计）</p>' % esc("、".join(missing)))
        if pending:
            notes.append('<p class="na">尚未到来：%s（不计入统计）</p>' % esc("、".join(pending)))
        body += '<div class="sub-title">数据覆盖</div>' + "".join(notes)
    return _card("周期汇总", body, color=YELLOW)


def _period_comparison_card(report: dict) -> str:
    """Same-period comparison, with 上期 beside 本期 so a delta has a scale."""
    comparison = report.get("comparison")
    if not comparison:
        return _card("周期环比", _na("上期无可比数据"), color=CYAN)
    summaries = report.get("summaries") or {}
    prevs = comparison.get("prevs") or {}
    deltas = comparison.get("deltas") or {}
    if not deltas:
        return _card("周期环比", _na("上期无可比数据"), color=CYAN)
    rows = []
    for key, delta in deltas.items():
        spread = (summaries.get(key) or {}).get("std")
        rows.append([
            esc(render_label(key)),
            esc(summary_value(key, prevs.get(key))),
            esc(summary_value(key, (summaries.get(key) or {}).get("mean"))),
            '<span class="%s">%s</span>' % (
                _tone(insights.delta_tone(key, delta, spread)), esc(delta_value(key, delta))),
        ])
    body = '<p class="note">%s</p>%s' % (
        esc(comparison.get("note", "")),
        _table(["指标", "上期", "本期", "较上期"], rows))
    # Says why most deltas are plain text: only movements past the period's own
    # noise band get a colour, so an uncoloured row is not a missing verdict.
    body += ('<p class="muted" style="margin:10px 0 0">较上期在本期标准差 1 倍以内的变化'
             '视为正常波动，不标色。</p>')
    return _card("周期环比", body, color=CYAN)


def _period_events_card(report: dict) -> str:
    summary_events = report.get("events_summary")
    if not summary_events:
        return _card("事件统计", _na(), color=BLUE)
    workout = summary_events.get("workout") or {}
    session = summary_events.get("session") or {}
    tag = summary_events.get("tag") or {}
    rows = [
        ["锻炼", esc(workout.get("count", 0)),
         esc(fmt_duration(workout.get("total_duration"))),
         "%s 千卡" % esc(workout.get("total_calories", 0))],
        ["会话", esc(session.get("count", 0)),
         esc(fmt_duration(session.get("total_duration"))), "—"],
        ["标签", esc(tag.get("count", 0)), "—",
         esc("、".join(item.get("text", "") for item in (tag.get("top") or [])) or "—")],
    ]
    intensities = workout.get("intensities") or {}
    intensity_text = "、".join("%s %d 次" % (enum_label(WORKOUT_INTENSITY_LABELS, key), count)
                               for key, count in sorted(intensities.items(), key=lambda kv: -kv[1]))
    body = _table(["类型", "次数", "总时长", "其他"], rows)
    if intensity_text:
        body += '<p class="muted" style="margin:10px 0 0">锻炼强度分布：%s</p>' % esc(intensity_text)
    return _card("事件统计", body, color=BLUE)


DOCS = [
    "数据来源为 Oura Cloud API v2（api.ouraring.com），睡眠/准备度/活动/血氧/压力等分域独立拉取。",
    "睡眠时长在聚合层以秒存储，此处换算为「小时/分」；效率、分数单位为 0–100。",
    "归属日采用 API 返回的 day（睡眠结束当天的本地日期），不做二次归属；心率等时序数据按系统本地时区切日。",
    "主睡眠取 long_sleep，小睡（sleep/late_nap）单列展示，不并入主睡眠时长以免与 Oura 分数重复计算。",
    "已删除（deleted）与误检（rest）的睡眠记录一律排除；缺失日期显式标注，不做插值补齐。",
    "「与昨天变化」取前一日同口径数值；「近 7 天趋势」为含当天在内的 7 个自然日，缺失日留空不插值。",
    "训练灯号、信号解读与建议均由规则根据当日数据生成（准备度 ≥85 绿灯、70–84 黄灯、<70 红灯），不构成医疗建议。",
    "周期报告中的「环比」在周期未结束时按已过天数对齐上一周期的前 N 天，避免周末与工作日混比。",
    "个人数据，仅供参考，不构成医疗建议。",
]


def _docs_panel() -> str:
    items = "".join("<li>%s</li>" % esc(line) for line in DOCS)
    return _card("数据说明", '<ul class="docs">%s</ul>' % items, color=MUTED)


def render_html(report: dict) -> str:
    """Render a Report as a single self-contained HTML dashboard."""
    period = report.get("period", "daily")
    is_daily = period == "daily"
    title = {"daily": "Oura 日报", "weekly": "Oura 周报", "monthly": "Oura 月报"}.get(period, "Oura 报告")
    start, end = report.get("start"), report.get("end")
    span = start if start == end else "%s — %s" % (start, end)

    body = ['<div class="wrap">', _hero(report), _chips(report),
            '<div class="grid g-gauges">%s%s</div>' % (_gauges_card(report), _physio_card(report))]
    if is_daily:
        body.append('<div class="grid">%s</div>' % _sleep_card(report))
        body.append('<div class="grid g-pair">%s%s</div>'
                    % (_readiness_parts_card(report), _signals_card(report)))
        body.append('<div class="grid g-activity">%s%s%s</div>'
                    % (_activity_card(report), _trend_card(report), _summary_card(report)))
        body.append('<div class="grid">%s</div>' % _advice_card(report))
        body.append('<div class="grid g-two">%s%s</div>'
                    % (_heartrate_card(report), _extended_card(report)))
        body.append('<div class="grid g-two">%s%s</div>'
                    % (_events_card(report), _device_card(report)))
    else:
        body.append('<div class="grid">%s</div>' % _period_sleep_card(report))
        body.append('<div class="grid g-activity-pair">%s%s</div>'
                    % (_period_activity_card(report), _period_stress_card(report)))
        body.append('<div class="grid">%s</div>' % _period_trend_card(report))
        body.append('<div class="grid g-two">%s%s</div>'
                    % (_period_summary_card(report), _period_comparison_card(report)))
        body.append('<div class="grid">%s</div>' % _summary_card(report, period=True))
        body.append('<div class="grid">%s</div>' % _period_events_card(report))

    body.append('<div class="grid g-two">%s</div>' % _footer_cards(report))
    body.append('<div class="grid">%s</div>' % _docs_panel())
    body.append('<footer><span>由 oura skill v%s 生成，数据来自 Oura Cloud API v2</span>'
                '<span>个人数据，仅供参考，不构成医疗建议</span></footer>' % SKILL_VERSION)
    body.append("</div>")

    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>%s %s</title><style>%s</style></head><body>%s</body></html>"
            % (esc(title), esc(span), STYLE, "".join(body)))



# ----------------------------------------------------------------- Markdown


def _md_cell(value: object) -> str:
    """Escape a value for a Markdown table cell."""
    text = "—" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _md_delta(current: object, previous: object, digits: int = 0) -> str:
    try:
        delta = float(current) - float(previous)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if abs(delta) < 0.5 / (10 ** digits):
        return "持平"
    arrow = "↑" if delta > 0 else "↓"
    # fmt_trim, not fmt_number: one decimal on a score must still read 「↓ 21」,
    # not 「↓ 21.0」.
    return "%s %s" % (arrow, fmt_trim(abs(delta), digits))


def render_markdown(report: dict) -> str:
    """Render a compact Markdown summary. The agent appends interpretation below."""
    period = report.get("period", "daily")
    title_period = {"daily": "日报", "weekly": "周报", "monthly": "月报"}.get(period, "报告")
    start, end = report.get("start"), report.get("end")
    span = start if start == end else "%s ~ %s" % (start, end)

    scores = report.get("scores") or {}
    lines = ["# Oura %s：%s" % (title_period, span), ""]
    lines.append("> 由 oura skill v%s 生成，数据来源 Oura Cloud API v2" % SKILL_VERSION)
    lines.append("")

    if report.get("is_partial"):
        lines.append("> 周期未结束，已过 %s 天。" % report.get("elapsed_days"))
        lines.append("")

    partial = _partial_day(report)
    if partial:
        lines.append("> %s 数据截至 %s（当天未结束，日均类指标偏低）。" % (partial[0], partial[1]))
        lines.append("")

    lines.append("## 核心指标")
    lines.append("")
    lines.append("| 指标 | 数值 | %s |" % ("较前一日" if period == "daily" else "较上期"))
    lines.append("| --- | --- | --- |")
    previous_scores = (report.get("previous") or {}).get("scores") or {}
    deltas = ((report.get("comparison") or {}).get("deltas") or {})
    for label, key, delta_key in (("睡眠分数", "sleep", "sleep_score"),
                                  ("准备度", "readiness", "readiness_score"),
                                  ("活动分数", "activity", "activity_score")):
        value = (scores.get(key) or {}).get("value")
        # 1 decimal: scores are means, so whole-number deltas hide the movement.
        if period == "daily":
            delta = _md_delta(value, previous_scores.get(key), 1)
        else:
            delta = _md_delta(value, float(value) - float(deltas[delta_key]), 1) \
                if (delta_key in deltas and value is not None) else "—"
        lines.append("| %s | %s | %s |" % (label, _md_cell(fmt_number(value) if period == "daily" else fmt_trim(value)), delta))

    activity = scores.get("activity") or {}
    if period == "daily":
        lines.append("| 步数 | %s | %s |" % (_md_cell(activity.get("steps")),
                                            _md_delta(activity.get("steps"),
                                                      ((report.get("previous") or {}).get("metrics") or {}).get("steps"))))
    else:
        steps_mean = (report.get("summaries") or {}).get("steps_avg", {}).get("mean")
        lines.append("| 步数（日均） | %s | %s |" % (_md_cell(fmt_number(steps_mean)),
                                                   _md_delta(steps_mean, float(steps_mean) - float(deltas["steps_avg"]))
                                                   if "steps_avg" in deltas and steps_mean is not None else "—"))

    if period == "daily":
        main = report.get("sleep_main") or {}
        if main:
            lines.append("| 总睡眠 | %s | — |" % fmt_duration(main.get("total_sleep_duration")))
            lines.append("| 睡眠效率 | %s%% | — |" % _md_cell(fmt_number(main.get("efficiency"))))
            lines.append("| 入睡耗时 | %s | — |" % fmt_duration(main.get("latency")))
            lines.append("| 平均 HRV | %s ms | %s |" % (
                _md_cell(fmt_number(main.get("hrv"))),
                _md_delta(main.get("hrv"), ((report.get("previous") or {}).get("metrics") or {}).get("hrv"))))
            lines.append("| 最低心率 | %s bpm | %s |" % (
                _md_cell(fmt_number(main.get("lowest_hr"))),
                _md_delta(main.get("lowest_hr"), ((report.get("previous") or {}).get("metrics") or {}).get("lowest_hr"))))
            lines.append("| 平均夜间心率 | %s bpm | — |" % _md_cell(fmt_number(main.get("avg_hr"), 1)))
            lines.append("| 呼吸频率 | %s /min | — |" % _md_cell(fmt_number(main.get("breath"), 1)))
        readiness = scores.get("readiness") or {}
        lines.append("| 体温偏差 | %s ℃ | — |" % _md_cell(fmt_signed(readiness.get("temperature_deviation"), 2)))
        spo2 = (report.get("spo2") or {}).get("average")
        lines.append("| 血氧饱和度 | %s %% | %s |" % (
            _md_cell(fmt_number(spo2, 1)),
            _md_delta(spo2, ((report.get("previous") or {}).get("metrics") or {}).get("spo2"), 1)))
        lines.append("| 中高强度活动 | %s | — |" % fmt_duration(activity.get("active_time")))
        lines.append("| 久坐时间 | %s | — |" % fmt_duration(activity.get("sedentary_time")))
    else:
        summaries = report.get("summaries") or {}
        duration = summaries.get("sleep_duration_avg", {}).get("mean")
        if duration is not None:
            lines.append("| 平均睡眠时长 | %s | %s |" % (
                fmt_duration(duration), delta_value("sleep_duration_avg", deltas.get("sleep_duration_avg"))
                if "sleep_duration_avg" in deltas else "—"))
        for field, unit in (("efficiency", "%"), ("hrv", "ms"), ("resting_hr", "bpm"),
                            ("avg_hr", "bpm"), ("temperature_deviation", "℃"), ("spo2_avg", "%"),
                            ("bdi", ""), ("vascular_age", "岁"), ("pulse_wave_velocity", "m/s")):
            mean = (summaries.get(field) or {}).get("mean")
            if mean is not None:
                value_text = _md_cell(fmt_trim(mean)) + ((" " + unit) if unit else "")
                lines.append("| %s（均值） | %s | %s |" % (
                    render_label(field), value_text,
                    delta_value(field, deltas.get(field)) if field in deltas else "—"))
    lines.append("")

    if period == "daily" and report.get("trend_metrics"):
        lines.append("## 近 %d 天趋势" % TREND_DAYS)
        lines.append("")
        lines.append("| 指标 | 变化 | 与 7 日均值对比 | 状态 |")
        lines.append("| --- | --- | --- | --- |")
        for metric in report["trend_metrics"]:
            cells = insights.trend_cells(metric)
            lines.append("| %s | %s | %s | %s |" % (
                _md_cell(metric["label"]), _md_cell(cells["change"]), _md_cell(cells["vs_avg"]),
                _md_cell(metric.get("status"))))
        lines.append("")

    summaries = report.get("summaries") or {}
    if summaries and period != "daily":
        lines.append("## 周期汇总")
        lines.append("")
        lines.append("| 指标 | 均值 | 最低 | 最高 | 标准差 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for name, summary in summaries.items():
            lines.append("| %s | %s | %s | %s | %s |" % (
                _md_cell(render_label(name)),
                _md_cell(summary_value(name, summary.get("mean"))),
                _md_cell(summary_value(name, summary.get("min"))),
                _md_cell(summary_value(name, summary.get("max"))),
                _md_cell(summary_value(name, summary.get("std")))))
        lines.append("")

    comparison = report.get("comparison")
    if comparison:
        lines.append("## 环比")
        lines.append("")
        lines.append("> %s" % _md_cell(comparison.get("note")))
        lines.append("")
        for key, value in (comparison.get("deltas") or {}).items():
            previous = (comparison.get("prevs") or {}).get(key)
            current = (summaries.get(key) or {}).get("mean")
            if previous is None or current is None:
                lines.append("- %s：%s" % (_md_cell(render_label(key)), delta_value(key, value)))
            else:
                # 上期 beside 本期: a bare -4.8 does not say whether it fell from
                # 67 or from 95, and that is the difference between noise and news.
                lines.append("- %s：%s（上期 %s）%s" % (
                    _md_cell(render_label(key)), _md_cell(summary_value(key, current)),
                    _md_cell(summary_value(key, previous)), delta_value(key, value)))
        lines.append("")

    missing = report.get("missing_days") or []
    if missing:
        lines.append("## 缺失日期")
        lines.append("")
        lines.append("、".join(missing))
        lines.append("")

    tags = (report.get("events") or {}).get("tag") or []
    if tags:
        lines.append("## 标签")
        lines.append("")
        for tag in tags:
            lines.append("- %s" % _md_cell(tag.get("text")))
        lines.append("")

    lines.append("## 解读")
    lines.append("")
    lines.append("<!-- AGENT-APPEND-BELOW -->")
    lines.append("")
    return "\n".join(lines)
