# 주차구역 상태와 연결된 장비 및 탐지 기록 상세를 표시합니다.
from collections import Counter
from collections.abc import Callable
from html import escape

import streamlit as st

from components.cards import field_numbers
from components.status import device_status_badge, device_status_label, field_zone_badge, last_device_received
from domain.models import DeviceSnapshot, Festival
from domain.operations import FieldZone
from views.details.detection_list import render_detection_rows


def render_zone_detail(
    row: FieldZone, festival: Festival, snapshots: dict[str, DeviceSnapshot],
    types: list[str], on_open: Callable[[str], None],
    *, display_status: str | None = None, show_records: bool = True,
    on_device: Callable[[str], None] | None = None,
    field_style: bool = False,
    map_style: bool = False,
) -> None:
    if field_style or map_style:
        _render_field_zone(
            row, festival, snapshots, types, on_open, display_status or row.priority.status,
            show_records=show_records, on_device=on_device, field_style=field_style,
        )
        return
    zone = row.zone
    st.subheader(zone["name"])
    location = f"{festival['short_name']} · {festival['district']}"
    st.caption(f"{location} · 장애인전용 {zone['accessible_spaces']}면")
    field_zone_badge(display_status or row.priority.status)
    if show_records:
        counts = Counter(record["status"] for record in row.records)
        totals = (("위반 의심", len(row.records), "건", "all"),
                  ("미확인", counts["unc"], "건", "unc"), ("확인 완료", counts["done"], "건", "done"))
        for column, (label, value, _, _) in zip(st.columns(3), totals, strict=True):
            column.metric(label, value)

    st.markdown("**관리 장비**")
    if not row.devices:
        st.caption("설치된 장비가 없습니다.")
    for device in row.devices:
        snapshot = snapshots.get(device["id"])
        status = device_status_label(snapshot["status"] if snapshot else None)
        label = f"{device['id']} · {device['device_type']} · {status}"
        if on_device:
            st.button(label, key=f"management-zone-device-{device['id']}",
                      on_click=on_device, args=(device["id"],), width="stretch")
        else:
            st.text(label)
        if snapshot:
            st.caption(f"마지막 수신 · {snapshot['last_received_time'] or '수신 기록 없음'}")

    if not show_records:
        st.caption("이 기준일에는 진행 중인 축제의 탐지 기록을 조회할 수 있습니다.")
        return
    st.markdown(f"**오늘 위반 의심 기록 {len(row.records)}건**")
    _render_records(row, types, on_open)


def _render_field_zone(
    row: FieldZone, festival: Festival, snapshots: dict[str, DeviceSnapshot],
    types: list[str], on_open: Callable[[str], None], status: str,
    *, show_records: bool, on_device: Callable[[str], None] | None, field_style: bool,
) -> None:
    zone = row.zone
    with st.container(key="field-zone-summary", gap="xsmall"):
        label, badge = st.columns([4, 1.4], vertical_alignment="center", gap="xsmall")
        label.html(
            '<div class="field-zone-identity">'
            f'<h2 class="field-section-title">{escape(zone["name"])}</h2>'
            f'<p>{escape(festival["short_name"])} · {escape(festival["district"])}</p></div>'
        )
        with badge:
            field_zone_badge(status)
        counts = Counter(record["status"] for record in row.records)
        st.html(field_numbers((("장애인전용 주차면", zone["accessible_spaces"], "면", "neutral"),)))
        if show_records:
            st.html(field_numbers((
                ("위반 의심", len(row.records), "건", "all"),
                ("미확인", counts["unc"], "건", "unc"),
                ("확인 완료", counts["done"], "건", "done"),
            )))

    with st.container(key="field-zone-equipment", gap="xsmall"):
        st.html('<h3 class="field-section-title">관리 장비</h3>')
        if not row.devices:
            st.caption("설치된 장비가 없습니다.")
        for device in row.devices:
            snapshot = snapshots.get(device["id"])
            with st.container(key=f"field-device-card-{device['id']}", gap="xsmall"):
                icon = "videocam" if device["device_type"] == "AI 카메라" else "sensors"
                with st.container(horizontal=True, gap="xsmall", vertical_alignment="center"):
                    st.markdown(f":material/{icon}: **{device['device_type']}**", width="content")
                    device_status_badge(snapshot["status"] if snapshot else None)
                st.text(device["id"])
                st.caption(f"마지막 데이터 수신 · {last_device_received(snapshot)}")
                if on_device:
                    st.button("장비 상세 보기", key=f"management-zone-device-{device['id']}",
                              on_click=on_device, args=(device["id"],), icon=":material/arrow_forward:")

    with st.container(key="field-zone-records", gap="xsmall"):
        if show_records:
            st.html(f'<h3 class="field-section-title">오늘 위반 의심 기록 {len(row.records)}건</h3>')
            _render_records(row, types, on_open, field_style=field_style)
        else:
            st.caption("이 기준일에는 진행 중인 축제의 탐지 기록을 조회할 수 있습니다.")


def _render_records(
    row: FieldZone, types: list[str], on_open: Callable[[str], None], *, field_style: bool = False,
) -> None:
    rank = {"unc": 0, "prog": 1, "done": 2}
    recent_first = sorted(row.records, key=lambda record: record["detected_time"], reverse=True)
    ordered = sorted(recent_first, key=lambda record: rank[record["status"]])
    render_detection_rows(ordered, {row.zone["id"]: row.zone}, types, on_open, field_style=field_style)
