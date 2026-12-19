"""Read-only equipment inventory. Cached only in the authenticated session."""
from html import escape

import streamlit as st

from data.api_client import ApiError
from data.api_repository import AUTH, RADIUS, timestamp
from views.api_field import _session, take_status

LABELS = {"all": "전체", "ok": "정상", "warn": "확인 필요", "unk": "상태 미확인", None: "설치 전"}

ALL_DEVICES = "전체 장비"


def label(value):
    return LABELS[value]


def value(item):
    return "데이터 없음" if item is None else str(item)


def received(item):
    return timestamp(item).strftime("%Y-%m-%d %H:%M KST") if item else "데이터 없음"


def pill(status):
    return f'<span class="eq-pill eq-{status or "unk"}">{label(status)}</span>'


def kind(row):
    return "실제 AI 카메라" if row["is_real"] else "분석용 더미"


def failure(repo, error):
    _session(repo)
    st.error({404: "장비를 찾을 수 없습니다.", 403: "조회 권한이 없습니다.",
              422: "요청 형식을 확인해 주세요.", "invalid": "데이터 형식 오류입니다."}.get(error.code, f"장비 조회 실패 · {error}"))


def select_status(code):
    st.session_state.api_eq_status = code


def select_device(current, row):
    current.equipment["selected"] = row["device_id"]
    current.equipment["detail"] = row


def dismiss():
    current = st.session_state.get(AUTH)
    if current:
        current.equipment["selected"] = None


@st.dialog("장비 상세", width=540, position="right", on_dismiss=dismiss)
def detail(repo, at):
    state = _session(repo).equipment
    row = state["detail"]
    with st.container(key="equipment-drawer", gap=None):
        if st.button("최신 정보 다시 조회"):
            try:
                row = repo.device(state["selected"], at)
                state["detail"] = row
            except ApiError as error:
                failure(repo, error)
                st.caption("아래는 이전 조회 정보입니다.")
        st.html(f'<div class="eq-identity"><div><h3>{escape(row["device_id"])}</h3>'
                f'<p>{escape(value(row["device_type"]))}</p></div>{pill(row["status"])}</div>'
                f'<div class="eq-banner"><b>{kind(row)}</b></div>')
        pairs = [("설치 위치", row["lot_name"]), ("지역", row["district"]),
                 ("거리(m)", row["distance_m"]), ("설치일", row["installed_on"]),
                 ("마지막 데이터 수신", received(row["last_received_at"])), ("메모", row["memo"])]
        st.html('<div class="eq-grid">' + "".join(
            f'<div><span>{name}</span><b>{escape(value(v))}</b></div>' for name, v in pairs) + '</div>')
        st.html("<h4>최근 6시간 수신 상태</h4>")
        statuses = row["hourly_statuses"]
        if not statuses:
            st.caption("데이터 없음")
        else:
            cells = []
            for i, status in enumerate(statuses):
                hour = (at.hour - len(statuses) + 1 + i) % 24
                text = label(status) if status is not None else "데이터 없음"
                cells.append(f'<div class="eq-{status or "unk"}" title="{text}" aria-label="{hour}시 · {text}">'
                             f'<span>{text}</span><span>{hour}시</span></div>')
            st.html('<div class="eq-history">' + "".join(cells) + '</div>')


@st.fragment
def render_equipment(repo, festival_id, at):
    current = _session(repo)
    requested = take_status()
    if requested in ("ok", "warn", "unk"):
        # The tile counts every device, so open the same scope. The reset below applies the status.
        current.equipment.clear()
        current.equipment["requested"] = requested
        st.session_state.api_eq_scope = ALL_DEVICES
    scope = st.radio("조회 범위", ["선택 축제 반경 내", ALL_DEVICES], horizontal=True, key="api_eq_scope")
    context = (scope, festival_id, at, RADIUS)
    state = current.equipment
    if state.get("context") != context:
        status = state.get("requested", "all")
        state.clear()
        state["context"] = context
        for key, default in (("api_eq_status", status), ("api_eq_region", "전체 지역"), ("api_eq_search", "")):
            st.session_state[key] = default
    retry = st.button("다시 조회", key="api_eq_retry")
    if "rows" not in state or retry:
        try:
            rows = repo.devices(festival_id if scope == "선택 축제 반경 내" else None, at, RADIUS)
            state["rows"], state["error"] = rows, None
            chosen = next((r for r in rows if r["device_id"] == state.get("selected")), None)
            state["selected"] = chosen["device_id"] if chosen else None
            state["detail"] = chosen
        except ApiError as error:
            _session(repo)
            state["rows"], state["error"] = None, error.code
    with st.container(key="equipment-page"):
        st.html('<div class="eq-title"><h1>장비 현황</h1></div>'
                '<div class="eq-banner">장비 데이터는 분석용 더미이며 실제 AI 카메라는 CAM-0066 한 대입니다.</div>')
        if state.get("error") is not None:
            failure(repo, ApiError(state["error"]))
            return
        rows = state["rows"]
        with st.container(key="equipment-kpis"):
            for col, code in zip(st.columns(4), ("all", "ok", "warn", "unk")):
                count = len(rows) if code == "all" else sum(r["status"] == code for r in rows)
                with col, st.container(key=f"equipment-kpi-{code}", gap=None):
                    st.html(f'<div class="equipment-kpi-body"><span>{LABELS[code]}</span>'
                            f'<strong>{count}<small>대</small></strong></div>')
                    st.button(f"{LABELS[code]} {count}대", key=f"api-eq-{code}",
                              on_click=select_status, args=(code,), width="stretch")
        before = sum(r["status"] is None for r in rows)
        if before:
            st.caption(f"설치 전 {before}대")
        status = st.segmented_control("운영 상태", list(LABELS), format_func=LABELS.get,
                                      required=True, key="api_eq_status")
        regions = ["전체 지역", *dict.fromkeys(r["district"] or "지역 정보 없음" for r in rows)]
        if st.session_state.get("api_eq_region") not in regions:
            st.session_state.api_eq_region = "전체 지역"
        col, search = st.columns([1, 3])
        region = col.selectbox("지역", regions, key="api_eq_region")
        query = search.text_input("장비 ID·설치 위치 검색", key="api_eq_search").strip().casefold()
        filtered = [r for r in rows if (status == "all" or r["status"] == status)
                    and (region == "전체 지역" or (r["district"] or "지역 정보 없음") == region)
                    and query in (r["device_id"] + " " + (r["lot_name"] or "")).casefold()]
        if not rows:
            st.info("선택 범위에 장비가 없습니다.")
        elif not filtered:
            st.info("조건에 맞는 장비가 없습니다.")
        else:
            with st.container(key="equipment-list", gap=None, height=420):
                st.html('<div class="eq-line eq-head">' + "".join(f"<span>{h}</span>" for h in
                        ("장비 ID", "종류", "설치 위치", "지역", "운영 상태", "마지막 데이터 수신", "구분")) + '</div>')
                for row in filtered:
                    with st.container(key=f'equipment-row-{row["device_id"]}', gap=None):
                        cells = "".join(f"<span>{escape(value(v))}</span>" for v in
                                        (row["device_id"], row["device_type"], row["lot_name"], row["district"]))
                        badge = f'<span class="eq-pill eq-ok">{kind(row)}</span>' if row["is_real"] else f'<span>{kind(row)}</span>'
                        st.html(f'<div class="eq-line">{cells}{pill(row["status"])}'
                                f'<span>{received(row["last_received_at"])}</span>{badge}</div>')
                        st.button(f'{row["device_id"]} 장비 상세', key=f'api-eq-open-{row["device_id"]}',
                                  on_click=select_device, args=(current, row), width="stretch")
        if state.get("selected") and state.get("detail"):
            detail(repo, at)
