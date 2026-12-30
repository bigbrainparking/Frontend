"""Admin-only account management. Only explicit button events enqueue a write.

Passwords are read once in the submit callback, removed from the widget state there,
and held only inside the queued action until it is popped right before the request.
"""
from html import escape
from re import sub

import pandas as pd
import streamlit as st

from data.api_client import ApiError
from data.api_repository import AUTH, DISTRICTS, ROLES, timestamp, valid_login_id, valid_password
from views.api_field import _session

TABS = ("계정", "계정 만들기", "기관", "로그인 기록", "활동 기록")
TAB_KEY = "accounts-tabs"
ROLE_LABELS = {"admin": "관리자", "officer": "담당 공무원", "viewer": "조회 전용"}
STATUSES = ("사용 중", "비활성", "잠김")
PILLS = {"사용 중": "ok", "비활성": "unk", "잠김": "warn"}
RESULTS = {"ok": "성공", "wrong_password": "비밀번호 틀림", "no_user": "없는 아이디",
           "locked": "잠김", "inactive": "비활성"}
PERIODS = {1: "최근 24시간", 7: "최근 7일", 30: "최근 30일"}
ACTIVITY_KINDS = ("로그인", "조회", "위반 처리", "계정 변경")
DETAIL_LABELS = {"role": "권한", "is_active": "사용 여부", "org_id": "소속 기관", "login_id": "아이디",
                 "name": "이름", "email": "이메일", "phone": "전화번호", "password": "비밀번호"}
ADMIN_ONLY = "관리자만 볼 수 있습니다."
SELF_LIMIT = "자기 계정은 비활성화하거나 권한을 낮출 수 없습니다."
UNCERTAIN = "처리 여부를 확인할 수 없습니다. 목록을 다시 조회해 확인해 주세요."
PASSWORD_RULE = "임시 비밀번호는 8자 이상이어야 하고 확인 입력과 같아야 합니다."
ERRORS = {400: "입력한 값을 확인해 주세요.", 403: "관리자만 처리할 수 있습니다.", 404: "없는 사용자입니다.",
          422: "입력 형식을 확인해 주세요."}
# Optional fields that a save can clear, with the Korean object particle for the last one named.
CLEARABLE = {"email": ("이메일", "을"), "phone": ("전화번호", "를"), "org_id": ("소속 기관", "을")}


def _state():
    current = st.session_state.get(AUTH)
    return current.accounts if current else {}


def _advance(revision):
    """One accepted event per drawn form or button. A repeated click carries an old revision."""
    state = _state()
    if state.get("revision", 0) != revision or state.get("action"):
        return None
    state.update(revision=revision + 1, notice=None)
    return state


def _take(key):
    """Read a password once and delete it from the widget state."""
    value = st.session_state.get(key) or ""
    if key in st.session_state:
        del st.session_state[key]
    return value


def _text(key):
    return (st.session_state.get(key) or "").strip()


def _drop(*names):
    state = _state()
    for name in names:
        state.pop(name, None)


def _left_tab():
    _drop("action", "notice", "confirm", "selected", "edit")


def _reload(*names):
    _drop("notice", *names)


def _check_accounts():
    _reload("users", "orgs")
    st.session_state[TAB_KEY] = TABS[0]


def _dismiss():
    _left_tab()
    state = _state()
    state["table"] = state.get("table", 0) + 1  # A fresh table lets the same row be picked again.


def _rows(repo, state, name, call):
    """Request once, then keep the rows or the error until a save or an explicit retry."""
    if name not in state:
        try:
            state[name] = (call(), None)
        except ApiError as error:
            _session(repo)  # Returns to the login screen after a 401.
            state[name] = (None, ADMIN_ONLY if error.code == 403 else str(error))
    return state[name]


def _queue(state, scope, kind, **values):
    state["action"] = (scope, kind, values)


def _failure(kind, error, *, own=False):
    """Return the message and whether the outcome on the server is unknown."""
    code = error.code
    if code in ("config", "insecure") or type(code) is int and 400 <= code < 500:
        if code == 409 and kind == "create":
            return "이미 있는 아이디입니다.", False
        if code == 400 and own:
            return f"{ERRORS[400]} {SELF_LIMIT}", False
        return ERRORS.get(code, str(error)), False
    return f"{error} {UNCERTAIN}", True


def _send(repo, state, box):
    """Draw a disabled view, then send exactly once. Nothing is ever sent again by a rerun."""
    with box.container():
        st.caption("요청을 처리하고 있습니다.")
        st.button("처리 중…", key=f"accounts-busy-{state.get('revision', 0)}", disabled=True)
    # No Streamlit call may come between this pop and the stored result.
    scope, kind, values = state.pop("action")
    try:
        if kind == "create":
            repo.create_user(**values)
            stale, text = ["users"], "계정을 만들었습니다. 첫 로그인 때 비밀번호를 바꾸게 됩니다."
            if values["org_id"] is not None:
                stale.append("orgs")
        elif kind == "org":
            repo.create_org(**values)
            stale, text = ["orgs"], "기관을 추가했습니다."
        elif kind == "update":
            repo.update_user(values["user_id"], values["changes"])
            stale, text = ["users"], "변경 내용을 저장했습니다."
            if "org_id" in values["changes"]:
                stale.append("orgs")
        else:
            repo.reset_password(**values)
            stale, text = ["users"], "비밀번호를 초기화했습니다. 다음 로그인 때 비밀번호를 바꾸게 됩니다."
        for name in (*stale, {"create": "draft", "org": "org_draft", "update": "edit"}.get(kind)):
            state.pop(name, None)
        state["notice"] = (scope, "success", text, False)
    except ApiError as error:
        own = kind == "update" and _is_self(st.session_state.get(AUTH), values)
        text, uncertain = _failure(kind, error, own=own)
        state["notice"] = (scope, "error", text, uncertain)
        _session(repo)
    st.rerun()


def _notice(state, scope, retry):
    notice = state.get("notice")
    if notice and notice[0] == scope:
        _, level, text, uncertain = notice
        getattr(st, level)(text)
        if uncertain:
            st.button("목록 다시 조회", key=f"accounts-check-{scope}", on_click=retry)


def _is_self(current, row):
    return bool(current) and (row["user_id"] == current.user.get("user_id")
                              or row.get("login_id") == current.user["login_id"])


def _status(row):
    return "비활성" if not row["is_active"] else "잠김" if row["locked"] else "사용 중"


def _time(value):
    return timestamp(value).strftime("%Y-%m-%d %H:%M KST") if value else "기록 없음"


def _role(value):
    return f"{ROLE_LABELS[value]} ({value})"


def _plain(value):
    """Keep server text from being read as Markdown in alerts."""
    return sub(r"([\\`*_{}\[\]()#+.!|<>~$:-])", r"\\\1", value)


def _org_options(orgs, row=None):
    names = {None: "선택 안 함"}
    for org in orgs or ():
        names[org["org_id"]] = org["name"] + (f' · {org["district"]}' if org["district"] else "")
    if row and row["org_id"] is not None:
        names.setdefault(row["org_id"], row["org_name"] or f'기관 #{row["org_id"]}')
    return names


def _org_select(names, value, key):
    options = list(names)
    return st.selectbox("기관", options, index=options.index(value) if value in names else 0,
                        format_func=names.get, key=key)


def _password_inputs(prefix):
    st.text_input("임시 비밀번호 (8자 이상)", type="password", max_chars=200, key=f"{prefix}-password")
    st.text_input("임시 비밀번호 확인", type="password", max_chars=200, key=f"{prefix}-confirm")


def _take_password(prefix):
    password, confirm = _take(f"{prefix}-password"), _take(f"{prefix}-confirm")
    return password if valid_password(password) and password == confirm else None


# ---------- 계정 ----------
def _select(key, ids):
    # Resolve the client index against the exact ordered snapshot it was shown.
    state = _state()
    selection = st.session_state[key]["selection"]["rows"]
    if len(selection) == 1 and type(selection[0]) is int and 0 <= selection[0] < len(ids):
        _drop("notice", "confirm", "edit")
        state["selected"] = ids[selection[0]]


def _accounts(repo, state):
    rows, error = _rows(repo, state, "users", repo.users)
    _, org_error = _rows(repo, state, "orgs", repo.orgs)
    st.button("다시 조회", key="accounts-reload", on_click=_reload, args=("users", "orgs"))
    if org_error:
        st.warning(f"기관 목록 조회 실패 · {org_error}")
    if error:
        st.error(f"계정 목록 조회 실패 · {error}")
        return
    search, role, status = st.columns([2, 1, 1])
    query = search.text_input("아이디·이름 검색", key="accounts-search").strip().casefold()
    role = role.selectbox("권한", ["전체", *ROLES], key="accounts-role",
                          format_func=lambda value: ROLE_LABELS.get(value, value))
    status = status.selectbox("상태", ["전체", *STATUSES], key="accounts-status")
    shown = [row for row in rows if query in f'{row["login_id"]} {row["name"] or ""}'.casefold()
             and role in ("전체", row["role"]) and status in ("전체", _status(row))]
    st.caption(f"전체 {len(rows):,}개 중 {len(shown):,}개 · 행을 선택하면 상세 정보가 열립니다.")
    if not shown:
        st.info("조건에 맞는 계정이 없습니다." if rows else "계정이 없습니다.")
        return
    ids = tuple(row["user_id"] for row in shown)
    key = f"accounts-table-{state.get('table', 0)}-" + "-".join(map(str, ids))
    st.dataframe([{"아이디": row["login_id"], "이름": row["name"] or "이름 없음",
                   "권한": ROLE_LABELS[row["role"]], "기관": row["org_name"] or "기관 없음",
                   "상태": _status(row), "마지막 로그인": _time(row["last_login_at"])} for row in shown],
                 hide_index=True, width="stretch", key=key, selection_mode="single-row",
                 on_select=lambda: _select(key, ids))


def _submit_edit(revision, prefix, row, own):
    state = _advance(revision)
    if state is None:
        return
    values = {name: _text(f"{prefix}-{name}") or None for name in ("name", "email", "phone")}
    values["org_id"] = st.session_state.get(f"{prefix}-org_id")
    values["role"] = row["role"] if own else st.session_state.get(f"{prefix}-role")
    state["edit"] = values
    changes = {name: value for name, value in values.items() if value != (row[name] or None)}
    if not changes:
        state["notice"] = ("detail", "info", "바뀐 항목이 없습니다.", False)
    elif "name" in changes and values["name"] is None:
        state["notice"] = ("detail", "error", "이름은 비울 수 없습니다.", False)
    elif "role" in changes or None in changes.values():
        state["confirm"] = ("update", changes)
    else:
        _queue(state, "detail", "update", user_id=row["user_id"], changes=changes)


def _ask(revision, kind, changes=None):
    state = _advance(revision)
    if state is not None:
        state["confirm"] = (kind, changes)


def _cancel(revision):
    state = _advance(revision)
    if state is not None:
        state.pop("confirm", None)


def _submit_update(revision, row, changes):
    state = _advance(revision)
    if state is not None:
        state.pop("confirm", None)
        _queue(state, "detail", "update", user_id=row["user_id"], changes=changes)


def _submit_reset(revision, prefix, row):
    password = _take_password(prefix)
    state = _advance(revision)
    if state is None:
        return
    if password is None:
        state["notice"] = ("detail", "error", PASSWORD_RULE, False)
        return
    state.pop("confirm", None)
    _queue(state, "detail", "reset", user_id=row["user_id"], temp_password=password)


def _confirmation(state, row, revision, prefix):
    kind, changes = state["confirm"]
    login_id = _plain(row["login_id"])
    if kind == "reset":
        st.warning(f"{login_id} 계정의 비밀번호를 초기화합니다. 지금 쓰는 비밀번호로는 로그인할 수 없게 되고, "
                   "계정 잠금도 풀립니다.")
        with st.form(f"{prefix}-reset"):
            _password_inputs(prefix)
            st.form_submit_button("비밀번호 초기화 확인", type="primary", on_click=_submit_reset,
                                  args=(revision, prefix, row))
    else:
        if changes.get("is_active") is False:
            text = f"{login_id} 계정을 비활성화합니다. 이 사용자는 로그인할 수 없게 됩니다."
        else:
            steps = []
            if "role" in changes:
                steps.append(f'{login_id} 계정의 권한을 {ROLE_LABELS[row["role"]]}에서 '
                             f'{ROLE_LABELS[changes["role"]]}(으)로 바꿉니다.')
            cleared = [label for name, label in CLEARABLE.items() if name in changes and changes[name] is None]
            if cleared:
                names = ", ".join(name for name, _ in cleared)
                steps.append(f"{login_id} 계정의 {names}{cleared[-1][1]} 지웁니다.")
            if len(changes) > len(cleared) + ("role" in changes):
                steps.append("함께 수정한 다른 항목도 저장됩니다.")
            text = " ".join(steps)
        st.warning(text)
        st.button("확인하고 저장", key=f"{prefix}-yes", type="primary", on_click=_submit_update,
                  args=(revision, row, changes))
    st.button("취소", key=f"{prefix}-no", on_click=_cancel, args=(revision,))


def _editor(state, row, orgs, own, revision, prefix):
    draft = state.get("edit") or row
    with st.form(f"{prefix}-edit"):
        st.text_input("이름", value=draft["name"] or "", max_chars=50, key=f"{prefix}-name")
        st.selectbox("권한", ROLES, index=ROLES.index(draft["role"]), format_func=_role, disabled=own,
                     key=f"{prefix}-role")
        _org_select(_org_options(orgs, row), draft["org_id"], f"{prefix}-org_id")
        st.text_input("이메일", value=draft["email"] or "", max_chars=200, key=f"{prefix}-email")
        st.text_input("전화번호", value=draft["phone"] or "", max_chars=50, key=f"{prefix}-phone")
        st.form_submit_button("변경 저장", type="primary", on_click=_submit_edit,
                              args=(revision, prefix, row, own))
    if own:
        st.caption(SELF_LIMIT)
    with st.container(horizontal=True, gap="small"):
        if row["is_active"]:
            st.button("계정 비활성화", key=f"{prefix}-off", disabled=own, on_click=_ask,
                      args=(revision, "update", {"is_active": False}))
        else:
            st.button("다시 사용", key=f"{prefix}-on", on_click=_submit_update,
                      args=(revision, row, {"is_active": True}))
        st.button("비밀번호 초기화", key=f"{prefix}-ask-reset", on_click=_ask, args=(revision, "reset"))


@st.dialog("계정 상세", width=540, position="right", on_dismiss=_dismiss)
def _detail(repo):
    current = _session(repo)
    state = current.accounts
    if state.get("selected") is None or "users" not in state or "orgs" not in state:
        st.rerun()  # The page behind the panel reloads the lists.
    # The shared drawer key reuses the ADM-07 panel style.
    with st.container(key="equipment-drawer", gap="small"), st.container(key="accounts-detail", gap="small"):
        box = st.empty() if state.get("action") else st.container()
        if state.get("action"):
            _send(repo, state, box)
        with box:
            _notice(state, "detail", lambda: _reload("users", "orgs"))
            rows, error = state["users"]
            row = next((item for item in rows or () if item["user_id"] == state["selected"]), None)
            if row is None:
                st.error(f"계정 목록 조회 실패 · {error}" if error else "목록에 없는 사용자입니다.")
                st.button("다시 조회", key="accounts-detail-reload", on_click=_reload, args=("users", "orgs"))
                return
            own = _is_self(current, row)
            status = _status(row)
            st.html(f'<div class="eq-identity"><div><h3>{escape(row["login_id"])}</h3>'
                    f'<p>{escape(row["name"] or "이름 없음")}{" · 로그인한 계정" if own else ""}</p></div>'
                    f'<span class="eq-pill eq-{PILLS[status]}">{status}</span></div>')
            pairs = (("권한", _role(row["role"])), ("기관", row["org_name"] or "기관 없음"),
                     ("이메일", row["email"] or "미등록"), ("전화번호", row["phone"] or "미등록"),
                     ("마지막 로그인", _time(row["last_login_at"])), ("만든 시각", _time(row["created_at"])))
            st.html('<div class="eq-grid">' + "".join(
                f"<div><span>{name}</span><b>{escape(value)}</b></div>" for name, value in pairs) + "</div>")
            revision = state.get("revision", 0)
            prefix = f'account-{row["user_id"]}-{revision}'
            if state.get("confirm"):
                _confirmation(state, row, revision, prefix)
            else:
                _editor(state, row, state["orgs"][0], own, revision, prefix)


# ---------- 계정 만들기 ----------
def _submit_create(revision, prefix):
    password = _take_password(prefix)
    state = _advance(revision)
    if state is None:
        return
    draft = {name: _text(f"{prefix}-{name}") or None for name in ("login_id", "name", "email", "phone")}
    draft.update({name: st.session_state.get(f"{prefix}-{name}") for name in ("role", "org_id")})
    state["draft"] = draft
    problem = None
    if not valid_login_id(draft["login_id"]):
        problem = "아이디는 영문, 숫자, _ . - 만 사용해 3~30자로 입력해 주세요."
    elif not draft["name"]:
        problem = "이름을 입력해 주세요."
    elif password is None:
        problem = PASSWORD_RULE
    if problem:
        state["notice"] = ("create", "error", problem, False)
    else:
        _queue(state, "create", "create", temp_password=password, **draft)


def _create(repo, state):
    orgs, error = _rows(repo, state, "orgs", repo.orgs)
    _notice(state, "create", _check_accounts)
    if error:
        st.warning(f"기관 목록 조회 실패 · {error}")
        st.button("기관 다시 조회", key="accounts-create-orgs", on_click=_reload, args=("orgs",))
    draft = state.get("draft") or {}
    revision = state.get("revision", 0)
    prefix = f"account-new-{revision}"
    with st.form(prefix):
        st.text_input("아이디 (영문·숫자·_.- 3~30자)", value=draft.get("login_id") or "", max_chars=30,
                      key=f"{prefix}-login_id")
        st.text_input("이름", value=draft.get("name") or "", max_chars=50, key=f"{prefix}-name")
        st.selectbox("권한", ROLES, index=ROLES.index(draft.get("role") or "officer"), format_func=_role,
                     key=f"{prefix}-role")
        _org_select(_org_options(orgs), draft.get("org_id"), f"{prefix}-org_id")
        st.text_input("이메일 (선택)", value=draft.get("email") or "", max_chars=200, key=f"{prefix}-email")
        st.text_input("전화번호 (선택)", value=draft.get("phone") or "", max_chars=50, key=f"{prefix}-phone")
        _password_inputs(prefix)
        st.form_submit_button("계정 만들기", type="primary", on_click=_submit_create, args=(revision, prefix))


# ---------- 기관 ----------
def _submit_org(revision, prefix):
    state = _advance(revision)
    if state is None:
        return
    draft = {"name": _text(f"{prefix}-name"), "district": st.session_state.get(f"{prefix}-district")}
    state["org_draft"] = draft
    if draft["name"]:
        _queue(state, "org", "org", **draft)
    else:
        state["notice"] = ("org", "error", "기관명을 입력해 주세요.", False)


def _organizations(repo, state):
    rows, error = _rows(repo, state, "orgs", repo.orgs)
    _notice(state, "org", lambda: _reload("orgs"))
    st.button("다시 조회", key="accounts-org-reload", on_click=_reload, args=("orgs",))
    if error:
        st.error(f"기관 목록 조회 실패 · {error}")
    elif not rows:
        st.info("등록된 기관이 없습니다.")
    else:
        st.dataframe([{"기관명": row["name"], "구": row["district"] or "정보 없음", "소속 인원": row["users"]}
                      for row in rows], hide_index=True, width="stretch")
    draft = state.get("org_draft") or {}
    revision = state.get("revision", 0)
    prefix = f"account-org-{revision}"
    districts = (None, *DISTRICTS)
    with st.form(prefix):
        st.text_input("기관명", value=draft.get("name") or "", max_chars=100, key=f"{prefix}-name")
        st.selectbox("구 (선택)", districts, index=districts.index(draft.get("district")),
                     format_func=lambda value: value or "선택 안 함", key=f"{prefix}-district")
        st.form_submit_button("기관 추가", type="primary", on_click=_submit_org, args=(revision, prefix))


# ---------- 로그인 기록 ----------
def _login_logs(repo, state):
    users, error = _rows(repo, state, "users", repo.users)
    names = {row["user_id"]: row["login_id"] for row in users or ()}
    if error:
        st.warning(f"계정 목록 조회 실패 · {error} 전체 기록만 조회할 수 있습니다.")
    who, count = st.columns([2, 1])
    user_id = who.selectbox("사용자", [None, *names], format_func=lambda value: names.get(value, "전체"),
                            key="accounts-log-user")
    limit = count.selectbox("건수", [50, 100, 200], index=1, key="accounts-log-limit")
    st.button("다시 조회", key="accounts-log-reload", on_click=_reload,
              args=("logs", "users") if error else ("logs",))
    if state.get("log_query") != (user_id, limit):
        state.pop("logs", None)
        state["log_query"] = (user_id, limit)
    rows, error = _rows(repo, state, "logs", lambda: repo.login_logs(user_id, limit))
    if error:
        st.error(f"로그인 기록 조회 실패 · {error}")
        return
    if not rows:
        st.info("로그인 기록이 없습니다.")
        return
    failed = sum(row["result"] != "ok" for row in rows)
    st.caption(f"최신순 {len(rows):,}건 · 실패 {failed:,}건")
    table = pd.DataFrame([{
        "시각 (KST)": timestamp(row["logged_at"]).strftime("%Y-%m-%d %H:%M:%S"),
        "아이디": row["login_id"], "이름": row["user_name"] or "정보 없음",
        "결과": ("" if row["result"] == "ok" else "⚠ ") + RESULTS[row["result"]],
        "IP": row["ip"] or "정보 없음"} for row in rows])
    st.dataframe(table.style.map(
        lambda value: "" if value == RESULTS["ok"] else "background-color:#fdebed;color:#a81524;font-weight:700",
        subset=["결과"]), hide_index=True, width="stretch")


# ---------- 활동 기록 ----------
def _activity_kind(action):
    if action.startswith("로그인"):
        return "로그인"
    if action.startswith("위반 처리"):
        return "위반 처리"
    return "조회" if action.endswith(("조회", "열람", "내려받기")) else "계정 변경"


def _activity_target(row, names):
    kind, target = row["target_type"], row["target_id"]
    if target is None:
        return "-"
    if kind == "violation":
        return f"위반 #{target}"
    if kind == "media":
        return "증거 파일 " + target.rsplit("/", 1)[-1]
    if kind == "user":
        detail = row["detail"] or {}
        known = names.get(int(target)) if target.isdecimal() else None
        login_id = known or detail.get("login_id")  # A deleted account keeps its ID in the record.
        return f"계정 {login_id}" if isinstance(login_id, str) else f"계정 #{target}"
    return target


def _activity_detail(row):
    """Only known keys are shown. Values stay limited to roles and login IDs."""
    detail = row["detail"] or {}
    if "result" in detail:
        return RESULTS.get(detail["result"], "실패")
    parts = []
    for key, label in DETAIL_LABELS.items():
        value = detail.get(key)
        if value is None:
            continue
        if key == "role":
            value = [ROLE_LABELS.get(item, str(item)) for item in (value if isinstance(value, list) else [value])]
        if key in ("role", "login_id"):
            parts.append(f"{label} " + (" → ".join(map(str, value)) if isinstance(value, list) else str(value)))
        elif key != "is_active":  # The action already says enabled or disabled.
            parts.append(f"{label} 바뀜")
    return " · ".join(parts) or "-"


def _activity_logs(repo, state):
    users, error = _rows(repo, state, "users", repo.users)
    names = {row["user_id"]: row["login_id"] for row in users or ()}
    if error:
        st.warning(f"계정 목록 조회 실패 · {error} 전체 기록만 조회할 수 있습니다.")
    who, period, kind, count = st.columns([2, 1, 1, 1])
    user_id = who.selectbox("사용자", [None, *names], format_func=lambda value: names.get(value, "전체"),
                            key="accounts-activity-user")
    days = period.selectbox("기간", list(PERIODS), index=1, format_func=PERIODS.get, key="accounts-activity-days")
    kind = kind.selectbox("종류", ["전체", *ACTIVITY_KINDS], key="accounts-activity-kind")
    limit = count.selectbox("건수", [100, 200, 500, 1000], index=1, key="accounts-activity-limit")
    st.button("다시 조회", key="accounts-activity-reload", on_click=_reload,
              args=("activities", "users") if error else ("activities",))
    if state.get("activity_query") != (user_id, days, limit):
        state.pop("activities", None)
        state["activity_query"] = (user_id, days, limit)
    rows, error = _rows(repo, state, "activities", lambda: repo.activity_logs(user_id, days, limit))
    if error:
        st.error(f"활동 기록 조회 실패 · {error}")
        return
    if not rows:
        st.info("이 기간의 활동 기록이 없습니다.")
        return
    shown = [row for row in rows if kind in ("전체", _activity_kind(row["action"]))]
    text = f"최신순 {len(rows):,}건 중 {len(shown):,}건 · 같은 조회를 10분 안에 반복하면 한 번만 기록됩니다."
    if len(rows) == limit:
        text += " 더 오래된 기록이 있을 수 있으니 건수를 늘려 확인해 주세요."
    st.caption(text)
    if not shown:
        st.info("조건에 맞는 활동 기록이 없습니다.")
        return
    table = pd.DataFrame([{
        "시각 (KST)": timestamp(row["at"]).strftime("%Y-%m-%d %H:%M:%S"),
        "아이디": row["login_id"] or "알 수 없음", "사번": row["employee_no"] or "-",
        "종류": _activity_kind(row["action"]), "활동": row["action"],
        "대상": _activity_target(row, names), "내용": _activity_detail(row)} for row in shown])
    st.dataframe(table.style.map(
        lambda value: "background-color:#fdebed;color:#a81524;font-weight:700" if value == "로그인 실패" else "",
        subset=["활동"]), hide_index=True, width="stretch")


def render_accounts(repo):
    current = _session(repo)
    if current.user["role"] != "admin":
        st.info(ADMIN_ONLY)
        return
    state = current.accounts
    draw = {"계정": (_accounts, "detail"), "계정 만들기": (_create, "create"),
            "기관": (_organizations, "org"), "로그인 기록": (_login_logs, None),
            "활동 기록": (_activity_logs, None)}
    with st.container(key="accounts-page"):
        st.html('<div class="accounts-title"><h1>계정 관리</h1>'
                '<p>저장하면 연결된 서버의 계정이 바로 바뀝니다. 목록은 자동으로 갱신되지 않습니다.</p></div>')
        tabs = st.tabs(TABS, key=TAB_KEY, on_change=_left_tab)
        for index, (name, tab) in enumerate(zip(TABS, tabs, strict=True)):
            if not tab.open:
                continue
            render, scope = draw[name]
            with tab, st.container(key=f"accounts-panel-{index}", gap="small"):
                sending = scope != "detail" and state.get("action", (None,))[0] == scope is not None
                box = st.empty() if sending else st.container()
                if sending:
                    _send(repo, state, box)
                with box:
                    render(repo, state)
    if state.get("selected") is not None:
        _detail(repo)
