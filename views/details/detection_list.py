# 축제와 확인 상태에 따라 선택된 탐지 기록 목록을 표시합니다.
from collections.abc import Callable, Sequence
from html import escape

import streamlit as st

from components.status import review_badge
from domain.models import Detection, ParkingZone

LIST_TITLES = {
    "all": "오늘 위반 의심 전체",
    "unc": "미확인 기록",
    "done": "확인 완료 기록",
    "prog": "현장 확인 중 기록",
}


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
        key = f"field-record-card-{record['status']}-{record['id']}" if field_style else None
        with st.container(border=True, key=key, gap="xsmall" if field_style else "small"):
            if field_style:
                st.html(
                    f'<p class="field-record-heading"><time>{escape(record["detected_time"])}</time>'
                    f'<strong>{escape(types[record["type_index"]])}</strong></p>'
                )
                review_badge(record["status"])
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
            st.caption(
                f"탐지 #{record['number']} · {zone['name'] if zone else '구역 정보 없음'}"
                f" · 신뢰도 {record['confidence_pct']}%"
            )
            if not field_style:
                review_badge(record["status"])
