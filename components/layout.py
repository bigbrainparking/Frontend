# 메뉴, 공통 헤더, 시연 기준일 선택기의 레이아웃을 담당합니다.
from collections.abc import Callable
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from components.icons import icon_image, icon_url, svg_url
from data.repository import Repository
from data.report_session import read_report_ids
from data.review_session import list_reviewed_detections
from domain.models import Scenario
from domain.operations import equipment_status_counts, festival_status, upcoming_festivals

SERVICE_TITLE = "축제기간 주차구역 운영 지원"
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

PAGE_IDS = {
    "home": "ADM-01", "prep": "ADM-02", "field": "ADM-03", "map": "ADM-05",
    "results": "ADM-06", "equipment": "ADM-07", "stats": "ADM-08",
}

MENU_ART = {
    "home": ("home", "#0E1630"),
    "prep": ("clip", "#E07E00"),
    "field": ("radar", "#1F5BFF"),
    "map": ("map", "#0B86A3"),
    "results": ("result", "#0C9467"),
    "equipment": ("device", "#475569"),
    "stats": ("stats", "#3B4CCA"),
}

SHELL_ICONS = "<style>" + "".join(
    f'.st-key-dashboard-menu [class*="st-key-menu-{key}"] {{'
    f'--menu-art: url("{icon_url(icon, "#C9D2EA")}");'
    f'--menu-selected-art: url("{icon_url(icon, "#FFFFFF")}");'
    f'--menu-accent: {accent};}}'
    for key, (icon, accent) in MENU_ART.items()
) + ":root {" + "".join(
    f'--shell-icon-{name}: url("{icon_url(name, "#0E1630")}");'
    for name in ("side", "menu", "cal")
) + "}</style>"


def _render_brand() -> None:
    logo = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        '<rect width="40" height="40" rx="11" fill="#fff" fill-opacity=".08"/>'
        '<rect x="8" y="19" width="6.5" height="13" rx="3.2" fill="#FFB02E"/>'
        '<rect x="16.8" y="8" width="6.5" height="24" rx="3.2" fill="#3D7BFF"/>'
        '<rect x="25.5" y="14" width="6.5" height="18" rx="3.2" fill="#18B27D"/></svg>'
    )
    st.html(
        '<div class="dashboard-brand">'
        f'<img src="{svg_url(logo)}" width="42" height="42" alt="">'
        f'<div><strong>빅브레인</strong><span>{escape(SERVICE_TITLE)}</span></div></div>'
    )


def _menu_counts(repository: Repository, selected: date) -> dict[str, int | None]:
    festivals = repository.list_festivals()
    states = {festival["id"]: festival_status(festival, selected) for festival in festivals}
    read = read_report_ids()
    date_key = selected.isoformat()
    snapshots = {row["device_id"]: row["status"] for row in repository.list_device_snapshots(date_key)}
    equipment = equipment_status_counts(snapshots.get(device["id"]) for device in repository.list_devices())
    warning, unknown = equipment["warn"], equipment["unk"]
    return {
        "prep": len(upcoming_festivals(selected, festivals)),
        "field": sum(
            row["status"] == "unc" and states.get(row["festival_id"]) == "on"
            for row in list_reviewed_detections(repository, date_key)
        ),
        "results": sum(state == "end" and identifier not in read for identifier, state in states.items()),
        "equipment": warning + unknown if warning is not None and unknown is not None else None,
    }


def _render_menu_item(name: str, page: StreamlitPage, selected: bool, count: int | None) -> None:
    suffix = "-selected" if selected else ""
    with st.container(key=f"menu-{name}{suffix}", gap=None):
        st.page_link(page, label="홈" if name == "home" else page.title, width="stretch")
        if count:
            st.html(f'<span class="dashboard-menu-badge">{count:,}</span>')


def render_layout(repository: Repository, home: Callable[[], None]) -> None:
    st.html(STYLE_PATH)
    st.html(SHELL_ICONS)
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

    scenario = repository.get_scenario()
    current_key = next(key for group in groups.values() for key, page in group if page.url_path == current.url_path)
    title = "메인 대시보드" if current_key == "home" else current.title
    render_demo_header(scenario, PAGE_IDS[current_key], title)
    current.run()

    counts = _menu_counts(repository, st.session_state[DEMO_DATE_KEY])
    with st.sidebar:
        with st.container(key="service-brand", gap=None):
            _render_brand()
        with st.container(key="dashboard-menu", gap=None):
            for group_name, links in groups.items():
                with st.container(key=f"navigation-{links[0][0]}"):
                    st.html(f'<p class="dashboard-menu-group">{escape(group_name)}</p>')
                    for name, page in links:
                        _render_menu_item(name, page, name == current_key, counts.get(name))
        with st.container(key="dashboard-sidebar-footer", gap=None):
            st.html(
                '<p class="dashboard-sidebar-note"><strong>시연용 프로토타입</strong><br>'
                '모든 수치·지도·이미지는 더미데이터이며 실제 운영 정보가 아닙니다.</p>'
            )


def _select_demo_date(value: date) -> None:
    st.session_state[DEMO_DATE_KEY] = value


def render_demo_header(scenario: Scenario, page_id: str, title: str) -> None:
    default = date.fromisoformat(scenario["default_date"])
    selected = st.session_state.get(DEMO_DATE_KEY, default)
    date_label = f"{selected.month}월 {selected.day}일 ({WEEKDAYS[selected.weekday()]})"

    with st.container(key="dashboard-top", horizontal=True, vertical_alignment="center", gap="small"):
        st.html(f'<div class="dashboard-page-title"><span>{page_id}</span><strong>{escape(title)}</strong></div>')
        st.html(
            f'<span class="dashboard-demo-tag">{icon_image("info", 14, "#5E4300")}'
            '시연용 데이터 · 실시간 아님</span>'
        )
        with st.container(key="dashboard-date-control", width="content", gap=None):
            with st.popover(
                f"시연 기준일  **{date_label}**"
            ):
                st.html(
                    '<div class="dashboard-date-heading"><h4>시연 기준일 변경</h4>'
                    '<p>날짜를 바꾸면 예정·진행·종료 축제와 관리 정보가 함께 바뀌어요.</p></div>'
                )
                for preset in scenario["presets"]:
                    preset_date = date.fromisoformat(preset["date"])
                    st.button(
                        f"**{preset_date.month}월 {preset_date.day}일** {preset['label']}",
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
                st.caption(f"시연 기준 시각은 {scenario['reference_time']}로 고정돼요.")
