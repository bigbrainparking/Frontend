"""ADM-06 read-only reports. Server aggregates stay in the authenticated session."""
from datetime import date
from html import escape

import streamlit as st

from components.charts import render_report_bars, render_report_stacked_days
from components.icons import icon_image
from data.api_client import ApiError
from data.api_repository import AUTH, RADIUS
from domain.reporting import _percent
from views.api_field import _session

HOURS = range(9, 23)
ERRORS = {400: "조회 기간을 확인해 주세요.", 403: "조회 권한이 없습니다.", 404: "축제를 찾을 수 없습니다.",
          422: "요청 형식을 확인해 주세요.", "invalid": "데이터 형식 오류입니다."}


def _read(repo, fn):
    """Rows on success, a message on failure. Failures are kept too: no automatic retry."""
    try:
        return fn()
    except ApiError as error:
        _session(repo)  # Returns to the login screen after a 401.
        return ERRORS.get(error.code, str(error))


def _state():
    current = st.session_state.get(AUTH)
    return current.results if current else {}


def _open(fid):
    _state()["selected"] = fid


def _close():
    _state()["selected"] = None


def _retry_cards():
    summaries = _state().get("summaries", {})
    for fid in [fid for fid, rows in summaries.items() if isinstance(rows, str)]:
        del summaries[fid]


def _refresh(fid):
    for cache in ("summaries", "reports"):
        _state().get(cache, {}).pop(fid, None)


def _totals(rows):
    return {key: sum(row[key] for row in rows) for key in ("total", "completed", "in_progress", "unreviewed")}


def _rate(rows):
    """Failure, no daily rows, and a measured zero are three different answers."""
    if isinstance(rows, str):
        return "데이터 없음"
    if not rows:
        return "집계 없음"
    totals = _totals(rows)
    return f'처리율 {_percent(totals["completed"], totals["total"])}%' if totals["total"] else "기록 없음"


def _short(day):
    parsed = date.fromisoformat(day)
    return f"{parsed.month}.{parsed.day}"


def _value(value, unit=""):
    return "데이터 없음" if value is None else f"{value:,}{unit}"


def _card(festival, rows, selected, *, read, latest):
    fid = festival["festival_id"]
    elapsed = (selected - date.fromisoformat(festival["end_date"])).days
    totals = _totals(rows) if isinstance(rows, list) and rows else None
    rate = _rate(rows)
    width = min(100, 100 * totals["completed"] / totals["total"]) if totals and totals["total"] else 0
    color = "#fff" if latest else "#0E1630"
    number = f'{totals["total"]:,}<small>건</small>' if totals else "—"
    done, pending = (f"{totals[key]:,}" if totals else "—" for key in ("completed", "unreviewed"))
    with st.container(key=f"results-entry-{fid}", gap=None):
        st.html(
            f'<div class="res-card{" latest" if latest else ""}">'
            + ('<span class="res-new res-read">열람</span>' if read else "")
            + f'<div class="res-date">{_short(festival["start_date"])}~{_short(festival["end_date"])}'
            f' · 종료 {elapsed}일 지남</div><h3>{escape(festival["name"])}</h3>'
            f'<div class="res-number">{number}</div>위반 의심 총계 · {rate}'
            f'<div class="res-track" role="img" aria-label="{rate}"><i style="width:{width:.2f}%"></i></div>'
            f'<div class="res-foot"><span>{icon_image("check", 16, color)}확인 완료 {done}</span>'
            f'<span>{icon_image("alert", 16, color)}미처리 {pending}</span></div></div>'
        )
        st.button(f'{festival["name"]} 결과 보고서 보기 · {rate}', key=f"results-open-{fid}",
                  on_click=_open, args=(fid,), width="stretch")


def _panel(name, title, note=""):
    panel = st.container(key=f"results-panel-{name}", gap=None, height="stretch")
    panel.html(f'<h2 class="res-panel-title">{title}<span>{escape(note)}</span></h2>')
    return panel


def _peaks(hours):
    """Every tied hour within 09-22; an arbitrary single winner would misreport a tie."""
    peak = max(hours[hour] for hour in HOURS)
    return ("·".join(f"{hour}시" for hour in HOURS if hours[hour] == peak), peak) if peak else (None, 0)


def _lot_name(row):
    return row["name"] or f'주차장명 데이터 없음 (#{row["lot_id"]})'


def _top_lots(rows):
    if isinstance(rows, str):
        st.error("위반 많은 주차장 조회 실패 · " + rows)
        return
    if not rows:
        st.caption("축제 기간의 위반 의심 주차장이 없습니다.")
        return
    peak = max(row["violations"] for row in rows) or 1
    items = "".join(
        f'<li><span>{row["rank"]}. {escape(_lot_name(row))} <small>미처리 {row["unhandled"]:,}건 · '
        f'{escape(row["top_type"] or "유형 데이터 없음")}</small></span>'
        f'<div aria-hidden="true"><i style="width:{100 * row["violations"] / peak:.2f}%"></i></div>'
        f'<strong>{row["violations"]:,}건</strong></li>' for row in rows)
    st.html(f'<ul class="res-zones" aria-label="위반 많은 주차장">{items}</ul>')


def _phase_table(rows):
    if isinstance(rows, str):
        st.error("전·중·후 비교 조회 실패 · " + rows)
        return
    table = []
    for row in sorted(rows, key=lambda row: "전중후".index(row["phase"])):
        shown = row if row["days"] else {}
        occupancy = shown.get("avg_disabled_occupancy")
        table.append({
            "구분": f'{row["phase"]} ({_short(row["phase_start"])}~{_short(row["phase_end"])})',
            "평균 장애인면 점유율": "데이터 없음" if occupancy is None else f"{occupancy * 100:.1f}%",
            "최대 수요": _value(shown.get("peak_disabled_demand"), "면"),
            "최대 추가 필요": _value(shown.get("peak_additional_needed"), "면"),
            "하루 평균 위반": _value(shown.get("violations_per_day"), "건"),
        })
    st.table(table, hide_index=True, border="horizontal")


def _notes(hours, phases, top):
    """Facts returned by the server only; a missing fact drops its line."""
    notes = []
    if isinstance(top, list) and top and top[0]["rank"] == 1:
        row = top[0]
        notes.append((f"위반 많은 주차장 1위 · {_lot_name(row)}",
                      f'축제 중 위반 의심 {row["violations"]:,}건 · 미처리 {row["unhandled"]:,}건'))
    if hours:
        label, count = _peaks(hours)
        if label:
            notes.append((f"위반이 가장 많은 시간대 · {label}", f"09~22시 중 시간대별 최다 {count:,}건"))
    if isinstance(phases, list):
        during = next(row for row in phases if row["phase"] == "중")
        if during["days"] and during["peak_additional_needed"] is not None:
            notes.append((f'축제 중 최대 추가 필요 면수 · {during["peak_additional_needed"]:,}면',
                          "1시간 평균 기준 최댓값"))
    return notes


def _report(repo, state, festival):
    fid = festival["festival_id"]
    if fid not in state["summaries"]:
        state["summaries"][fid] = _read(repo, lambda: repo.daily_summary(fid, radius=RADIUS))
    if fid not in state["reports"]:
        state["reports"][fid] = (_read(repo, lambda: repo.phases(fid, RADIUS)),
                                 _read(repo, lambda: repo.violation_top(fid, "중", RADIUS, 10)))
    state["read"].add(fid)
    summary = state["summaries"][fid]
    phases, top = state["reports"][fid]
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button("운영 결과 목록", key="results-back", icon=":material/chevron_left:", on_click=_close)
        st.button("다시 조회", key="results-refresh", on_click=_refresh, args=(fid,))
    place = " ".join(escape(festival[key]) for key in ("district", "venue") if festival[key]) or "장소 정보 없음"
    st.html(f'<div class="res-header"><div><h1>{escape(festival["name"])} 결과 보고서</h1><div>{place} · '
            f'{festival["start_date"]} ~ {festival["end_date"]} · 반경 {RADIUS}m · 분석용 기록 포함</div></div></div>')
    days = sorted(summary, key=lambda row: row["day"]) if isinstance(summary, list) else []
    hours = [sum(row["hourly_counts"][hour] for row in days) for hour in range(24)] if days else None
    if isinstance(summary, str):
        st.error("일별 요약 조회 실패 · " + summary)
    elif not days:
        st.info("서버에 이 축제의 일별 집계가 없습니다.")
    totals = _totals(days) if days else None
    tiles = "".join(
        f'<div class="res-{tone}"><dt>{label}</dt><dd>'
        + (f"{totals[key]:,}<small>건</small>" if totals else "—") + '</dd></div>'
        for tone, label, key in (("total", "위반 의심 총계", "total"), ("done", "확인 완료", "completed"),
                                 ("peak", "확인중", "in_progress"), ("pending", "미처리", "unreviewed")))
    rate = _rate(summary)
    if rate.startswith("처리율 "):
        rate_tile = f'<dd>{rate.removeprefix("처리율 ").removesuffix("%")}<small>%</small></dd>'
    else:
        rate_tile = f'<dd>—</dd><dd class="res-rate">{rate}</dd>'
    st.html(f'<dl class="res-kpis res-kpis-api">{tiles}<div class="res-peak"><dt>처리율</dt>{rate_tile}</div></dl>')

    with st.container(key="results-chart-grid"):
        daily, hourly = st.columns([1, 1.4])
        with daily, _panel("daily", "일자별 위반 의심", f"{len(days)}일 집계" if days else ""):
            if days:
                render_report_stacked_days([
                    (_short(row["day"]), row["total"], row["completed"], row["in_progress"], row["unreviewed"])
                    for row in days])
            else:
                st.caption(rate)
        peaks = _peaks(hours)[0] if hours else None
        with hourly, _panel("hourly", "시간대별 탐지", f"{peaks} 최다" if peaks else ""):
            if hours:
                render_report_bars([(str(hour), hours[hour]) for hour in HOURS], category="시간대")
                outside = sum(hours) - sum(hours[hour] for hour in HOURS)
                if outside:
                    st.caption(f"09~22시만 표시합니다. 그 외 시간대 {outside:,}건은 그래프에 없습니다.")
            else:
                st.caption(rate)
        lots, right = st.columns([1, 1.4])
        with lots, _panel("zones", "위반 많은 주차장", "축제 기간 상위 10곳"):
            _top_lots(top)
        with right:
            with _panel("phases", "축제 전·중·후 비교"):
                _phase_table(phases)
            with _panel("notes", "다음 행사 참고사항", "서버 집계 기준"):
                notes = _notes(hours, phases, top)
                if notes:
                    items = "".join(f"<li><b>{escape(title)}</b><span>{escape(body)}</span></li>"
                                    for title, body in notes)
                    st.html(f'<ol class="res-notes" tabindex="0">{items}</ol>')
                else:
                    st.caption("참고사항을 표시할 집계 데이터가 없습니다.")
    if days:
        with st.expander("일자별 집계 표"):
            st.table([{"일자": row["day"], "위반 의심": f'{row["total"]:,}', "확인 완료": f'{row["completed"]:,}',
                       "확인중": f'{row["in_progress"]:,}', "미처리": f'{row["unreviewed"]:,}'} for row in days],
                     hide_index=True, border="horizontal")


@st.fragment
def render_results(repo, festivals, day):
    state = _session(repo).results
    if state.get("day") != day:
        state["day"], state["selected"] = day, None
    for key, kind in (("summaries", dict), ("reports", dict), ("read", set)):
        state.setdefault(key, kind())
    ended = sorted((row for row in festivals if date.fromisoformat(row["end_date"]) < day),
                   key=lambda row: row["end_date"], reverse=True)
    with st.container(key="results-page"):
        selected = next((row for row in ended if row["festival_id"] == state.get("selected")), None)
        if selected:
            with st.container(key="results-report", gap="xsmall"):
                _report(repo, state, selected)
            return
        st.html(f'<div class="res-header"><div><h1>운영 결과</h1><div>종료된 축제 {len(ended)}개 · '
                '카드를 누르면 결과 보고서가 열려요</div></div></div>')
        if not ended:
            st.info("선택한 날짜 기준으로 종료된 축제가 없습니다.")
            return
        st.caption("열람 표시는 이 브라우저 세션에만 저장됩니다")
        retry = st.empty()
        with st.container(key="results-list", gap=None):
            for index, festival in enumerate(ended):
                fid = festival["festival_id"]
                if fid not in state["summaries"]:
                    state["summaries"][fid] = _read(repo, lambda: repo.daily_summary(fid, radius=RADIUS))
                _card(festival, state["summaries"][fid], day, read=fid in state["read"], latest=index == 0)
        failures = sorted({rows for row in ended
                           if isinstance(rows := state["summaries"][row["festival_id"]], str)})
        if failures:
            with retry.container(horizontal=True, vertical_alignment="center"):
                st.error("일부 축제 조회 실패 · " + " / ".join(failures))
                st.button("다시 조회", key="results-retry", on_click=_retry_cards)
