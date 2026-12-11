"""Aggregation: turn cached documents into the Report shape the renderer eats.

Pure functions, no IO. Every number a report prints is computed here, so the
sleep-type filter and the unit discipline live in one place.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

# Sleep types that must never reach a statistic:
#   deleted = the user removed this sleep in the app
#   rest    = falsely detected, rejected by the user
IGNORED_SLEEP_TYPES = ("deleted", "rest")
MAIN_SLEEP_TYPE = "long_sleep"
NAP_SLEEP_TYPES = ("sleep", "late_nap")
# Oura sometimes labels a few seconds of stillness as a 「sleep」 segment (a
# 60-second document is not a nap). Anything shorter than this is neither
# listed nor used as the fallback main sleep of a day without a long sleep.
MIN_NAP_SECONDS = 5 * 60

# The daily report carries a trailing window so it can draw sparklines and
# compare today with its own recent average (the reference dashboard's
# 「近 7 天趋势」block).
TREND_DAYS = 7

# trend table columns: key -> (label, unit, favourable direction, decimals).
# ``None`` means neither direction is good or bad (temperature deviation).
TREND_METRICS = (
    ("readiness", "准备度", "", "up", 0),
    ("sleep", "睡眠", "", "up", 0),
    ("hrv", "心率变异性（HRV）", "ms", "up", 0),
    ("lowest_hr", "最低心率", "bpm", "down", 0),
    ("avg_hr", "平均夜间心率", "bpm", "down", 1),
    ("temperature_deviation", "体温偏差", "℃", None, 2),
    # SpO2 moves by tenths of a percent from night to night; that is noise, not
    # a direction worth flagging (the reference dashboard shows it as 稳定 too).
    ("spo2", "血氧饱和度", "%", None, 1),
)

# Oura flags a skin-temperature deviation from +/-0.5 °C upwards in the app;
# the report uses the same line to separate 「正常范围」 from 「偏离基线」.
TEMPERATURE_NORMAL_BAND = 0.5

# domain key -> label used in Report["missing_domains"]
DAILY_DOMAINS = {
    "daily_sleep": "sleep",
    "daily_readiness": "readiness",
    "daily_activity": "activity",
    "daily_spo2": "spo2",
    "daily_stress": "stress",
    "daily_resilience": "resilience",
    "daily_cardiovascular_age": "cardio_age",
    "vO2_max": "vo2max",
    "sleep_time": "sleep_time",
    "sleep": "sleep_detail",
}


def _docs(docs: Dict[str, List[dict]], key: str) -> List[dict]:
    return list(docs.get(key) or [])


def _one(docs: Dict[str, List[dict]], key: str, day: date) -> Optional[dict]:
    for doc in _docs(docs, key):
        if doc.get("day") == str(day):
            return doc
    return None


def _local_tz():
    return datetime.now().astimezone().tzinfo


def _parse_iso(text: object) -> Optional[datetime]:
    """Parse an API timestamp defensively across Python versions.

    Python 3.9's ``fromisoformat`` only accepts 3 or 6 fractional digits and
    rejects ``Z``; 3.11+ accepts any count. Normalise instead of requiring a
    recent interpreter.
    """
    if not text:
        return None
    raw = str(text).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        pass
    # Normalise the fractional part to 6 digits and retry once.
    import re

    match = re.match(r"^(.*?\.)(\d+)(.*)$", raw)
    if not match:
        return None
    head, digits, tail = match.groups()
    padded = (digits + "000000")[:6]
    try:
        return datetime.fromisoformat(head + padded + tail)
    except ValueError:
        return None


def local_day_of(timestamp: str) -> Optional[date]:
    """Convert an API UTC timestamp to a date in the machine's local timezone."""
    moment = _parse_iso(timestamp)
    if moment is None:
        return None
    return moment.astimezone(_local_tz()).date()


def _is_real_nap(doc: dict) -> bool:
    return (doc.get("type") in NAP_SLEEP_TYPES
            and (doc.get("total_sleep_duration") or 0) >= MIN_NAP_SECONDS)


def filter_sleep_docs(docs: List[dict]) -> Tuple[Optional[dict], List[dict]]:
    """Split sleep documents into (main sleep, naps).

    ``deleted`` and ``rest`` never enter either bucket. Naps are shown for
    information only: Oura already counts them in the daily score, so merging
    them into the main duration would double-count. A nap shorter than
    ``MIN_NAP_SECONDS`` is dropped on both counts: it is not listed, and a day
    whose only 「sleep」 was a few seconds of stillness has no main sleep.
    """
    usable = [d for d in docs if d.get("type") not in IGNORED_SLEEP_TYPES]
    main = next((d for d in usable if d.get("type") == MAIN_SLEEP_TYPE), None)
    naps = [d for d in usable if _is_real_nap(d)]
    if main is None and naps:
        # No long_sleep today: fall back to the longest real nap so a day
        # whose only sleep was a confirmed nap still shows something.
        naps = sorted(naps, key=lambda d: d.get("total_sleep_duration") or 0,
                      reverse=True)
        main, naps = naps[0], naps[1:]
    else:
        naps = [d for d in naps if d is not main]
    return main, naps


def _sleep_main(main: Optional[dict]) -> Optional[dict]:
    if not main:
        return None
    return {
        "total_sleep_duration": main.get("total_sleep_duration"),
        "time_in_bed": main.get("time_in_bed"),
        "efficiency": main.get("efficiency"),
        "deep": main.get("deep_sleep_duration"),
        "light": main.get("light_sleep_duration"),
        "rem": main.get("rem_sleep_duration"),
        "awake": main.get("awake_time"),
        "latency": main.get("latency"),
        "hrv": main.get("average_hrv"),
        "avg_hr": main.get("average_heart_rate"),
        "lowest_hr": main.get("lowest_heart_rate"),
        "breath": main.get("average_breath"),
        "bedtime_start": main.get("bedtime_start"),
        "bedtime_end": main.get("bedtime_end"),
        "phases": main.get("sleep_phase_5_min") or "",
    }


def _naps(naps: List[dict]) -> List[dict]:
    return [{"type": n.get("type"), "duration": n.get("total_sleep_duration") or 0}
            for n in naps]


def _scores(docs: Dict[str, List[dict]], day: date) -> dict:
    ds = _one(docs, "daily_sleep", day)
    dr = _one(docs, "daily_readiness", day)
    da = _one(docs, "daily_activity", day)
    return {
        "sleep": {
            "value": ds.get("score") if ds else None,
            "contributors": dict(ds.get("contributors") or {}) if ds else {},
        },
        "readiness": {
            "value": dr.get("score") if dr else None,
            "contributors": dict(dr.get("contributors") or {}) if dr else {},
            "temperature_deviation": dr.get("temperature_deviation") if dr else None,
            "temperature_trend_deviation": dr.get("temperature_trend_deviation") if dr else None,
        },
        "activity": {
            "value": da.get("score") if da else None,
            "steps": da.get("steps") if da else None,
            "active_calories": da.get("active_calories") if da else None,
            "contributors": dict(da.get("contributors") or {}) if da else {},
            # The dashboard shows the activity load in full: calories, the
            # time bands and sedentary time all come straight from the same
            # daily_activity document.
            "total_calories": da.get("total_calories") if da else None,
            "target_calories": da.get("target_calories") if da else None,
            "target_meters": da.get("target_meters") if da else None,
            "equivalent_walking_distance": da.get("equivalent_walking_distance") if da else None,
            "high_activity_time": da.get("high_activity_time") if da else None,
            "medium_activity_time": da.get("medium_activity_time") if da else None,
            "low_activity_time": da.get("low_activity_time") if da else None,
            "sedentary_time": da.get("sedentary_time") if da else None,
            "inactivity_alerts": da.get("inactivity_alerts") if da else None,
            "active_time": _active_time(da) if da else None,
        },
    }


# Seconds spent in the medium + high bands: the dashboard's 「中高强度活动」.
ACTIVE_TIME_FIELDS = ("medium_activity_time", "high_activity_time")


def _active_time(activity: Optional[dict]):
    """Medium + high activity time in seconds, None when neither band exists."""
    if not activity:
        return None
    bands = [activity.get(field) for field in ACTIVE_TIME_FIELDS]
    if all(band is None for band in bands):
        return None
    return int(sum(band or 0 for band in bands))


def _day_snapshot(docs: Dict[str, List[dict]], day: date) -> dict:
    """One metric row for one day, read straight from the documents.

    Shared by the daily report's trailing window and by the period report's
    per-day table, so both draw from one definition of 「a day」.
    """
    scores = _scores(docs, day)
    readiness = scores["readiness"]
    activity = scores["activity"]
    main, _naps = filter_sleep_docs(
        [d for d in _docs(docs, "sleep") if d.get("day") == str(day)])
    sleep = _sleep_main(main) if main else {}
    _sp = _one(docs, "daily_spo2", day)
    _st = _one(docs, "daily_stress", day)
    _cv = _one(docs, "daily_cardiovascular_age", day)
    return {
        "day": str(day),
        "bdi": _sp.get("breathing_disturbance_index") if _sp else None,
        "sleep": scores["sleep"]["value"],
        "readiness": readiness["value"],
        "activity": activity["value"],
        "sleep_duration": sleep.get("total_sleep_duration"),
        "time_in_bed": sleep.get("time_in_bed"),
        "deep": sleep.get("deep"),
        "light": sleep.get("light"),
        "rem": sleep.get("rem"),
        "awake": sleep.get("awake"),
        "efficiency": sleep.get("efficiency"),
        "latency": sleep.get("latency"),
        "steps": activity.get("steps"),
        "active_calories": activity.get("active_calories"),
        "total_calories": activity.get("total_calories"),
        "sedentary_time": activity.get("sedentary_time"),
        "active_time": _active_time(activity),
        "lowest_hr": sleep.get("lowest_hr"),
        "avg_hr": sleep.get("avg_hr"),
        "hrv": sleep.get("hrv"),
        "breath": sleep.get("breath"),
        "spo2": (_sp.get("spo2_percentage") or {}).get("average") if _sp else None,
        "temperature_deviation": readiness.get("temperature_deviation"),
        "stress_high": _st.get("stress_high") if _st else None,
        "recovery_high": _st.get("recovery_high") if _st else None,
        "stress_summary": _st.get("day_summary") if _st else None,
        "bedtime_start": sleep.get("bedtime_start"),
        "bedtime_end": sleep.get("bedtime_end"),
        "vascular_age": _cv.get("vascular_age") if _cv else None,
        "pulse_wave_velocity": _cv.get("pulse_wave_velocity") if _cv else None,
    }


def _trend_metrics(rows: List[dict], require_latest: bool = False) -> List[dict]:
    """Per-metric summary of a trailing window (oldest day first).

    ``change`` is the latest value minus the most recent earlier value, so a
    gap day never produces a fake jump against an empty cell. ``vs_avg_pct``
    is the latest value against the window mean; temperature deviation has no
    meaningful percentage (the mean sits around zero), so it gets a band
    verdict instead.

    ``require_latest`` (the daily report) refuses to speak for a day that has
    no value: today's missing SpO2 must not be described by yesterday's.
    Period reports allow the latest available day to stand in.
    """
    out = []
    for key, label, unit, favourable, digits in TREND_METRICS:
        values = [row.get(key) for row in rows]
        present = [v for v in values if v is not None]
        # The latest available value stands for the window's right edge: a
        # period that ends on days without data still gets a verdict.
        current = present[-1] if present else None
        earlier = present[:-1]
        previous = earlier[-1] if earlier else None
        avg = statistics.fmean(present) if present else None
        change = current - previous if (current is not None and previous is not None) else None
        vs_avg = current - avg if (current is not None and avg is not None) else None
        pct = None
        band = None
        if unit == "℃":
            if current is not None:
                band = "正常范围" if abs(current) < TEMPERATURE_NORMAL_BAND else "偏离基线"
        elif vs_avg is not None and avg:
            pct = round(vs_avg / avg * 100.0, 1)
        if require_latest and (values and values[-1] is None):
            current = change = vs_avg = pct = band = None
        if change is None:
            direction = None
        else:
            direction = "up" if change > 0 else ("down" if change < 0 else "flat")
        if current is None:
            status = "无数据"
        elif direction is None or direction == "flat" or favourable is None:
            status = "稳定"
        else:
            status = "向好" if direction == favourable else "需留意"
        out.append({
            "key": key, "label": label, "unit": unit, "digits": digits,
            "values": values,
            "current": current,
            "avg": round(avg, 2) if avg is not None else None,
            "change": round(change, digits) if change is not None else None,
            "direction": direction,
            "vs_avg_pct": pct,
            "band": band,
            "status": status,
        })
    return out


def _previous_day(docs: Dict[str, List[dict]], day: date) -> dict:
    """Yesterday's headline scores and physio metrics, for day-over-day deltas."""
    previous_day = day - timedelta(days=1)
    snapshot = _day_snapshot(docs, previous_day)
    metrics = {key: snapshot.get(key) for key in (
        "sleep_duration", "lowest_hr", "avg_hr", "hrv", "breath",
        "temperature_deviation", "spo2", "steps", "sedentary_time", "bdi",
        "vascular_age", "pulse_wave_velocity")}
    return {
        "date": str(previous_day),
        "scores": {"sleep": snapshot["sleep"], "readiness": snapshot["readiness"],
                   "activity": snapshot["activity"]},
        "metrics": metrics,
    }


def _rest_mode(docs: Dict[str, List[dict]], day: date) -> List[dict]:
    hits = []
    for doc in _docs(docs, "rest_mode_period"):
        start = doc.get("start_day")
        end = doc.get("end_day") or start
        if not start:
            continue
        try:
            if date.fromisoformat(start) <= day <= date.fromisoformat(end):
                hits.append(doc)
        except ValueError:
            continue
    return hits


def _timeseries(docs: Dict[str, List[dict]], key: str, day: date,
                value_field: str) -> List[Tuple[str, float]]:
    rows = []
    for doc in _docs(docs, key):
        if local_day_of(doc.get("timestamp")) != day:
            continue
        value = doc.get(value_field)
        if value is None:
            continue
        rows.append((str(doc.get("timestamp")), float(value)))
    # Cache merging can append out-of-order rows when a window is backfilled;
    # an unsorted series draws a zig-zag line.
    rows.sort(key=lambda pair: pair[0])
    return rows


def _heartrate_block(rows: List[Tuple[str, float]]) -> dict:
    if not rows:
        return {"min": [], "avg": [], "max": [], "curve": []}
    values = [v for _ts, v in rows]
    curve = []
    for stamp, value in rows:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        curve.append((moment.astimezone(_local_tz()).strftime("%H:%M"), value))
    return {
        "min": [min(values)],
        "avg": [round(statistics.fmean(values), 1)],
        "max": [max(values)],
        "curve": curve,
    }


def _battery_block(rows: List[Tuple[str, float]]) -> dict:
    values = [v for _ts, v in rows]
    return {"level": values, "lowest": min(values) if values else None}


def _enhanced_tags(docs: Dict[str, List[dict]], day: date) -> List[dict]:
    """Enhanced tags span start_day..end_day, so they are not day-keyed."""
    hits = []
    for doc in _docs(docs, "enhanced_tag"):
        start = doc.get("start_day")
        if not start:
            continue
        end = doc.get("end_day") or start
        try:
            if date.fromisoformat(start) <= day <= date.fromisoformat(end):
                hits.append(doc)
        except ValueError:
            continue
    return hits


def _duration_between(start: object, end: object):
    a = _parse_iso(start)
    b = _parse_iso(end)
    if a is None or b is None:
        return None
    return (b - a).total_seconds()


def _events_summary(daily_reports: List[dict]) -> dict:
    """Period view of the event families: counts, totals, distributions."""
    workouts = [w for r in daily_reports for w in r["events"]["workout"]]
    sessions = [s for r in daily_reports for s in r["events"]["session"]]
    tags = [t for r in daily_reports for t in r["events"]["tag"]]
    enhanced = [t for r in daily_reports for t in r["events"]["enhanced_tag"]]

    intensities: Dict[str, int] = {}
    for workout in workouts:
        key = str(workout.get("intensity") or "unknown")
        intensities[key] = intensities.get(key, 0) + 1

    tag_counts: Dict[str, int] = {}
    for tag in tags:
        key = str(tag.get("text") or "")
        tag_counts[key] = tag_counts.get(key, 0) + 1
    top = sorted(tag_counts.items(), key=lambda pair: pair[1], reverse=True)[:5]

    return {
        "workout": {
            "count": len(workouts),
            "total_duration": int(sum(_duration_between(w.get("start_datetime"),
                                                        w.get("end_datetime")) or 0
                                      for w in workouts)),
            "total_calories": int(sum(w.get("calories") or 0 for w in workouts)),
            "intensities": intensities,
        },
        "session": {
            "count": len(sessions),
            "total_duration": int(sum(_duration_between(s.get("start_datetime"),
                                                        s.get("end_datetime")) or 0
                                      for s in sessions)),
        },
        "tag": {"count": len(tags), "top": [{"text": k, "n": v} for k, v in top]},
        "enhanced_tag": {"count": len(enhanced)},
    }


def _context(docs: Dict[str, List[dict]]) -> Optional[dict]:
    """Report header context. email and biological_sex are excluded as PII."""
    info = _docs(docs, "personal_info")
    if not info:
        return None
    source = info[0]
    context = {}
    for field in ("age", "height", "weight"):
        if source.get(field) is not None:
            context[field] = source[field]
    return context or None


def _device(docs: Dict[str, List[dict]]) -> Optional[dict]:
    rings = _docs(docs, "ring_configuration")
    if not rings:
        return None
    ring = rings[0]
    return {k: ring.get(k) for k in ("design", "color", "hardware_type", "size", "firmware_version")
            if ring.get(k) is not None}


def build_daily(docs: Dict[str, List[dict]], day: date, context: bool = True) -> dict:
    """Aggregate one calendar day into a Report.

    ``context`` adds the trailing ``TREND_DAYS`` window and yesterday's
    snapshot. Period reports turn it off: they build one Report per day and
    already carry the whole window themselves.
    """
    day_docs = {k: [d for d in v if d.get("day") == str(day)]
                for k, v in docs.items()}
    day_enhanced_tags = _enhanced_tags(docs, day)

    has_heartrate = bool(_timeseries(docs, "heartrate", day, "bpm"))
    has_battery = bool(_timeseries(docs, "ring_battery_level", day, "level"))
    has_any = any(day_docs.get(k) for k in
                  ("daily_sleep", "daily_readiness", "daily_activity", "sleep",
                   "daily_spo2", "daily_stress", "workout", "session", "tag")) \
        or has_heartrate or has_battery or bool(day_enhanced_tags)
    if not has_any:
        _empty = {
            "period": "daily", "start": str(day), "end": str(day),
            "is_partial": False, "elapsed_days": 1,
            "scores": {"sleep": {"value": None, "contributors": {}},
                       "readiness": {"value": None, "contributors": {},
                                     "temperature_deviation": None},
                       "activity": {"value": None, "steps": None,
                                    "active_calories": None, "contributors": {}}},
            "sleep_main": None, "naps": [],
            "spo2": None, "stress": None, "resilience": None,
            "cardio_age": None, "vo2max": None, "sleep_time": None,
            "rest_mode": [],
            "events": {"workout": [], "session": [], "tag": [],
                       "enhanced_tag": day_enhanced_tags},
            "timeseries": {"heartrate": {"min": [], "avg": [], "max": [], "curve": []},
                           "battery": {"level": [], "lowest": None}},
            "previous": None, "trend": [], "trend_metrics": [],
            "missing_days": [str(day)], "missing_domains": [],
            "context": _context(docs), "device": _device(docs),
        }
        if context:
            _empty["previous"] = _previous_day(docs, day)
            _empty["trend"] = _trend_window(docs, day)
            _empty["trend_metrics"] = _trend_metrics(_empty["trend"], require_latest=True)
        return _empty

    _sp = _one(docs, "daily_spo2", day)
    _st = _one(docs, "daily_stress", day)
    _rs = _one(docs, "daily_resilience", day)
    _cv = _one(docs, "daily_cardiovascular_age", day)
    _vo = _one(docs, "vO2_max", day)
    _slt = _one(docs, "sleep_time", day)

    main, naps = filter_sleep_docs(day_docs.get("sleep") or [])

    missing_domains = []
    for key, label in DAILY_DOMAINS.items():
        if not day_docs.get(key):
            missing_domains.append(label)

    report = {
        "period": "daily",
        "start": str(day),
        "end": str(day),
        "is_partial": False,
        "elapsed_days": 1,
        "scores": _scores(docs, day),
        "sleep_main": _sleep_main(main),
        "naps": _naps(naps),
        "spo2": {"average": (_sp.get("spo2_percentage") or {}).get("average"),
                 "bdi": _sp.get("breathing_disturbance_index")} if _sp else None,
        "stress": {"stress_high": _st.get("stress_high"),
                   "recovery_high": _st.get("recovery_high"),
                   "stress_avg": _st.get("stress_avg"),
                   "recovery_avg": _st.get("recovery_avg"),
                   "day_summary": _st.get("day_summary")} if _st else None,
        "resilience": {"level": _rs.get("level"),
                       "contributors": _rs.get("contributors") or {}} if _rs else None,
        "cardio_age": {"vascular_age": _cv.get("vascular_age"),
                       "pulse_wave_velocity": _cv.get("pulse_wave_velocity")} if _cv else None,
        "vo2max": {"vo2_max": _vo.get("vo2_max")} if _vo else None,
        "sleep_time": {"status": _slt.get("status"),
                       "recommendation": _slt.get("recommendation"),
                       "optimal_bedtime": _slt.get("optimal_bedtime")} if _slt else None,
        "rest_mode": _rest_mode(docs, day),
        "events": {
            "workout": day_docs.get("workout") or [],
            "session": day_docs.get("session") or [],
            "tag": day_docs.get("tag") or [],
            "enhanced_tag": day_enhanced_tags,
        },
        "timeseries": {
            "heartrate": _heartrate_block(_timeseries(docs, "heartrate", day, "bpm")),
            "battery": _battery_block(
                _timeseries(docs, "ring_battery_level", day, "level")),
        },
        "previous": None, "trend": [], "trend_metrics": [],
        "missing_days": [],
        "missing_domains": missing_domains,
        "context": _context(docs),
        "device": _device(docs),
    }
    if context:
        report["previous"] = _previous_day(docs, day)
        report["trend"] = _trend_window(docs, day)
        report["trend_metrics"] = _trend_metrics(report["trend"], require_latest=True)
    return report


def _trend_window(docs: Dict[str, List[dict]], day: date) -> List[dict]:
    """The ``TREND_DAYS`` days ending on ``day`` (inclusive), oldest first."""
    start = day - timedelta(days=TREND_DAYS - 1)
    return [_day_snapshot(docs, start + timedelta(days=i)) for i in range(TREND_DAYS)]

# ------------------------------------------------------------ period reports

import calendar  # noqa: E402 - kept next to its only user

SUMMARY_FIELDS = {
    "sleep_score": ("scores", "sleep", "value"),
    "readiness_score": ("scores", "readiness", "value"),
    "activity_score": ("scores", "activity", "value"),
    "efficiency": ("sleep_main", "efficiency"),
    "hrv": ("sleep_main", "hrv"),
    "resting_hr": ("sleep_main", "lowest_hr"),
    "avg_hr": ("sleep_main", "avg_hr"),
    "breath": ("sleep_main", "breath"),
    "temperature_deviation": ("scores", "readiness", "temperature_deviation"),
    "spo2_avg": ("spo2", "average"),
    # The period report has no 扩展指标 card, so the three metrics that card
    # shows for a single day are summarised here and printed in the period's
    # key-metrics table.
    "bdi": ("spo2", "bdi"),
    "vascular_age": ("cardio_age", "vascular_age"),
    "pulse_wave_velocity": ("cardio_age", "pulse_wave_velocity"),
    # Steps are a count, not a score: averaging them is the meaningful period view.
    "steps_avg": ("scores", "activity", "steps"),
    "sleep_duration_avg": ("sleep_main", "total_sleep_duration"),
    "active_time_avg": ("scores", "activity", "active_time"),
    "sedentary_avg": ("scores", "activity", "sedentary_time"),
}

# Chinese labels for the summary table: the report is Chinese, and the internal
# snake_case names are an implementation detail.
SUMMARY_LABELS = {
    "sleep_score": "睡眠分数",
    "readiness_score": "准备度",
    "activity_score": "活动分数",
    "efficiency": "睡眠效率",
    "hrv": "平均 HRV",
    "resting_hr": "最低心率",
    "avg_hr": "平均夜间心率",
    "breath": "平均呼吸率",
    "temperature_deviation": "体温偏差",
    "spo2_avg": "血氧饱和度",
    "bdi": "呼吸紊乱指数",
    "vascular_age": "心血管年龄",
    "pulse_wave_velocity": "脉搏波速度",
    "steps_avg": "日均步数",
    "sleep_duration_avg": "平均睡眠时长",
    "active_time_avg": "中高强度活动（日均）",
    "sedentary_avg": "久坐时间（日均）",
}


def week_bounds(anchor: date) -> Tuple[date, date]:
    """ISO week: Monday through Sunday."""
    start = anchor - timedelta(days=anchor.weekday())
    return start, start + timedelta(days=6)


def month_bounds(anchor: date) -> Tuple[date, date]:
    last = calendar.monthrange(anchor.year, anchor.month)[1]
    return date(anchor.year, anchor.month, 1), date(anchor.year, anchor.month, last)


def _metric_value(report: dict, path: Tuple[str, ...]):
    node = report
    for step in path:
        if not isinstance(node, dict):
            return None
        node = node.get(step)
    return node


def _summarize(values: List[float]) -> dict:
    if not values:
        return {"mean": None, "min": None, "max": None, "std": None, "n": 0}
    return {
        "mean": round(statistics.fmean(values), 2),
        "min": min(values),
        "max": max(values),
        # Population standard deviation: the period's days are the whole
        # population under discussion, not a sample of it.
        "std": round(statistics.pstdev(values), 2),
        "n": len(values),
    }


def build_period(docs: Dict[str, List[dict]], start: date, end: date,
                 prev_docs: Optional[Dict[str, List[dict]]] = None,
                 today: Optional[date] = None) -> dict:
    """Aggregate a date range into a weekly/monthly Report."""
    today = today or date.today()
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    daily_reports = [build_daily(docs, d, context=False) for d in days]

    # One definition of 「a day」 for the per-day table and the daily report's
    # trailing window: the snapshot comes straight from the documents.
    trend = []
    for r in daily_reports:
        row = _day_snapshot(docs, date.fromisoformat(r["start"]))
        row["missing"] = bool(r.get("missing_days"))
        trend.append(row)
    sleep_totals = [{"day": r["start"],
                     "total_sleep_duration": (r["sleep_main"] or {}).get("total_sleep_duration")}
                    for r in daily_reports]

    summaries = {}
    for name, path in SUMMARY_FIELDS.items():
        values = [_metric_value(r, path) for r in daily_reports]
        summaries[name] = _summarize([v for v in values if v is not None])

    # Stage totals feed the period donut; only days with a main sleep count.
    stage_totals = {"deep": 0, "light": 0, "rem": 0, "awake": 0, "days": 0}
    for r in daily_reports:
        main = r.get("sleep_main") or {}
        if not main:
            continue
        stage_totals["days"] += 1
        for key in ("deep", "light", "rem", "awake"):
            stage_totals[key] += int(main.get(key) or 0)

    steps_values = [r["steps"] for r in trend if r.get("steps") is not None]
    calorie_values = [r["active_calories"] for r in trend
                      if r.get("active_calories") is not None]
    period_totals = {
        "steps": int(sum(steps_values)) if steps_values else None,
        "active_calories": int(sum(calorie_values)) if calorie_values else None,
        "step_days": len(steps_values),
    }

    stress_counts: Dict[str, int] = {}
    for r in trend:
        if r.get("stress_summary"):
            key = str(r.get("stress_summary"))
            stress_counts[key] = stress_counts.get(key, 0) + 1
    stress_high = [r["stress_high"] for r in trend if r.get("stress_high") is not None]
    recovery_high = [r["recovery_high"] for r in trend if r.get("recovery_high") is not None]
    stress_summary = {
        "days": sum(stress_counts.values()),
        "summaries": stress_counts,
        "stress_high_avg": round(statistics.fmean(stress_high)) if stress_high else None,
        "recovery_high_avg": round(statistics.fmean(recovery_high)) if recovery_high else None,
    }

    scored = [(r["start"], r["scores"]["sleep"]["value"]) for r in daily_reports
              if r["scores"]["sleep"]["value"] is not None]
    best = max(scored, key=lambda pair: pair[1]) if scored else None
    worst = min(scored, key=lambda pair: pair[1]) if len(scored) > 1 else None

    elapsed = (min(today, end) - start).days + 1
    elapsed = max(1, min(elapsed, len(days)))
    is_partial = today < end

    comparison = None
    if prev_docs is not None:
        prev_end = start - timedelta(days=1)
        # Align to the START of the previous period, not its tail: comparing
        # Mon-Wed against last Fri-Sun would mix weekdays with weekends and
        # make every mid-week report look like a decline.
        if (end - start).days == 6:
            prev_start = start - timedelta(days=7)
        else:
            prev_start = month_bounds(prev_end)[0]
        prev_span = (prev_end - prev_start).days + 1
        prev_days = [prev_start + timedelta(days=i)
                     for i in range(min(elapsed, prev_span))]
        prev_reports = [build_daily(prev_docs, d) for d in prev_days]
        deltas = {}
        prevs = {}
        for name, path in SUMMARY_FIELDS.items():
            prev_values = [_metric_value(r, path) for r in prev_reports]
            prev_values = [v for v in prev_values if v is not None]
            if not prev_values:
                continue
            previous_mean = statistics.fmean(prev_values)
            # The comparison table prints 上期 next to 本期, so it has to print
            # the very number the delta was computed from: re-deriving it from a
            # rounded delta would drift by a cent in the last digit.
            prevs[name] = round(previous_mean, 2)
            current = summaries[name]["mean"]
            if current is not None:
                deltas[name] = round(current - previous_mean, 2)
        if is_partial:
            note = ("本期截至 %s（%d 天），与上期同天数对比" % (min(today, end), elapsed))
        else:
            note = "完整周期，与上一周期同口径对比"
        compared_end = prev_days[-1] if prev_days else prev_start
        comparison = {"prev_start": str(prev_start), "prev_end": str(compared_end),
                      "prev_days": len(prev_days), "deltas": deltas, "prevs": prevs,
                      "note": note}

    # Days that have not happened yet are not "missing": reporting tomorrow as
    # missing reads as data loss to anyone looking at a mid-week report.
    horizon = min(today, end)
    missing_days = [r["start"] for r in daily_reports
                    if r["missing_days"] and date.fromisoformat(r["start"]) <= horizon]
    pending_days = [r["start"] for r in daily_reports
                    if date.fromisoformat(r["start"]) > horizon]

    augmented = dict(daily_reports[0]) if daily_reports else {}
    # Score cards must describe the period, not its first day: a weekly report
    # whose Monday has no sleep score would otherwise show an empty card.
    base_scores = dict(augmented.get("scores") or {})
    for key, field in (("sleep", "sleep_score"), ("readiness", "readiness_score"),
                       ("activity", "activity_score")):
        block = dict(base_scores.get(key) or {})
        block["value"] = summaries[field]["mean"]
        base_scores[key] = block
    augmented["scores"] = base_scores
    # Everything below is a period aggregate. The day-0 fields that only make
    # sense for a single day (sleep_main, spo2, stress, events, previous,
    # trend_metrics, missing_domains) are cleared so no renderer can mistake
    # Monday's night for the week's.
    for key in ("sleep_main", "spo2", "stress", "resilience", "cardio_age", "vo2max",
                "sleep_time", "previous"):
        augmented[key] = None
    augmented["naps"] = []
    augmented["events"] = {"workout": [], "session": [], "tag": [], "enhanced_tag": []}
    augmented["missing_domains"] = []
    augmented.update({
        "period": "weekly" if (end - start).days == 6 else "monthly",
        "start": str(start),
        "end": str(end),
        "is_partial": is_partial,
        "elapsed_days": elapsed,
        "trend": trend,
        # Same metric summary as the daily report, over the period's own days.
        "trend_metrics": _trend_metrics(trend),
        "sleep_totals": sleep_totals,
        "summaries": summaries,
        "stage_totals": stage_totals,
        "period_totals": period_totals,
        "stress_summary": stress_summary,
        "events_summary": _events_summary(daily_reports),
        "best_worst": {
            "best": {"day": best[0], "value": best[1]} if best else None,
            "worst": {"day": worst[0], "value": worst[1]} if worst else None,
        },
        "comparison": comparison,
        "missing_days": missing_days,
        "pending_days": pending_days,
        "days": [r["start"] for r in daily_reports],
    })
    return augmented
