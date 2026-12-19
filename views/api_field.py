"""ADM-03 read-only field operations. Each refresh uses the selected KST instant."""
from html import escape

import streamlit as st

from components.icons import icon_image
from data.api_client import ApiError
from data.api_repository import AUTH, RADIUS, VIOLATION_STAGES, Review, timestamp
from views.details.api_detection import show_detail
from views.api_map import lots_for_map, render_workspace
from views.api_zones import shortage_summary

REFRESH = "10s"


def _session(repo):
    current = repo.session
    if current is None:
        st.session_state.api_expired = True
        st.rerun()
    if current.user["must_change_password"]:
        st.rerun()
    return current


def take_status():
    """Read the status sent by an ADM-01 tile once, so later reruns keep the user's own filter."""
    value = st.query_params.get("status")
    if value is not None:
        del st.query_params["status"]
    return value


def _failure(repo, label, error):
    # Fragment reruns do not pass through the outer login/error handler.
    _session(repo)
    st.error(f"{label} 조회 실패 · {error}")


def _amount(value, unit="면"):
    return "데이터 없음" if value is None else f"{value:,}{unit}"


@st.fragment(run_every=REFRESH)
def _kpis(repo, festival_id, at):
    _session(repo)
    try:
        kpi = repo.kpi(festival_id, at, RADIUS)
    except ApiError as error:
        _failure(repo, "주요 지표", error)
        return
    observed = timestamp(kpi["observed_at"])
    st.caption(f"데이터 기준 시각 {observed:%Y-%m-%d %H:%M:%S} KST" if observed else "데이터 기준 시각 · 데이터 없음")
    cards = (
        ("all", "오늘 위반 의심", kpi["violations_today"], "건",
         f'미처리 {_amount(kpi["violations_unhandled"], "건")}', "radar", "#FFFFFF"),
        ("unc", "추가 필요 면수", kpi["additional_needed"], "면",
         f'장애인전용 수요 {_amount(kpi["disabled_demand"])}', "alert", "#E0343A"),
        ("done", "빈 면", kpi["disabled_free"], "면",
         f'전체 장애인면 {_amount(kpi["disabled_capacity"])} · 사용 중 {_amount(kpi["disabled_occupied"])}',
         "park", "#12A46E"),
    )
    with st.container(key="field-kpis"):
        for col, (key, title, value, unit, note, icon, color) in zip(st.columns([1.25, 1, 1]), cards, strict=True):
            with col, st.container(key=f"field-kpi-{key}", gap=None):
                display = "<small>데이터 없음</small>" if value is None else f"{value:,}<small>{unit}</small>"
                st.html(f'<div class="field-kpi-content"><h2>{icon_image(icon, 18, color)}{title}</h2>'
                        f'<p class="field-kpi-value">{display}</p><p class="field-kpi-note">{note}</p></div>')


@st.fragment(run_every=REFRESH)
def _map(repo, festival, at):
    current = _session(repo)
    fid = festival["festival_id"]
    notice = st.empty()
    map_failed = False
    try:
        lots = lots_for_map(repo.festival_map(fid, at, RADIUS), fid)
        _session(repo)
        current.field_map = (fid, at, lots)
    except ApiError as error:
        _session(repo)
        if not current.field_map or current.field_map[:2] != (fid, at):
            notice.error(f"지도 조회 실패 · {error}")
            lots = {}
            map_failed = True
        else:
            notice.warning(f"지도 갱신 실패 · {error} 같은 조건의 마지막 성공 결과를 표시합니다.")
            lots = current.field_map[2]
    # One timer keeps marker selection and the server-ranked rows in sync.
    try:
        zones = repo.festival_zones(fid, at, RADIUS)
    except ApiError as error:
        _session(repo)
        st.error(f"관리 구역 조회 실패 · {_ops_error(error)}")
        zones = None
    with st.container(key="management-map-page"):
        render_workspace(festival, at, lots, field=True, zones=zones, map_failed=map_failed)


def _ops_error(error):
    return {403: "조회 권한이 없습니다.", 404: "축제를 찾을 수 없습니다.",
            422: "요청 형식을 확인해 주세요.", "invalid": "데이터 형식 오류입니다."}.get(error.code, str(error))


def _retry_shortage():
    current = st.session_state.get(AUTH)
    if current:
        current.shortage = None


@st.fragment
def _shortage(repo, fid, radius):
    current = _session(repo)
    if current.shortage is None or current.shortage[:2] != (fid, radius):
        try:
            data = repo.festival_shortage(fid, radius)
        except ApiError as error:
            _session(repo)
            data = _ops_error(error)
        current.shortage = (fid, radius, data)
    result = current.shortage[2]
    if isinstance(result, str):
        st.error(f"축제 기간 추가 필요 면수 조회 실패 · {result}")
        st.button("다시 조회", key="shortage-retry", on_click=_retry_shortage)
    else:
        shortage_summary(result)


def _record(row):
    # Keep vehicle numbers and evidence URLs out of the list and browser.
    return {
        "기록 ID": row["violation_id"],
        "탐지 시각 (KST)": timestamp(row["detected_at"]).strftime("%H:%M:%S"),
        "주차장": row["lot_name"] or "데이터 없음",
        "주차면 번호": _amount(row["slot_no"], ""),
        "위반 의심 유형": row["violation_type"],
        "확인 단계": VIOLATION_STAGES[row["status"]],
        "처리 상태": row["status"],
        "출처": {"ai": "AI", "dummy": "분석용", "officer": "공무원"}.get(row["detected_by"], "정보 없음"),
    }


def _select_record(repo, key, ids):
    # Resolve the client index against the exact ordered snapshot it was shown.
    current = repo.session
    selection = st.session_state[key]["selection"]["rows"]
    if current and not current.review and len(selection) == 1:
        index = selection[0]
        if type(index) is int and 0 <= index < len(ids):
            current.review = Review(ids[index])


@st.fragment(run_every=REFRESH)
def _list(repo, festival_id, at, status, limit, offset):
    current = _session(repo)
    if current.review and current.review.opening:
        current.review.opening = False
        st.rerun()
    try:
        rows = repo.list_violations(festival_id, at, RADIUS, status=status, limit=limit, offset=offset)
    except ApiError as error:
        _failure(repo, "위반 의심 목록", error)
        return
    if not rows:
        st.info("이 페이지에 기록이 없습니다. 앞 페이지를 확인하세요." if offset
                else "선택 조건의 위반 의심 기록이 없습니다.")
        return
    ids = tuple(row["violation_id"] for row in rows)
    key = "api-records-" + "-".join(map(str, ids))
    st.dataframe([_record(row) for row in rows], hide_index=True, width="stretch",
                 key=key, selection_mode="single-row",
                 on_select="ignore" if current.review else lambda: _select_record(repo, key, ids))


def _reset_page():
    st.session_state.field_list_page = 1


def render_field(repo, festival, at):
    fid = festival["festival_id"]
    if take_status() == "prog":  # "done" covers four server statuses, which no existing filter selects.
        st.session_state.field_list_status = "확인중"
        _reset_page()
    with st.container(key="field-page"):
        st.html(f'<div class="field-heading-identity"><h1>{escape(festival["name"])}</h1>'
                f'<p>{at:%Y-%m-%d} 00:00 ~ {at:%H:%M} KST · 반경 {RADIUS}m · 선택 시각 고정 · '
                '10초마다 조회</p></div>')
        st.caption("분석용 기록과 추정 면수가 포함되어 있어 실제 현장 상황과 다를 수 있습니다. "
                   "축제 전체의 추가 필요 면수와 주차장별 부족량의 합은 다를 수 있습니다.")
        _kpis(repo, fid, at)
        _map(repo, festival, at)
        _shortage(repo, fid, RADIUS)

        st.html('<h2 class="field-section-title">오늘 위반 의심 목록</h2>')
        st.caption("행을 선택하면 상세 기록이 열립니다. 미확인 = 미처리 · 확인중 = 검토 진행 중 · 완료 = 정상이용, 계도, 과태료부과, 오탐")
        # Keep controls outside the timed fragments, including uncommitted page input.
        context = (fid, at)
        if st.session_state.get("field_list_context") != context:
            st.session_state.field_list_context = context
            _reset_page()
        filters, sizes, pages = st.columns([2, 1, 1])
        status = filters.selectbox("처리 상태", ["전체", *VIOLATION_STAGES], key="field_list_status",
                                   on_change=_reset_page)
        limit = sizes.selectbox("페이지당 건수", [10, 20, 50, 100], index=1, key="field_list_limit",
                                on_change=_reset_page)
        page = pages.number_input("페이지", min_value=1, step=1, key="field_list_page")
        _list(repo, fid, at, None if status == "전체" else status, limit, (page - 1) * limit)
    if _session(repo).review:
        show_detail(repo)
