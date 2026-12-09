# 축제 보고서의 열람 상태를 현재 Streamlit 세션에 유지합니다.
import streamlit as st

READ_REPORTS_KEY = "session_read_festival_reports"


def read_report_ids() -> frozenset[str]:
    return st.session_state.get(READ_REPORTS_KEY, frozenset())


def mark_report_read(festival_id: str) -> None:
    read = read_report_ids()
    if festival_id not in read:
        st.session_state[READ_REPORTS_KEY] = read | {festival_id}
