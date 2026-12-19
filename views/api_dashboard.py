"""Authenticated API navigation and ADM-01."""
from datetime import date, datetime, time
from html import escape

import streamlit as st

from components.cards import stage_card, status_card
from components.icons import icon_url
from components.layout import MENU_GROUPS, SHELL_ICONS, STYLE_PATH, WEEKDAYS, _render_brand
from data.api_client import ApiError
from data.api_repository import DEMO_AT, DEMO_ID, RADIUS, SEOUL, ApiRepository, Session, timestamp

# Entrypoint widgets that the account page does not draw but must not reset.
SHARED_KEYS = ("api_day", "api_hour", "api_festival")
# Pages that use the shared festival. The others have their own list or filter.
FESTIVAL_ROUTES = ("home", "field", "map", "equipment")
ACCOUNT_ICON = ('<style>.st-key-dashboard-menu [class*="st-key-menu-accounts"] {'
                f'--menu-art: url("{icon_url("users", "#BBC8E0")}");'
                f'--menu-selected-art: url("{icon_url("users", "#91BEFF")}");}}</style>')


def d_day(days: int) -> str:
    if days == 0:
        return "D-day"
    return f"D-{days}" if days > 0 else f"D+{-days}"


def _sidebar(pages, active_page, repo, user):
    with st.sidebar:
        with st.container(key="service-brand", gap=None):
            _render_brand()
        with st.container(key="dashboard-menu", gap=None):
            for group, entries in MENU_GROUPS.items():
                with st.container(key=f"navigation-{entries[0][0]}"):
                    st.html(f'<p class="dashboard-menu-group">{escape(group)}</p>')
                    for name, _, title, _ in entries:
                        active = name in pages and pages[name].url_path == active_page.url_path
                        suffix = "-selected" if active else ""
                        with st.container(key=f"menu-{name}{suffix}", gap=None):
                            st.page_link(pages.get(name, pages["home"]), label="홈" if name == "home" else title,
                                         disabled=name not in pages, width="stretch")
            if user["role"] == "admin":
                with st.container(key="navigation-accounts"):
                    st.html(ACCOUNT_ICON)
                    st.html('<p class="dashboard-menu-group">관리자</p>')
                    suffix = "-selected" if pages["accounts"].url_path == active_page.url_path else ""
                    with st.container(key=f"menu-accounts{suffix}", gap=None):
                        st.page_link(pages["accounts"], label="계정 관리", width="stretch")
        with st.container(key="dashboard-sidebar-footer"):
            st.html(f'<p class="dashboard-sidebar-note">{escape(user["login_id"])} · '
                    f'{escape(user["role"])}<br>서버 데이터 · 분석용 기록 포함</p>')
        # The footer is hidden on compact sidebars.
        if st.button("로그아웃", width="stretch"):
            repo.logout()
            st.rerun()


def _header(start, end, route, repo, pages):
    from views.api_notifications import notification_bell
    default = max(start.date(), min(end.date(), DEMO_AT.date()))
    with st.container(key="dashboard-top", horizontal=True, vertical_alignment="center", gap="small"):
        code, title = {"home": ("ADM-01", "메인 대시보드"), "field": ("ADM-03", "현장 관리"),
                       "map": ("ADM-05", "관리 지도"), "equipment": ("ADM-07", "장비 현황"),
                       "prep": ("ADM-02", "사전 준비"), "results": ("ADM-06", "운영 결과"),
                       "stats": ("ADM-08", "전체 통계")}[route]
        st.html(f'<div class="dashboard-page-title"><span>{code}</span><strong>{title}</strong></div>')
        st.html('<span class="dashboard-demo-tag">서버 데이터 · 실시간 아님</span>')
        with st.container(key="dashboard-date-control", width="content", gap=None):
            with st.popover("시연 기준일 및 시각"):
                day = st.date_input("시연 기준일", default, min_value=start.date(), max_value=end.date(),
                                    key="api_day")
                hour = st.radio("한국 표준시", [DEMO_AT.hour, 19], key="api_hour",
                                format_func=lambda h: f"{h:02}:00" + (" · AI 테스트" if h == 19 else " · 기본"))
        notification_bell(repo, pages["field"], route == "field")
    return datetime.combine(day, time(hour), tzinfo=SEOUL)


def _keep(*keys):
    """Streamlit drops the value of a widget that a run does not draw, unless it is set again."""
    for key in keys:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def _accounts(page, repo, current, field_page):
    """No festival, date or public API is needed here."""
    from views.api_notifications import notification_bell
    _keep(*SHARED_KEYS)
    with st.container(key="dashboard-top", horizontal=True, vertical_alignment="center", gap="small"):
        st.html('<div class="dashboard-page-title"><span>ADMIN</span><strong>계정 관리</strong></div>')
        st.html('<span class="dashboard-demo-tag">서버 데이터 · 실시간 아님</span>')
        if current.user["role"] == "admin":
            notification_bell(repo, field_page, False)
    page.run()


def _equipment_counts(repo, state, at):
    """Status counts of every device, requested once per visit and reference time."""
    if state.get("at") != at:
        try:
            devices, error = repo.devices(None, at), None
        except ApiError as failure:
            from views.api_field import _session
            _session(repo)  # Returns to the login screen after a 401.
            devices, error = [], str(failure)
        # Devices without a status are not installed yet. No status at all means no data, not zero.
        statuses = [row["status"] for row in devices if row["status"] is not None]
        state.update(at=at, error=error,
                     counts={code: statuses.count(code) for code in ("warn", "unk")} if statuses else {})
    return state["counts"], state["error"]


def _cards(rows, at, pages, repo, state, *, in_range):
    from views.api_preparation import upcoming_festivals
    upcoming = upcoming_festivals(rows, at.date())
    ongoing = [r for r in rows if r["status"] == "진행중"]
    ended = sorted((r for r in rows if r["status"] == "종료"), key=lambda r: r["end_date"], reverse=True)
    with st.container(key="home-dashboard", gap=None):
        st.html('<div class="home-greeting">'
                f'<p>{at.year}년 {at.month}월 {at.day}일 {WEEKDAYS[at.weekday()]}요일 · '
                f'시연 기준 시각 {at:%H:%M} KST · 반경 {RADIUS}m</p>'
                f'<h1>{at.month}월 {at.day}일, 오늘 어디를 챙겨야 할까요?</h1></div>')
        with st.container(key="home-stages"):
            prep, field, results = st.columns([1, 1.5, 1])
            with prep:
                stage_card("prep", "예정 행사", len(upcoming), "개 행사", pages["prep"], "준비할 일 보기",
                           summary="가장 가까운 행사까지" if upcoming else "45일 안에 예정된 행사가 없어요",
                           days_until_start=(date.fromisoformat(upcoming[0]["start_date"]) - at.date()).days
                           if upcoming else None,
                           note=upcoming[0]["short_name"] if upcoming else "")
            with field:
                events = tuple((r["short_name"], f"{r['start_date'][5:]} ~ {r['end_date'][5:]}")
                               for r in ongoing[:3])
                stage_card("field", "진행 중인 행사", len(ongoing), "개 행사", pages["field"],
                           "현장 관리 시작" if ongoing else "현장 관리 화면 보기",
                           summary="" if ongoing else "오늘 진행 중인 행사가 없어요",
                           events=events, extra_events=max(0, len(ongoing) - len(events)))
            with results:
                stage_card("results", "종료 행사", len(ended), "개 행사", pages["results"], "결과 보고서 보기",
                           summary="최근 종료 행사" if ended else "종료된 행사가 없어요",
                           note=ended[0]["short_name"] if ended else "")
        with st.container(key="home-metrics"):
            counts, error = _equipment_counts(repo, state, at) if in_range else ({}, None)
            # No server value matches today's review counts up to the reference time, so they stay empty.
            metrics = (("done", "건", "field"), ("prog", "건", "field"),
                       ("warn", "대", "equipment"), ("unk", "대", "equipment"))
            for column, (code, unit, target) in zip(st.columns(4, gap="small"), metrics, strict=True):
                with column:
                    status_card(code, counts.get(code), unit, pages[target])
        if error:
            st.error(f"장비 상태 조회 실패 · {error}")
            st.button("장비 상태 다시 조회", key="home-equipment-retry", on_click=state.clear)


def _festivals(rows, row):
    st.text(f"{row['district'] or '지역 정보 없음'} · {row['venue'] or '장소 정보 없음'} · "
            f"{row['start_date']} ~ {row['end_date']} · {row['status']} · {d_day(row['d_day'])}")
    with st.expander("전체 축제 일정"):
        st.dataframe([{"축제": r["name"], "지역": r["district"] or "정보 없음",
                       "시작일": r["start_date"], "종료일": r["end_date"],
                       "상태": r["status"], "D-day": d_day(r["d_day"])} for r in rows],
                     hide_index=True, width="stretch")


def render_api_home(repo: ApiRepository, current: Session):
    def dashboard():
        _festivals(rows, festival)

    def management():
        from views.api_map import render_map
        render_map(repo, festival, at)

    def field():
        from views.api_field import render_field
        render_field(repo, festival, at)

    def equipment():
        from views.api_equipment import render_equipment
        render_equipment(repo, festival["festival_id"], at)

    def preparation():
        from views.api_preparation import render_preparation
        render_preparation(repo, rows, at)

    def results():
        from views.api_results import render_results
        render_results(repo, rows, at.date())

    def statistics():
        from views.api_statistics import render_statistics
        render_statistics(repo, rows, at.date(), start.date())

    def accounts():
        from views.api_accounts import render_accounts
        render_accounts(repo)

    st.html(STYLE_PATH)
    st.html(SHELL_ICONS)
    pages = {
        "home": st.Page(dashboard, title="홈 대시보드", default=True),
        "prep": st.Page(preparation, title="사전 준비", url_path="api-preparation"),
        "field": st.Page(field, title="현장 관리", url_path="api-field"),
        "map": st.Page(management, title="관리 지도", url_path="api-map"),
        "results": st.Page(results, title="운영 결과", url_path="api-results"),
        "equipment": st.Page(equipment, title="장비 현황", url_path="api-equipment"),
        "stats": st.Page(statistics, title="전체 통계", url_path="api-statistics"),
        # Registered for every role so that a direct link explains itself.
        "accounts": st.Page(accounts, title="계정 관리", url_path="api-accounts"),
    }
    page = st.navigation(list(pages.values()), position="hidden")
    route = next(key for key, item in pages.items() if item.url_path == page.url_path)
    if route != "home":
        current.home.clear()  # Each visit to the home page reads the device status again.
    if route != "accounts":
        current.accounts.clear()  # Personal data and drafts do not outlive the page.
    _sidebar(pages, page, repo, current.user)
    if route == "accounts":
        _accounts(page, repo, current, pages["field"])
        return
    if route not in FESTIVAL_ROUTES:
        _keep("api_festival")
    if current.info is None:
        current.info = repo.data_info()
    start, end = (timestamp(current.info[k]) for k in ("occupancy_from", "occupancy_to"))
    if start is None or end is None:
        st.info("점유 데이터 조회 기간이 제공되지 않았습니다.")
        return
    at = _header(start, end, route, repo, pages)
    rows = repo.festivals(at.date())
    if repo.session is None:
        st.rerun()
    if not rows:
        st.info("조회된 축제가 없습니다.")
        return
    in_range = start <= at <= end
    if not in_range:
        st.warning("선택 시각은 점유 데이터 범위 밖입니다. 축제 일정만 표시합니다.")
        if route != "home":
            return
    # Widgets in the entrypoint keep their values across page switches.
    if route == "home":
        _cards(rows, at, pages, repo, current.home, in_range=in_range)
    if route in FESTIVAL_ROUTES:
        by_id = {r["festival_id"]: r for r in rows}
        ids = list(by_id)
        selected = st.selectbox(f"축제 ({len(rows)}개)", ids, key="api_festival",
                                index=ids.index(DEMO_ID) if DEMO_ID in ids else 0,
                                format_func=lambda i: f"{by_id[i]['short_name']} · #{i}")
        festival = by_id[selected]
    page.run()
