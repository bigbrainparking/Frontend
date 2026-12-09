# 기간, 지역, 행사별 통계 화면을 담당합니다.
from datetime import date

import streamlit as st

from components.charts import render_count_bars, render_status_stack
from components.layout import DEMO_DATE_KEY
from data.provider import get_repository
from data.repository import Repository
from data.review_session import list_reviewed_detections
from domain.reporting import StatisticsSummary, build_statistics, statistics_start

ALL = "all"
PERIODS = {"4w": "최근 4주", "12w": "최근 12주", "season": "축제 시즌 전체 (9월~)"}
BLUE = "#1f5bff"


def _format_count(count: int | None) -> str:
    return f"{count:,}건" if count is not None else "—"


def _render_indicators(summary: StatisticsSummary) -> None:
    totals = summary.totals
    items = (
        ("total", "누적 위반 의심", totals.total if totals else None),
        ("done", "확인 완료", totals.completed if totals else None),
        ("pending", "미확인 · 확인 중", totals.unreviewed + totals.in_progress if totals else None),
    )
    with st.container(key="statistics-kpis"):
        for column, (code, label, count) in zip(st.columns(3, gap="small"), items, strict=True):
            with column, st.container(key=f"statistics-kpi-{code}", gap=None):
                st.metric(label, _format_count(count))
                if code == "done":
                    rate = summary.review_percent
                    st.caption(f"확인율 {rate}%" if rate is not None else "확인율 데이터 없음")


def _render_breakdowns(summary: StatisticsSummary) -> None:
    weeks = [(f"{day.month}.{day.day}", count) for day, count in summary.weeks]
    hourly = [
        (f"{hour:02d}시", summary.hourly_counts[hour - 9] if summary.hourly_counts is not None else None)
        for hour in range(9, 23)
    ]
    totals = summary.totals
    statuses = (
        ("확인 완료", totals.completed, "#12a46e"),
        ("확인 중", totals.in_progress, "#d98a00"),
        ("미확인", totals.unreviewed, "#e0343a"),
    ) if totals else ()
    with st.container(key="statistics-chart-grid"):
        trend, review = st.columns([2, 1], gap="small")
        with trend, st.container(key="statistics-panel-weeks"):
            st.subheader("기간별 위반 의심 탐지 (주 단위)")
            st.caption("선택한 기간의 시작일부터 7일 단위 · 건")
            render_count_bars(weeks, category="주 시작일", color=BLUE, height=165)
        with review, st.container(key="statistics-panel-review"):
            st.subheader("확인 및 처리 현황")
            st.caption("담당자 확인 상태 · 건")
            render_status_stack(statuses)
        area, event, hour = st.columns(3, gap="small")
        panels = (
            (area, "district", "지역별 탐지", summary.districts, "지역", True),
            (event, "event", "행사별 탐지 비교", summary.festivals, "행사", True),
            (hour, "hour", "시간대별 탐지", hourly, "시각", False),
        )
        for column, key, title, values, category, horizontal in panels:
            with column, st.container(key=f"statistics-panel-{key}"):
                st.subheader(title)
                render_count_bars(values, category=category, horizontal=horizontal, color=BLUE,
                                  height=None if horizontal else 165)

    with st.expander("통계 데이터 표"):
        rows = [
            ("주간 탐지", [(day.isoformat(), count) for day, count in summary.weeks]),
            ("확인 상태", [(label, count) for label, count, _ in statuses] or
             [(label, None) for label in ("확인 완료", "확인 중", "미확인")]),
            ("지역별 탐지", summary.districts),
            ("행사별 탐지", summary.festivals),
            ("시간대별 탐지", hourly),
        ]
        st.table([
            {"구분": group, "항목": label, "건수": str(count) if count is not None else "데이터 없음"}
            for group, values in rows for label, count in values
        ])


def render_statistics(repository: Repository, selected: date) -> None:
    scenario = repository.get_scenario()
    festivals = repository.list_festivals()
    names = {festival["id"]: festival["short_name"] for festival in festivals}
    with st.container(key="statistics-page"):
        st.title("전체 통계")
        if not festivals:
            st.warning("축제 일정 데이터가 제공되지 않아 통계를 조회할 수 없습니다.")
            return
        period_col, district_col, festival_col = st.columns([2, 1, 1], gap="small")
        with period_col:
            period = st.segmented_control(
                "조회 기간", list(PERIODS), default="season", required=True,
                format_func=PERIODS.__getitem__, key="statistics-period",
            )
        with district_col:
            district = st.selectbox(
                "지역", [ALL, *scenario["districts"]], key="statistics-district",
                format_func=lambda value: "전체 지역" if value == ALL else value,
            )
        with festival_col:
            festival_id = st.selectbox(
                "행사", [ALL, *names], key="statistics-festival",
                format_func=lambda value: "모든 행사" if value == ALL else names[value],
            )
        start = statistics_start(selected, period, date.fromisoformat(scenario["min_date"]))
        districts = scenario["districts"] if district == ALL else [district]
        filtered = [
            festival for festival in festivals
            if (district == ALL or festival["district"] == district)
            and (festival_id == ALL or festival["id"] == festival_id)
        ]
        summary = build_statistics(
            start, selected, filtered, districts, repository.list_daily_summaries(),
            list_reviewed_detections(repository, selected.isoformat()),
        )
        st.caption(f"조회 기간 {start.isoformat()} ~ {selected.isoformat()} · 시연용 데이터")
        st.caption(
            f"기준일 이전은 일별 운영 집계, 기준일은 {scenario['reference_time']}까지의 상세 탐지 기록과 "
            "현재 세션의 담당자 확인 상태를 사용합니다."
        )
        _render_indicators(summary)
        if summary.missing_days:
            st.warning(
                f"일별 운영 집계가 누락된 축제·일자 조합이 {summary.missing_days}건 있습니다. "
                "영향을 받는 수치는 데이터 없음으로 표시합니다."
            )
        elif summary.totals is not None and not summary.totals.total:
            st.info("선택한 조건에 해당하는 위반 의심 탐지 기록이 없어요.")
        _render_breakdowns(summary)


if __name__ == "__main__":
    render_statistics(get_repository(), st.session_state[DEMO_DATE_KEY])
