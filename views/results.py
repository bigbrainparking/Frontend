# 종료 축제 목록과 행사별 운영 결과 보고서를 표시합니다.
from collections import Counter, defaultdict
from datetime import date
from html import escape

import streamlit as st

from components.charts import render_report_bars, render_report_zone_bars
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
from components.status import status_badge
from data.provider import get_repository
from data.report_session import mark_report_read, read_report_ids
from data.repository import Repository
from domain.models import Festival
from domain.reporting import FestivalReport, build_festival_report, ended_festivals, report_notes

REPORT_PARAM = "festival"
CONTEXT_KEY = "results_report_context"


def _open_report(festival_id: str) -> None:
    st.query_params[REPORT_PARAM] = festival_id


def _close_report() -> None:
    if REPORT_PARAM in st.query_params:
        del st.query_params[REPORT_PARAM]


def _period(festival: Festival) -> str:
    return f"{festival['start_date']} ~ {festival['end_date']}"


def _measure(label: str, value: int | None, unit: str, tone: str, icon: str = "") -> str:
    suffix = f"<small>{escape(unit)}</small>" if value is not None else ""
    marker = f'<span aria-hidden="true">{escape(icon)}</span> ' if icon else ""
    return (
        f'<div class="report-measure report-measure-{tone}"><dt>{marker}{escape(label)}</dt>'
        f'<dd>{f"{value:,}" if value is not None else "—"}{suffix}</dd></div>'
    )


def _review_rate(report: FestivalReport, *, detailed: bool = False) -> str:
    percent = report.review_percent
    label = "담당자 확인율" if detailed else "확인율"
    if percent is None:
        reason = "탐지 0건" if report.totals is not None else "집계 데이터 없음"
        return f'<p class="report-rate-empty">{label} · {reason}</p>'
    if detailed:
        return (
            '<div class="report-rate report-rate-compact">'
            f'<span>{label}</span><progress aria-label="{label}" value="{percent}" max="100">{percent}%</progress>'
            f'<strong>{percent}%</strong></div>'
        )
    return (
        '<div class="report-rate">'
        f'<p>{label}<strong>{percent}%</strong></p>'
        f'<progress aria-label="{label}" value="{percent}" max="100">{percent}%</progress>'
        '</div>'
    )


def _card(festival: Festival, report: FestivalReport, selected: date, read: bool) -> None:
    suffix = "read" if read else "unread"
    with st.container(key=f"results-card-{suffix}-{festival['id']}", gap="xsmall", height="stretch"):
        status_badge("열람 완료" if read else "미열람", "green" if read else "orange")
        elapsed = (selected - date.fromisoformat(festival["end_date"])).days
        totals = report.totals
        st.html(
            '<div class="report-card-body">'
            f'<h3>{escape(festival["name"])}</h3>'
            f'<p>{escape(festival["district"])} · 종료 {elapsed}일 경과</p>'
            f'<p>{escape(_period(festival))}</p>'
            '<dl class="report-card-numbers">'
            + _measure("총 위반 의심", totals.total if totals else None, "건", "total")
            + _measure("확인 완료", totals.completed if totals else None, "건", "done")
            + _measure("미확인", totals.unreviewed if totals else None, "건", "pending")
            + '</dl>' + _review_rate(report) + '</div>'
        )
        st.button(
            "결과 보고서 보기", key=f"results-open-{festival['id']}", icon=":material/arrow_forward:",
            on_click=_open_report, args=(festival["id"],), width="stretch",
        )


def _render_report(
    repository: Repository, festival: Festival,
) -> None:
    festival_id = festival["id"]
    zones = repository.list_parking_zones(festival_id)
    device_counts = Counter(device["zone_id"] for device in repository.list_devices())
    report = build_festival_report(festival, repository.list_daily_summaries(festival_id), zones)
    mark_report_read(festival_id)
    with st.container(key="results-heading", gap="xsmall"):
        heading, actions = st.columns([3, 2], gap="small", vertical_alignment="center")
        with heading:
            st.html(
                '<div class="report-heading-text">'
                f'<h1>{escape(festival["name"])} 결과 보고서</h1>'
                f'<p><span>운영 기간 · {escape(_period(festival))} ({len(report.days)}일)</span>'
                f'<span>장소 · {escape(festival["district"])} {escape(festival["venue"])}</span></p></div>'
            )
        with actions, st.container(horizontal=True, horizontal_alignment="right", gap="xsmall"):
            st.button("운영 결과 목록", key="results-back", icon=":material/arrow_back:", on_click=_close_report)
            st.button(
                "보고서 다운로드 · 검토용", key="results-download", icon=":material/download:",
                help="시안의 검토용 기능으로 실제 파일을 생성하지 않습니다.", on_click=_show_download_notice,
            )

    totals = report.totals
    if totals is None:
        st.warning("일별 집계가 누락되어 행사 전체의 탐지·확인 수치를 표시할 수 없습니다.")
    kpis = (
        ("총 위반 의심", totals.total if totals else None, "건", "total", "◎"),
        ("확인 완료", totals.completed if totals else None, "건", "done", "✓"),
        ("미확인", totals.unreviewed if totals else None, "건", "pending", "!"),
        ("탐지가 가장 많은 시간", report.peak_hour, "시", "peak", "◷"),
    )
    with st.container(key="results-kpis"):
        st.html(f'<dl class="report-kpis">{"".join(_measure(*item) for item in kpis)}</dl>')
    with st.container(key="results-panel-rate", gap="xsmall"):
        st.html(_review_rate(report, detailed=True))
    _render_charts(report, device_counts)
    with st.container(key="results-report-tables", gap=None):
        _render_report_tables(report, device_counts)
    st.caption(
        "축제 운영일 전체의 일별 시연 집계 · AI 위반 의심과 담당자 확인을 구분합니다. "
        "현장 확인 변경은 일별 집계에 반영되지 않으며, 열람 상태는 현재 세션에만 유지됩니다."
    )


def _show_download_notice() -> None:
    st.toast("검토용 기능입니다. 실제 보고서 파일은 생성되지 않습니다.")


def _render_charts(report: FestivalReport, device_counts: Counter[str]) -> None:
    with st.container(key="results-chart-grid", gap="xsmall"):
        daily, hourly = st.columns([1, 2], gap="xsmall")
        with daily, st.container(key="results-panel-daily", gap=None):
            st.html('<h2 class="report-panel-title">일자별 위반 의심 탐지</h2>')
            render_report_bars(
                [(f"{day.month}.{day.day}", row["total"]) for day, row in report.days if row is not None],
                category="일자",
            )
        with hourly, st.container(key="results-panel-hourly", gap=None):
            st.html('<h2 class="report-panel-title">시간대별 탐지</h2>')
            render_report_bars(
                [(f"{index}시", count) for index, count in enumerate(report.hourly_counts or (), 9)],
                category="시간대",
            )
        zones, notes = st.columns([1, 1.1], gap="xsmall")
        with zones, st.container(key="results-panel-zones", gap=None):
            st.html('<h2 class="report-panel-title">구역별 탐지</h2>')
            render_report_zone_bars([(zone["name"], count) for zone, count in report.zone_counts])
        with notes, st.container(key="results-panel-notes", gap="xsmall"):
            st.html(
                '<h2 class="report-panel-title">다음 행사 관리 참고사항</h2>'
                '<p class="report-panel-caption">시연 집계 기반 · 검토용 참고 정보</p>'
            )
            uninstalled = [zone for zone, _ in report.zone_counts if not device_counts[zone["id"]]]
            notes = report_notes(report, uninstalled)
            if not notes:
                st.caption("참고사항을 표시할 집계 데이터가 없습니다.")
            cells = []
            for title, body in notes:
                icon, label = _note_heading(title)
                body = _compact_note(label, body)
                variant = " report-note-extra" if title.startswith("장비 미설치") else " report-note-pending" if title.startswith("미확인") else ""
                cells.append(
                    f'<div class="report-note{variant}">'
                    f'<p><span aria-hidden="true">{icon}</span> {label}</p>'
                    f'<strong>{escape(title)}</strong><p>{escape(body)}</p></div>'
                )
            if cells:
                st.html(f'<div class="report-note-grid">{"".join(cells)}</div>')


def _note_heading(title: str) -> tuple[str, str]:
    if title.startswith("장비 미설치"):
        return "◉", "장비 설치 검토"
    if title.startswith("미확인"):
        return "!", "미확인 기록 현황"
    if " 하루 " in title:
        return "▤", "최다 탐지 일자"
    if "시~" in title:
        return "◷", "집중 관리 시간대"
    return "⌖", "우선 관리 검토 구역"


def _compact_note(label: str, body: str) -> str:
    if label == "미확인 기록 현황" and body.startswith("행사 종료 후"):
        return "행사 종료 후 기록 정리 절차 점검"
    return {
        "집중 관리 시간대": "현장 순회 집중 검토",
        "우선 관리 검토 구역": "안내 표지 보강·사전 홍보 검토",
        "최다 탐지 일자": "같은 요일·일정에 현장 확인 확대 검토",
    }.get(label, body)


def _render_report_tables(report: FestivalReport, device_counts: Counter[str]) -> None:
    daily, zones = st.columns(2, gap="xsmall")
    with daily.expander("일자별 집계 표"):
        st.caption("단위: 건")
        st.table([
            {
                "일자": day.isoformat(),
                "위반 의심": str(row["total"]) if row is not None else "데이터 없음",
                "확인 완료": str(row["completed"]) if row is not None else "데이터 없음",
                "미확인": str(row["unreviewed"]) if row is not None else "데이터 없음",
            }
            for day, row in report.days
        ], hide_index=True, border="horizontal")
    with zones.expander("관리 주차구역 현황"):
        if not report.zone_counts:
            st.caption("관리 주차구역 데이터가 없습니다.")
            return
        st.caption("위반 의심 단위: 건")
        st.table([
            {
                "주차구역": zone["name"],
                "장애인전용(면)": zone["accessible_spaces"],
                "설치 장비(대)": device_counts[zone["id"]],
                "위반 의심": str(count) if count is not None else "데이터 없음",
            }
            for zone, count in report.zone_counts
        ], hide_index=True, border="horizontal")


def render_results(repository: Repository, selected: date) -> None:
    visit = st.session_state.get(ROUTE_VISIT_KEY)
    previous = st.session_state.get(CONTEXT_KEY)
    if previous is not None and previous[0] == visit and previous[1] != selected:
        _close_report()
    st.session_state[CONTEXT_KEY] = (visit, selected)
    festivals = repository.list_festivals()
    ended = ended_festivals(festivals, selected)
    with st.container(key="results-page"):
        requested = st.query_params.get(REPORT_PARAM)
        festival = next((event for event in ended if event["id"] == requested), None)
        if festival is not None:
            with st.container(key="results-report", gap="xsmall"):
                _render_report(repository, festival)
            return
        st.title("운영 결과")
        if not festivals:
            st.warning("축제 일정 데이터가 없습니다.")
            return
        if requested:
            st.info("이 기준일에 열 수 있는 보고서가 아니어서 목록을 표시합니다.")
        if not ended:
            st.info("종료된 축제가 없어요. 기준일 이전에 끝난 축제가 없습니다.")
            st.page_link("views/preparation.py", label="사전 준비 보기")
            return
        summaries = defaultdict(list)
        for row in repository.list_daily_summaries():
            summaries[row["festival_id"]].append(row)
        read = read_report_ids()
        read_count = sum(event["id"] in read for event in ended)
        st.html(
            '<dl class="report-list-summary">'
            + _measure("종료된 축제", len(ended), "개", "total")
            + _measure("미열람 보고서", len(ended) - read_count, "건", "pending")
            + _measure("열람 완료 보고서", read_count, "건", "done")
            + '</dl>'
        )
        st.html('<div class="report-list-heading"><h2>축제별 결과 보고서</h2><p>최근 종료순</p></div>')
        st.caption("보고서 열람 상태는 현재 시연 세션에만 유지됩니다.")
        grid = st.grid(3, min_column_width=290, gap="small", key="results-list")
        for event in ended:
            with grid.cell():
                _card(event, build_festival_report(event, summaries[event["id"]]), selected, event["id"] in read)


if __name__ == "__main__":
    render_results(get_repository(), st.session_state[DEMO_DATE_KEY])
