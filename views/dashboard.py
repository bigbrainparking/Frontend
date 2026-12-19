# 사전 준비, 현장 관리, 운영 결과의 핵심 지표를 표시하는 홈 화면입니다.
from datetime import date
from html import escape

import streamlit as st

from components.cards import stage_card, status_card
from components.layout import WEEKDAYS
from data.repository import Repository
from data.report_session import read_report_ids
from data.review_session import list_reviewed_detections
from domain.operations import summarize_dashboard


def _short_date(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day.month}.{day.day}"


def render_dashboard(repository: Repository, selected: date) -> None:
    date_key = selected.isoformat()
    dashboard = summarize_dashboard(
        selected,
        repository.list_festivals(),
        repository.list_parking_zones(),
        repository.list_devices(),
        repository.list_device_snapshots(date_key),
        list_reviewed_detections(repository, date_key),
    )

    reference_time = escape(repository.get_scenario()["reference_time"])
    day = f"{selected.month}월 {selected.day}일"
    with st.container(key="home-dashboard", gap=None):
        st.html(
            '<div class="home-greeting">'
            f'<p>{selected.year}년 {day} {WEEKDAYS[selected.weekday()]}요일 · 시연 기준 시각 {reference_time}</p>'
            f'<h1>{day}, 오늘 어디를 챙겨야 할까요?</h1></div>'
        )
        with st.container(key="home-stages"):
            prep, field, results = st.columns([1, 1.5, 1])
            with prep:
                summary = "45일 안에 예정된 행사가 없어요"
                note = "새 행사가 다가오면 여기에 표시돼요"
                days = None
                if dashboard.upcoming:
                    next_event = dashboard.upcoming[0]
                    days = (date.fromisoformat(next_event["start_date"]) - selected).days
                    summary = "가장 가까운 행사까지"
                    count = dashboard.zones_needing_checks
                    checks = f"{count}곳" if count is not None else "데이터 없음"
                    note = f"{next_event['short_name']} · 전체 점검 필요 구역 {checks}"
                stage_card(
                    "prep", "사전 준비", len(dashboard.upcoming), "개 행사",
                    "views/preparation.py", "준비할 일 보기",
                    summary=summary, note=note, days_until_start=days,
                )
            with field:
                events = tuple(
                    (row["short_name"], f"{_short_date(row['start_date'])}~{_short_date(row['end_date'])}")
                    for row in dashboard.ongoing[:3]
                )
                stage_card(
                    "field", "진행 중인 행사", len(dashboard.ongoing), "개 행사",
                    "views/field_operations.py",
                    "현장 관리 시작" if events else "현장 관리 화면 보기",
                    summary="" if events else "오늘 진행 중인 행사가 없어요",
                    events=events,
                    extra_events=max(0, len(dashboard.ongoing) - len(events)),
                )
            with results:
                note = "종료된 행사가 없어요"
                read = read_report_ids()
                if dashboard.ended:
                    latest = dashboard.ended[0]
                    note = (
                        f"종료 행사 {len(dashboard.ended)}개 · 최근 {latest['short_name']} "
                        f"({_short_date(latest['end_date'])} 종료)"
                    )
                stage_card(
                    "results", "운영 결과",
                    sum(event["id"] not in read for event in dashboard.ended), "건",
                    "views/results.py", "결과 보고서 보기",
                    summary="아직 열어보지 않은 결과 보고서", note=note,
                )

        with st.container(key="home-metrics"):
            metrics = (
                ("done", dashboard.completed, "건", "views/field_operations.py"),
                ("prog", dashboard.in_progress, "건", "views/field_operations.py"),
                ("warn", dashboard.equipment_warning, "대", "views/equipment.py"),
                ("unk", dashboard.equipment_unknown, "대", "views/equipment.py"),
            )
            for column, (code, count, unit, page) in zip(st.columns(4, gap="small"), metrics, strict=True):
                with column:
                    status_card(code, count, unit, page)
