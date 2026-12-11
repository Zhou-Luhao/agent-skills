"""Rule-based reading of a Report: grades, signals, suggestions and quotes.

The dashboard does not only print numbers; it narrates them — a grade under
each score, a training light, 「身体信号解读」, the three things to do today
and a quote of the day. This module produces that narrative from the Report
that ``aggregate.py`` built.

Rules of the house:

* every number is read from the Report, never recomputed or invented;
* text describes data and suggests everyday habits (move, sleep, recover).
  It never diagnoses, never names a cause for a value and never predicts a
  score;
* a missing metric yields 「暂无数据」, never a crash or a fabricated value.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from fmt import fmt_duration, fmt_duration_short, fmt_number, fmt_signed

GOOD = "good"
WARN = "warn"
BAD = "bad"
NONE = "none"

HOUR = 3600

# Lifestyle thresholds the narrative refers to. They are not medical cut-offs:
# they are the lines the text uses to decide when a habit nudge is worth
# showing (7 h of sleep, an hour of brisk activity, 8 h of sitting).
SLEEP_ENOUGH = 7 * HOUR
SLEEP_MINIMUM = 6 * HOUR
ACTIVE_ENOUGH = HOUR
SEDENTARY_LONG = 8 * HOUR
SEDENTARY_VERY_LONG = 10 * HOUR
RECOVERY_INDEX_LOW = 60
DEEP_SHARE_LOW = 0.15
REM_SHARE_LOW = 0.20


def _number(value: object) -> Optional[float]:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _delta(current: object, previous: object) -> Optional[float]:
    a, b = _number(current), _number(previous)
    return a - b if (a is not None and b is not None) else None


def _score(report: dict, key: str) -> Optional[float]:
    return _number(((report.get("scores") or {}).get(key) or {}).get("value"))


def grade(value: object) -> dict:
    """Grade label for a 0-100 Oura score, in the app's own bands."""
    score = _number(value)
    if score is None:
        return {"label": "暂无数据", "tone": NONE}
    if score >= 85:
        return {"label": "优秀", "tone": GOOD}
    if score >= 70:
        return {"label": "良好", "tone": GOOD}
    if score >= 60:
        return {"label": "一般", "tone": WARN}
    return {"label": "偏低", "tone": BAD}


def efficiency_grade(value: object) -> dict:
    """Sleep efficiency is a percentage and reads on a tighter scale."""
    score = _number(value)
    if score is None:
        return {"label": "暂无数据", "tone": NONE}
    if score >= 90:
        return {"label": "优秀", "tone": GOOD}
    if score >= 85:
        return {"label": "良好", "tone": GOOD}
    if score >= 80:
        return {"label": "一般", "tone": WARN}
    return {"label": "偏低", "tone": BAD}


def training_light(score: object) -> dict:
    """绿灯 / 黄灯 / 红灯 derived from the readiness score alone."""
    value = _number(score)
    if value is None:
        return {"tone": NONE, "label": "—", "title": "暂无数据",
                "text": "同步后可判断今日训练强度"}
    if value >= 85:
        return {"tone": "green", "label": "绿灯", "title": "身体状态优秀",
                "text": "适合高质量训练"}
    if value >= 70:
        return {"tone": "yellow", "label": "黄灯", "title": "状态平稳",
                "text": "适合中等强度，量力而行"}
    return {"tone": "red", "label": "红灯", "title": "恢复不足",
            "text": "以恢复为主，避免高强度"}


def headline(report: dict) -> str:
    """The one-sentence status next to the headline score."""
    readiness = _score(report, "readiness")
    if readiness is None:
        return "暂无准备度数据，打开 Oura App 同步后即可查看身体状态。"
    if readiness >= 85:
        text = "身体恢复充足，今天适合高质量训练和专注思考。保持节奏，继续巩固！"
    elif readiness >= 70:
        text = "恢复良好、状态平稳，适合保持常规训练节奏，注意劳逸结合。"
    else:
        text = "恢复尚未到位，今天建议以轻松活动为主，优先保证今晚的睡眠。"
    duration = ((report.get("sleep_main") or {}).get("total_sleep_duration"))
    if duration is not None and duration < SLEEP_MINIMUM:
        text += "昨晚睡眠偏短（%s），下午可安排短暂休息。" % fmt_duration_short(duration)
    return text


# ------------------------------------------------------------------ sleep


def sleep_verdict(report: dict) -> Optional[dict]:
    """我的判断 for one night: amount, quality, highlight, what to improve."""
    main = report.get("sleep_main")
    if not main:
        return None
    duration = main.get("total_sleep_duration")
    if duration is None:
        amount = {"label": "暂无数据", "tone": NONE, "text": ""}
    elif duration >= SLEEP_ENOUGH:
        amount = {"label": "充足", "tone": GOOD,
                  "text": "实际睡眠 %s" % fmt_duration(duration)}
    elif duration >= SLEEP_MINIMUM:
        amount = {"label": "尚可", "tone": WARN,
                  "text": "实际睡眠 %s，略少于 7 小时" % fmt_duration(duration)}
    else:
        amount = {"label": "偏短", "tone": BAD,
                  "text": "实际睡眠 %s，建议今晚提早休息" % fmt_duration(duration)}

    quality = efficiency_grade(main.get("efficiency"))
    quality = {"label": quality["label"], "tone": quality["tone"],
               "text": "睡眠效率 %s%%" % fmt_number(main.get("efficiency"))}

    contributors = ((report.get("scores") or {}).get("sleep") or {}).get("contributors") or {}
    ranked = sorted(((k, v) for k, v in contributors.items() if _number(v) is not None),
                    key=lambda kv: kv[1], reverse=True)
    from render import contributor_label  # lazy: render owns the vocabulary

    if ranked and ranked[0][1] >= 85:
        highlight = "%s表现突出（%s 分）" % (contributor_label(ranked[0][0]),
                                         fmt_number(ranked[0][1]))
    elif ranked:
        highlight = "各维度表现均衡，最高为 %s（%s 分）" % (
            contributor_label(ranked[0][0]), fmt_number(ranked[0][1]))
    else:
        highlight = "暂无评分构成数据"
    if ranked and ranked[-1][1] < 75:
        improve = "%s（%s 分）仍有提升空间" % (contributor_label(ranked[-1][0]),
                                         fmt_number(ranked[-1][1]))
    else:
        improve = "暂无明显短板"
    return {"amount": amount, "quality": quality,
            "highlight": highlight, "improve": improve}


# ---------------------------------------------------------------- activity


def activity_verdict(report: dict) -> dict:
    """活动负荷判断: one verdict label plus a sentence built from the data."""
    activity = (report.get("scores") or {}).get("activity") or {}
    score = _number(activity.get("value"))
    steps = _number(activity.get("steps"))
    sedentary = _number(activity.get("sedentary_time"))
    active = _number(activity.get("active_time"))
    if score is None and steps is None and sedentary is None and active is None:
        return {"label": "暂无数据", "tone": NONE, "text": "同步后可查看活动负荷。"}

    notes = []
    if active is not None:
        notes.append("中高强度活动 %s%s" % (
            fmt_duration_short(active), "，较为充足" if active >= ACTIVE_ENOUGH else ""))
    if steps is not None:
        notes.append("步数 %s 步" % fmt_number(steps))
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        notes.append("久坐 %s，时间偏长，建议每小时起身活动 3~5 分钟"
                     % fmt_duration_short(sedentary))
    text = "；".join(notes) + "。" if notes else ""

    sitting = sedentary is not None and sedentary >= SEDENTARY_VERY_LONG
    if sitting and (active is None or active < ACTIVE_ENOUGH):
        label, tone = "久坐偏长", WARN
    elif active is not None and active >= ACTIVE_ENOUGH:
        label, tone = ("活跃但久坐", WARN) if sitting else ("合理偏高", GOOD)
    elif (score is not None and score >= 85) or (steps is not None and steps >= 10000):
        label, tone = "活动充足", GOOD
    elif (steps is not None and steps < 5000) or (score is not None and score < 70):
        label, tone = "活动偏少", WARN
    else:
        label, tone = "状态平稳", GOOD
    return {"label": label, "tone": tone, "text": text}


# ---------------------------------------------------------------- signals


def signals(report: dict) -> List[dict]:
    """身体信号解读: ✓ / ⚠ items, each grounded in one or two metrics."""
    main = report.get("sleep_main") or {}
    previous = (report.get("previous") or {}).get("metrics") or {}
    readiness = (report.get("scores") or {}).get("readiness") or {}
    contributors = readiness.get("contributors") or {}
    out: List[dict] = []

    hrv_delta = _delta(main.get("hrv"), previous.get("hrv"))
    hr_delta = _delta(main.get("lowest_hr"), previous.get("lowest_hr"))
    facts = "HRV %s ms，最低心率 %s bpm" % (fmt_number(main.get("hrv")),
                                           fmt_number(main.get("lowest_hr")))
    if main.get("hrv") is None and main.get("lowest_hr") is None:
        pass  # nothing to read: no signal rather than a row of dashes
    elif hrv_delta is not None and hr_delta is not None and hrv_delta > 0 and hr_delta < 0:
        out.append({"tone": GOOD, "title": "心血管恢复良好",
                    "text": "%s；HRV 上升，最低心率下降，心血管系统状态良好。" % facts})
    elif hrv_delta is not None and hr_delta is not None and hrv_delta < 0 and hr_delta > 0:
        out.append({"tone": WARN, "title": "心血管负担偏高",
                    "text": "%s；HRV 下降，最低心率上升，身体可能仍在恢复。" % facts})
    elif hrv_delta is not None:
        out.append({"tone": GOOD, "title": "心率平稳",
                    "text": "%s；较昨日无明显单向变化。" % facts})
    else:
        out.append({"tone": GOOD, "title": "心率指标", "text": "%s。" % facts})

    deviation = _number(readiness.get("temperature_deviation"))
    if deviation is None:
        out.append({"tone": NONE, "title": "体温偏差暂无数据",
                    "text": "同步后可查看相对个人基线的体温偏差。"})
    elif abs(deviation) < 0.5:
        out.append({"tone": GOOD, "title": "体温正常",
                    "text": "体温偏差 %s℃，处于日常范围内。" % fmt_number(deviation, 2)})
    else:
        side = "偏高" if deviation > 0 else "偏低"
        out.append({"tone": WARN, "title": "体温%s" % side,
                    "text": "体温偏差 %s℃，偏离个人基线，注意休息与补水。"
                            % fmt_signed(deviation, 2)})

    spo2 = _number((report.get("spo2") or {}).get("average"))
    if spo2 is None:
        out.append({"tone": NONE, "title": "血氧饱和度暂无数据",
                    "text": "同步后可查看夜间平均血氧。"})
    elif spo2 >= 95:
        out.append({"tone": GOOD, "title": "血氧饱和度良好",
                    "text": "夜间平均血氧 %s%%。" % fmt_number(spo2, 1)})
    else:
        # Below 95% is stated, not judged: whether it matters is a question
        # for a clinician, not for a rule in a report.
        out.append({"tone": NONE, "title": "血氧饱和度",
                    "text": "夜间平均血氧 %s%%。" % fmt_number(spo2, 1)})

    recovery_index = _number(contributors.get("recovery_index"))
    if recovery_index is not None and recovery_index < RECOVERY_INDEX_LOW:
        out.append({"tone": WARN, "title": "注意点（恢复指数偏低）",
                    "text": "进入深度恢复的时间偏晚，建议晚餐不过晚、睡前放松，"
                            "避免过度刺激。"})
    elif recovery_index is not None:
        out.append({"tone": GOOD, "title": "恢复指数正常",
                    "text": "恢复指数 %s，夜间恢复节奏良好。" % fmt_number(recovery_index)})

    latency = _number(main.get("latency"))
    if latency is not None and latency > 30 * 60:
        out.append({"tone": WARN, "title": "入睡较慢",
                    "text": "入睡耗时 %s，睡前可尝试放松或呼吸练习。"
                            % fmt_duration(latency)})
    return out


def attention_points(report: dict) -> List[str]:
    """需要注意: up to three data-backed nudges, or a clean bill."""
    main = report.get("sleep_main") or {}
    activity = (report.get("scores") or {}).get("activity") or {}
    contributors = ((report.get("scores") or {}).get("readiness") or {}).get("contributors") or {}
    previous = (report.get("previous") or {}).get("metrics") or {}
    points: List[str] = []
    has_data = any(main.get(key) is not None for key in ("total_sleep_duration", "hrv")) \
        or any(activity.get(key) is not None for key in ("steps", "sedentary_time", "value"))
    if not has_data:
        return ["当天暂无数据，同步后再看提醒"]

    sedentary = _number(activity.get("sedentary_time"))
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        points.append("久坐时间偏长（%s）" % fmt_duration_short(sedentary))

    recovery_index = _number(contributors.get("recovery_index"))
    if recovery_index is not None and recovery_index < RECOVERY_INDEX_LOW:
        points.append("恢复指数偏低")

    duration = _number(main.get("total_sleep_duration"))
    if duration is not None and duration < SLEEP_ENOUGH:
        points.append("睡眠时长不足（%s）" % fmt_duration_short(duration))

    total = duration
    for key, label, floor in (("deep", "深睡", DEEP_SHARE_LOW), ("rem", "REM", REM_SHARE_LOW)):
        stage = _number(main.get(key))
        if stage is not None and total and stage / total < floor:
            points.append("%s占比可再提升" % label)

    hrv_delta = _delta(main.get("hrv"), previous.get("hrv"))
    if hrv_delta is not None and hrv_delta <= -5:
        points.append("HRV 较昨日下降 %s ms" % fmt_number(abs(hrv_delta)))

    stress_high = _number((report.get("stress") or {}).get("stress_high"))
    if stress_high is not None and stress_high >= 2 * HOUR:
        points.append("高压力时段较长（%s）" % fmt_duration_short(stress_high))

    return points[:3] or ["各项指标平稳，继续保持当前节奏"]


# ------------------------------------------------------------------ trends


def _movement(labels_up: List[str], labels_down: List[str]) -> str:
    """「A、B上升，C回落」 — the direction is stated per metric, because a
    falling heart rate and a rising HRV are both improvements."""
    parts = []
    if labels_up:
        parts.append("%s上升" % "、".join(labels_up))
    if labels_down:
        parts.append("%s回落" % "、".join(labels_down))
    return "，".join(parts)


def _trend_groups(metrics: List[dict]) -> Tuple[List[str], List[str]]:
    """(improving movement, worsening movement) as ready-made phrases."""
    good_up = [m["label"] for m in metrics
               if m.get("status") == "向好" and m.get("direction") == "up"]
    good_down = [m["label"] for m in metrics
                 if m.get("status") == "向好" and m.get("direction") == "down"]
    bad_up = [m["label"] for m in metrics
              if m.get("status") == "需留意" and m.get("direction") == "up"]
    bad_down = [m["label"] for m in metrics
                if m.get("status") == "需留意" and m.get("direction") == "down"]
    return _movement(good_up, good_down), _movement(bad_up, bad_down)


def trend_summary(report: dict) -> str:
    """趋势总结: one paragraph from the trailing window's metric statuses."""
    metrics = [m for m in (report.get("trend_metrics") or []) if m.get("current") is not None]
    if not metrics:
        return "近 7 天数据不足，同步后再看趋势。"
    good, bad = _trend_groups(metrics)
    if good and not bad:
        return "整体趋势向好：%s，恢复能力在提升，继续保持当前生活节奏。" % good
    if good and bad:
        return "整体趋势向好：%s；%s，建议留意。" % (good, bad)
    if bad:
        return "近期部分指标有波动：%s，建议优先保证睡眠与恢复。" % bad
    return "各项指标基本平稳，没有明显的单向趋势。"


# ----------------------------------------------------------------- actions


def actions(report: dict) -> List[dict]:
    """今天只做 3 件事, picked by priority from the data."""
    main = report.get("sleep_main") or {}
    activity = (report.get("scores") or {}).get("activity") or {}
    contributors = ((report.get("scores") or {}).get("readiness") or {}).get("contributors") or {}
    readiness = _score(report, "readiness")
    sedentary = _number(activity.get("sedentary_time"))
    duration = _number(main.get("total_sleep_duration"))
    recovery_index = _number(contributors.get("recovery_index"))
    stress_high = _number((report.get("stress") or {}).get("stress_high"))
    candidates: List[Tuple[int, dict]] = []

    if readiness is not None and readiness >= 85:
        candidates.append((0, {"title": "保持高质量训练",
                               "text": "抓住身体状态最佳的今天。"}))
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        candidates.append((1, {"title": "控制久坐",
                               "text": "每小时起身 3~5 分钟活动。"}))
    if (recovery_index is not None and recovery_index < RECOVERY_INDEX_LOW) \
            or (duration is not None and duration < SLEEP_ENOUGH):
        candidates.append((2, {"title": "睡前放松",
                               "text": "让身体更早进入深度恢复。"}))
    if stress_high is not None and stress_high >= 2 * HOUR:
        candidates.append((3, {"title": "安排放松练习",
                               "text": "用呼吸或冥想打断高压力时段。"}))
    if readiness is not None and readiness < 70:
        candidates.append((4, {"title": "降低强度",
                               "text": "今天以散步、拉伸等轻松活动为主。"}))
    chosen = [item for _priority, item in sorted(candidates, key=lambda pair: pair[0])][:3]
    fillers = [
        {"title": "保持规律作息", "text": "固定就寝与起床时间，有助于稳定昼夜节律。"},
        {"title": "多走动", "text": "用步行代替短途乘车，轻松补足活动量。"},
        {"title": "坚持记录", "text": "晨间打开 Oura App 同步，报告会更完整。"},
    ]
    for filler in fillers:
        if len(chosen) >= 3:
            break
        if filler not in chosen:
            chosen.append(filler)
    return chosen


def exercise_advice(report: dict) -> List[dict]:
    """Five exercise slots, each with a status tinted by the training light."""
    light = training_light(_score(report, "readiness"))["tone"]
    sedentary = _number(((report.get("scores") or {}).get("activity") or {})
                        .get("sedentary_time"))
    if light == "green":
        zone2 = ("推荐", GOOD, ["30~60 分钟", "中等强度有氧（心率区间 60~70%）"])
        strength = ("推荐", GOOD, ["RPE 6~8 / 10", "保留 2~3 次余力，追求质量"])
        hiit = ("可以尝试", WARN, ["身体状态良好", "可进行高强度训练或冲刺"])
    elif light == "yellow":
        zone2 = ("推荐", GOOD, ["30~60 分钟", "中等强度有氧（心率区间 60~70%）"])
        strength = ("可以尝试", WARN, ["降低重量", "保留 3~4 次余力"])
        hiit = ("暂缓", BAD, ["优先中低强度", "待状态回升再冲高强度"])
    elif light == "red":
        zone2 = ("暂缓", BAD, ["以散步为主", "避免让心率长时间升高"])
        strength = ("暂缓", BAD, ["以轻量或拉伸为主", "避免力竭"])
        hiit = ("暂缓", BAD, ["恢复不足", "今天不做高强度"])
    else:
        zone2 = strength = hiit = ("待定", NONE, ["同步后给出建议", "根据准备度判断"])
    return [
        {"name": "Zone 2 有氧", "status": zone2[0], "tone": zone2[1], "lines": zone2[2]},
        {"name": "力量训练", "status": strength[0], "tone": strength[1], "lines": strength[2]},
        {"name": "高强度间歇", "status": hiit[0], "tone": hiit[1], "lines": hiit[2]},
        {"name": "日常活动", "status": "多走动", "tone": GOOD,
         "lines": ["每小时起身活动 3~5 分钟",
                   "减少久坐影响" if (sedentary is not None and sedentary >= SEDENTARY_LONG)
                   else "保持活动节奏"]},
        {"name": "恢复活动", "status": "推荐", "tone": GOOD,
         "lines": ["拉伸 / 灵活性练习", "冥想放松，帮助更好恢复"]},
    ]


def quote(report: dict) -> dict:
    """今日一句话, chosen from the readiness band and last night's sleep."""
    readiness = _score(report, "readiness")
    duration = _number((report.get("sleep_main") or {}).get("total_sleep_duration"))
    if readiness is None:
        return {"zh": "了解身体，是长期进步的第一步。",
                "en": "Know your body; it is where progress starts."}
    if readiness >= 85:
        if duration is not None and duration >= 7 * HOUR + 30 * 60:
            return {"zh": "恢复得好的一天，也值得稳稳地过。",
                    "en": "Feel restored. Keep a steady rhythm."}
        return {"zh": "身体状态非常好，利用好今天的能量，但别忘了恢复才是长期进步的关键。",
                "en": "Use the energy — and keep recovery as the engine of progress."}
    if readiness >= 70:
        return {"zh": "状态平稳的一天，按自己的节奏前进，就是最好的策略。",
                "en": "A steady day. Steady is a strategy too."}
    return {"zh": "恢复不是退步，而是下一次进步的起点。",
            "en": "Recovery is not a step back; it is where the next step starts."}


def focus_next(report: dict) -> List[str]:
    """明日重点关注: the metrics most worth watching tomorrow."""
    main = report.get("sleep_main") or {}
    contributors = ((report.get("scores") or {}).get("readiness") or {}).get("contributors") or {}
    items: List[str] = []
    duration = _number(main.get("total_sleep_duration"))
    if duration is None or duration < SLEEP_ENOUGH:
        items.append("睡眠时长")
    if _number(contributors.get("recovery_index")) is None \
            or _number(contributors.get("recovery_index")) < RECOVERY_INDEX_LOW:
        items.append("恢复指数")
    sedentary = _number(((report.get("scores") or {}).get("activity") or {})
                        .get("sedentary_time"))
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        items.append("久坐时间")
    if not items:
        items = ["睡眠时长", "恢复指数"]
    return items[:2]


# ------------------------------------------------------------ period reports


# Direction that counts as an improvement, per summary key. ``None`` means the
# report states the movement but does not grade it — the same restraint the
# trend table applies to body temperature, SpO2 and breathing rate.
PERIOD_DIRECTIONS = {
    "sleep_score": "up", "readiness_score": "up", "activity_score": "up",
    "efficiency": "up", "hrv": "up",
    "resting_hr": "down", "avg_hr": "down",
    "breath": None, "temperature_deviation": None, "spo2_avg": None,
    "bdi": "down", "vascular_age": "down", "pulse_wave_velocity": "down",
    "steps_avg": "up", "sleep_duration_avg": "up", "active_time_avg": "up",
    "sedentary_avg": "down",
}

# A period mean that moved less than one standard deviation of that period's own
# days cannot be told apart from the week-to-week noise those days carry. Every
# period produces a handful of ±0.4σ wobbles; reporting them as 回落 is what
# made the old summary contradict the comparison table.
SIGNIFICANT_SIGMA = 1.0


def period_lead(report: dict) -> str:
    """Where the period stands, stated from absolute means (not from deltas)."""
    summaries = report.get("summaries") or {}

    def mean(key: str) -> Optional[float]:
        return _number((summaries.get(key) or {}).get("mean"))

    clauses: List[str] = []
    duration = mean("sleep_duration_avg")
    if duration is not None and duration < SLEEP_ENOUGH:
        clauses.append("睡眠日均 %s，低于 7 小时目标" % fmt_duration(duration))
    sedentary = mean("sedentary_avg")
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        clauses.append("久坐日均 %s，超过 8 小时" % fmt_duration(sedentary))
    readiness = mean("readiness_score")
    if readiness is not None and readiness < 75:
        clauses.append("准备度均值 %s，低于 75" % fmt_number(readiness))
    if not clauses:
        return "本期睡眠、久坐与准备度都在目标区间内。"
    return "%s。" % "；".join(clauses[:2])


def _sigma(delta: object, spread: object) -> Optional[float]:
    """How many of the period's own standard deviations a change is worth."""
    value, scale = _number(delta), _number(spread)
    if value is None or not scale:
        return None
    return abs(value) / scale


def delta_tone(key: str, delta: object, spread: object = None) -> str:
    """Grade one comparison delta.

    Neutral when the metric carries no favourable direction, and also when the
    movement sits inside the noise band — a -0.4 on a metric whose days swing by
    8 points is stated in the table but not dressed up as 回落. This is the one
    place the table and the paragraph both ask, so they cannot disagree.
    """
    direction = PERIOD_DIRECTIONS.get(key)
    value = _number(delta)
    if direction is None or value is None or not value:
        return NONE
    if spread is not None:
        sigma = _sigma(delta, spread)
        if sigma is not None and sigma < SIGNIFICANT_SIGMA:
            return NONE
    return GOOD if (value > 0) == (direction == "up") else WARN


def period_moves(report: dict, limit: int = 2) -> Tuple[List[dict], int]:
    """The comparison deltas worth a sentence, plus how many were left out.

    Reads ``comparison.deltas`` — the same dict the 环比 table prints — so the
    paragraph and the table can never state opposite directions again.
    """
    comparison = report.get("comparison") or {}
    deltas = comparison.get("deltas") or {}
    summaries = report.get("summaries") or {}
    moves: List[dict] = []
    for key, delta in deltas.items():
        tone = delta_tone(key, delta, (summaries.get(key) or {}).get("std"))
        if tone == NONE:
            continue
        moves.append({
            "key": key,
            "delta": delta,
            "sigma": round(_sigma(delta, (summaries.get(key) or {}).get("std")) or 0.0, 1),
            "tone": tone,
        })
    moves.sort(key=lambda move: (-move["sigma"], move["key"]))
    best = [move for move in moves if move["tone"] == GOOD][:limit]
    worst = [move for move in moves if move["tone"] == WARN][:limit]
    shown = best + worst
    return shown, len(deltas) - len(shown)


def period_summary(report: dict) -> dict:
    """本期总结: where it stands, what really moved, and what did not."""
    moves, hidden = period_moves(report)
    return {"lead": period_lead(report), "moves": moves, "hidden": hidden}


def period_actions(report: dict) -> List[dict]:
    """下期建议: up to three nudges from period averages."""
    summaries = report.get("summaries") or {}
    mean = lambda key: (summaries.get(key) or {}).get("mean")  # noqa: E731
    candidates: List[Tuple[int, dict]] = []

    sedentary = _number(mean("sedentary_avg"))
    if sedentary is not None and sedentary >= SEDENTARY_LONG:
        candidates.append((0, {"title": "减少久坐",
                               "text": "每坐满 1 小时起身活动 3~5 分钟。"}))
    duration = _number(mean("sleep_duration_avg"))
    if duration is not None and duration < SLEEP_ENOUGH:
        candidates.append((1, {"title": "保证睡眠时长",
                               "text": "把就寝时间固定下来，优先补足时长。"}))
    workouts = ((report.get("events_summary") or {}).get("workout") or {}).get("count") or 0
    if workouts == 0:
        candidates.append((2, {"title": "安排规律运动",
                               "text": "本期没有记录到锻炼，可从每周 2~3 次力量或有氧开始。"}))
    stressful = ((report.get("stress_summary") or {}).get("summaries") or {}).get("stressful") or 0
    if stressful:
        candidates.append((3, {"title": "安排放松练习",
                               "text": "本期有 %d 天压力总结为「压力偏高」，可加入冥想或呼吸练习。"
                                       % stressful}))
    readiness = _number(mean("readiness_score"))
    if readiness is not None and readiness < 75:
        candidates.append((4, {"title": "优先恢复",
                               "text": "在准备度回到 75 以上之前，不要加大训练量。"}))
    chosen = [item for _priority, item in sorted(candidates, key=lambda pair: pair[0])][:3]
    fillers = [
        {"title": "保持规律作息", "text": "固定就寝与起床时间，有助于稳定昼夜节律。"},
        {"title": "坚持记录", "text": "晨间打开 Oura App 同步，报告会更完整。"},
        {"title": "多走动", "text": "用步行代替短途乘车，轻松补足活动量。"},
    ]
    for filler in fillers:
        if len(chosen) >= 3:
            break
        chosen.append(filler)
    return chosen


def period_quote(report: dict) -> dict:
    readiness = _number(((report.get("summaries") or {}).get("readiness_score") or {})
                        .get("mean"))
    if readiness is None:
        return {"zh": "了解身体，是长期进步的第一步。",
                "en": "Know your body; it is where progress starts."}
    if readiness >= 85:
        return {"zh": "长期主义，是对身体最好的投资。",
                "en": "Long-term thinking is the best investment in your body."}
    if readiness >= 70:
        return {"zh": "一周的平稳，胜过一天的爆发。",
                "en": "A steady week beats a single strong day."}
    return {"zh": "把恢复排进计划，而不是等累了才休息。",
            "en": "Schedule recovery before fatigue does it for you."}


def trend_cells(metric: dict) -> Dict[str, str]:
    """Display strings for one row of the 7-day trend table."""
    if metric.get("current") is None:
        return {"change": "—", "vs_avg": "—"}
    change = metric.get("change")
    if change is None:
        change_text = "—"
    else:
        arrow = "↑" if change > 0 else ("↓" if change < 0 else "→")
        unit = metric.get("unit") or ""
        change_text = ("%s %s %s" % (arrow, fmt_number(abs(change), metric.get("digits") or 0), unit)
                       if unit else "%s %s" % (arrow, fmt_number(abs(change), metric.get("digits") or 0)))
    if metric.get("band"):
        return {"change": change_text, "vs_avg": metric["band"]}
    if metric.get("vs_avg_pct") is None:
        return {"change": change_text, "vs_avg": "—"}
    pct = metric["vs_avg_pct"]
    # +8% rather than +8.0%; keep a decimal only when it carries information.
    digits = 0 if abs(pct - round(pct)) < 0.05 else 1
    return {"change": change_text, "vs_avg": "%s%%" % fmt_signed(pct, digits)}
