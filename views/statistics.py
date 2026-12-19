# 기간, 지역, 행사별 통계 화면을 담당합니다.
from datetime import date
from html import escape

import streamlit as st

from components.charts import statistics_columns, statistics_rows, statistics_stack
from components.icons import icon_image
from components.layout import DEMO_DATE_KEY
from data.provider import get_repository
from data.repository import Repository
from data.review_session import list_reviewed_detections
from domain.reporting import StatisticsSummary, build_statistics, statistics_start

ALL = "all"
PERIODS = {"4w": "최근 4주", "12w": "최근 12주", "season": "축제 시즌 전체 (9월~)"}


def _render_indicators(summary: StatisticsSummary) -> None:
    totals = summary.totals
    items = (
        ("total", "누적 위반 의심", totals.total if totals else None, ""),
        ("done", "확인 완료", totals.completed if totals else None, "check"),
        ("pending", "미확인 · 확인 중", totals.unreviewed + totals.in_progress if totals else None, "alert"),
    )
    tiles = []
    for code, label, count, icon in items:
        symbol = icon_image(icon, 16, "#596379") if icon else ""
        number = f"{count:,}<small>건</small>" if count is not None else "—"
        note = ""
        if code == "done":
            rate = summary.review_percent
            note = f"확인율 {rate}%" if rate is not None else "확인율 데이터 없음"
        elif code == "total" and count == 0:
            note = "선택한 조건에 해당하는 기록이 없어요"
        tiles.append(
            f'<div class="stats-{code}"><span>{symbol}{label}</span>'
            f'<strong>{number}</strong>{note}</div>'
        )
    st.html(f'<div class="stats-tiles">{"".join(tiles)}</div>')


def _render_breakdowns(summary: StatisticsSummary, reference_time: str) -> None:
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
    panels = (
        ("weeks", "기간별 위반 의심 탐지 (주 단위)", statistics_columns(weeks, weekly=True)),
        ("review", "확인 및 처리 현황", statistics_stack(statuses)),
        ("district", "지역별 탐지", statistics_rows(summary.districts)),
        ("event", "행사별 탐지 비교", statistics_rows(summary.festivals)),
        ("hour", "시간대별 탐지", statistics_columns(hourly, weekly=False)),
    )
    cards = "".join(
        f'<section class="stats-{key}"><h2>{title}</h2>{content}</section>'
        for key, title, content in panels
    )
    st.html(f'<div class="stats-grid">{cards}</div>')

    with st.expander("통계 데이터 표"):
        st.caption(
            f"기준일 이전은 일별 운영 집계, 기준일은 {reference_time}까지의 상세 탐지 기록과 "
            "현재 세션의 담당자 확인 상태를 사용합니다. 주간 탐지는 조회 시작일부터 7일 단위입니다."
        )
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
        heading = st.empty()
        if not festivals:
            heading.title("전체 통계")
            st.warning("축제 일정 데이터가 제공되지 않아 통계를 조회할 수 없습니다.")
            return
        with st.container(key="statistics-filters", horizontal=True, vertical_alignment="center", gap="xsmall"):
            period = st.segmented_control(
                "조회 기간", list(PERIODS), default="season", required=True,
                format_func=PERIODS.__getitem__, key="statistics-period", label_visibility="collapsed",
            )
            with st.container(key="statistics-select-area", width=158, gap=None):
                st.html(icon_image("pin", 16, "#0E1630"))
                district = st.selectbox(
                    "지역", [ALL, *scenario["districts"]], key="statistics-district",
                    format_func=lambda value: "전체 지역" if value == ALL else value,
                    label_visibility="collapsed",
                )
            with st.container(key="statistics-select-event", width=242, gap=None):
                st.html(icon_image("flag", 16, "#0E1630"))
                festival_id = st.selectbox(
                    "행사", [ALL, *names], key="statistics-festival",
                    format_func=lambda value: "모든 행사" if value == ALL else names[value],
                    label_visibility="collapsed",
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
        scope = names.get(festival_id, "모든 축제")
        if district != ALL:
            scope = f"{district} · {scope}"
        heading.html(
            '<div class="stats-heading"><div><h1>전체 통계</h1>'
            f'{start.month}월 {start.day}일 ~ {selected.month}월 {selected.day}일 · '
            f'{escape(scope)}의 누적 관리 현황</div><span>시연용 데이터</span></div>'
        )
        _render_indicators(summary)
        if summary.missing_days:
            st.warning(
                f"일별 운영 집계가 누락된 축제·일자 조합이 {summary.missing_days}건 있습니다. "
                "영향을 받는 수치는 데이터 없음으로 표시합니다."
            )
        _render_breakdowns(summary, scenario["reference_time"])


if __name__ == "__main__":
    render_statistics(get_repository(), st.session_state[DEMO_DATE_KEY])
