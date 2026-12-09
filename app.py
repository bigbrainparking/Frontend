# 데이터 소스를 선택하고 공통 레이아웃과 현재 페이지를 실행합니다.
import streamlit as st

from components.layout import DEMO_DATE_KEY, SERVICE_TITLE, render_layout
from data.provider import get_repository
from views.dashboard import render_dashboard

st.set_page_config(page_title=SERVICE_TITLE, layout="wide", initial_sidebar_state="expanded")


def home() -> None:
    render_dashboard(get_repository(), st.session_state[DEMO_DATE_KEY])


render_layout(get_repository(), home).run()
