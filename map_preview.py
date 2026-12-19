"""Standalone loopback preview. Never loads the officer app or authentication state."""
from datetime import datetime, time

import streamlit as st

from components.layout import STYLE_PATH
from data.api_client import ApiError
from data.api_repository import DEMO_AT, DEMO_ID, SEOUL, ApiRepository
from views.api_map import render_map


def preview():
    st.set_page_config(page_title="공개 주차 지도 미리보기", layout="wide")
    if st.get_option("server.address") not in ("127.0.0.1", "::1", "localhost"):
        st.error("로컬 미리보기는 --server.address=127.0.0.1 옵션으로 실행하세요.")
        return
    st.html(STYLE_PATH)
    st.caption("로컬 지도 미리보기 · 공개 API · 분석용 기록 포함")
    day_col, hour_col, festival_col = st.columns([1, 1, 2])
    day = day_col.date_input("조회 기준일", DEMO_AT.date())
    hour = hour_col.selectbox("한국 시간", [DEMO_AT.hour, 19], format_func=lambda h: f"{h}:00")
    try:
        repo = ApiRepository({})
        rows = repo.festivals(day)
        if not rows:
            st.info("조회된 축제가 없습니다.")
            return
        by_id = {row["festival_id"]: row for row in rows}
        ids = list(by_id)
        selected = festival_col.selectbox("축제", ids, index=ids.index(DEMO_ID) if DEMO_ID in ids else 0,
                                          format_func=lambda i: f"{by_id[i]['short_name']} · #{i}")
        render_map(repo, by_id[selected], datetime.combine(day, time(hour), tzinfo=SEOUL))
    except ApiError as error:
        st.error(str(error))
        if st.button("다시 시도"):
            st.rerun()


if __name__ == "__main__":
    preview()
