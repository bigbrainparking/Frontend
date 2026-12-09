# 관리 개략도의 필터, 레이어 선택, 마커 상세 화면을 담당합니다.
from collections import Counter
from datetime import date, time
from html import escape

import streamlit as st

from components.cards import field_numbers
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.schematic_map import management_schematic
from components.status import MAP_ZONE_LABELS, field_zone_badge, status_badge
from data.provider import get_repository
from data.repository import Repository
from data.review_session import list_reviewed_detections
from domain.models import DeviceSnapshot, Festival, Scenario
from domain.operations import FieldZone, festival_status, field_zones, management_zone_status
from views.details.detection import render_detection_detail
from views.details.device import render_device_detail
from views.details.zone import render_zone_detail

ALL = "all"
STACK = "management_map_selection_stack"
CONTEXT = "management_map_context"
EVENT = "management_map_festival_filter"
DISTRICT = "management_map_district_filter"
STATUS = "management_map_status_filter"
ZONE_PICKER = "management_map_zone_picker"
FESTIVAL_LABELS = {"up": "예정", "on": "진행 중", "end": "종료"}
LAYERS = {"venue": "행사장", "zone": "주차구역", "device": "장비"}
LAYER_SYMBOLS = {"venue": "⚑", "zone": "▣", "device": "◉"}
ZONE_SYMBOLS = {"urgent": "!", "prog": "◷", "ok": "✓", "unknown": "?", "prep": "▤", "ended": "⚑"}


def _select(kind: str, identifier: str) -> None:
    st.session_state[STACK] = [(kind, identifier)]


def _open(kind: str, identifier: str) -> None:
    st.session_state[STACK] = [*st.session_state[STACK], (kind, identifier)]


def _back() -> None:
    st.session_state[STACK] = st.session_state[STACK][:-1]


def _pick_zone() -> None:
    identifier = st.session_state[ZONE_PICKER]
    st.session_state[STACK] = [("zone", identifier)] if identifier else []


def _toggle_status(status: str) -> None:
    st.session_state[STATUS] = ALL if st.session_state[STATUS] == status else status


def _filters(
    festivals: dict[str, Festival], states: dict[str, str], districts: list[str],
) -> tuple[str, str, str]:
    with st.container(key="management-map-filters", gap="small"):
        festival_col, district_col, status_col = st.columns([1.4, 1, 1], gap="small")
        with festival_col:
            festival = st.selectbox(
                "축제", [ALL, *festivals], key=EVENT,
                format_func=lambda fid: "모든 축제" if fid == ALL else
                f"{festivals[fid]['short_name']} ({FESTIVAL_LABELS[states[fid]]})",
            )
        with district_col:
            district = st.selectbox(
                "지역", [ALL, *districts], key=DISTRICT,
                format_func=lambda value: "전체 지역" if value == ALL else value,
            )
        with status_col:
            status = st.selectbox(
                "주차구역 상태", [ALL, *MAP_ZONE_LABELS], key=STATUS,
                format_func=lambda value: "전체 상태" if value == ALL else MAP_ZONE_LABELS[value],
            )
    return festival, district, status


def _reset_focus() -> None:
    st.session_state[EVENT] = ALL


def _summary(counts: Counter[str], status_filter: str) -> None:
    st.html('<h2 class="management-section-title">구역 상태 요약</h2>')
    grid = st.grid(2, min_column_width=130, gap="xsmall")
    for status, label in MAP_ZONE_LABELS.items():
        selected = "-selected" if status == status_filter else ""
        with grid.cell(), st.container(key=f"mgmt-status-card-{status}{selected}", height="stretch", gap=None):
            st.html(f'<p class="mgmt-card-label"><span aria-hidden="true">{ZONE_SYMBOLS[status]}</span> {label}</p>'
                    f'<p class="mgmt-card-number">{counts[status]}<small>곳</small></p>')
            st.button(
                f"{label} {counts[status]}곳 · {'필터 해제' if selected else '필터 적용'}",
                key=f"management-map-count-{status}",
                on_click=_toggle_status, args=(status,), width="stretch",
            )


def _event_links(state: str, festival_id: str) -> None:
    page, label = {
        "up": ("views/preparation.py", "사전 준비 보기"),
        "on": ("views/field_operations.py", "현장 관리 보기"),
        "end": ("views/results.py", "운영 결과 보기"),
    }[state]
    with st.container(key="mgmt-report-link" if state == "end" else "mgmt-stage-link"):
        st.page_link(page, label=label, icon=":material/arrow_forward:",
                     query_params={"festival": festival_id} if state == "end" else None)


def _venue_detail(
    festival: Festival, state: str, rows: dict[str, FieldZone], statuses: dict[str, str],
) -> None:
    heading, badge = st.columns([3, 1], vertical_alignment="center", gap="xsmall")
    heading.html(f'<h2 class="management-section-title">{escape(festival["name"])}</h2>')
    with badge:
        status_badge(FESTIVAL_LABELS[state], {"up": "orange", "on": "green", "end": "gray"}[state])
    st.html(
        '<div class="mgmt-venue-info">'
        f'<p>⌖ <b>장소</b> {escape(festival["venue"])}</p>'
        f'<p>◇ <b>지역</b> {escape(festival["district"])}</p>'
        f'<p>◷ <b>운영 기간</b> {escape(festival["start_date"])} ~ {escape(festival["end_date"])}</p></div>'
    )
    st.caption("아래 수치는 현재 필터에 해당하는 주차구역 기준입니다.")
    st.html(field_numbers((
        ("관리 구역", len(rows), "곳", "neutral"),
        ("장애인전용", sum(row.zone["accessible_spaces"] for row in rows.values()), "면", "neutral"),
        ("관리 장비", sum(len(row.devices) for row in rows.values()), "대", "neutral"),
    )))
    for zid, row in rows.items():
        with st.container(key=f"mgmt-venue-zone-card-{zid}", gap="xsmall"):
            name, badge = st.columns([3, 1.4], gap="xsmall", vertical_alignment="center")
            name.html(f'<h3 class="management-section-title">{escape(row.zone["name"])}</h3>')
            with badge:
                field_zone_badge(statuses[zid])
            st.html(field_numbers((
                ("장애인전용", row.zone["accessible_spaces"], "면", "neutral"),
                ("관리 장비", len(row.devices), "대", "neutral"),
            )))
            st.button("주차구역 상세 보기", key=f"management-map-venue-zone-{zid}",
                      on_click=_open, args=("zone", zid), icon=":material/arrow_forward:", width="stretch")
    _event_links(state, festival["id"])


def render_management_map(repository: Repository, selected: date) -> None:
    date_key = selected.isoformat()
    scenario = repository.get_scenario()
    festivals = {festival["id"]: festival for festival in repository.list_festivals()}
    states = {fid: festival_status(festival, selected) for fid, festival in festivals.items()}
    with st.container(key="management-map-page"):
        st.html('<div class="mgmt-heading"><h1>관리 지도</h1>'
                '<p>예정·진행·종료 축제의 행사장, 장애인전용 주차구역과 관리 장비</p></div>')
        if not festivals:
            st.warning("축제 일정 데이터가 없습니다.")
            return
        event, district, status_filter = _filters(festivals, states, scenario["districts"])
        layers = {code for code in LAYERS if st.session_state.get(f"management-map-layer-{code}", True)}
        context = (st.session_state.get(ROUTE_VISIT_KEY), date_key, event, district, status_filter, frozenset(layers))
        if st.session_state.get(CONTEXT) != context:
            st.session_state[CONTEXT] = context
            st.session_state[STACK] = []
        scoped_events = {
            fid: festival for fid, festival in festivals.items()
            if (event == ALL or fid == event) and (district == ALL or festival["district"] == district)
        }
        zones = repository.list_parking_zones()
        snapshots = repository.list_device_snapshots(date_key)
        by_device = {snapshot["device_id"]: snapshot for snapshot in snapshots}
        records = [
            record for record in list_reviewed_detections(repository, date_key)
            if states.get(record["festival_id"]) == "on"
        ]
        scoped_rows = field_zones(
            [zone for zone in zones if zone["festival_id"] in scoped_events],
            repository.list_devices(), snapshots, records, time.fromisoformat(scenario["reference_time"]),
        )
        scoped_statuses = {
            row.zone["id"]: management_zone_status(states[row.zone["festival_id"]], row)
            for row in scoped_rows
        }
        displayed = {
            row.zone["id"]: row for row in scoped_rows
            if status_filter == ALL or scoped_statuses[row.zone["id"]] == status_filter
        }
        zone_count = f"{len(scoped_statuses)}<small>곳</small>" if zones else "—<small>데이터 없음</small>"
        st.html(
            '<div class="mgmt-overview-cards">'
            f'<div><p><span aria-hidden="true">⚑</span> 조회 축제</p><strong>{len(scoped_events)}<small>개</small></strong></div>'
            f'<div><p><span aria-hidden="true">▣</span> 관리 주차구역</p><strong>{zone_count}</strong></div></div>'
        )
        st.caption(f"축제·지역 기준 · 상태 필터 표시 {len(displayed)}곳" if zones else "축제·지역 기준")
        _render_map_and_details(
            date_key, event, layers, status_filter, scenario, scoped_events, states, bool(zones),
            by_device, displayed, scoped_statuses,
        )


def _render_map_and_details(
    date_key: str, event: str, layers: set[str], status_filter: str, scenario: Scenario,
    scoped_events: dict[str, Festival], states: dict[str, str], has_zones: bool,
    snapshots: dict[str, DeviceSnapshot], displayed: dict[str, FieldZone], statuses: dict[str, str],
) -> None:
    stack = st.session_state[STACK]
    zone_id = next((identifier for kind, identifier in reversed(stack) if kind == "zone"), None)
    selected = next((item for item in reversed(stack) if item[0] in LAYERS), None)
    if zone_id is not None and zone_id not in displayed:
        stack = st.session_state[STACK] = []
        zone_id = selected = None
    devices = {device["id"]: (device, row.zone) for row in displayed.values() for device in row.devices}
    record_index = {record["id"]: record for row in displayed.values() for record in row.records}
    workspace = st.container(key="management-map-workspace")
    map_col, detail_col = workspace.columns([1.8, 1], gap="small")
    with map_col, st.container(key="management-map-canvas"):
        with st.container(key="mgmt-map-tools", gap="xsmall"):
            st.html('<h2 class="management-section-title">지도 표시</h2>')
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                for code, label in LAYERS.items():
                    st.checkbox(f"{LAYER_SYMBOLS[code]} {label}", value=True, key=f"management-map-layer-{code}")
                if event != ALL:
                    st.button("전체 지도 보기", on_click=_reset_focus)
        management_schematic(
            [(festival, states[fid]) for fid, festival in scoped_events.items()],
            [(row.zone, row.devices, statuses[zid]) for zid, row in displayed.items()],
            snapshots, focus=scoped_events.get(event), layers=layers,
            key=f"management-overview-{date_key}-{event}-{st.session_state[DISTRICT]}-{status_filter}-{'-'.join(sorted(layers))}",
            selected=selected, on_select=_select,
            show_zone_names=event != ALL or st.session_state[DISTRICT] != ALL,
        )
        with st.container(horizontal=True, gap="xsmall"):
            for status in MAP_ZONE_LABELS:
                field_zone_badge(status)
        if not has_zones or (scoped_events and not statuses):
            st.warning("관리 대상 주차구역 데이터가 없습니다.")
        elif not displayed:
            st.info("선택한 조건에 해당하는 관리 구역이 없습니다.")
        elif not layers:
            st.info("지도에 표시할 항목을 선택하세요.")
    with detail_col, st.container(key="management-map-detail"):
        if displayed:
            if st.session_state.get(ZONE_PICKER) != zone_id:
                st.session_state[ZONE_PICKER] = zone_id
            st.selectbox(
                "관리 구역 선택", [None, *displayed],
                format_func=lambda zid: "지도 또는 목록에서 선택" if zid is None else displayed[zid].zone["name"],
                placeholder="지도 또는 목록에서 선택", key=ZONE_PICKER, on_change=_pick_zone,
            )
        if not stack:
            if has_zones and (statuses or not scoped_events):
                _summary(Counter(statuses.values()), status_filter)
            else:
                st.caption("구역 상태 요약을 표시할 데이터가 없습니다.")
            return
        st.button("이전" if len(stack) > 1 else "선택 해제", key="management-map-back", on_click=_back)
        kind, identifier = stack[-1]
        if kind == "zone" and identifier in displayed:
            row = displayed[identifier]
            fid = row.zone["festival_id"]
            render_zone_detail(
                row, scoped_events[fid], snapshots, scenario["detection_types"],
                lambda rid: _open("record", rid), display_status=statuses[identifier],
                show_records=states[fid] == "on", on_device=lambda did: _open("device", did), map_style=True,
            )
            _event_links(states[fid], fid)
        elif kind == "venue" and identifier in scoped_events:
            _venue_detail(scoped_events[identifier], states[identifier],
                          {zid: row for zid, row in displayed.items() if row.zone["festival_id"] == identifier}, statuses)
        elif kind == "device" and identifier in devices:
            device, zone = devices[identifier]
            render_device_detail(device, zone, scoped_events[zone["festival_id"]],
                                 snapshots.get(identifier), scenario["reference_time"], map_style=True)
        elif kind == "record" and identifier in record_index:
            record = record_index[identifier]
            render_detection_detail(
                record, scoped_events[record["festival_id"]], displayed[record["zone_id"]].zone,
                scenario, editable=False,
            )
        else:
            st.info("현재 조건에서 선택한 정보를 조회할 수 없습니다.")


if __name__ == "__main__":
    render_management_map(get_repository(), st.session_state[DEMO_DATE_KEY])
