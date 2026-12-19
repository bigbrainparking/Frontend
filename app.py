# 데이터 소스를 선택하고 공통 레이아웃과 현재 페이지를 실행합니다.
import os

import streamlit as st

from components.layout import DEMO_DATE_KEY, SERVICE_TITLE, render_layout
from data.provider import get_repository
from views.dashboard import render_dashboard

st.set_page_config(page_title=SERVICE_TITLE, layout="wide", initial_sidebar_state="expanded")


def home() -> None:
    render_dashboard(get_repository(), st.session_state[DEMO_DATE_KEY])


mode = os.getenv("DATA_MODE", "mock").strip().lower()
if mode == "api":
    from views.api_entry import render_api

    render_api()
else:
    st.session_state.pop("_api_auth", None)
    if mode == "mock":
        render_layout(get_repository(), home)
    else:
        st.error("DATA_MODE는 mock 또는 api로 설정해 주세요.")
