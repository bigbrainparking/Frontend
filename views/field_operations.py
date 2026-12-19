# 진행 축제의 탐지 요약, 행사 주변 개략도, 확인 우선순위를 표시합니다.
from collections import Counter
from datetime import date, time
from html import escape

import streamlit as st

from components.icons import icon_image
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.schematic_map import FIELD_MARKERS, field_map
from components.status import FIELD_ZONE_LABELS
from data.provider import get_repository
from data.repository import Repository
from data.review_session import SESSION_KEY as REVIEW_SESSION_KEY
from data.review_session import list_reviewed_detections
from domain.models import Festival
from domain.operations import FieldZone, festival_status, field_zones, upcoming_festivals
from views.details.detection import render_detection_detail
from views.details.detection_list import LIST_TITLES, render_detection_rows
from views.details.zone import render_zone_detail

STACK_KEY = "field_detail_stack"
CONTEXT_KEY = "field_detail_context"
FESTIVAL_KEY = "field_selected_festival"
TAB_LABEL_ESCAPES = str.maketrans({char: f"\\{char}" for char in "\\`*_[]<>~"})


def _open(kind: str, identifier: str) -> None:
    st.session_state[STACK_KEY] = [*st.session_state[STACK_KEY], (kind, identifier)]


def _select_zone(zone_id: str) -> None:
    st.session_state[STACK_KEY] = [("zone", zone_id)]


def _back() -> None:
    st.session_state[STACK_KEY] = st.session_state[STACK_KEY][:-1]
    if not st.session_state[STACK_KEY] and "status" in st.query_params:
        del st.query_params["status"]


def _close_drawer() -> None:
    st.session_state[STACK_KEY] = []
    if "status" in st.query_params:
        del st.query_params["status"]


def _select_festival(festival_id: str) -> None:
    st.session_state[FESTIVAL_KEY] = festival_id
    st.session_state[STACK_KEY] = []
    if "status" in st.query_params:
        del st.query_params["status"]


FIELD_STATUS_ICONS = {"urgent": "alert", "prog": "clock", "ok": "check", "unknown": "help"}


def _render_priority(rows: list[FieldZone], selected_zone: str | None = None) -> None:
    if not rows:
        st.info("이 축제의 주차구역 데이터가 없습니다.")
    for index, row in enumerate(rows, 1):
        zone = row.zone
        status = row.priority.status
        selected = "-selected" if zone["id"] == selected_zone else ""
        with st.container(key=f"field-zone-card-{status}{selected}-{zone['id']}", gap=None):
            unreviewed = sum(record["status"] == "unc" for record in row.records)
            open_tone = ' class="field-priority-unreviewed"' if unreviewed else ""
            _, _, ink = FIELD_MARKERS[status]
            st.html(
                '<div class="field-priority-row">'
                f'<b class="field-priority-rank">{index}</b>'
                f'<div><h3>{escape(zone["name"])}</h3><div class="field-priority-meta">'
                f'<span>위반 의심 <b>{len(row.records)}</b></span>'
                f'<span{open_tone}>미확인 <b>{unreviewed}</b></span>'
                f'<span>최근 탐지 <b>{escape(row.priority.last_detected_time or "없음")}</b></span></div></div>'
                f'<span class="field-priority-badge field-priority-{status}">'
                f'{icon_image(FIELD_STATUS_ICONS[status], 14, ink)}{FIELD_ZONE_LABELS[status]}</span></div>'
            )
            st.button(
                f"{zone['name']} 상세 보기",
                key=f"field-open-zone-{zone['id']}", on_click=_select_zone, args=(zone["id"],), width="stretch",
            )


def _render_map_overlays() -> None:
    keys = "".join(
        f'<span><i class="field-legend-zone field-legend-{status}" style="--field-marker:{color}">P</i>'
        f'{FIELD_ZONE_LABELS[status]} ({symbol})</span>'
        for status, (color, symbol, _) in FIELD_MARKERS.items()
    )
    st.html(
        '<div class="field-map-overlays">'
        f'<p class="field-map-notice">{icon_image("info", 14, "#FFFFFF")}시연용 지도 · 실제 위치와 다름</p>'
        f'<div class="field-map-legend" aria-label="지도 범례">{keys}'
        '<span><i class="field-legend-venue"></i>행사장</span>'
        '<span><i class="field-legend-device"></i>관리 장비</span></div></div>'
    )


def _render_empty(selected: date, festivals: list[Festival]) -> None:
    if not festivals:
        st.title("현장 관리")
        st.warning("축제 일정 데이터가 없습니다.")
        return
    upcoming = upcoming_festivals(selected, festivals)
    hint = "45일 안에 예정된 축제도 없어요."
    if upcoming:
        next_event = upcoming[0]
        days = (date.fromisoformat(next_event["start_date"]) - selected).days
        hint = f"다음 축제 {next_event['name']}까지 D-{days}"
    with st.container(key="field-empty", gap="small"):
        st.html(
            f'<span class="field-empty-icon">{icon_image("radar", 38, "#FFFFFF")}</span>'
            f'<h1>진행 중인 축제가 없어요</h1><p>{escape(hint)}</p>'
        )
        with st.container(horizontal=True, gap="small"):
            st.page_link("views/preparation.py", label="사전 준비 보기")
            st.page_link("views/results.py", label="운영 결과 보기")
        st.caption("상단의 ‘시연 기준일’을 바꾸면 다른 운영 상황을 볼 수 있어요.")


def render_field(repository: Repository, selected: date) -> None:
    festivals = repository.list_festivals()
    ongoing = sorted(
        (festival for festival in festivals if festival_status(festival, selected) == "on"),
        key=lambda festival: festival["start_date"],
    )
    with st.container(key="field-page"):
        if not ongoing:
            st.session_state.pop(CONTEXT_KEY, None)
            _render_empty(selected, festivals)
            return
        _render_active_field(repository, selected, ongoing)


def _render_active_field(
    repository: Repository, selected: date, ongoing: list[Festival],
) -> None:
    event_by_id = {event["id"]: event for event in ongoing}
    festival = event_by_id.get(st.session_state.get(FESTIVAL_KEY), ongoing[0])
    festival_id = festival["id"]
    date_key = selected.isoformat()
    scenario = repository.get_scenario()
    reference = scenario["reference_time"]
    home_filter = st.query_params.get("status")
    context = (st.session_state.get(ROUTE_VISIT_KEY), date_key, festival_id, home_filter)
    if st.session_state.get(CONTEXT_KEY) != context:
        st.session_state[CONTEXT_KEY] = context
        st.session_state[STACK_KEY] = (
            [("home-list", home_filter)] if home_filter in ("done", "prog") else []
        )
    stack = st.session_state[STACK_KEY]
    selected_zone = next((target for mode, target in reversed(stack) if mode == "zone"), None)

    all_records = [
        record for record in list_reviewed_detections(repository, date_key)
        if record["festival_id"] in event_by_id
    ]
    records = [record for record in all_records if record["festival_id"] == festival_id]
    counts = Counter(record["status"] for record in records)
    zone_lookup = {zone["id"]: zone for zone in repository.list_parking_zones()}
    snapshots = repository.list_device_snapshots(date_key)
    by_device = {row["device_id"]: row for row in snapshots}
    rows = field_zones(
        [zone for zone in zone_lookup.values() if zone["festival_id"] == festival_id],
        repository.list_devices(), snapshots, records, time.fromisoformat(reference),
    )

    with st.container(key="field-heading", horizontal=True, vertical_alignment="bottom", gap="small"):
        start, end = date.fromisoformat(festival["start_date"]), date.fromisoformat(festival["end_date"])
        st.html(
            '<div class="field-heading-identity">'
            f'<h1>{escape(festival["name"])}</h1>'
            f'<p>{escape(festival["district"])} {escape(festival["venue"])} · '
            f'{(selected - start).days + 1}일차 / {(end - start).days + 1}일'
            f' · 오늘 {escape(reference)}까지 기록 (시연 데이터)</p></div>',
            width="content",
        )
        open_counts = Counter(row["festival_id"] for row in all_records if row["status"] == "unc")
        with st.container(key="field-festival-choice", horizontal=True, width="content", gap="xsmall"):
            for event in ongoing:
                count = open_counts[event["id"]]
                active = event["id"] == festival_id
                state = "active" if active else "inactive"
                with st.container(key=f"field-tab-{state}-{event['id']}", width="content", gap=None):
                    st.button(
                        f"{event['short_name'].translate(TAB_LABEL_ESCAPES)} **{count}**",
                        key=f"field-festival-{event['id']}", on_click=_select_festival, args=(event["id"],),
                        type="primary" if active else "secondary",
                    )

    with st.container(key="field-kpis"):
        percent = (200 * counts["done"] + len(records)) // (2 * len(records)) if records else 0
        tiles = (
            ("all", "오늘 위반 의심", len(records), f"현장 확인 중 {counts['prog']}건 포함 · 누르면 전체 기록", "radar", "#FFFFFF"),
            ("unc", "미확인", counts["unc"], "먼저 확인이 필요해요", "alert", "#E0343A"),
            ("done", "확인 완료", counts["done"], f"확인율 {percent}%", "check", "#12A46E"),
        )
        for column, (code, label, count, note, icon, ink) in zip(st.columns([1.25, 1, 1]), tiles, strict=True):
            with column, st.container(key=f"field-kpi-{code}", gap=None):
                st.html(
                    f'<div class="field-kpi-content"><h2>{icon_image(icon, 18, ink)}{label}</h2>'
                    f'<p class="field-kpi-value">{count}<small>건</small></p><p class="field-kpi-note">{note}</p></div>'
                )
                st.button(
                    f"{label} 기록 보기", key=f"field-list-{code}",
                    on_click=_open, args=("list", code), width="stretch",
                )

    with st.container(key="field-grid"):
        map_column, detail_column = st.columns([1.4, 1], gap="small")
        with map_column, st.container(key="field-map-card", gap=None):
            field_map(
                festival, rows, by_device, key=f"field-map-{date_key}-{festival_id}",
                selected=selected_zone, on_select=_select_zone,
            )
            _render_map_overlays()
        with detail_column, st.container(key="field-panel"):
            with st.container(key="field-priority-heading", horizontal=True, vertical_alignment="center", gap="small"):
                st.html('<h2 class="field-section-title">먼저 확인할 구역</h2>', width="content")
                with st.popover("시연용 기준", icon=":material/info:"):
                    st.caption("미확인 × 3점 + 확인 중 × 1점 + 최근 30분 내 탐지 시 2점. 확정된 운영 기준은 아닙니다.")
            with st.container(key="field-priority-body", gap=None):
                _render_priority(rows, selected_zone)

    if not stack:
        return
    mode, target = stack[-1]
    title = {
        "list": LIST_TITLES.get(target, ""),
        "home-list": LIST_TITLES.get(target, ""),
        "zone": "관리 구역 상세",
        "record": "위반 의심 상세",
    }[mode]
    record = next((item for item in all_records if item["id"] == target), None) if mode == "record" else None

    @st.dialog(title, width=540, position="right", on_dismiss=_close_drawer)
    def render_drawer() -> None:
        # Dialog widgets rerun only this fragment. Refresh the full page when
        # the stack or review changes so the underlying map and KPIs agree.
        if st.session_state[STACK_KEY] != stack or (
            record is not None
            and st.session_state.get(REVIEW_SESSION_KEY, {}).get(record["id"], record) != record
        ):
            st.rerun()
        with st.container(key="field-drawer", gap="xsmall" if mode in ("list", "home-list") else "small"):
            if len(stack) > 1:
                st.button("이전", key="field-back", icon=":material/arrow_back:", on_click=_back)
            if mode in ("list", "home-list"):
                source = all_records if mode == "home-list" else records
                filtered = [item for item in source if target == "all" or item["status"] == target]
                scope = "진행 중인 축제 전체" if mode == "home-list" else festival["name"]
                st.html(
                    f'<p class="field-drawer-caption">{escape(scope)} · 오늘 {escape(reference)}까지 '
                    f'{len(filtered)}건 (시연 데이터)</p>'
                )
                render_detection_rows(filtered, zone_lookup, scenario["detection_types"], _open_record, field_style=True)
            elif mode == "zone":
                row = next(item for item in rows if item.zone["id"] == target)
                render_zone_detail(row, festival, by_device, scenario["detection_types"], _open_record, field_style=True)
            elif record is None:
                st.warning("이 탐지 기록의 데이터가 없습니다.")
            else:
                render_detection_detail(
                    record, event_by_id[record["festival_id"]],
                    zone_lookup.get(record["zone_id"]), scenario,
                )

    render_drawer()


def _open_record(record_id: str) -> None:
    _open("record", record_id)


if __name__ == "__main__":
    render_field(get_repository(), st.session_state[DEMO_DATE_KEY])
