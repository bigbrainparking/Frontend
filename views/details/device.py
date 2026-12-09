# 개별 장비의 설치 정보와 수신 상태 이력을 표시합니다.
from datetime import time
from html import escape

import streamlit as st

from components.status import device_status_badge, device_status_label, last_device_received
from domain.models import Device, DeviceSnapshot, Festival, ParkingZone


def render_device_detail(
    device: Device, zone: ParkingZone | None, festival: Festival | None, snapshot: DeviceSnapshot | None,
    reference_time: str, *, map_style: bool = False, equipment_style: bool = False,
) -> None:
    status = snapshot["status"] if snapshot else None
    if map_style:
        with st.container(key="mgmt-device-heading", gap=None):
            title, badge = st.columns([3, 1.65], gap="xsmall", vertical_alignment="center")
            title.html(f'<h2 class="management-section-title">{escape(device["id"])}</h2>')
            with badge:
                device_status_badge(status)
    elif equipment_style:
        with st.container(key="equipment-device-heading", gap=None):
            title, badge = st.columns([1, 1], gap="xsmall", vertical_alignment="center")
            title.html(f'<h2>{escape(device["id"])}</h2>')
            with badge:
                device_status_badge(status)
    else:
        st.subheader(device["id"])
        st.caption(f"{device['device_type']} · 시연용 장비")
    location = zone["name"] if zone else "데이터 미제공"
    if festival:
        location += f" ({festival['district']})"
    items = (
        ("설치 위치", location), ("연계 행사", festival["name"] if festival else "데이터 미제공"),
        ("설치일", device["installed_on"]), ("마지막 데이터 수신", last_device_received(snapshot)),
    )
    if map_style:
        icon = "◉" if device["device_type"] == "AI 카메라" else "⌁"
        st.html(f'<p class="mgmt-card-label">{icon} {escape(device["device_type"])} · 시연용 장비</p>'
                '<dl class="mgmt-device-info">'
                + "".join(f"<div><dt>{label}</dt><dd>{escape(value)}</dd></div>" for label, value in items)
                + "</dl>")
    elif equipment_style:
        missing = "데이터 미제공"
        fields = (
            ("장비 종류", device["device_type"]),
            ("설치일", device["installed_on"]),
            ("설치 위치", zone["name"] if zone else missing),
            ("지역", festival["district"] if festival else missing),
            ("연계 행사", festival["name"] if festival else missing),
        )
        st.html(
            '<dl class="equipment-device-info">'
            + "".join(f"<div><dt>{label}</dt><dd>{escape(value)}</dd></div>" for label, value in fields)
            + '</dl><dl class="equipment-receipt"><div><dt>마지막 데이터 수신</dt>'
            + f'<dd>{escape(last_device_received(snapshot))}</dd></div></dl>'
        )
    else:
        for label, value in items[:-1]:
            st.text(f"{label} · {value}")
    if not map_style and not equipment_style:
        device_status_badge(status)
        st.text(f"마지막 데이터 수신 · {last_device_received(snapshot)}")
    if equipment_style:
        st.html('<h3>최근 6시간 수신 상태</h3>')
    if snapshot is None:
        st.info("선택한 기준일의 수신 시각과 상태 이력이 제공되지 않았습니다.")
    else:
        if not equipment_style:
            st.markdown("**최근 6시간 수신 상태**")
        statuses = snapshot["hourly_statuses"]
        if statuses:
            start = time.fromisoformat(reference_time).hour - len(statuses) + 1
            symbols = {"ok": "✓", "warn": "!", "unk": "?"}
            cells = []
            for index, value in enumerate(statuses):
                hour = f"{(start + index) % 24:02d}시"
                symbol = symbols[value]
                heading = (
                    f'<span class="mgmt-history-icon" aria-hidden="true">{symbol}</span><strong>{hour}</strong>'
                    if map_style or equipment_style else f"<strong>{symbol} {hour}</strong>"
                )
                cells.append(f'<li class="device-history-{value}">{heading}<span>{device_status_label(value)}</span></li>')
            extra_class = " mgmt-device-history" if map_style else ""
            st.html(f'<ul class="device-history{extra_class}">{"".join(cells)}</ul>')
        else:
            st.caption("수신 상태 이력이 제공되지 않았습니다.")
    if map_style:
        with st.container(key="mgmt-device-actions"):
            request, equipment = st.columns(2, gap="xsmall")
            with request:
                _inspection_button(device["id"], stretch=True)
            equipment.page_link("views/equipment.py", label="장비 현황에서 보기", icon=":material/arrow_forward:",
                                query_params={"device": device["id"]}, width="stretch")
    else:
        _inspection_button(device["id"], stretch=equipment_style)


def _inspection_button(device_id: str, *, stretch: bool = False) -> None:
    if st.button("점검 요청", key=f"management-device-check-{device_id}", help="검토용 · 전송되지 않습니다.",
                 width="stretch" if stretch else "content"):
        st.toast("검토용 기능입니다. 실제 점검 요청은 전송되지 않습니다.")
