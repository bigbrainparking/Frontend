# 메뉴, 공통 헤더, 시연 기준일 선택기의 레이아웃을 담당합니다.
from collections.abc import Callable
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from data.repository import Repository
from domain.models import Scenario

SERVICE_TITLE = "축제기간 주차구역 운영 지원"
SERVICE_AUDIENCE = "광주시 축제 운영 담당 공무원용"
STYLE_PATH = Path(__file__).resolve().parents[1] / "assets" / "dashboard.css"
DEMO_DATE_KEY = "demo_reference_date"
ROUTE_VISIT_KEY = "dashboard_route_visit"
WEEKDAYS = "월화수목금토일"

MENU_GROUPS = {
    "축제 운영": (
        ("home", "dashboard", "홈 대시보드", "home"),
        ("prep", "preparation", "사전 준비", "checklist"),
        ("field", "field_operations", "현장 관리", "radar"),
        ("map", "management_map", "관리 지도", "map"),
        ("results", "results", "운영 결과", "assessment"),
    ),
    "평상시 관리": (
        ("equipment", "equipment", "장비 현황", "sensors"),
        ("stats", "statistics", "전체 통계", "bar_chart"),
    ),
}


def _service_identity(subtitle: str) -> None:
    st.html(
        '<div class="dashboard-identity">'
        f'<p class="dashboard-identity-title">{escape(SERVICE_TITLE)}</p>'
        f'<p class="dashboard-identity-subtitle">{escape(subtitle)}</p>'
        '</div>'
    )


def render_layout(repository: Repository, home: Callable[[], None]) -> StreamlitPage:
    st.html(STYLE_PATH)
    groups = {
        label: [
            (
                key,
                st.Page(
                    home if key == "home" else f"views/{file}.py",
                    title=title,
                    icon=f":material/{icon}:",
                    default=key == "home",
                ),
            )
            for key, file, title, icon in entries
        ]
        for label, entries in MENU_GROUPS.items()
    }
    current = st.navigation(
        [page for group in groups.values() for _, page in group], position="hidden"
    )
    previous_path, visit = st.session_state.get(ROUTE_VISIT_KEY, (None, 0))
    if current.url_path != previous_path:
        st.session_state[ROUTE_VISIT_KEY] = (current.url_path, visit + 1)

    with st.sidebar:
        with st.container(key="service-brand", gap=None):
            _service_identity(SERVICE_AUDIENCE)
        for group_name, links in groups.items():
            with st.container(key=f"navigation-{links[0][0]}"):
                st.caption(group_name)
                for name, page in links:
                    selected = "-selected" if page.url_path == current.url_path else ""
                    with st.container(key=f"menu-{name}{selected}"):
                        st.page_link(page, width="stretch")

    render_demo_header(repository.get_scenario())
    return current


def _select_demo_date(value: date) -> None:
    st.session_state[DEMO_DATE_KEY] = value


def render_demo_header(scenario: Scenario) -> None:
    default = date.fromisoformat(scenario["default_date"])
    selected = st.session_state.get(DEMO_DATE_KEY, default)
    date_label = f"{selected.month}월 {selected.day}일 ({WEEKDAYS[selected.weekday()]})"

    with st.container(key="dashboard-top", gap=None):
        info, control = st.columns([2, 1], gap="small", vertical_alignment="center")
        with info:
            _service_identity(f"시연용 데이터 · 시연 기준 시각 {scenario['reference_time']}")
        with control:
            with st.popover(
                f"시연 기준일 · {date_label}", icon=":material/calendar_today:", width="stretch"
            ):
                st.caption("기준일을 바꾸면 해당 날짜의 시연 데이터를 볼 수 있습니다.")
                for preset in scenario["presets"]:
                    preset_date = date.fromisoformat(preset["date"])
                    st.button(
                        f"{preset_date.month}월 {preset_date.day}일 · {preset['label']}",
                        key=f"demo-preset-{preset['date']}",
                        type="primary" if selected == preset_date else "secondary",
                        on_click=_select_demo_date,
                        args=(preset_date,),
                        width="stretch",
                    )
                st.date_input(
                    "직접 선택",
                    value=default,
                    min_value=date.fromisoformat(scenario["min_date"]),
                    max_value=date.fromisoformat(scenario["max_date"]),
                    format="YYYY-MM-DD",
                    key=DEMO_DATE_KEY,
                )
