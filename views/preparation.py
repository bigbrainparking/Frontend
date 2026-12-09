# 예정 축제 목록, 관리 대상 구역, 준비 체크리스트 화면을 담당합니다.
from datetime import date
from html import escape

import streamlit as st

from components.cards import preparation_card, readiness_ring
from components.layout import DEMO_DATE_KEY
from components.schematic_map import preparation_map
from components.status import device_status_label, preparation_badge
from data.provider import get_repository
from data.repository import Repository
from domain.models import DeviceSnapshot, Festival
from domain.operations import FestivalPreparation, preparation_overview, readiness_percent

SELECTION_KEY = "prep_selected_festival"
CHECKLIST_KEY = "prep_session_checklists"


def _period(festival: Festival, *, detailed: bool = False) -> str:
    start = date.fromisoformat(festival["start_date"])
    end = date.fromisoformat(festival["end_date"])
    if detailed:
        return f"{start.month}월 {start.day}일 ~ {end.month}월 {end.day}일 ({(end - start).days + 1}일)"
    return f"{start.month}.{start.day}~{end.month}.{end.day}"


def _set_selection(festival_id: str) -> None:
    st.session_state[SELECTION_KEY] = (st.session_state[DEMO_DATE_KEY].isoformat(), festival_id)


def _show_list() -> None:
    st.session_state.pop(SELECTION_KEY, None)


def _checks(item: FestivalPreparation, date_key: str) -> tuple[bool, ...] | None:
    if item.checklist is None:
        return None
    state_key = (date_key, item.festival["id"])
    saved = st.session_state.get(CHECKLIST_KEY, {}).get(state_key)
    return saved if saved is not None and len(saved) == len(item.checklist) else item.checklist


def _update_check(
    state_key: tuple[str, str], defaults: tuple[bool, ...], index: int, widget_key: str
) -> None:
    saved = st.session_state.setdefault(CHECKLIST_KEY, {})
    checked = list(saved.get(state_key, defaults))
    checked[index] = st.session_state[widget_key]
    saved[state_key] = tuple(checked)


def _detail_metrics(items: tuple[tuple[str, int | None, str], ...]) -> str:
    cells = []
    for label, value, unit in items:
        count = "데이터 미제공" if value is None else f"{value}<small>{escape(unit)}</small>"
        style = ' class="prep-detail-missing"' if value is None else ""
        cells.append(f"<div><dt>{escape(label)}</dt><dd{style}>{count}</dd></div>")
    return f'<dl class="prep-detail-metrics">{"".join(cells)}</dl>'


def _render_checklist(item: FestivalPreparation, date_key: str, labels: list[str]) -> None:
    with st.container(key="prep-checklist"):
        st.subheader("관리 준비 체크리스트")
        st.caption("체크 변경은 이 시연 세션에만 적용됩니다. 서버에는 저장되지 않습니다.")
        checks = _checks(item, date_key)
        if checks is None:
            st.warning("이 축제의 기준일 체크리스트 데이터가 없습니다.")
            return
        completed = sum(checks)
        metrics = _detail_metrics((
            ("전체 준비", len(checks), "개"),
            ("준비 완료", completed, "개"),
            ("남은 준비", len(checks) - completed, "개"),
        ))
        st.html(f'<div class="prep-check-summary">{readiness_ring(readiness_percent(checks))}{metrics}</div>')
        state_key = (date_key, item.festival["id"])
        for index, (label, checked) in enumerate(zip(labels, checks, strict=True)):
            widget_key = f"prep-check-{date_key}-{item.festival['id']}-{index}"
            # 안정된 초기값을 사용하고, 페이지 이동으로 위젯이 정리되면 저장된 값으로 복원합니다.
            if widget_key not in st.session_state:
                st.session_state[widget_key] = checked
            state = "done" if checked else "pending"
            with st.container(key=f"prep-task-{state}-{index}", gap=None):
                task, status = st.columns([4, 1], gap="small", vertical_alignment="center")
                task.checkbox(
                    label,
                    key=widget_key,
                    on_change=_update_check,
                    args=(state_key, checks, index, widget_key),
                )
                status.caption("완료" if checked else "미완료")


def _render_zones(item: FestivalPreparation, snapshots: dict[str, DeviceSnapshot]) -> None:
    with st.container(key="prep-zones"):
        heading = "관리 대상 주차구역"
        if item.zones:
            heading += f" {len(item.zones)}곳"
        st.subheader(heading)
        if not item.zones:
            st.warning("이 축제의 주차구역 데이터가 없습니다.")
            return
        preparation_map(item, snapshots)
        for number, row in enumerate(item.zones, 1):
            zone = row.zone
            with st.container(key=f"prep-zone-{row.status}-{zone['id']}", gap="xsmall"):
                with st.container(horizontal=True, vertical_alignment="center", gap="xsmall"):
                    st.html(
                        f'<h3 class="prep-zone-title"><span aria-hidden="true">P</span>'
                        f'{number}. {escape(zone["name"])}</h3>', width="content",
                    )
                    preparation_badge(row.status)
                st.html(_detail_metrics((
                    ("장애인전용", zone["accessible_spaces"], "면"),
                    ("설치 장비", len(row.devices), "대"),
                    ("지난 회차 위반 의심", row.past_count, "건"),
                )))
                if row.devices:
                    with st.expander(f"{zone['name']} 장비 상세"):
                        for device in row.devices:
                            snapshot = snapshots.get(device["id"])
                            state = device_status_label(snapshot["status"] if snapshot else None)
                            st.text(f"{device['id']} · {device['device_type']} · {state}")
                            if snapshot:
                                received = snapshot["last_received_time"] or "수신 기록 없음"
                                st.caption(f"마지막 수신 {received}")


def _render_review(item: FestivalPreparation) -> None:
    with st.expander("검토용 기능 · 미확정"):
        st.markdown("**관리 인력 배치**")
        st.caption("구역별 현장 확인 인력 배치안을 검토합니다.")
        st.markdown("**임시 장애인전용 주차구역 확보**")
        uninstalled = sum(row.status == "uninstalled" for row in item.zones)
        if uninstalled:
            st.caption(f"장비 미설치 구역 {uninstalled}곳 주변의 임시 구역 지정을 검토합니다.")
        else:
            st.caption("행사장 주변 임시 구역 지정을 검토합니다.")
        if st.button("검토 의견 남기기", key="prep-review"):
            st.toast("검토용입니다. 실제 배치·확보 요청은 전송되지 않습니다.")


def render_preparation(repository: Repository, selected: date) -> None:
    date_key = selected.isoformat()
    festivals = repository.list_festivals()
    snapshots = repository.list_device_snapshots(date_key)
    preparation = repository.get_preparation(date_key)
    items = preparation_overview(
        selected, festivals, repository.list_parking_zones(), repository.list_devices(),
        snapshots, preparation,
    )
    selection = st.session_state.get(SELECTION_KEY)
    chosen = next((item for item in items if selection == (date_key, item.festival["id"])), None)
    if chosen is None:
        _show_list()

    with st.container(key="preparation-page"):
        if chosen:
            st.button("사전 준비 목록", icon=":material/arrow_back:", on_click=_show_list)
            with st.container(
                key="prep-detail-title", horizontal=True, vertical_alignment="center", gap="small"
            ):
                st.html(
                    f'<p class="prep-dday"><small>시작까지</small>D-{chosen.days_until_start}</p>',
                    width="content",
                )
                with st.container(key="prep-detail-heading", width="content", gap="xsmall"):
                    st.title(chosen.festival["name"])
                    festival = chosen.festival
                    st.html(
                        '<div class="prep-detail-meta">'
                        f'<p><strong>장소</strong> {escape(festival["district"])} · {escape(festival["venue"])}</p>'
                        f'<p><strong>행사 기간</strong> {escape(_period(festival, detailed=True))}</p>'
                        '</div>'
                    )
            with st.container(key="prep-detail"):
                zones, tasks = st.columns([1.18, 1], gap="small")
                with zones:
                    _render_zones(chosen, {row["device_id"]: row for row in snapshots})
                with tasks:
                    _render_checklist(chosen, date_key, preparation["checklist_items"])
                    _render_review(chosen)
            return

        st.title("사전 준비")
        if not festivals:
            st.warning("축제 일정 데이터가 없습니다.")
            return
        if not items:
            st.info("예정된 축제가 없어요. 기준일로부터 45일 안에 시작하는 축제가 없습니다.")
            st.page_link("views/results.py", label="운영 결과 보기", icon=":material/arrow_forward:")
            return
        st.caption(f"다가오는 축제 {len(items)}개 · 축제를 선택하면 준비할 일을 볼 수 있어요")
        grid = st.grid(2 if len(items) > 1 else 1, min_column_width=330, gap="small", key="prep-list")
        for index, item in enumerate(items):
            featured = index == 0
            with grid.cell(row_span=2 if featured and len(items) > 2 else 1):
                _render_card(item, date_key, featured=featured)


def _render_card(item: FestivalPreparation, date_key: str, *, featured: bool = False) -> None:
    preparation_card(
        item, readiness_percent(_checks(item, date_key)), _period(item.festival),
        featured=featured, on_select=_set_selection,
    )


if __name__ == "__main__":
    render_preparation(get_repository(), st.session_state[DEMO_DATE_KEY])
