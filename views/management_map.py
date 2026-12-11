# 관리 개략도의 필터, 레이어 선택, 마커 상세 화면을 담당합니다.
from collections import Counter
from datetime import date, time
from html import escape

import streamlit as st

from components.cards import field_numbers
from components.icons import icon_image
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.schematic_map import MANAGEMENT_MARKERS, management_schematic
from components.status import MAP_ZONE_LABELS, device_status_label, last_device_received, status_badge
from data.provider import get_repository
from data.repository import Repository
from data.review_session import list_reviewed_detections
from domain.models import DeviceSnapshot, Festival, Scenario
from domain.operations import FieldZone, festival_status, field_zones, management_zone_status
from views.details.detection import render_detection_detail
from views.details.device import render_device_detail
from views.details.detection_list import render_detection_rows

ALL = "all"
STACK = "management_map_selection_stack"
CONTEXT = "management_map_context"
EVENT = "management_map_festival_filter"
DISTRICT = "management_map_district_filter"
STATUS = "management_map_status_filter"
ZONE_PICKER = "management_map_zone_picker"
FESTIVAL_LABELS = {"up": "예정", "on": "진행 중", "end": "종료"}
LAYERS = {"venue": "행사장", "zone": "주차구역", "device": "장비"}
ZONE_BADGES = {
    "urgent": ("alert", "#B0141B"),
    "prog": ("clock", "#7E4E00"),
    "ok": ("check", "#08623F"),
    "unknown": ("help", "#4A5468"),
    "prep": ("clip", "#844500"),
    "ended": ("flag", "#3F4A64"),
}




def _select(kind: str, identifier: str) -> None:
    st.session_state[STACK] = [(kind, identifier)]


def _open(kind: str, identifier: str) -> None:
    st.session_state[STACK] = [*st.session_state[STACK], (kind, identifier)]


def _back() -> None:
    st.session_state[STACK] = st.session_state[STACK][:-1]


def _clear_selection() -> None:
    st.session_state[STACK] = []


def _pick_zone() -> None:
    identifier = st.session_state[ZONE_PICKER]
    st.session_state[STACK] = [("zone", identifier)] if identifier else []


def _toggle_status(status: str) -> None:
    st.session_state[STATUS] = ALL if st.session_state[STATUS] == status else status


def _toggle_layer(layer_key: str) -> None:
    st.session_state[layer_key] = not st.session_state[layer_key]


def _filters(
    festivals: dict[str, Festival], states: dict[str, str], districts: list[str],
) -> tuple[str, str, str]:
    with st.container(key="management-map-filters", horizontal=True, vertical_alignment="center", gap="xsmall"):
        with st.container(key="mgmt-filter-festival", width=264, gap=None):
            st.html(icon_image("flag", 16, "#0E1630", css_class="mgmt-filter-icon"))
            festival = st.selectbox(
                "축제", [ALL, *festivals], key=EVENT, label_visibility="collapsed",
                format_func=lambda fid: "모든 축제" if fid == ALL else
                f"{festivals[fid]['short_name']} ({FESTIVAL_LABELS[states[fid]]})",
            )
        with st.container(key="mgmt-filter-district", width=158, gap=None):
            st.html(icon_image("pin", 16, "#0E1630", css_class="mgmt-filter-icon"))
            district = st.selectbox(
                "지역", [ALL, *districts], key=DISTRICT, label_visibility="collapsed",
                format_func=lambda value: "전체 지역" if value == ALL else value,
            )
        with st.container(key="mgmt-filter-status", width=184, gap=None):
            st.html(icon_image("layers", 16, "#0E1630", css_class="mgmt-filter-icon"))
            status = st.selectbox(
                "주차구역 상태", [ALL, *MAP_ZONE_LABELS], key=STATUS, label_visibility="collapsed",
                format_func=lambda value: "전체 상태" if value == ALL else MAP_ZONE_LABELS[value],
            )
        with st.container(key="mgmt-map-layers", horizontal=True, width="content", gap="xsmall"):
            for code, label in LAYERS.items():
                layer_key = f"management-map-layer-{code}"
                enabled = st.session_state.get(layer_key, True)
                st.session_state[layer_key] = enabled
                st.button(
                    label, key=f"{layer_key}-toggle", type="primary" if enabled else "secondary",
                    on_click=_toggle_layer, args=(layer_key,),
                )
    return festival, district, status


def _reset_focus() -> None:
    st.session_state[EVENT] = ALL


def _badge(status: str, label: str | None = None) -> str:
    icon, ink = ZONE_BADGES[status]
    return (
        f'<span class="mgmt-badge mgmt-badge-{status}">{icon_image(icon, 14, ink)}'
        f'{escape(label if label is not None else MAP_ZONE_LABELS[status])}</span>'
    )


def _summary(counts: Counter[str], status_filter: str, festival_count: int, displayed_count: int) -> None:
    st.html(
        '<div class="mgmt-panel-title"><h2>구역 상태 요약</h2>'
        f'<p>표시 중인 축제 {festival_count}개 · 관리 구역 {sum(counts.values())}곳</p></div>'
    )
    if status_filter != ALL:
        st.caption(f"상태 필터 표시 {displayed_count}곳")
    with st.container(key="mgmt-summary-rows", gap=None):
        for status, label in MAP_ZONE_LABELS.items():
            selected = "-selected" if status == status_filter else ""
            with st.container(key=f"mgmt-status-card-{status}{selected}", gap=None):
                st.html(f'<div class="mgmt-status-row">{_badge(status)}<b>{counts[status]}</b></div>')
                st.button(
                    f"{label} {counts[status]}곳 · {'필터 해제' if selected else '필터 적용'}",
                    key=f"management-map-count-{status}",
                    on_click=_toggle_status, args=(status,), width="stretch",
                )
    st.html(
        f'<p class="mgmt-hint">{icon_image("pin", 16, "#596379")}'
        '지도의 마커를 누르면 이 자리에 상세 정보가 표시돼요.</p>'
    )


def _map_overlays(focus: Festival | None) -> None:
    items = "".join(
        f'<span><i class="mgmt-legend-zone mgmt-legend-{status}" style="--mgmt-pin:{color}">P</i>'
        f'{MAP_ZONE_LABELS[status]}{f" ({symbol})" if symbol else ""}</span>'
        for status, (color, symbol, _) in MANAGEMENT_MARKERS.items()
    )
    prefix = f'{escape(focus["name"])} 주변 · ' if focus else ""
    st.html(
        '<div class="mgmt-map-overlays">'
        f'<p class="mgmt-map-notice">{icon_image("info", 14, "#FFFFFF")}{prefix}'
        '시연용 지도 · 실제 위치·축척과 다릅니다</p>'
        f'<div class="mgmt-map-legend" aria-label="지도 범례">{items}'
        '<span><i class="mgmt-legend-venue"></i>행사장</span>'
        '<span><i class="mgmt-legend-device"></i>관리 장비</span></div></div>'
    )


def _detail_header(kind: str, nested: bool) -> None:
    icon, label = {
        "zone": ("park", "장애인전용 주차구역"),
        "venue": ("flag", "행사장"),
        "device": ("device", "관리 장비 (시연용)"),
        "record": ("info", "위반 의심 상세"),
    }[kind]
    with st.container(key="mgmt-detail-top", horizontal=True, vertical_alignment="top", gap="small"):
        st.html(f'<p class="mgmt-detail-kicker">{icon_image(icon, 16, "#596379")}{label}</p>', width="content")
        st.button("선택 해제", key="management-map-back", icon=":material/close:", on_click=_clear_selection)
    if nested:
        st.button("이전", key="management-map-parent", icon=":material/arrow_back:", on_click=_back)


def _zone_detail(
    row: FieldZone, festival: Festival, state: str, status: str,
    snapshots: dict[str, DeviceSnapshot], types: list[str],
) -> None:
    zone = row.zone
    st.html(
        '<div class="mgmt-panel-title">'
        f'<h2>{escape(zone["name"])}</h2><p>{escape(festival["short_name"])} · '
        f'{escape(festival["district"])} · {zone["accessible_spaces"]}면</p></div>{_badge(status)}'
    )
    if state == "on":
        counts = Counter(record["status"] for record in row.records)
        st.html(field_numbers((
            ("위반 의심", len(row.records), "", "neutral"),
            ("미확인", counts["unc"], "", "unc"),
            ("확인 완료", counts["done"], "", "done"),
        )))
    st.html('<h3 class="mgmt-detail-section">관리 장비</h3>')
    if not row.devices:
        st.caption("설치된 장비가 없습니다.")
    for device in row.devices:
        snapshot = snapshots.get(device["id"])
        device_status = snapshot["status"] if snapshot else None
        tone = {"ok": "ok", "warn": "prog", "unk": "unknown", None: "unknown"}[device_status]
        label = device_status_label(device_status)
        with st.container(key=f'mgmt-item-device-{device["id"]}', gap=None):
            st.html(
                '<div class="mgmt-detail-item">'
                f'{icon_image("device", 18, "#0E1630")}'
                f'<div><b>{escape(device["id"])}</b><small>{escape(device["device_type"])}</small>'
                f'<small>마지막 수신 · {escape(last_device_received(snapshot))}</small></div>'
                f'{_badge(tone, label)}</div>'
            )
            st.button("장비 상세 보기", key=f'management-zone-device-{device["id"]}',
                      on_click=_open, args=("device", device["id"]), width="stretch")
    _event_links(state, festival["id"], zone_link=True)
    if state != "on":
        st.caption("이 기준일에는 진행 중인 축제의 탐지 기록을 조회할 수 있습니다.")
        return
    with st.expander(f"오늘 위반 의심 기록 {len(row.records)}건"):
        ranks = {"unc": 0, "prog": 1, "done": 2}
        records = sorted(row.records, key=lambda record: record["detected_time"], reverse=True)
        records.sort(key=lambda record: ranks[record["status"]])
        render_detection_rows(records, {zone["id"]: zone}, types, lambda rid: _open("record", rid))


def _event_links(state: str, festival_id: str, *, zone_link: bool = False) -> None:
    page, label = {
        "up": ("views/preparation.py", "사전 준비 보기"),
        "on": ("views/field_operations.py", "현장 관리에서 기록 보기" if zone_link else "현장 관리로 이동"),
        "end": ("views/results.py", "결과 보고서 보기"),
    }[state]
    with st.container(key="mgmt-report-link" if state == "end" else "mgmt-stage-link"):
        st.page_link(page, label=label, icon=":material/arrow_forward:", icon_position="right", width="stretch",
                     query_params={"festival": festival_id} if state == "end" else None)


def _venue_detail(
    festival: Festival, state: str, rows: dict[str, FieldZone], statuses: dict[str, str],
) -> None:
    start, end = date.fromisoformat(festival["start_date"]), date.fromisoformat(festival["end_date"])
    st.html(
        '<div class="mgmt-panel-title">'
        f'<h2>{escape(festival["name"])}</h2>'
        f'<p>{escape(festival["district"])} {escape(festival["venue"])}</p>'
        f'<p>{start.month}월 {start.day}일 ~ {end.month}월 {end.day}일</p></div>'
    )
    status_badge(FESTIVAL_LABELS[state], {"up": "orange", "on": "green", "end": "gray"}[state])
    st.html(f'<h3 class="mgmt-detail-section">관리 구역 {len(rows)}곳</h3>')
    for zid, row in rows.items():
        with st.container(key=f"mgmt-venue-zone-card-{zid}", gap=None):
            st.html(
                '<div class="mgmt-detail-item">'
                f'{icon_image("park", 18, "#0E1630")}<div><b>{escape(row.zone["name"])}</b>'
                f'<small>{row.zone["accessible_spaces"]}면 · 장비 {len(row.devices)}대</small></div>'
                f'{_badge(statuses[zid])}</div>'
            )
            st.button("주차구역 상세 보기", key=f"management-map-venue-zone-{zid}",
                      on_click=_open, args=("zone", zid), width="stretch")
    st.caption("아래 수치는 현재 필터에 해당하는 주차구역 기준입니다.")
    st.html(field_numbers((
        ("관리 구역", len(rows), "곳", "neutral"),
        ("장애인전용", sum(row.zone["accessible_spaces"] for row in rows.values()), "면", "neutral"),
        ("관리 장비", sum(len(row.devices) for row in rows.values()), "대", "neutral"),
    )))
    _event_links(state, festival["id"])


def render_management_map(repository: Repository, selected: date) -> None:
    date_key = selected.isoformat()
    scenario = repository.get_scenario()
    festivals = {festival["id"]: festival for festival in repository.list_festivals()}
    states = {fid: festival_status(festival, selected) for fid, festival in festivals.items()}
    with st.container(key="management-map-page"):
        st.html('<div class="mgmt-heading"><h1>관리 지도</h1>'
                '<p>행사장 · 장애인전용 주차구역 · 관리 장비의 위치와 상태</p></div>')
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
    with map_col, st.container(key="management-map-canvas", gap=None):
        management_schematic(
            [(festival, states[fid]) for fid, festival in scoped_events.items()],
            [(row.zone, row.devices, statuses[zid]) for zid, row in displayed.items()],
            snapshots, focus=scoped_events.get(event), layers=layers,
            key=f"management-overview-{date_key}-{event}-{st.session_state[DISTRICT]}-{status_filter}-{'-'.join(sorted(layers))}",
            selected=selected, on_select=_select,
            show_zone_names=event != ALL or st.session_state[DISTRICT] != ALL,
        )
        _map_overlays(scoped_events.get(event))
        if event != ALL:
            with st.container(key="mgmt-reset-focus", width="content", gap=None):
                st.button("전체 지도 보기", icon=":material/map:", on_click=_reset_focus)
        if not has_zones or (scoped_events and not statuses):
            st.warning("관리 대상 주차구역 데이터가 없습니다.")
        elif not displayed:
            st.info("선택한 조건에 해당하는 관리 구역이 없습니다.")
        elif not layers:
            st.info("지도에 표시할 항목을 선택하세요.")
    with detail_col, st.container(key="management-map-detail"):
        if not stack:
            if has_zones and (statuses or not scoped_events):
                _summary(Counter(statuses.values()), status_filter, len(scoped_events), len(displayed))
            else:
                st.caption("구역 상태 요약을 표시할 데이터가 없습니다.")
            _zone_selector(displayed, zone_id)
            return
        kind, identifier = stack[-1]
        _detail_header(kind, len(stack) > 1)
        if kind == "zone" and identifier in displayed:
            row = displayed[identifier]
            fid = row.zone["festival_id"]
            _zone_detail(row, scoped_events[fid], states[fid], statuses[identifier], snapshots, scenario["detection_types"])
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

        _zone_selector(displayed, zone_id)


def _zone_selector(displayed: dict[str, FieldZone], zone_id: str | None) -> None:
    if not displayed:
        return
    if st.session_state.get(ZONE_PICKER) != zone_id:
        st.session_state[ZONE_PICKER] = zone_id
    with st.expander("목록에서 관리 구역 선택"):
        st.selectbox(
            "관리 구역 선택", [None, *displayed],
            format_func=lambda zid: "지도 또는 목록에서 선택" if zid is None else displayed[zid].zone["name"],
            placeholder="지도 또는 목록에서 선택", key=ZONE_PICKER, on_change=_pick_zone,
        )


if __name__ == "__main__":
    render_management_map(get_repository(), st.session_state[DEMO_DATE_KEY])
