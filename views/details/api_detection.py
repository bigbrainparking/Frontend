"""Authenticated ADM-04 drawer. Only explicit button events enqueue a write."""
from html import escape

import streamlit as st

from components.status import review_badge
from data.api_client import ApiError
from data.api_repository import AUTH, VIOLATION_STAGES, timestamp
from views.details.detection import _information_card, _render_image

STAGES = {"unc": "미확인", "prog": "확인 진행 중", "done": "확인 완료"}
RESULTS = tuple(status for status, group in VIOLATION_STAGES.items() if group == "완료")

EVIDENCE = {"image": "증거 사진", "video": "증거 영상"}
EVIDENCE_ERRORS = {
    403: "열람 권한이 없습니다.", 404: "증거 파일이 없습니다.",
    "invalid": "증거 파일 형식을 확인할 수 없습니다.",
    "timeout": "증거 파일을 불러오지 못했습니다.", "network": "증거 파일을 불러오지 못했습니다.",
}


def _stage(status):
    return {"미처리": "unc", "확인중": "prog"}.get(status, "done")


def _time(value):
    return timestamp(value).strftime("%Y-%m-%d %H:%M:%S KST") if value else "미제공"


def _dismiss():
    current = st.session_state.get(AUTH)
    if current:
        current.review = None


def _error(error, operation):
    if error.code == 401:
        st.session_state.pop(AUTH, None)
        st.session_state.api_expired = True
        st.rerun()
    message = {400: "요청 내용이나 메모를 확인해 주세요.", 403: "이 작업을 수행할 권한이 없습니다.",
               404: "해당 위반 기록을 찾을 수 없습니다.", 422: "상태값과 입력 형식을 확인해 주세요."}
    if operation.endswith("저장") and error.code not in message:
        st.error(f"{operation} 결과 확인 실패 · {error} 다시 전송하기 전에 서버 이력을 확인해 주세요.")
    else:
        st.error(f"{operation} 실패 · {message.get(error.code, str(error))}")


def _evidence(review, kind, slot, *, loading=False):
    """Draw one evidence slot from session state. This never performs a request."""
    path = review.detail[f"{kind}_path"]
    if review.media.get(kind, (path,))[0] != path:
        del review.media[kind]
    if not path:
        if kind == "image":
            with slot.container():
                _render_image(None)
        return
    name = EVIDENCE[kind]
    content = review.media.get(kind, (path, None))[1]
    with slot.container(gap="xsmall"):
        if loading:
            st.button(f"{name} 불러오는 중…", key=f"{review.key}-{kind}-loading", disabled=True, width="stretch")
            return
        if isinstance(content, bytes):
            try:
                with st.container(key=f"adm04-{kind}", gap=None):
                    if kind == "image":
                        st.image(content, width="stretch")
                    else:
                        st.video(content, format="video/mp4")
                st.caption("차량번호가 포함된 증거 자료입니다. 화면 캡처·외부 공유에 주의하세요.")
                return
            except Exception:  # Undecodable bytes must not break the drawer.
                content = EVIDENCE_ERRORS["invalid"]
                review.media[kind] = (path, content)
        if content:
            st.error(content)
        else:
            st.html(f'<div class="adm04-image-empty"><p>{name} · 버튼을 누르면 불러옵니다</p></div>')
        _button(review, kind, "다시 시도" if content else f"{name} 보기")


def _load_evidence(repo, review, kind, slot):
    path = review.detail[f"{kind}_path"]
    try:
        result = repo.violation_media(review.violation_id, kind)
    except ApiError as error:
        if error.code == 401:
            _error(error, EVIDENCE[kind])
        result = EVIDENCE_ERRORS.get(error.code, str(error))
    # Store before any Streamlit call, so an interrupting rerun cannot lose the result.
    review.media[kind] = (path, result)
    _evidence(review, kind, slot)


def _information(review, action):
    row = review.detail
    with st.container(key="adm04-header", gap="xsmall"):
        title, badge = st.columns([3, 1.3], gap="xsmall", vertical_alignment="center")
        title.html('<div class="adm04-header-text"><h2>위반 의심 상세</h2>'
                   f'<p>탐지 ID · {row["violation_id"]}</p></div>')
        with badge:
            review_badge(_stage(row["status"]))
    st.html('<p class="adm04-notice">위반 의심 기록입니다. 처리 결과는 담당자가 확인한 후 기록합니다.</p>')
    slots = {kind: st.empty() for kind in EVIDENCE}
    for kind, slot in slots.items():
        _evidence(review, kind, slot, loading=action == kind)
    video = "제공" if row["video_path"] else "미제공"
    source = {"ai": "AI", "officer": "공무원", "dummy": "분석용"}.get(row["detected_by"], row["detected_by"])
    handler = row["handled_by_name"] or (f'담당자 #{row["handled_by"]}' if row["handled_by"] is not None else "미제공")
    location = " · ".join(x for x in (row["district"], row["address"]) if x)
    slot = f' · {row["slot_no"]}번 면' if row["slot_no"] is not None else ""
    progress = "진행 중" if row["ongoing"] else "종료"
    if row["confidence"] is not None:
        confidence = f'AI 신뢰도(참고) {row["confidence"]}%'
    else:
        confidence = "해당 없음(담당자 등록)" if row["detected_by"] == "officer" else "미제공"
    device = f'장비 {row["device_id"]}' if row["device_id"] else "장비 정보 미제공"
    card = _information_card
    st.html(
        '<div class="adm04-information">'
        + card("!", "위반 의심 유형", row["violation_type"], featured=True)
        + '<div class="adm04-information-pair">'
        + card("◷", "탐지 발생 시각", _time(row["detected_at"]))
        + card("◉", "탐지 출처", source, f"진행 여부 · {progress}")
        + '</div>'
        + card("⌖", "발생 위치", (row["lot_name"] or "미제공") + slot, location)
        + '<div class="adm04-information-pair">'
        + card("P", "차량번호", row["plate_number"] or "미제공")
        + card("✓", "처리 상태", row["status"], STAGES[_stage(row["status"])])
        + '</div>'
        + card("◷", "처리자 · 처리 시각", handler, _time(row["handled_at"]))
        + card("◎", "AI 신뢰도 · 장비 정보", confidence, f"{device} · 영상 · {video}")
        + '</div>'
    )
    return slots


def _history(logs):
    with st.container(key="adm04-history", gap="xsmall"):
        st.html("<h3>현장 확인 및 처리 기록</h3>")
        if not logs:
            st.caption("확인 이력이 없습니다.")
            return
        events = []
        for log in reversed(logs):
            parts = [log["user_name"], log["status"], log["memo"], "분석용" if log["is_dummy"] else None]
            description = " · ".join(escape(x) for x in parts if x)
            events.append(f'<li><div><time>{_time(log["at"])}</time><strong>{escape(log["action"])}</strong>'
                          f'</div><p>{description}</p></li>')
        st.html(f'<ol class="adm04-timeline" aria-label="처리 기록 최근순">{"".join(events)}</ol>')


def _queue(key, revision, action):
    current = st.session_state.get(AUTH)
    review = current.review if current else None
    if review and review.key == key and review.revision == revision and review.action is None:
        review.action = action
        review.revision += 1


def _button(review, action, label, disabled=False):
    args = (review.key, review.revision, action)
    st.button(label, key=f"{review.key}-{action}-{review.revision}", disabled=disabled,
              on_click=_queue, args=args, type="primary" if action in ("status", "note") else "secondary")


def _controls(repo, review, action):
    row = review.detail
    key = review.key
    with st.container(key="adm04-review", gap="xsmall"):
        st.html("<h3>담당자 확인 및 메모</h3>")
        stage = st.segmented_control("확인 상태 변경", list(STAGES), required=True,
                                     default=_stage(row["status"]), format_func=STAGES.get, key=f"{key}-stage")
        target = {"unc": "미처리", "prog": "확인중"}.get(stage)
        if stage == "done":
            index = RESULTS.index(row["status"]) if row["status"] in RESULTS else None
            target = st.selectbox("확인 결과", RESULTS, index=index, placeholder="처리 결과를 선택하세요",
                                  key=f"{key}-result")
        allowed = bool(target and target != row["status"])
        if allowed and target == "과태료부과":
            allowed = st.checkbox("담당자가 확인한 과태료 부과 결과를 기록합니다. 자동 부과되지 않습니다.",
                                  key=f"{key}-confirmed")
        elif allowed and target == "미처리":
            st.warning("미처리로 되돌리면 현재 처리자·처리 시각·처리 메모가 지워집니다.")
        _button(review, "status", "처리 상태 저장", disabled=not allowed)
        note = st.text_area("관리 메모", max_chars=500, height=95, key=f"{key}-memo-{review.memo_version}")
        _button(review, "note", "메모 남기기")
        if action not in ("status", "note"):
            return
        try:
            if action == "status":
                if not allowed:
                    st.warning("변경할 상태와 확인 결과를 선택해 주세요.")
                    return
                repo.set_violation_status(review.violation_id, target)
                review.detail = None
                review.notice = "처리 상태를 저장했습니다."
            else:
                if not note.strip() or len(note) > 500:
                    st.warning("공백을 제외한 내용이 있는 500자 이하의 메모를 입력해 주세요.")
                    return
                repo.add_violation_memo(review.violation_id, note)
                review.memo_version += 1
                review.notice = "메모를 저장했습니다."
        except ApiError as error:
            _error(error, "처리 상태 저장" if action == "status" else "메모 저장")
            return
        review.logs = None
        st.rerun()


@st.dialog("위반 의심 상세", width=540, position="right", on_dismiss=_dismiss)
def show_detail(repo):
    current = repo.session
    if not current or current.user["must_change_password"] or not current.review:
        st.rerun()
    review = current.review
    # Consume before any I/O. An uncertain outcome must never replay on a rerun.
    action, review.action = review.action, None
    if action == "refresh":
        review.detail = review.logs = None
    with st.container(key="field-drawer", gap="xsmall"), st.container(key="adm04-detail", gap="small"):
        if review.notice:
            st.success(review.notice)
            review.notice = ""
        try:
            if review.detail is None:
                review.detail = repo.violation_detail(review.violation_id)
        except ApiError as error:
            _error(error, "상세 조회")
            _button(review, "refresh", "서버 기록 다시 조회")
            return
        slots = _information(review, action)
        if current.user["role"] in ("admin", "officer"):
            _controls(repo, review, action)
        else:
            st.caption("조회 전용 계정입니다.")
        try:
            if review.logs is None:
                review.logs = repo.violation_logs(review.violation_id)
            _history(review.logs)
        except ApiError as error:
            _error(error, "처리 이력 조회")
        _button(review, "refresh", "서버 기록 다시 조회")
        # Last, so a slow file never holds back the form or the history.
        if action in slots and review.detail[f"{action}_path"]:
            _load_evidence(repo, review, action, slots[action])
