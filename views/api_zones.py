"""ADM-03 server-ordered management zones and festival-wide shortage."""
from html import escape

import streamlit as st

from data.api_repository import timestamp


def _value(value, unit=""):
    return "데이터 없음" if value is None else f"{value:,}{unit}"


def _time(value):
    return timestamp(value).strftime("%Y-%m-%d %H:%M KST") if value else "데이터 없음"


def _select(picker, lot_id):
    st.session_state[picker] = lot_id


def priority(rows, picker, selected, colors):
    with st.container(key="field-priority-heading", horizontal=True, vertical_alignment="center"):
        st.html('<h2 class="field-section-title">먼저 확인할 구역</h2>', width="content")
        expanded = st.toggle("전체 보기", key=f"all-{picker}", disabled=len(rows) <= 5)
    with st.container(key="field-priority-body", gap=None, border=False,
                      height=320 if expanded else "content"):
        for rank, row in enumerate(rows if expanded else rows[:5], 1):
            lot_id, status = row["lot_id"], row["status"]
            name = row["name"] or "데이터 없음"
            active = "-selected" if selected == lot_id else ""
            recent = "있음" if row["recent_30min"] else "없음"
            with st.container(key=f"field-zone-card-api{active}-{lot_id}", gap=None):
                st.html(
                    '<div class="field-priority-row" style="padding:6px 4px;gap:6px">'
                    f'<b class="field-priority-rank">{rank}</b><div><h3>{escape(name)}</h3>'
                    '<div class="field-priority-meta">'
                    f'<span>미처리 <b>{row["unconfirmed"]}건</b> · 확인중 {row["in_progress"]}건</span>'
                    f'<span>최근 30분 탐지 {recent}</span></div>'
                    f'<div class="field-priority-meta">장애인면 사용 중/전체 '
                    f'{_value(row["disabled_occupied"], "면")} / {_value(row["disabled_spaces"], "면")}</div></div>'
                    f'<div><span class="field-priority-badge" style="background:{colors[status]};color:white">'
                    f'{status}</span><div class="field-priority-meta">우선순위 {row["priority"]}점</div></div></div>'
                )
                st.button(f"{name} 상세 보기", key=f"api-zone-{lot_id}", on_click=_select,
                          args=(picker, lot_id), width="stretch")


def zone_detail(row, color):
    estimated = " · 추정치(총면수 3%)" if row["disabled_estimated"] else ""
    st.html(
        f'<div class="mgmt-panel-title"><h2>{escape(row["name"] or "데이터 없음")}</h2>'
        f'<p><b style="color:{color}">{row["status"]}</b> · 거리 {_value(row["distance_m"], "m")}'
        f' · 기준 시각 {_time(row["observed_at"])}</p></div>'
        f'<p class="mgmt-detail-section">장애인면{estimated}</p>'
        f'<div>전체 {_value(row["disabled_spaces"], "면")} · 사용 중 {_value(row["disabled_occupied"], "면")}'
        f' · 빈 면 {_value(row["disabled_free"], "면")}</div>'
        f'<div>수요 {_value(row["disabled_demand"], "면")} · 추가 필요 '
        f'<b>{_value(row["additional_needed"], "면")}</b></div>'
        f'<div>장비 {row["devices"]}대 · 이상 장비 {row["devices_issue"]}대</div>'
    )


def shortage_summary(data):
    days, lots = data["total_by_day"], data["lots"]
    peak = max(days, key=lambda row: row["additional_needed"], default=None)
    title = "축제 기간 추가 확보 필요 장애인면"
    if peak:
        title += f' · 최대 {peak["additional_needed"]}면 ({peak["day"]} {peak["peak_hour"]}시)'
    with st.expander(title, key="api-shortage"):
        st.caption("반경 전체 합계는 주변 주차장의 빈 면을 상쇄한 값이라 주차장별 부족 면수를 더한 값과 다릅니다.")
        if not days and not lots:
            st.info("축제 기간 중 부족했던 기록이 없습니다.")
            return
        daily, parking = st.columns([1, 1.5])
        with daily:
            st.markdown("**반경 전체 · 일별 추가 필요 면수**")
            if days:
                st.dataframe([{"날짜": d["day"], "최대 수요 시각": f'{d["peak_hour"]}시',
                               "추가 필요": _value(d["additional_needed"], "면")} for d in days],
                             height=220, hide_index=True, width="stretch")
            else:
                st.caption("일별 데이터 없음")
        with parking:
            st.markdown("**주차장별 추가 필요 면수**")
            if not lots:
                st.caption("부족했던 주차장이 없습니다.")
                return
            show_all = len(lots) > 5 and st.toggle("나머지 보기", key="api-shortage-more")
            st.dataframe([{"주차장": p["name"] or "데이터 없음",
                           "추가 필요": _value(p["additional_needed"], "면"),
                           "부족 시간": _value(p["short_hours"], "시간"),
                           "가장 모자란 시각": _time(p["peak_at"])} for p in (lots if show_all else lots[:5])],
                         height=220, hide_index=True, width="stretch")
