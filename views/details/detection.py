# 위반 의심 기록 상세와 담당자의 확인 결과, 메모, 처리 이력을 표시합니다.
from html import escape
from typing import cast

import streamlit as st

from components.status import review_badge
from data.review_session import save_review
from domain.models import Detection, DetectionStatus, Festival, ParkingZone, Scenario
from domain.operations import (
    DETECTION_STATUS_LABELS, append_detection_log, change_detection_result, change_detection_status,
)


def _save_status(record: Detection, key: str, at: str) -> None:
    status = cast(DetectionStatus, st.session_state[key])
    save_review(change_detection_status(record, status, at))


def _save_result(record: Detection, key: str, labels: list[str], at: str) -> None:
    index = st.session_state[key]
    if index is not None:
        save_review(change_detection_result(record, index, labels[index], at))


def _detail_value(label: str, value: str, context: str | None = None) -> None:
    with st.container(gap=None):
        st.caption(label)
        st.text(value)
        if context:
            st.caption(context)


def render_detection_detail(
    record: Detection, festival: Festival, zone: ParkingZone | None, scenario: Scenario,
    *, editable: bool = True, image: bytes | str | None = None,
) -> None:
    if not editable:
        _render_map_detection(record, festival, zone, scenario)
        return

    with st.container(key="adm04-detail", gap="small"):
        with st.container(key="adm04-header", gap="xsmall"):
            title, badge = st.columns([3, 1.3], gap="xsmall", vertical_alignment="center")
            title.html(
                '<div class="adm04-header-text"><h2>위반 의심 상세</h2>'
                f'<p>탐지 ID · {escape(record["id"])}</p></div>'
            )
            with badge:
                review_badge(record["status"])
        st.html('<p class="adm04-notice">시연용 AI 위반 의심 정보입니다. 담당자 확인 결과는 아래에 별도로 기록합니다.</p>')
        _render_image(image)
        _render_detection_information(record, festival, zone, scenario)
        _render_review_controls(record, scenario)
        _render_timeline(record)


def _render_image(image: bytes | str | None) -> None:
    if image is None:
        st.html(
            '<div class="adm04-image-empty"><span aria-hidden="true">▧</span>'
            '<p>탐지 이미지 미제공</p></div>'
        )
    else:
        with st.container(key="adm04-image", gap=None):
            st.image(image, caption="탐지 이미지", width="stretch")


def _information_card(icon: str, label: str, value: str, context: str = "", *, featured: bool = False) -> str:
    style = " adm04-information-featured" if featured else ""
    description = f'<p class="adm04-information-context">{escape(context)}</p>' if context else ""
    return (
        f'<div class="adm04-information-card{style}"><p class="adm04-information-label">'
        f'<span aria-hidden="true">{escape(icon)}</span> {escape(label)}</p>'
        f'<p class="adm04-information-value">{escape(value)}</p>{description}</div>'
    )


def _render_detection_information(
    record: Detection, festival: Festival, zone: ParkingZone | None, scenario: Scenario,
) -> None:
    confidence = record["confidence_pct"]
    st.html(
        '<div class="adm04-information">'
        + _information_card("!", "위반 의심 유형", scenario["detection_types"][record["type_index"]], featured=True)
        + '<div class="adm04-information-pair">'
        + _information_card("◷", "탐지 발생 시각", record["detected_time"], f"탐지 #{record['number']}")
        + _information_card("◉", "탐지 장비", record["device_id"] or "장비 정보 없음")
        + '</div>'
        + _information_card(
            "⌖", "발생 위치", zone["name"] if zone else "구역 정보 없음",
            f"{festival['short_name']} · {festival['district']}",
        )
        + '<div class="adm04-information-card adm04-confidence">'
        + '<p class="adm04-information-label"><span aria-hidden="true">◎</span> AI 신뢰도 · 시연용</p>'
        + f'<p class="adm04-information-value">{confidence}<small>%</small></p>'
        + f'<progress value="{confidence}" max="100" aria-label="시연용 AI 탐지 신뢰도">{confidence}%</progress>'
        + '</div></div>'
    )


def _render_timeline(record: Detection) -> None:
    with st.container(key="adm04-history", gap="xsmall"):
        st.html('<h3>현장 확인 및 처리 기록</h3>')
        if not record["logs"]:
            st.caption("확인 이력이 없습니다.")
            return
        events = []
        for log in reversed(record["logs"]):
            message = log["message"]
            if message.startswith("메모:"):
                kind = "메모"
            elif message.startswith(("확인 결과", "확인 완료")):
                kind = "확인 결과"
            elif message.startswith(("상태 변경", "현장 확인")):
                kind = "확인 상태"
            else:
                kind = "탐지 기록"
            events.append(
                f'<li><div><time>{escape(log["time"])}</time><strong>{kind}</strong></div>'
                f'<p>{escape(message)}</p></li>'
            )
        st.html(f'<ol class="adm04-timeline" aria-label="처리 기록 최근순">{"".join(events)}</ol>')


def _render_map_detection(
    record: Detection, festival: Festival, zone: ParkingZone | None, scenario: Scenario,
) -> None:
    st.subheader("위반 의심 상세")
    st.warning("AI 신뢰도와 위반 의심 탐지 정보는 시연용입니다. 담당자 확인 결과는 아래에서 별도로 기록합니다.")
    st.caption("탐지 이미지 미제공")
    with st.container(key="field-detection-metadata"):
        left, right = st.columns(2, gap="small")
        with left:
            _detail_value("탐지 발생 시각", f"{record['detected_time']} · 탐지 #{record['number']}")
            _detail_value("위반 의심 유형", scenario["detection_types"][record["type_index"]])
            _detail_value("탐지 장비", record["device_id"] or "장비 정보 없음")
        with right:
            _detail_value(
                "발생 위치", zone["name"] if zone else "구역 정보 없음",
                f"{festival['short_name']} · {festival['district']}",
            )
            _detail_value("AI 신뢰도 · 시연용", f"{record['confidence_pct']}%")
            with st.container(gap=None):
                st.caption("확인 상태")
                review_badge(record["status"])

    result = record["result_index"]
    st.markdown("**담당자 확인 결과**")
    st.text(scenario["review_results"][result] if result is not None else "확인 결과 미기록")

    st.markdown("**현장 확인 및 처리 기록**")
    for log in reversed(record["logs"]):
        st.text(f"{log['time']} · {log['message']}")


def _render_review_controls(record: Detection, scenario: Scenario) -> None:
    with st.container(key="adm04-review", gap="xsmall"):
        _render_review_form(record, scenario)


def _render_review_form(record: Detection, scenario: Scenario) -> None:
    st.html("<h3>담당자 확인 및 메모</h3>")
    st.caption("변경 내용은 현재 시연 세션에만 적용되며 서버에는 저장되지 않습니다.")
    at = scenario["reference_time"]
    status_key = f"field-review-status-{record['id']}"
    statuses = list(DETECTION_STATUS_LABELS)
    st.segmented_control(
        "확인 상태 변경", statuses, default=record["status"], required=True,
        format_func=DETECTION_STATUS_LABELS.__getitem__, key=status_key,
        on_change=_save_status, args=(record, status_key, at),
    )
    if record["status"] == "done":
        results = scenario["review_results"]
        result_key = f"field-review-result-{record['id']}"
        st.selectbox(
            "확인 결과", range(len(results)), index=record["result_index"],
            format_func=results.__getitem__, placeholder="확인 결과를 선택하세요", key=result_key,
            on_change=_save_result, args=(record, result_key, results, at),
        )
    with st.form(f"field-note-form-{record['id']}", clear_on_submit=True):
        note = st.text_area("관리 메모", height=95, key=f"field-note-{record['id']}")
        if st.form_submit_button("메모 남기기", type="primary"):
            if note.strip():
                save_review(append_detection_log(record, at, f"메모: {note.strip()}"))
                st.rerun()
            st.warning("메모 내용을 입력해 주세요.")

