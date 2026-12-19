"""ADM-07 장비 상태 배지와 오른쪽 상세 패널."""
from collections.abc import Callable
from datetime import date, time
from html import escape

import streamlit as st

from components.icons import icon_image
from components.status import device_status_label, last_device_received
from domain.models import DeviceSnapshot, DeviceStatus
from domain.operations import EquipmentRow, festival_status

STATUS_ICONS = {"ok": "check", "warn": "alert", "unk": "help"}
COLORS = {"ok": "#08623F", "warn": "#7E4E00", "unk": "#4A5468"}


def status_pill(status: DeviceStatus | None) -> str:
    tone = status or "unk"
    icon = icon_image(STATUS_ICONS[tone], 14, COLORS[tone])
    return f'<span class="eq-pill eq-{tone}">{icon}{device_status_label(status)}</span>'


def received_at(snapshot: DeviceSnapshot | None) -> str:
    value = last_device_received(snapshot)
    return f"{snapshot['date']} {value}" if snapshot and snapshot["last_received_time"] else value


def _history(snapshot: DeviceSnapshot | None, reference_time: str) -> None:
    st.html('<h4>최근 6시간 수신 상태</h4>')
    if snapshot is None:
        st.info("선택한 기준일의 수신 시각과 상태 이력이 제공되지 않았습니다.")
        return
    statuses = snapshot["hourly_statuses"]
    if not statuses:
        st.caption("수신 상태 이력이 제공되지 않았습니다.")
        return
    start = time.fromisoformat(reference_time).hour - len(statuses) + 1
    cells = []
    for index, status in enumerate(statuses):
        hour = (start + index) % 24
        label = f"{hour}시대 · {device_status_label(status)}"
        cells.append(
            f'<div class="eq-{status}" title="{label}" role="img" aria-label="{label}">'
            f'{icon_image(STATUS_ICONS[status], 16, COLORS[status])}<span>{hour}시</span></div>'
        )
    st.html(f'<div class="eq-history">{"".join(cells)}</div>')


def render_equipment_detail(
    row: EquipmentRow, selected: date, reference_time: str, on_close: Callable[[], None],
) -> None:
    @st.dialog("장비 상세", width=540, position="right", on_dismiss=on_close)
    def drawer() -> None:
        device, festival = row.device, row.festival
        zone = row.zone["name"] if row.zone else "데이터 미제공"
        stage = {"up": "예정", "on": "진행 중", "end": "종료"}
        fields = (
            ("설치 위치", zone, festival["district"] if festival else ""),
            ("마지막 데이터 수신", received_at(row.snapshot), ""),
            ("연계 행사", festival["name"] if festival else "데이터 미제공",
             stage[festival_status(festival, selected)] if festival else ""),
            ("설치일", device["installed_on"], "시연용"),
        )
        cards = "".join(
            f"<div><span>{label}</span><b>{escape(value)}</b><small>{escape(note)}</small></div>"
            for label, value, note in fields
        )
        with st.container(key="equipment-drawer", gap=None):
            st.html(
                f'<div class="eq-identity"><div><h3>{escape(device["id"])}</h3>'
                f'<p>{escape(device["device_type"])} · {escape(zone)}</p></div>{status_pill(row.status)}</div>'
                f'<div class="eq-banner">{icon_image("info", 16, "#5B4300")}'
                '<span>시연용 데이터 · 실제 장비 상태 연동 여부 미확정</span></div>'
                f'<div class="eq-grid">{cards}</div>'
            )
            _history(row.snapshot, reference_time)
            if st.button("점검 요청 **검토용**", key=f"management-device-check-{device['id']}",
                         help="검토용 · 전송되지 않습니다."):
                st.toast("검토용 기능입니다. 실제 점검 요청은 전송되지 않습니다.")

    drawer()
