# 장비 상태 요약과 필터가 적용된 장비 목록을 표시합니다.
from datetime import date
from hashlib import sha256

import streamlit as st
from pandas import DataFrame

from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.status import device_status_label, last_device_received
from data.provider import get_repository
from data.repository import Repository
from domain.operations import EquipmentRow, equipment_inventory, equipment_status_counts
from views.details.device import render_device_detail

ALL = "all"
STATUS_LABELS = {ALL: "전체", "warn": "확인 필요", "unk": "상태 미확인", "ok": "정상 작동"}
STATUS_KEY = "equipment_status_filter"
DISTRICT_KEY = "equipment_district_filter"
ENTRY_KEY = "equipment_entry_context"
DATE_KEY = "equipment_view_date"
STATUS_ICONS = {ALL: "▦", "ok": "✓", "warn": "!", "unk": "?"}
STATUS_TONES = {"ok": "#08623f", "warn": "#7e4e00", "unk": "#4a5468", None: "#4a5468"}


def _clear_device_link() -> None:
    if "device" in st.query_params:
        del st.query_params["device"]


def _prepare_view(selected: date) -> tuple[str, int]:
    route = st.session_state.get(ROUTE_VISIT_KEY)
    requested = st.query_params.get("status", ALL)
    initial = requested if requested in STATUS_LABELS else ALL
    entry = (route, initial)
    if st.session_state.get(ENTRY_KEY) != entry:
        st.session_state[ENTRY_KEY] = entry
        st.session_state[STATUS_KEY] = ALL if st.query_params.get("device") else initial
        st.session_state[DISTRICT_KEY] = ALL
    previous = st.session_state.get(DATE_KEY)
    if previous is not None and previous[0] == route and previous[1] != selected:
        _clear_device_link()
    st.session_state[DATE_KEY] = (route, selected)
    return selected.isoformat(), route[1] if route else 0


def _table_status(row: EquipmentRow) -> str:
    return f"{STATUS_ICONS.get(row.status, '?')} {device_status_label(row.status)}"


def _table_row(row: EquipmentRow) -> dict[str, str]:
    missing = "데이터 미제공"
    return {
        "장비 ID": row.device["id"],
        "종류": row.device["device_type"],
        "설치 위치": row.zone["name"] if row.zone else missing,
        "지역": row.festival["district"] if row.festival else missing,
        "운영 상태": _table_status(row),
        "마지막 데이터 수신": last_device_received(row.snapshot),
        "연계 행사": row.festival["short_name"] if row.festival else missing,
    }


def _select_status(status: str) -> None:
    if st.session_state[STATUS_KEY] != status:
        st.session_state[STATUS_KEY] = status
        _clear_device_link()


def _close_detail(table_key: str) -> None:
    _clear_device_link()
    st.session_state[table_key] = {"selection": {"rows": []}}


def _render_summary(inventory: list[EquipmentRow], status: str) -> None:
    counts = equipment_status_counts(row.status for row in inventory)
    summaries = (
        ("all", "전체 장비", len(inventory)),
        ("ok", "정상 작동", counts["ok"]),
        ("warn", "확인 필요", counts["warn"]),
        ("unk", "상태 미확인", counts["unk"]),
    )
    with st.container(key="equipment-kpis"):
        for column, (code, label, count) in zip(st.columns(4, gap="small"), summaries, strict=True):
            active = code == status
            suffix = "-active" if active else ""
            value = f"{count:,}<small>대</small>" if count is not None else "—"
            with column, st.container(key=f"equipment-kpi-{code}{suffix}", gap=None):
                st.html(
                    f'<div class="equipment-kpi-body" aria-hidden="true">'
                    f'<span class="equipment-kpi-icon">{STATUS_ICONS[code]}</span>'
                    f'<span>{label}</span><strong>{value}</strong></div>'
                )
                accessible_value = f"{count:,}대" if count is not None else "데이터 미제공"
                st.button(
                    f"{label} {accessible_value} · {'선택됨' if active else '필터 적용'}",
                    key=f"equipment-filter-{code}", on_click=_select_status, args=(code,), width="stretch",
                )
    if counts["ok"] is None:
        st.caption("기준일 상태 데이터가 빠진 장비가 있어 상태별 전체 수를 확정할 수 없습니다.")


def render_equipment(repository: Repository, selected: date) -> None:
    date_key, visit = _prepare_view(selected)
    scenario = repository.get_scenario()
    inventory = equipment_inventory(
        repository.list_devices(), repository.list_parking_zones(),
        repository.list_festivals(), repository.list_device_snapshots(date_key),
    )
    with st.container(key="equipment-page", gap="xsmall"):
        st.title("장비 현황")
        st.caption(
            f"장애인전용 주차구역 관리 장비 · 시연용 데이터 · 시연 기준 시각 {scenario['reference_time']}"
        )
        _render_summary(inventory, st.session_state[STATUS_KEY])
        with st.container(key="equipment-filters", gap=None):
            status_col, district_col = st.columns([2, 1], gap="small", vertical_alignment="bottom")
            with status_col:
                status = st.segmented_control(
                    "운영 상태", list(STATUS_LABELS), format_func=STATUS_LABELS.__getitem__,
                    required=True, key=STATUS_KEY, on_change=_clear_device_link,
                )
            with district_col:
                district = st.selectbox(
                    "지역", [ALL, *scenario["districts"]],
                    format_func=lambda value: "전체 지역" if value == ALL else value,
                    key=DISTRICT_KEY, on_change=_clear_device_link,
                )
        rows = [
            row for row in inventory
            if (status == ALL or row.status == status)
            and (district == ALL or (row.festival is not None and row.festival["district"] == district))
        ]
        device_id = st.query_params.get("device")
        linked_index = next((i for i, row in enumerate(rows) if row.device["id"] == device_id), None)
        if device_id and linked_index is None:
            st.info("현재 조건에서 연결된 장비를 찾을 수 없습니다.")
        if rows:
            _render_inventory(rows, len(inventory), visit, date_key, status, district,
                              linked_index, scenario["reference_time"])
        elif not inventory:
            st.info("등록된 관리 장비가 없습니다.")
        else:
            st.info("조건에 맞는 장비가 없어요.")


def _render_inventory(
    rows: list[EquipmentRow], total: int, visit: int, date_key: str, status: str,
    district: str, linked_index: int | None, reference_time: str,
) -> None:
    identity = sha256("\0".join(row.device["id"] for row in rows).encode()).hexdigest()[:12]
    table_key = f"equipment-table-{visit}-{date_key}-{status}-{district}-{identity}"
    initial = {"selection": {"rows": [] if linked_index is None else [linked_index]}}
    indices = st.session_state.get(table_key, initial)["selection"]["rows"]
    chosen = rows[indices[0]] if indices and 0 <= indices[0] < len(rows) else None
    with st.container(key="equipment-workspace", gap=None):
        listing, detail = st.columns([1.85, 1], gap="small") if chosen else (st.container(gap=None), None)
        with listing, st.container(key="equipment-list", gap="xsmall"):
            st.html(f'<h2>장비 목록 <span>{len(rows):,}대 / 전체 {total:,}대</span></h2>')
            st.caption("행을 선택하면 장비 상세가 열립니다.")
            frame = DataFrame([_table_row(row) for row in rows])
            tones = {_table_status(row): STATUS_TONES[row.status] for row in rows}
            styled = frame.style.set_properties(**{"background-color": "#ffffff"}).map(
                lambda value: f"color: {tones[value]}", subset=["운영 상태"],
            )
            if chosen:
                styled = styled.set_properties(subset=([indices[0]], slice(None)), **{"background-color": "#eaf2ff"})
            st.dataframe(
                styled, hide_index=True, width="stretch", height=min(400, 39 + 35 * len(rows)),
                row_height=35, selection_mode="single-row", on_select=_clear_device_link,
                key=table_key, selection_default=initial,
                column_order=["장비 ID", "설치 위치", "운영 상태", "종류", "마지막 데이터 수신", "지역", "연계 행사"],
            )
        if chosen and detail is not None:
            with detail, st.container(key="equipment-detail-panel", gap="xsmall"):
                st.button("상세 닫기", key="equipment-close", icon=":material/close:",
                          on_click=_close_detail, args=(table_key,))
                render_device_detail(
                    chosen.device, chosen.zone, chosen.festival, chosen.snapshot,
                    reference_time, equipment_style=True,
                )


if __name__ == "__main__":
    render_equipment(get_repository(), st.session_state[DEMO_DATE_KEY])
