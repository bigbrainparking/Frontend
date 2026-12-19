"""API preparation with session-local reads and explicit single checkbox writes."""
from datetime import date
from html import escape

import streamlit as st

from components.cards import preparation_card, readiness_ring
from data.api_client import ApiError
from data.api_repository import AUTH, RADIUS, timestamp
from domain.operations import FestivalPreparation, readiness_percent
from views.api_field import _session, _shortage


def upcoming_festivals(festivals, day):
    """Festivals starting 1 to 45 days after the day, soonest first. ADM-01 counts the same list.

    A festival that starts on the day is already ongoing, so it is not upcoming.
    """
    return sorted((f for f in festivals if 1 <= (date.fromisoformat(f["start_date"]) - day).days <= 45),
                  key=lambda f: f["start_date"])


def read(repo, fn):
    try:
        return fn()
    except ApiError as error:
        _session(repo)
        return str(error)


def open_festival(state, fid):
    state["selected"] = int(fid)
    state["enter"] = True


def queue(key, generation, item, widget):
    current = st.session_state.get(AUTH)
    if not current:
        return
    state = current.preparation
    if state.get("key") == key and state.get("generation", 0) == generation and not state.get("pending"):
        state["pending"] = (item, st.session_state[widget])
        state["generation"] = generation + 1


def checklist_panel(repo, state, fid, day):
    cache = state["checks"]
    key = (fid, day)
    rows = cache.get(key)
    pending = state.pop("pending", None)
    if pending and isinstance(rows, list):
        item, checked = pending
        # Rebuild widgets from the last server state while the PUT is outstanding.
        state["saving"] = item
    with st.container(key="prep-checklist", gap="xsmall"):
        if st.button("서버 기록 다시 조회"):
            cache[key] = rows = read(repo, lambda: repo.checklist(fid))
            state["generation"] = state.get("generation", 0) + 1
        if not isinstance(rows, list):
            st.error("체크리스트 조회 실패 · " + str(rows))
            return
        if state.get("notice"):
            st.warning(state.pop("notice"))
        percent = readiness_percent([r["checked"] for r in rows])
        st.html('<div class="prep-panel-heading"><h2>사전 점검 체크리스트</h2>'
                + readiness_ring(percent, size=66) + '</div>')
        viewer = _session(repo).user["role"] == "viewer"
        if viewer:
            st.caption("조회 전용 계정입니다.")
        generation = state.get("generation", 0)
        for row in rows:
            i = row["item_no"]
            widget = f"api-prep-check-{fid}-{day}-{i}-{generation}"
            with st.container(key=f"prep-task-{'done' if row['checked'] else 'pending'}-{i}", gap=None):
                st.checkbox(row["label"], value=row["checked"], key=widget,
                            disabled=viewer or state.get("saving") == i,
                            on_change=queue, args=(state["key"], generation, i, widget))
                if state.get("saving") == i:
                    st.caption("저장 중")
                elif row["checked"]:
                    who = row["checked_by_name"] or "확인자 데이터 없음"
                    when = timestamp(row["checked_at"])
                    st.caption(f"{who} · {when:%Y-%m-%d %H:%M KST}" if when else f"{who} · 시각 데이터 없음")
        if pending:
            item, checked = pending
            try:
                repo.set_checklist(fid, item, checked)
            except ApiError as error:
                _session(repo)
                state["notice"] = ("저장 여부를 확인할 수 없습니다. 서버 기록 다시 조회로 확인해 주세요."
                                   if error.code in ("timeout", "network", "invalid", 500, 503)
                                   else f"체크 저장 실패 · {error}")
            else:
                cache[key] = read(repo, lambda: repo.checklist(fid))
                state["notice"] = "저장했습니다." if isinstance(cache[key], list) else "저장은 성공했지만 재조회에 실패했습니다."
            state.pop("saving", None)
            state["generation"] = generation + 1
            st.rerun()


@st.fragment
def render_preparation(repo, festivals, at):
    state = _session(repo).preparation
    day = at.date()
    if state.get("day") != day:
        state["day"], state["selected"] = day, None
    state.setdefault("checks", {})
    state.setdefault("details", {})
    upcoming = upcoming_festivals(festivals, day)
    with st.container(key="preparation-page", gap=None):
        selected = next((f for f in upcoming if f["festival_id"] == state.get("selected")), None)
        if selected is None:
            if not upcoming:
                st.info("기준일로부터 45일 안에 시작하는 축제가 없어요")
                return
            st.html('<div class="prep-list-heading"><div><h1>사전 준비</h1>'
                    f'<p class="prep-subtitle">다가오는 축제 {len(upcoming)}개 · 축제를 누르면 준비할 일을 볼 수 있어요</p>'
                    '</div></div>')
            grid = st.grid(2, min_column_width=330, gap=18, key="prep-list")
            for index, festival in enumerate(upcoming):
                fid = festival["festival_id"]
                cache_key = (fid, day)
                if cache_key not in state["checks"]:
                    state["checks"][cache_key] = read(repo, lambda: repo.checklist(fid))
                checks = state["checks"][cache_key]
                pct = readiness_percent([r["checked"] for r in checks]) if isinstance(checks, list) else None
                adapted = {**festival, "id": str(fid), "district": festival["district"] or "데이터 없음",
                           "venue": festival["venue"] or "데이터 없음"}
                item = FestivalPreparation(adapted, (date.fromisoformat(festival["start_date"]) - day).days,
                                            [], None, None, None, None)
                with grid.cell(row_span=2 if index == 0 else 1):
                    preparation_card(item, pct, f'{festival["start_date"]} ~ {festival["end_date"]}',
                                     featured=index == 0, on_select=lambda fid: open_festival(state, fid))
                    if pct is None:
                        st.caption("준비율 데이터 없음")
            return
        fid = selected["festival_id"]
        key = (fid, at, RADIUS)
        if state.pop("enter", False):
            state["checks"][fid, day] = read(repo, lambda: repo.checklist(fid))
            state["generation"] = state.get("generation", 0) + 1
        state["key"] = key
        with st.container(key="prep-back", gap=None):
            if st.button("사전 준비 목록", icon=":material/arrow_back:"):
                state["selected"] = None
                st.rerun()
        with st.container(key="prep-detail-title", gap=None):
            st.html('<div class="prep-detail-hero"><p class="prep-dday"><small>시작까지</small>'
                    f'<b>D-{(date.fromisoformat(selected["start_date"])-day).days}</b></p>'
                    f'<div><h1>{escape(selected["name"])}</h1><p class="prep-subtitle">'
                    f'{escape(selected["district"] or "데이터 없음")} · '
                    f'{escape(selected["venue"] or "데이터 없음")} · {selected["start_date"]} ~ {selected["end_date"]}</p></div></div>')
        if key not in state["details"]:
            state["details"][key] = (read(repo, lambda: repo.festival_zones(fid, at, RADIUS)),
                                     read(repo, lambda: repo.past_counts(fid, RADIUS)))
        zones, past = state["details"][key]
        with st.container(key="prep-detail"):
            left, right = st.columns([1.15, 1], gap="small")
        with left, st.container(key="prep-zones"):
            st.html('<div class="prep-panel-heading"><h2>관리 대상 주차구역</h2></div>')
            if isinstance(zones, str):
                st.error("관리 구역 조회 실패 · " + zones)
            else:
                lookup = {p["lot_id"]: p for p in past} if isinstance(past, list) else {}
                if isinstance(past, str):
                    st.error("지난 회차 조회 실패 · " + past)
                if not zones:
                    st.info("관리 대상 주차구역이 없습니다.")
                for row in zones:
                    previous = lookup.get(row["lot_id"])
                    count = f'{previous["past_count"]}건' if previous else "데이터 없음"
                    dummy = " · 추정(더미)" if previous and previous["is_dummy"] else ""
                    capacity = "데이터 없음" if row["disabled_spaces"] is None else f'{row["disabled_spaces"]}면'
                    estimate = " (추정치)" if row["disabled_estimated"] else ""
                    st.html(f'<div class="prep-zone-identity"><div><h3>{escape(row["name"] or "데이터 없음")}</h3>'
                            f'<p>장애인면 {capacity}{estimate} · 장비 {row["devices"]}대 · 이상 장비 {row["devices_issue"]}대</p>'
                            f'<p>지난 회차 위반 의심 {count}{dummy}</p></div></div>')
        with right:
            _shortage(repo, fid, RADIUS)
            checklist_panel(repo, state, fid, day)
