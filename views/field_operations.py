# 진행 축제의 탐지 요약, 행사 주변 개략도, 확인 우선순위를 표시합니다.
from collections import Counter
from datetime import date, time
from html import escape

import streamlit as st

from components.cards import field_numbers
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.schematic_map import field_map
from components.status import FIELD_ZONE_LABELS, field_zone_badge
from data.provider import get_repository
from data.repository import Repository
from data.review_session import list_reviewed_detections
from domain.models import Festival
from domain.operations import FieldZone, festival_status, field_zones, upcoming_festivals
from views.details.detection import render_detection_detail
from views.details.detection_list import LIST_TITLES, render_detection_rows
from views.details.zone import render_zone_detail

STACK_KEY = "field_detail_stack"
CONTEXT_KEY = "field_detail_context"
FESTIVAL_KEY = "field_selected_festival"


def _open(kind: str, identifier: str) -> None:
    st.session_state[STACK_KEY] = [*st.session_state[STACK_KEY], (kind, identifier)]


def _select_zone(zone_id: str) -> None:
    st.session_state[STACK_KEY] = [("zone", zone_id)]


def _back() -> None:
    st.session_state[STACK_KEY] = st.session_state[STACK_KEY][:-1]
    if not st.session_state[STACK_KEY] and "status" in st.query_params:
        del st.query_params["status"]


def _select_festival(festival_id: str) -> None:
    st.session_state[FESTIVAL_KEY] = festival_id
    st.session_state[STACK_KEY] = []
    if "status" in st.query_params:
        del st.query_params["status"]


def _render_priority(rows: list[FieldZone], selected_zone: str | None = None) -> None:
    if not rows:
        st.info("이 축제의 주차구역 데이터가 없습니다.")
    for index, row in enumerate(rows, 1):
        zone = row.zone
        selected = zone["id"] == selected_zone
        with st.container(key=f"field-zone-card-{row.priority.status}{'-selected' if selected else ''}-{zone['id']}", gap=None):
            with st.container(key=f"field-zone-head-{zone['id']}", gap=None):
                identity, status = st.columns([4, 1.4], gap="xsmall", vertical_alignment="center")
                with identity:
                    st.html(
                        f'<h3 class="field-zone-name"><span>{index}</span>{escape(zone["name"])}'
                        '<small aria-hidden="true">→</small></h3>',
                    )
                with status:
                    field_zone_badge(row.priority.status)
            unreviewed = sum(record["status"] == "unc" for record in row.records)
            st.html(field_numbers((
                ("위반 의심", len(row.records), "건", "all"),
                ("미확인", unreviewed, "건", "unc" if unreviewed else "neutral"),
                ("최근 탐지", row.priority.last_detected_time or "없음", "", "neutral"),
            )))
            st.button(
                f"{zone['name']} 상세 보기", key=f"field-open-zone-{zone['id']}",
                on_click=_select_zone, args=(zone["id"],), width="stretch",
            )


def _render_empty(selected: date, festivals: list[Festival]) -> None:
    st.title("현장 관리")
    if not festivals:
        st.warning("축제 일정 데이터가 없습니다.")
        return
    st.info("진행 중인 축제가 없어요.")
    upcoming = upcoming_festivals(selected, festivals)
    if upcoming:
        next_event = upcoming[0]
        days = (date.fromisoformat(next_event["start_date"]) - selected).days
        st.caption(f"다음 축제 {next_event['name']}까지 D-{days}")
    else:
        st.caption("45일 안에 예정된 축제도 없어요.")
    preparation, results = st.columns(2)
    preparation.page_link("views/preparation.py", label="사전 준비 보기")
    results.page_link("views/results.py", label="운영 결과 보기")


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

    with st.container(key="field-heading", gap="small"):
        start, end = date.fromisoformat(festival["start_date"]), date.fromisoformat(festival["end_date"])
        st.html(
            '<div class="field-heading-identity">'
            f'<h1>{escape(festival["name"])}</h1>'
            f'<p class="field-heading-location">{escape(festival["district"])} · {escape(festival["venue"])}</p>'
            f'<p class="field-heading-time">{(selected - start).days + 1}일차 / {(end - start).days + 1}일'
            f' · 시연 기준 시각 {escape(reference)}까지</p></div>'
        )
    with st.container(key="field-festival-picker", gap="xsmall"):
        st.caption("진행 중인 축제 선택")
        open_counts = Counter(row["festival_id"] for row in all_records if row["status"] == "unc")
        with st.container(key="field-festival-choice", horizontal=True, gap="small"):
            for event in ongoing:
                st.button(
                    f"{event['short_name']} · 미확인 {open_counts[event['id']]}건",
                    key=f"field-festival-{event['id']}", on_click=_select_festival, args=(event["id"],),
                    type="primary" if event["id"] == festival_id else "secondary",
                    help="진행 중인 축제의 미확인 건수",
                )

    with st.container(key="field-kpis"):
        percent = (200 * counts["done"] + len(records)) // (2 * len(records)) if records else 0
        tiles = (
            ("all", "오늘 위반 의심", len(records), f"현장 확인 중 {counts['prog']}건 포함"),
            ("unc", "미확인", counts["unc"], "먼저 확인이 필요해요"),
            ("done", "확인 완료", counts["done"], f"확인율 {percent}%"),
        )
        for column, (code, label, count, note) in zip(st.columns(3, gap="small"), tiles, strict=True):
            with column, st.container(key=f"field-kpi-{code}", gap=None):
                icon = {"all": "◎", "unc": "!", "done": "✓"}[code]
                st.html(f'<div class="field-kpi-title"><h2>{label}</h2><span aria-hidden="true">{icon}</span></div>'
                        f'<p class="field-kpi-value">{count}<small>건</small></p>')
                st.caption(note)
                st.button(
                    f"{label} 기록 보기", key=f"field-list-{code}",
                    on_click=_open, args=("list", code), width="stretch",
                )

    with st.container(key="field-grid"):
        map_column, detail_column = st.columns([1.16, 1], gap="small")
        with map_column, st.container(key="field-map-card"):
            field_map(
                festival, rows, by_device, key=f"field-map-{date_key}-{festival_id}",
                selected=selected_zone, on_select=_select_zone,
            )
            with st.container(horizontal=True, gap="small"):
                for status in FIELD_ZONE_LABELS:
                    field_zone_badge(status)
        with detail_column, st.container(key="field-panel"):
            if not stack:
                st.html('<h2 class="field-section-title">먼저 확인할 구역</h2>')
                with st.container(key="field-priority-body", gap="xsmall"):
                    _render_priority(rows)
                with st.expander("시연용 우선순위 기준"):
                    st.caption("미확인 × 3점 + 확인 중 × 1점 + 최근 30분 내 탐지 시 2점. 확정된 운영 기준은 아닙니다.")
                return
            st.button("우선 확인 목록으로" if len(stack) == 1 else "이전",
                      key="field-back", icon=":material/arrow_back:", on_click=_back)
            with st.expander("먼저 확인할 구역 목록"):
                _render_priority(rows, selected_zone)
            mode, target = stack[-1]
            if mode in ("list", "home-list"):
                source = all_records if mode == "home-list" else records
                filtered = [row for row in source if target == "all" or row["status"] == target]
                st.subheader(LIST_TITLES[target])
                scope = "진행 중인 축제 전체" if mode == "home-list" else festival["name"]
                st.caption(f"{scope} · {reference}까지 {len(filtered)}건 (시연 데이터)")
                render_detection_rows(filtered, zone_lookup, scenario["detection_types"], _open_record, field_style=True)
            elif mode == "zone":
                row = next(item for item in rows if item.zone["id"] == target)
                render_zone_detail(row, festival, by_device, scenario["detection_types"], _open_record, field_style=True)
            else:
                record = next((item for item in all_records if item["id"] == target), None)
                if record is None:
                    st.warning("이 탐지 기록의 데이터가 없습니다.")
                else:
                    render_detection_detail(
                        record, event_by_id[record["festival_id"]],
                        zone_lookup.get(record["zone_id"]), scenario,
                    )


def _open_record(record_id: str) -> None:
    _open("record", record_id)


if __name__ == "__main__":
    render_field(get_repository(), st.session_state[DEMO_DATE_KEY])
