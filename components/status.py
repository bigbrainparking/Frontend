# 상태 문구, 색상, 아이콘을 공통 배지로 표시합니다.
from typing import NamedTuple

import streamlit as st

from domain.models import DeviceSnapshot, DeviceStatus
from domain.operations import DETECTION_STATUS_LABELS, ZonePreparationStatus


class StatusDisplay(NamedTuple):
    label: str
    symbol: str


DASHBOARD_STATUSES = {
    "done": StatusDisplay("오늘 확인 완료", "✓"),
    "prog": StatusDisplay("현장 확인 중", "◷"),
    "warn": StatusDisplay("장비 확인 필요", "!"),
    "unk": StatusDisplay("장비 상태 미확인", "?"),
}

STATUS_ICONS = {
    "green": ":material/check_circle:",
    "orange": ":material/warning:",
    "red": ":material/error:",
    "gray": ":material/help:",
}


def status_badge(label: str, color: str, *, icon: str | None = None) -> None:
    st.badge(label, color=color, icon=icon or STATUS_ICONS[color])


def metric_value(value: int | None) -> str:
    return f"{value:,}" if value is not None else "—"


def preparation_badge(status: ZonePreparationStatus) -> None:
    label, color = {
        "uninstalled": ("장비 미설치", "orange"),
        "needs_check": ("장비 확인 필요", "orange"),
        "missing": ("데이터 없음", "gray"),
        "normal": ("점검 이상 없음", "green"),
    }[status]
    status_badge(label, color)


def device_status_label(status: DeviceStatus | None) -> str:
    return {
        "ok": "정상",
        "warn": "확인 필요",
        "unk": "상태 미확인",
        None: "상태 데이터 없음",
    }[status]


def device_status_badge(status: DeviceStatus | None) -> None:
    colors = {"ok": "green", "warn": "orange", "unk": "gray", None: "gray"}
    status_badge(device_status_label(status), colors[status])


def last_device_received(snapshot: DeviceSnapshot | None) -> str:
    if snapshot is None:
        return "데이터 미제공"
    received = snapshot["last_received_time"]
    if received is None:
        return "수신 기록 없음"
    return f"{received} (지연)" if snapshot["status"] == "warn" else received


FIELD_ZONE_LABELS = {
    "urgent": "긴급 확인",
    "prog": "확인 중",
    "ok": "정상",
    "unknown": "데이터 미확인",
}
MAP_ZONE_LABELS = {**FIELD_ZONE_LABELS, "prep": "사전 준비", "ended": "운영 종료"}


def field_zone_badge(status: str) -> None:
    colors = {"urgent": "red", "prog": "orange", "ok": "green", "unknown": "gray",
              "prep": "orange", "ended": "gray"}
    icons = {"prog": ":material/schedule:", "prep": ":material/checklist:", "ended": ":material/flag:"}
    status_badge(MAP_ZONE_LABELS[status], colors[status], icon=icons.get(status))


def review_badge(status: str) -> None:
    colors = {"unc": "red", "prog": "orange", "done": "green"}
    status_badge(
        DETECTION_STATUS_LABELS[status], colors[status],
        icon=":material/schedule:" if status == "prog" else None,
    )
