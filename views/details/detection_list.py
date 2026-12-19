# 축제와 확인 상태에 따라 선택된 탐지 기록 목록을 표시합니다.
from collections.abc import Callable, Sequence
from html import escape

import streamlit as st

from components.icons import icon_image
from components.status import review_badge
from domain.models import Detection, ParkingZone
from domain.operations import DETECTION_STATUS_LABELS

LIST_TITLES = {
    "all": "오늘 위반 의심 전체",
    "unc": "미확인 기록",
    "done": "확인 완료 기록",
    "prog": "현장 확인 중 기록",
}

REVIEW_ICONS = {"unc": ("alert", "#B0141B"), "prog": ("clock", "#7E4E00"), "done": ("check", "#08623F")}


def render_detection_rows(
    records: Sequence[Detection],
    zones: dict[str, ParkingZone],
    types: list[str],
    on_open: Callable[[str], None],
    *, field_style: bool = False,
) -> None:
    if not records:
        st.info("해당하는 기록이 없어요.")
        return
    for record in records:
        zone = zones.get(record["zone_id"])
        label = types[record["type_index"]]
        metadata = (
            f"탐지 #{record['number']} · {zone['name'] if zone else '구역 정보 없음'}"
            f" · 신뢰도 {record['confidence_pct']}%"
        )
        key = f"field-record-card-{record['status']}-{record['id']}" if field_style else None
        with st.container(border=not field_style, key=key, gap=None if field_style else "small"):
            if field_style:
                status = record["status"]
                icon, ink = REVIEW_ICONS[status]
                st.html(
                    '<div class="field-drawer-record">'
                    f'<time>{escape(record["detected_time"])}</time>'
                    f'<div><strong>{escape(label)}</strong><small>{escape(metadata)}</small></div>'
                    f'<span class="field-drawer-badge field-drawer-badge-{status}">'
                    f'{icon_image(icon, 14, ink)}{DETECTION_STATUS_LABELS[status]}</span></div>'
                )
            button_label = (
                f"탐지 #{record['number']} 상세 보기" if field_style
                else f"{record['detected_time']} · {types[record['type_index']]}"
            )
            st.button(
                button_label,
                key=f"field-open-record-{record['id']}",
                on_click=on_open,
                args=(record["id"],),
                width="stretch",
            )
            if not field_style:
                st.caption(metadata)
                review_badge(record["status"])
