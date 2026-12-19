"""ADM-08 read-only statistics. Each figure comes from one API over one range."""
from datetime import date, timedelta
from html import escape

import streamlit as st

from components.charts import statistics_columns, statistics_stack
from components.icons import icon_image
from data.api_repository import AUTH, DISTRICTS, RADIUS
from domain.reporting import _percent, statistics_start
from views.api_field import _session
from views.api_results import HOURS, _read

ALL = "all"
NO_DATA = "데이터 없음"
PERIODS = {"4w": "최근 4주", "12w": "최근 12주", "season": "축제 시즌 전체"}
TYPES = (("무표지주차", "no_sign"), ("표지부당사용", "sign_misuse"), ("주차방해", "obstruction"))
DONE = ("normal_use", "warned", "fined", "false_alarm")


def _fetch(repo, state, key, fn):
    """One request per condition. Failures are kept as well, so nothing retries by itself."""
    state["shown"].add(key)
    if key not in state["cache"]:
        state["cache"][key] = _read(repo, fn)
    return state["cache"][key]


def _refresh():
    current = st.session_state.get(AUTH)
    if current:
        for key in current.statistics.get("shown", ()):
            current.statistics["cache"].pop(key, None)


def _span(festival, start, end):
    """The part of the festival inside the selected period, or None."""
    first = max(start, date.fromisoformat(festival["start_date"]))
    last = min(end, date.fromisoformat(festival["end_date"]))
    return (first, last) if first <= last else None


def _empty(text):
    return f'<div class="stats-empty">{escape(text)}</div>'


def _rows(items, *, selected=None, total=None, scroll=False):
    """Items are (key, label, count). With a total, bars and text show the share of it."""
    if not items:
        return _empty("표시할 데이터가 없어요")
    scale = total or max((count or 0 for _, _, count in items), default=0) or 1
    rows = []
    for key, label, count in items:
        value = NO_DATA if count is None else f"{count:,}건"
        if total and count is not None:
            value += f" · {_percent(count, total)}%"
        chosen = key == selected
        tip = escape(f'{label} · {value}{" · 선택됨" if chosen else ""}')
        rows.append(
            f'<div class="stats-row{" stats-selected" if chosen else ""}" tabindex="0" role="img" aria-label="{tip}">'
            f'<span>{escape(label)}</span><div><i style="width:{min(100, 100 * (count or 0) / scale):.3f}%"></i></div>'
            f'<b>{value}</b></div>')
    return f'<div class="stats-rows{" stats-scroll" if scroll else ""}">{"".join(rows)}</div>'


def _weeks(rows, start, end):
    counts = [0] * ((end - start).days // 7 + 1)
    for row in rows:
        counts[(date.fromisoformat(row["day"]) - start).days // 7] += row["violations"]
    return [(start + timedelta(weeks=index), count) for index, count in enumerate(counts)]


def _tiles(totals):
    if totals:
        rate = f'처리율 {_percent(totals["done"], totals["violations"])}%' if totals["violations"] else "기록 없음"
        values = (totals["violations"], totals["done"], totals["unhandled"] + totals["in_progress"])
    else:
        rate, values = NO_DATA, (None,) * 3
    notes = (NO_DATA if not totals else "" if totals["violations"] else "기록 없음", rate,
             f'미확인 {totals["unhandled"]:,} · 확인 중 {totals["in_progress"]:,}' if totals else NO_DATA)
    tiles = []
    for (code, label, icon), value, note in zip(
            (("total", "누적 위반 의심", ""), ("done", "확인 완료", "check"),
             ("pending", "미확인 · 확인 중", "alert")), values, notes, strict=True):
        symbol = icon_image(icon, 16, "#596379") if icon else ""
        shown = "—" if value is None else f"{value:,}<small>건</small>"
        tiles.append(f'<div class="stats-{code}"><span>{symbol}{label}</span><strong>{shown}</strong>{note}</div>')
    st.html(f'<div class="stats-tiles">{"".join(tiles)}</div>')


def _ordered(items):
    return sorted(items, key=lambda item: (item[2] is not None, item[2] or 0), reverse=True)


def _hours(rows):
    """Summed 09-22 counts, plus how many records fall outside that window."""
    counts = [sum(row["hourly_counts"][hour] for row in rows) for hour in range(24)]
    shown = [(f"{hour:02d}시", counts[hour]) for hour in HOURS]
    return shown, sum(counts) - sum(count for _, count in shown)


def _hour_panel(festival, summary):
    if festival is None:
        return _empty("행사를 선택하면 시간대별 현황을 볼 수 있어요")
    if isinstance(summary, str):
        return _empty("조회 실패 · " + summary)
    shown, outside = _hours(summary)
    chart = statistics_columns(shown, weekly=False) if any(count for _, count in shown) else _empty("기록 없음")
    return chart + (_empty(f"그 외 시간대 {outside:,}건은 그래프에 없습니다.") if outside else "")


def _table(weeks, end, statuses, types, districts, events, hours):
    blocks = (
        ("주간 탐지", [(f"{day} ~ {min(day + timedelta(days=6), end)}", count) for day, count in weeks]),
        ("확인 상태", [(label, count) for label, count, _ in statuses]),
        ("위반 유형", [(label, count) for _, label, count in types]),
        ("지역별 탐지", [(label, count) for _, label, count in districts]),
        ("행사별 탐지", [(label, count) for _, label, count in events]),
        ("시간대별 탐지", hours),
    )
    with st.expander("통계 데이터 표"):
        st.caption(
            f"타일·주간·확인 상태·위반 유형은 일별 KPI, 지역별은 지역 합계, 행사별·시간대별은 축제 반경 {RADIUS}m "
            "일별 요약입니다. 집계 범위가 달라 서로 합계가 다를 수 있습니다. 조회 종료일은 하루 전체를 집계하며, "
            "주간 탐지는 조회 시작일부터 7일 단위이고 마지막 주는 더 짧을 수 있습니다.")
        st.dataframe([
            {"구분": group, "항목": label, "건수": NO_DATA if count is None else f"{count:,}"}
            for group, values in blocks for label, count in values or [("전체", None)]
        ], hide_index=True, width="stretch")


def _filters(festivals, day, season_start):
    with st.container(key="statistics-filters", horizontal=True, vertical_alignment="center", gap="xsmall"):
        period = st.segmented_control("조회 기간", list(PERIODS), default="4w", required=True,
                                      format_func=PERIODS.get, key="api_stats_period",
                                      label_visibility="collapsed")
        start = statistics_start(day, period, season_start)
        spans = {row["festival_id"]: span for row in festivals if (span := _span(row, start, day))}
        names = {row["festival_id"]: row["short_name"] for row in festivals if row["festival_id"] in spans}
        with st.container(key="statistics-select-area", width=158, gap=None):
            st.html(icon_image("pin", 16, "#0E1630"))
            district = st.selectbox("지역", [ALL, *DISTRICTS], key="api_stats_district",
                                    format_func=lambda value: "전체 지역" if value == ALL else value,
                                    label_visibility="collapsed")
        if st.session_state.get("api_stats_festival", ALL) not in (ALL, *names):
            st.session_state.api_stats_festival = ALL  # The new period no longer covers it.
        with st.container(key="statistics-select-event", width=242, gap=None):
            st.html(icon_image("flag", 16, "#0E1630"))
            event = st.selectbox("행사", [ALL, *names], key="api_stats_festival",
                                 format_func=lambda value: "전체 행사" if value == ALL else names[value],
                                 label_visibility="collapsed")
        st.button("다시 조회", key="api_stats_refresh", on_click=_refresh)
    return start, spans, district, None if event == ALL else event


@st.fragment
def render_statistics(repo, festivals, day, season_start):
    state = _session(repo).statistics
    state.setdefault("cache", {})
    state["shown"] = set()
    with st.container(key="statistics-page"):
        heading = st.empty()
        start, spans, district, event = _filters(festivals, day, season_start)
        by_id = {row["festival_id"]: row for row in festivals}
        scope = by_id[event]["short_name"] if event else "전체 주차장"
        heading.html('<div class="stats-heading"><div><h1>전체 통계</h1>'
                     f'{start} ~ {day} · {escape(scope)}의 누적 관리 현황</div><span>분석용 기록 포함</span></div>')
        if start < season_start:
            st.caption(f"서버 점유 데이터는 {season_start}부터 있습니다. 그 이전 날짜의 0건은 기록이 없다는 뜻입니다.")
        if district != ALL:
            st.caption("지역 필터는 지역별·행사별 블록에만 적용됩니다")
        if event:
            st.caption("행사 필터는 지역별·행사별 블록에는 적용되지 않습니다")
        problems = st.empty()

        kpi = _fetch(repo, state, ("kpi", event, start, day), lambda: repo.kpi_daily(start, day, event, RADIUS))
        totals = None
        weeks, statuses, types = [], (), []
        if isinstance(kpi, list):
            totals = {key: sum(row[key] for row in kpi)
                      for key in ("violations", "unhandled", "in_progress", *DONE, *(key for _, key in TYPES))}
            totals["done"] = sum(totals[key] for key in DONE)
            weeks = _weeks(kpi, start, day)
            statuses = (("확인 완료", totals["done"], "#12a46e"), ("확인 중", totals["in_progress"], "#d98a00"),
                        ("미확인", totals["unhandled"], "#e0343a"))
            types = [(key, label, totals[key]) for label, key in TYPES]
        _tiles(totals)

        areas = _fetch(repo, state, ("district", start, day), lambda: repo.district_totals(start, day))
        districts = _ordered((row["district"], row["district"], row["total"]) for row in areas) \
            if isinstance(areas, list) else []
        compared = [fid for fid in spans if district in (ALL, by_id[fid]["district"])]
        summaries = {}
        progress = st.empty()
        needed = list(dict.fromkeys([*compared, *([event] if event else [])]))
        for index, fid in enumerate(needed, 1):
            first, last = spans[fid]
            key = ("event", fid, first, last)
            if key not in state["cache"]:
                # Also the point where a new filter choice can interrupt a long load.
                progress.caption(f"행사별 집계를 불러오는 중입니다. {index}/{len(needed)}")
            summaries[fid] = _fetch(repo, state, key, lambda: repo.daily_summary(fid, first, last, RADIUS))
        progress.empty()
        events = _ordered(
            (fid, by_id[fid]["short_name"],
             sum(row["total"] for row in summaries[fid]) if isinstance(summaries[fid], list) else None)
            for fid in compared)

        failures = [f"{name}: {result}" for name, result in (("일별 KPI", kpi), ("지역별", areas))
                    if isinstance(result, str)]
        failed = [rows for rows in summaries.values() if isinstance(rows, str)]
        if failed:
            failures.append(f"행사별 {len(failed)}곳: " + " / ".join(sorted(set(failed))))
        if failures:
            problems.error("일부 통계 조회 실패 · " + " · ".join(failures))

        def kpi_panel(content):
            if isinstance(kpi, str):
                return _empty("조회 실패 · " + kpi)
            return content if totals["violations"] else _empty("기록 없음")

        summary = summaries.get(event)
        panels = (
            ("weeks" + (" stats-dense" if len(weeks) > 12 else ""), "기간별 위반 의심 탐지 (주 단위)",
             kpi_panel(statistics_columns([(f"{first.month}.{first.day}", count) for first, count in weeks],
                                          weekly=True))),
            ("review", "확인 및 처리 현황", kpi_panel(statistics_stack(statuses))),
            ("type", "위반 유형별 비율", kpi_panel(_rows(types, total=totals and totals["violations"]))),
            ("district", "지역별 탐지", _rows(districts, selected=district) if districts
             else _empty(f"조회 실패 · {areas}")),
            ("event", "행사별 탐지 비교", _rows(events, selected=event, scroll=True) if events
             else _empty("조건에 해당하는 축제가 없습니다.")),
            ("hour", "시간대별 탐지", _hour_panel(event, summary)),
        )
        st.html('<div class="stats-grid stats-grid-api">' + "".join(
            f'<section class="stats-{key}"><h2>{title}</h2>{content}</section>' for key, title, content in panels
        ) + '</div>')
        hours = _hours(summary)[0] if isinstance(summary, list) else []
        _table(weeks, day, statuses, types, districts, events, hours)
