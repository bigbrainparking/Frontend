# 종료 축제 목록과 행사별 운영 결과 보고서를 표시합니다.
from collections import Counter, defaultdict
from datetime import date
from html import escape

import streamlit as st

from components.charts import render_report_bars, render_report_zone_bars
from components.icons import icon_image
from components.layout import DEMO_DATE_KEY, ROUTE_VISIT_KEY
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


def _format_day(value: str, *, short: bool = False) -> str:
    day = date.fromisoformat(value)
    return f"{day.month}.{day.day}" if short else f"{day.month}월 {day.day}일"


def _count(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def _card(festival: Festival, report: FestivalReport, selected: date, read: bool, latest: bool) -> None:
    elapsed = (selected - date.fromisoformat(festival["end_date"])).days
    totals = report.totals
    badge = '' if read else '<span class="res-new">새 결과</span>'
    color = "#fff" if latest else "#0E1630"
    rate = _rate_label(report)
    width = 100 * totals.completed / totals.total if totals and totals.total else 0
    with st.container(key=f"results-entry-{festival['id']}", gap=None):
        st.html(
            f'<div class="res-card{" latest" if latest else ""}">{badge}'
            f'<div class="res-date">{_format_day(festival["start_date"], short=True)}~'
            f'{_format_day(festival["end_date"], short=True)} · 종료 {elapsed}일 지남</div>'
            f'<h3>{escape(festival["name"])}</h3>'
            f'<div class="res-number">{_count(totals.total if totals else None)}'
            f'{"<small>건</small>" if totals else ""}</div>총 위반 의심'
            f'<div class="res-track" title="{rate}" role="img" aria-label="{rate}">'
            f'<i style="width:{width:.2f}%"></i></div>'
            f'<div class="res-foot"><span>{icon_image("check", 16, color)}'
            f'확인 완료 {_count(totals.completed if totals else None)}</span>'
            f'<span>{icon_image("alert", 16, color)}미확인 {_count(totals.unreviewed if totals else None)}</span>'
            f'</div>{rate if report.review_percent is None else ""}</div>'
        )
        st.button(
            f"{festival['name']} 결과 보고서 보기 · {rate}", key=f"results-open-{festival['id']}",
            on_click=_open_report, args=(festival["id"],), width="stretch",
        )


def _rate_label(report: FestivalReport) -> str:
    if report.review_percent is None:
        return "탐지 0건" if report.totals is not None else "집계 데이터 없음"
    return f"확인율 {report.review_percent}%"


def _render_report(
    repository: Repository, festival: Festival,
) -> None:
    festival_id = festival["id"]
    zones = repository.list_parking_zones(festival_id)
    device_counts = Counter(device["zone_id"] for device in repository.list_devices())
    report = build_festival_report(festival, repository.list_daily_summaries(festival_id), zones)
    mark_report_read(festival_id)
    st.button("운영 결과 목록", key="results-back", icon=":material/chevron_left:", on_click=_close_report)
    with st.container(horizontal=True, vertical_alignment="bottom", horizontal_alignment="distribute"):
        st.html(
            '<div class="res-header"><div>'
            f'<h1>{escape(festival["name"])} 결과 보고서</h1>'
            f'<div>{escape(festival["district"])} {escape(festival["venue"])} · 행사 기간 '
            f'{_format_day(festival["start_date"])} ~ {_format_day(festival["end_date"])} '
            f'({len(report.days)}일) · 시연용 데이터</div></div></div>',
            width="content",
        )
        st.button(
            "보고서 다운로드 **검토용**", key="results-download", icon=":material/download:",
            help="시안의 검토용 기능으로 실제 파일을 생성하지 않습니다.", on_click=_show_download_notice,
        )

    totals = report.totals
    if totals is None:
        st.warning("일별 집계가 누락되어 행사 전체의 탐지·확인 수치를 표시할 수 없습니다.")
    kpis = (
        ("총 위반 의심", totals.total if totals else None, "total"),
        ("확인 완료", totals.completed if totals else None, "done"),
        ("미확인", totals.unreviewed if totals else None, "pending"),
        ("탐지가 가장 많은 시간", report.peak_hour, "peak"),
    )
    tiles = []
    for label, value, tone in kpis:
        unit = "시" if tone == "peak" else "<small>건</small>"
        rate = f'<dd class="res-rate">{_rate_label(report)}</dd>' if tone == "done" else ""
        tiles.append(
            f'<div class="res-{tone}"><dt>{label}</dt>'
            f'<dd>{_count(value)}{unit if value is not None else ""}</dd>{rate}</div>'
        )
    st.html(f'<dl class="res-kpis">{"".join(tiles)}</dl>')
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
    with st.container(key="results-chart-grid"):
        daily, hourly = st.columns([1, 1.4])
        with daily, st.container(key="results-panel-daily", gap=None, height="stretch"):
            st.html('<h2 class="res-panel-title">일자별 위반 의심 탐지</h2>')
            render_report_bars(
                [(f"{day.month}.{day.day}", row["total"]) for day, row in report.days if row is not None],
                category="일자",
            )
        with hourly, st.container(key="results-panel-hourly", gap=None, height="stretch"):
            peak = f"{report.peak_hour}시대 최다" if report.peak_hour is not None else ""
            st.html(f'<h2 class="res-panel-title">시간대별 탐지<span>{peak}</span></h2>')
            render_report_bars(
                [(str(index), count) for index, count in enumerate(report.hourly_counts or (), 9)],
                category="시간대",
            )
        zones, notes = st.columns([1, 1.4])
        with zones, st.container(key="results-panel-zones", gap=None, height="stretch"):
            st.html('<h2 class="res-panel-title">구역별 탐지</h2>')
            render_report_zone_bars([(zone["name"], count) for zone, count in report.zone_counts])
        with notes, st.container(key="results-panel-notes", gap=None, height="stretch"):
            st.html(
                '<h2 class="res-panel-title">다음 행사 관리 참고사항'
                '<span class="res-tag">시연용 자동 요약</span></h2>'
            )
            uninstalled = [zone for zone, _ in report.zone_counts if not device_counts[zone["id"]]]
            items = "".join(
                f'<li><b>{escape(title)}</b><span>{escape(body)}</span></li>'
                for title, body in report_notes(report, uninstalled)
            )
            if items:
                st.html(f'<ol class="res-notes" tabindex="0">{items}</ol>')
            else:
                st.caption("참고사항을 표시할 집계 데이터가 없습니다.")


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
        st.html(
            '<div class="res-header"><div><h1>운영 결과</h1>'
            f'<div>종료된 축제 {len(ended)}개 · 카드를 누르면 결과 보고서가 열려요</div></div>'
            '<span class="res-tag">시연용 데이터</span></div>'
        )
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
        with st.container(key="results-list", gap=None):
            for index, event in enumerate(ended):
                report = build_festival_report(event, summaries[event["id"]])
                _card(event, report, selected, event["id"] in read, latest=index == 0)


if __name__ == "__main__":
    render_results(get_repository(), st.session_state[DEMO_DATE_KEY])
