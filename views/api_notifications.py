"""Shared notifications in the header. Only explicit button events enqueue a write."""
from html import escape
from time import monotonic

import streamlit as st

from components.icons import icon_url
from data.api_client import ApiError
from data.api_repository import AUTH, Review, timestamp
from views.api_field import _session

KEY = "api-notices"
PAGE, LIMIT = 20, 200
INTERVAL = 30
TYPES = {"violation": "위반 의심", "shortage": "주차면 부족", "system": "시스템"}
ERRORS = {403: "알림을 처리할 권한이 없습니다.", 422: "요청 형식을 확인해 주세요.", "invalid": "데이터 형식 오류입니다."}
UNCERTAIN = ("timeout", "network", "invalid", 500, 503)


def _state():
    current = st.session_state.get(AUTH)
    return current.notices if current else {}


def _opened():
    state = _state()
    for key in ("rows", "error", "notice", "confirm", "action", "load"):
        state.pop(key, None)
    if st.session_state.get(KEY):
        state["load"] = "first"


def _reload():
    _state().update(load="first", notice=None)


def _more(offset):
    state = _state()
    if state.get("offset") == offset:
        state["load"] = "more"


def _confirm(show):
    _state()["confirm"] = show


def _queue(revision, action):
    state = _state()
    if state.get("revision", 0) == revision and not state.get("action"):
        state.update(action=action, revision=revision + 1, confirm=False, notice=None)


def _go(violation_id):
    st.session_state[KEY] = False
    _state()["goto"] = violation_id


def _count(repo, state):
    state["checked"] = monotonic()
    try:
        state["count"] = repo.unread_count()
    except ApiError:
        _session(repo)  # Returns to the login screen after a 401.
        state["count"] = None


def _badge(slot, count):
    if count is None:
        slot.html('<span class="notice-failed" role="status">알림 확인 실패</span>')
    elif count:
        shown = "99+" if count >= 100 else count
        slot.html(f'<span class="notice-badge" role="status" aria-label="안 읽은 알림 {count}건">{shown}</span>')
    else:
        slot.empty()


def _load(repo, state, unread, *, more=False, limit=PAGE):
    offset = state["offset"] if more else 0
    try:
        rows = repo.notifications(unread, limit, offset)
    except ApiError as error:
        _session(repo)
        state["error"] = f"알림 조회 실패 · {ERRORS.get(error.code, str(error))}"
        if not more:
            state["rows"] = None
        return
    # New arrivals shift the offset, so a page can repeat rows that are already shown.
    known = {row["notification_id"] for row in state["rows"]} if more else set()
    kept = state["rows"] if more else []
    state.update(rows=kept + [row for row in rows if row["notification_id"] not in known],
                 offset=offset + len(rows), more=len(rows) == limit, error=None)


def _write(repo, state, action, unread):
    kind, number = action
    try:
        updated = repo.read_all_notifications() if kind == "all" else repo.read_notification(number)
    except ApiError as error:
        _session(repo)
        message = ("처리 여부를 확인할 수 없습니다. 다시 조회로 확인해 주세요." if error.code in UNCERTAIN
                   else ERRORS.get(error.code, str(error)))
        state["notice"] = ("error", f"읽음 처리 실패 · {message}")
        return
    if updated:
        state["notice"] = ("success", f"{updated:,}건을 읽음으로 표시했습니다.")
    else:
        state["notice"] = ("info", "새로 읽음 처리할 알림이 없습니다." if kind == "all"
                           else "이미 다른 담당자가 읽었거나 없는 알림입니다.")
    _count(repo, state)
    # Keep the depth the user had already paged to.
    _load(repo, state, unread, limit=min(LIMIT, max(PAGE, state.get("offset", 0))))


def _read_label(row):
    if not row["is_read"]:
        return "안 읽음"
    read = timestamp(row["read_at"])
    when = "시각 데이터 없음"
    if read:
        same_day = read.date() == timestamp(row["created_at"]).date()
        when = f"{read:%H:%M}" if same_day else f"{read:%Y-%m-%d %H:%M}"
    return f'읽음 · {row["read_by_name"] or "읽은 사람 데이터 없음"} · {when}'


def _item(row, revision, *, writer, busy):
    number = row["notification_id"]
    kind = row["type"] if row["type"] in TYPES else "other"
    body = f'<p>{escape(row["body"])}</p>' if row["body"] else ""
    st.html(f'<div class="notice-item{"" if row["is_read"] else " notice-unread"}"><div>'
            f'<span class="notice-type notice-{kind}">{TYPES.get(kind, "기타")}</span>'
            f'<time>{timestamp(row["created_at"]):%Y-%m-%d %H:%M} KST</time></div>'
            f'<strong>{escape(row["title"])}</strong>{body}<small>{escape(_read_label(row))}</small></div>')
    opens = row["type"] == "violation" and row["violation_id"] is not None
    reads = writer and not row["is_read"]
    if opens or reads:
        suffix = f"{number}-{revision}{'-busy' if busy else ''}"
        with st.container(horizontal=True, gap="xsmall"):
            if opens:
                st.button("위반 상세 열기", key=f"notice-open-{suffix}", disabled=busy,
                          on_click=_go, args=(row["violation_id"],))
            if reads:
                st.button("읽음", key=f"notice-read-{suffix}", disabled=busy,
                          on_click=_queue, args=(revision, ("one", number)))


def _draw(slot, state, *, writer, busy=False):
    """Draw session state only. Keys differ while busy because both draws share one run."""
    revision = state.get("revision", 0)
    suffix = f"{revision}{'-busy' if busy else ''}"
    rows = state.get("rows")
    with slot.container(gap="xsmall"):
        if busy:
            st.caption("읽음 처리 중입니다.")
        if state.get("notice"):
            level, text = state["notice"]
            getattr(st, level)(text)
        if writer and state.get("confirm"):
            st.warning("모든 담당자에게 읽음으로 표시됩니다. 계속할까요?")
            with st.container(horizontal=True, gap="xsmall"):
                st.button("계속", key=f"notice-all-{suffix}", type="primary", disabled=busy,
                          on_click=_queue, args=(revision, ("all", None)))
                st.button("취소", key=f"notice-cancel-{suffix}", disabled=busy, on_click=_confirm, args=(False,))
        elif writer:
            st.button("모두 읽음", key=f"notice-ask-{suffix}", on_click=_confirm, args=(True,),
                      disabled=busy or (state.get("count") == 0 and all(row["is_read"] for row in rows or ())))
        if rows is not None:
            if not rows:
                st.info("알림이 없습니다.")
            else:
                with st.container(key=f"notice-list{'-busy' if busy else ''}", height=420, gap="xsmall"):
                    for row in rows:
                        _item(row, revision, writer=writer, busy=busy)
                    if state.get("more"):
                        st.button("더 보기", key=f"notice-more-{state['offset']}-{suffix}", width="stretch",
                                  disabled=busy, on_click=_more, args=(state["offset"],))
        if state.get("error"):
            st.error(state["error"])


def _panel(repo, current, state, badge):
    st.caption("알림은 실제 서버 시각 기준입니다")
    writer = current.user["role"] in ("admin", "officer")
    if not writer:
        st.caption("조회 전용 계정입니다.")
    with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
        unread = st.toggle("안 읽은 알림만", key="notice-unread-only", on_change=_reload)
        st.button("다시 조회", key="notice-reload", on_click=_reload)
    slot = st.empty()
    # Consume before any I/O. An uncertain outcome must never replay on a rerun.
    action, load = state.pop("action", None), state.pop("load", None)
    if action:
        _draw(slot, state, writer=writer, busy=True)
        _write(repo, state, action, unread)
        _badge(badge, state["count"])
    elif load:
        _load(repo, state, unread, more=load == "more")
    _draw(slot, state, writer=writer)


@st.fragment(run_every=INTERVAL)
def notification_bell(repo, field_page, on_field):
    current = _session(repo)
    state = current.notices
    target = state.pop("goto", None)
    if target is not None:
        current.review = Review(target, opening=False)
        if on_field:
            st.rerun()
        st.switch_page(field_page)
    # The header reruns with every interaction; only an elapsed interval may poll again.
    if "checked" not in state or monotonic() - state["checked"] >= INTERVAL - 1:
        _count(repo, state)
    st.html(f'<style>:root {{--shell-icon-bell: url("{icon_url("bell", "#0E1630")}");}}</style>')
    with st.container(key="notice-bell", width="content", gap=None):
        badge = st.empty()
        _badge(badge, state["count"])
        # A changed label or help text is a new widget to Streamlit and would close the popover.
        popover = st.popover("알림", key=KEY, on_change=_opened)
        if popover.open:
            with popover:
                _panel(repo, current, state, badge)
