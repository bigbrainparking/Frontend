# 저장소에서 읽은 탐지 기록에 현재 Streamlit 세션의 확인 변경분을 적용합니다.
import streamlit as st

from data.repository import Repository
from domain.models import Detection

SESSION_KEY = "field_detection_reviews"


def list_reviewed_detections(repository: Repository, date: str) -> list[Detection]:
    changes = st.session_state.get(SESSION_KEY, {})
    return [
        changes.get(row["id"], row)
        for row in repository.list_detections(date)
    ]


def save_review(record: Detection) -> None:
    st.session_state.setdefault(SESSION_KEY, {})[record["id"]] = record
