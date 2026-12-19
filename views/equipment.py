# 장비 상태 요약과 필터가 적용된 장비 목록을 표시합니다.
from datetime import date
from html import escape

import streamlit as st

from components.icons import icon_image
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.status import device_status_label
from data.provider import get_repository
from data.repository import Repository
from domain.operations import EquipmentRow, equipment_inventory, equipment_status_counts
from views.details.equipment import STATUS_ICONS, received_at, render_equipment_detail, status_pill

ALL = "all"
STATUS_LABELS = {ALL: "전체", "warn": "확인 필요", "unk": "상태 미확인", "ok": "정상 작동"}
STATUS_KEY = "equipment_status_filter"
DISTRICT_KEY = "equipment_district_filter"
ENTRY_KEY = "equipment_entry_context"
DATE_KEY = "equipment_view_date"
COLUMNS = ("장비", "종류", "설치 위치", "지역", "운영 상태", "마지막 데이터 수신", "연계 행사")
SEARCH = "equipment_search"
SORT = "equipment_sort"
DESC = "equipment_desc"


def _open_device(identifier: str) -> None:
    st.query_params["device"] = identifier


def _clear_device_link() -> None:
    if "device" in st.query_params:
        del st.query_params["device"]


def _prepare_view(selected: date) -> str:
    route = st.session_state.get(ROUTE_VISIT_KEY)
    requested = st.query_params.get("status", ALL)
    initial = requested if requested in STATUS_LABELS else ALL
    entry = (route, initial)
    if st.session_state.get(ENTRY_KEY) != entry:
        st.session_state[ENTRY_KEY] = entry
        st.session_state[STATUS_KEY] = ALL if st.query_params.get("device") else initial
        st.session_state[DISTRICT_KEY] = ALL
        for key in (SEARCH, SORT, DESC):
            st.session_state.pop(key, None)
    previous = st.session_state.get(DATE_KEY)
    if previous is not None and previous[0] == route and previous[1] != selected:
        _clear_device_link()
    st.session_state[DATE_KEY] = (route, selected)
    return selected.isoformat()


def _table_row(row: EquipmentRow) -> dict[str, str]:
    missing = "데이터 미제공"
    return {
        "장비": row.device["id"],
        "종류": row.device["device_type"],
        "설치 위치": row.zone["name"] if row.zone else missing,
        "지역": row.festival["district"] if row.festival else missing,
        "운영 상태": device_status_label(row.status),
        "마지막 데이터 수신": received_at(row.snapshot),
        "연계 행사": row.festival["short_name"] if row.festival else missing,
    }


def _select_status(status: str) -> None:
    if st.session_state[STATUS_KEY] != status:
        st.session_state[STATUS_KEY] = status
        _clear_device_link()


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
            icon = icon_image(STATUS_ICONS[code], 16, "#596379") if code != ALL else ""
            value = f"{count:,}<small>대</small>" if count is not None else "—"
            with column, st.container(key=f"equipment-kpi-{code}", gap=None, height="stretch"):
                st.html(
                    f'<div class="equipment-kpi-body" aria-hidden="true">'
                    f'<span>{icon}{label}</span><strong>{value}</strong></div>'
                )
                accessible_value = f"{count:,}대" if count is not None else "데이터 미제공"
                st.button(
                    f"{label} {accessible_value} · {'선택됨' if active else '필터 적용'}",
                    key=f"equipment-filter-{code}", on_click=_select_status, args=(code,), width="stretch",
                )
    if counts["ok"] is None:
        st.caption("기준일 상태 데이터가 빠진 장비가 있어 상태별 전체 수를 확정할 수 없습니다.")


def _filters(districts: list[str]) -> tuple[str, str]:
    with st.container(key="equipment-filters", width="content", horizontal=True, vertical_alignment="center", gap="xsmall"):
        status = st.segmented_control(
            "운영 상태", list(STATUS_LABELS), format_func=STATUS_LABELS.__getitem__,
            required=True, key=STATUS_KEY, on_change=_clear_device_link, label_visibility="collapsed",
        )
        with st.container(key="equipment-region", width=164, gap=None):
            st.html(icon_image("pin", 16, "#0E1630"))
            district = st.selectbox(
                "지역", [ALL, *districts], label_visibility="collapsed",
                format_func=lambda value: "전체 지역" if value == ALL else value,
                key=DISTRICT_KEY, on_change=_clear_device_link,
            )
    return status, district


def _list_tools(rows: list[EquipmentRow]) -> list[EquipmentRow]:
    with st.popover("목록 도구", icon=":material/tune:"):
        query = st.text_input("목록 검색", key=SEARCH, on_change=_clear_device_link).strip().casefold()
        column = st.selectbox("정렬 기준", ["기본 순서", *COLUMNS], key=SORT, on_change=_clear_device_link)
        reverse = st.checkbox("내림차순", key=DESC, on_change=_clear_device_link)
        records = [(row, _table_row(row)) for row in rows]
        if query:
            records = [(row, data) for row, data in records if query in " ".join(data.values()).casefold()]
        if column in COLUMNS:
            records.sort(key=lambda item: item[1][column], reverse=reverse)
        elif reverse:
            records.reverse()
        st.caption(f"검색 결과 {len(records):,}대 / 필터 적용 {len(rows):,}대")
        if records:
            with st.expander("표 도구 · 전체 화면 및 다운로드"):
                st.dataframe([data for _, data in records], hide_index=True, width="stretch")
    return [row for row, _ in records]


def _render_list(rows: list[EquipmentRow], selected_id: str | None) -> None:
    with st.container(key="equipment-list", gap=None):
        headers = "".join(f"<span>{label}</span>" for label in COLUMNS)
        st.html(f'<div class="eq-line eq-head">{headers}</div>')
        for row in rows:
            identifier = row.device["id"]
            selected = " eq-selected" if identifier == selected_id else ""
            cells = "".join(
                status_pill(row.status) if label == "운영 상태" else f"<span>{escape(value)}</span>"
                for label, value in _table_row(row).items()
            )
            with st.container(key=f"equipment-row-{identifier}", gap=None):
                st.html(f'<div class="eq-line{selected}">{cells}</div>')
                st.button(
                    f"{identifier} 장비 상세", key=f"equipment-open-{identifier}", width="stretch",
                    on_click=_open_device, args=(identifier,),
                )


def render_equipment(repository: Repository, selected: date) -> None:
    date_key = _prepare_view(selected)
    scenario = repository.get_scenario()
    inventory = equipment_inventory(
        repository.list_devices(), repository.list_parking_zones(),
        repository.list_festivals(), repository.list_device_snapshots(date_key),
    )
    with st.container(key="equipment-page"):
        st.html(
            '<div class="eq-title"><h1>장비 현황</h1>'
            f'장애인전용 주차구역 관리 장비 {len(inventory):,}대 · 평상시 관리</div>'
        )
        st.html(
            f'<div class="eq-banner">{icon_image("info", 20, "#5B4300")}'
            '<span><b>시연용 데이터</b> — 실제 장비 운영 상태 데이터의 확보 여부는 아직 확정되지 않았습니다. '
            f'수신 시각은 시연 기준 시각({escape(scenario["reference_time"])})을 기준으로 만든 예시입니다.</span></div>'
        )
        _render_summary(inventory, st.session_state[STATUS_KEY])
        with st.container(horizontal=True, vertical_alignment="center", gap="xsmall", key="equipment-controls"):
            status, district = _filters(scenario["districts"])
            rows = _list_tools([
                row for row in inventory if (status == ALL or row.status == status)
                and (district == ALL or (row.festival and row.festival["district"] == district))
            ])
        device_id = st.query_params.get("device")
        chosen = next((row for row in rows if row.device["id"] == device_id), None)
        if device_id and not chosen:
            st.info("현재 조건에서 연결된 장비를 찾을 수 없습니다.")
        if rows:
            _render_list(rows, device_id)
        else:
            st.info("조건에 맞는 장비가 없어요." if inventory else "등록된 관리 장비가 없습니다.")
        if chosen:
            render_equipment_detail(chosen, selected, scenario["reference_time"], _clear_device_link)


if __name__ == "__main__":
    render_equipment(get_repository(), st.session_state[DEMO_DATE_KEY])
