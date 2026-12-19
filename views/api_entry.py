"""Isolated API entry point. ADM pages still require the complete mock contract."""
import streamlit as st

from components.layout import STYLE_PATH, SERVICE_TITLE
from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository


def credentials(repo, change):
    st.subheader("비밀번호 변경" if change else "공무원 로그인")
    if not repo.client.secure:
        st.warning(str(ApiError("insecure")))
        st.button("로그인", disabled=True, width="stretch")
        return
    if change:
        st.info("계속하려면 임시 비밀번호를 변경해 주세요.")
    with st.form("change" if change else "login", clear_on_submit=True):
        if change:
            old = st.text_input("현재 비밀번호", type="password", max_chars=200)
            new = st.text_input("새 비밀번호 (8자 이상)", type="password", max_chars=200)
            confirm = st.text_input("새 비밀번호 확인", type="password", max_chars=200)
        else:
            login_id = st.text_input("아이디", max_chars=30)
            password = st.text_input("비밀번호", type="password", max_chars=200)
        submit = st.form_submit_button("변경하기" if change else "로그인", width="stretch")
    if not submit:
        return
    if change:
        if not old or len(new) < 8 or new != confirm:
            st.error("현재 비밀번호와 8자 이상의 새 비밀번호, 확인 입력을 확인해 주세요.")
            return
        repo.change_password(old, new)
    else:
        if not login_id.strip() or not password:
            st.error("아이디와 비밀번호를 입력해 주세요.")
            return
        try:
            repo.login(login_id.strip(), password)
        except ApiError as error:
            if error.code != 401:
                raise
            st.error("아이디 또는 비밀번호가 틀립니다.")
            return
    st.rerun()


@st.fragment(run_every="5s")
def check_expiry():
    # Local check only. No HTTP polling or user data in a shared cache.
    if not session_active():
        st.session_state.api_expired = True
        st.rerun()


def session_active():
    try:
        return ApiRepository(st.session_state).session is not None
    except ApiError:
        st.session_state.pop(AUTH, None)
        return False


def render_api():
    try:
        repo = ApiRepository(st.session_state)
        had_session = AUTH in st.session_state
        current = repo.session
        if current:
            check_expiry()
            if not current.user["must_change_password"]:
                from views.api_dashboard import render_api_home

                render_api_home(repo, current)
                return

        with st.container(horizontal=True, horizontal_alignment="center"):
            with st.container(width=460, border=True, key="api-entry"):
                st.html("""<style>
                    .st-key-api-entry h2, .st-key-api-entry h3 {color:#0d1838}
                    .st-key-api-entry [data-testid="stFormSubmitButton"] button {
                        background:#0d1838;color:white;border-color:#0d1838}
                    </style>""")
                st.image(str(STYLE_PATH.with_name("gwangju_logo.png")), width=52)
                st.header(SERVICE_TITLE)
                if current:
                    st.text(f"{current.user['login_id']} · {current.user['role']}")
                    if st.button("로그아웃"):
                        repo.logout()
                        st.rerun()
                elif st.session_state.pop("api_expired", False) or had_session:
                    st.warning("인증이 만료되었습니다. 다시 로그인해 주세요.")
                credentials(repo, current is not None)
    except ApiError as error:
        if error.code in ("config", "insecure"):
            st.session_state.pop(AUTH, None)
        if error.code == 401 and AUTH not in st.session_state:
            st.session_state.api_expired = True
            st.rerun()
        st.error(str(error))
        if st.button("다시 시도"):
            st.rerun()
