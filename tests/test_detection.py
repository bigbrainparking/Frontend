import json
import os
import unittest
from unittest.mock import patch

import requests
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from streamlit.testing.v1 import AppTest

from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository
from test_api import AT, KPI, response
from test_field import BASE, RECORD, session, timers
from test_map import EVENT, PROPS, geo, html


def button(app, label):
    return next(b for b in app.button if b.label == label)


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.detail = dict(RECORD, violation_id=73, district="남구", address="테스트 장소",
                           handled_by=None, handled_by_name=None, handled_at=None, handle_memo=None)
        self.log = dict(log_id=1, at=AT, action="탐지", user_id=None, user_name=None,
                        status="미처리", memo=None, is_dummy=True)
        self.rows = [RECORD, self.detail]
        self.logs = [self.log]
        self.calls = []
        self.failure = {}
        request = patch("requests.Session.request", side_effect=self.request)
        request.start()
        self.addCleanup(request.stop)

    def request(self, method, url, **kwargs):
        path = url.removeprefix(BASE)
        self.calls.append((method, path))
        self.assertFalse(kwargs["allow_redirects"])
        if "/admin/" in path:
            self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        failure = self.failure.get((method, path))
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return response({}, failure)
        if method == "GET":
            return response({
                "/api/festivals": [EVENT],
                "/api/admin/devices": [],
                "/api/admin/festivals/23/kpi": KPI,
                "/api/admin/festivals/23/zones": [],
                "/api/admin/festivals/23/shortage": {"total_by_day": [], "lots": []},
                "/api/festivals/23/map": geo(PROPS),
                "/api/admin/violations": self.rows,
                "/api/admin/violations/73": self.detail,
                "/api/admin/violations/73/logs": self.logs,
            }[path])
        if method == "PATCH":
            self.assertEqual(path, "/api/admin/violations/73")
            self.assertEqual(set(kwargs["json"]), {"status"})
            status = kwargs["json"]["status"]
            self.detail.update(status=status, handled_by_name="담당자", handled_at=AT)
            self.logs.append(dict(self.log, log_id=2, action="상태 변경", status=status))
            return response(self.detail)
        self.assertEqual((method, path), ("POST", "/api/admin/violations/73/logs"))
        self.assertEqual(set(kwargs["json"]), {"memo"})
        self.logs.append(dict(self.log, log_id=3, action="메모", memo=kwargs["json"]["memo"]))
        return response(self.logs[-1], 201)

    def open(self, role="officer"):
        app = AppTest.from_file("../app.py", default_timeout=15)
        current = session()
        current.user["role"] = role
        app.session_state[AUTH] = current
        app.run()
        app._page_hash = next(e.proto.page_script_hash for e in app.sidebar
                              if e.type == "page_link" and e.proto.page == "api-field")
        app.run()
        self.assertNotIn("비공개번호", app.dataframe[0].value.to_string())
        # AppTest has no dataframe row-click helper. Submit the Streamlit selection event.
        event = WidgetStates()
        event.widgets.add(id=app.dataframe[0].proto.id, string_value=json.dumps(
            {"selection": {"rows": [1], "columns": [], "cells": []}}))
        app._run(widget_state=event, fragment_id=timers(app)[-1])
        self.assertFalse(app.exception)
        return app

    def writes(self):
        return [call for call in self.calls if call[0] != "GET"]

    def test_status_and_memo(self):
        app = self.open()
        self.assertIn("비공개번호", html(app))
        self.assertIn("탐지 이미지 미제공", html(app))
        self.assertIn("탐지 ID · 73", html(app))
        app.segmented_control[0].set_value("prog").run()
        self.assertFalse(self.writes())
        self.calls.clear()
        button(app, "처리 상태 저장").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.writes(), [("PATCH", "/api/admin/violations/73")])
        for path in ("festivals/23/kpi", "violations", "violations/73", "violations/73/logs"):
            self.assertIn(("GET", "/api/admin/" + path), self.calls)
        self.assertIn("상태 변경", html(app))
        self.assertIn("담당자", html(app))
        app.text_area[0].input("별도 기록")
        button(app, "메모 남기기").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(self.writes()), 2)
        self.assertIn("별도 기록", html(app))
        self.assertEqual(app.text_area[0].value, "")
        self.assertEqual(self.detail["status"], "확인중")

    def test_viewer_no_media_fetch(self):
        self.detail.update(image_path="https://invalid.example/picture", video_path="/private/video")
        app = self.open("viewer")
        self.assertIn("비공개번호", html(app))
        self.assertNotIn("invalid.example", html(app))
        self.assertNotIn("/private/video", html(app))
        self.assertFalse(app.segmented_control)
        self.assertFalse(app.text_area)
        self.assertFalse(self.writes())

    def test_failure_preserves_draft(self):
        app = self.open("admin")
        self.failure["POST", "/api/admin/violations/73/logs"] = requests.Timeout()
        app.text_area[0].input("작성 중")
        button(app, "메모 남기기").click().run()
        self.assertTrue(app.error)
        self.assertEqual(app.text_area[0].value, "작성 중")
        app.run()
        self.assertEqual(len(self.writes()), 1)
        self.failure["PATCH", "/api/admin/violations/73"] = 403
        app.segmented_control[0].set_value("prog").run()
        button(app, "처리 상태 저장").click().run()
        self.assertIn("권한", app.error[0].value)
        self.assertEqual(app.text_area[0].value, "작성 중")
        self.assertEqual(app.segmented_control[0].value, "prog")
        self.assertEqual(app.session_state[AUTH].review.detail["status"], "미처리")

    def test_refresh_preserves_selection(self):
        app = self.open()
        events = timers(app)
        self.assertEqual(len(events), 3)
        app.text_area[0].input("작성 중").run()
        self.rows = [RECORD]
        for fragment in events:
            app._run(fragment_id=fragment)
        self.assertFalse(app.exception)
        self.assertEqual(app.text_area[0].value, "작성 중")
        self.assertIn("탐지 ID · 73", html(app))
        self.assertFalse(self.writes())

    def test_confirm_result(self):
        app = self.open("admin")
        app.segmented_control[0].set_value("done").run()
        self.assertTrue(button(app, "처리 상태 저장").disabled)
        next(s for s in app.selectbox if s.label == "확인 결과").set_value("과태료부과").run()
        self.assertTrue(button(app, "처리 상태 저장").disabled)
        app.checkbox[0].check().run()
        self.assertFalse(self.writes())
        button(app, "처리 상태 저장").click().run()
        self.assertEqual(self.detail["status"], "과태료부과")
        self.assertEqual(len(self.writes()), 1)

    def test_validation_and_http(self):
        state = {AUTH: session()}
        repo = ApiRepository(state)
        for fn, arg in ((repo.set_violation_status, "계도"), (repo.add_violation_memo, "내용")):
            with self.assertRaises(ApiError) as error:
                fn(73, arg)
            self.assertEqual(error.exception.code, 403)
        state[AUTH].user["role"] = "officer"
        for text in ("  ", "", "가" * 501):
            with self.assertRaises(ApiError):
                repo.add_violation_memo(73, text)
        self.assertFalse(self.calls)
        repo.add_violation_memo(73, "가" * 500)
        self.assertEqual(len(self.writes()), 1)
        os.environ["API_BASE_URL"] = state[AUTH].base = "http://api.invalid"
        repo = ApiRepository(state)
        for fn, arg in ((repo.set_violation_status, "계도"), (repo.add_violation_memo, "내용")):
            with self.assertRaises(ApiError) as error:
                fn(73, arg)
            self.assertEqual(error.exception.code, "insecure")
        self.assertEqual(len(self.writes()), 1)

    def test_missing_record_and_retry(self):
        path = ("GET", "/api/admin/violations/73")
        self.failure[path] = 404
        app = self.open()
        self.assertIn("찾을 수 없습니다", app.error[0].value)
        self.assertNotIn("비공개번호", html(app))
        self.assertFalse(app.text_area)
        self.failure.clear()
        button(app, "서버 기록 다시 조회").click().run()
        self.assertIn("비공개번호", html(app))
        self.assertFalse(self.writes())

    def test_write_unauthorized(self):
        app = self.open()
        self.failure["POST", "/api/admin/violations/73/logs"] = 401
        app.text_area[0].input("만료 전")
        button(app, "메모 남기기").click().run()
        self.assertFalse(app.exception)
        self.assertNotIn(AUTH, app.session_state)
        self.assertNotIn("비공개번호", html(app))
        self.assertFalse(app.text_area)
        self.assertEqual(len(app.text_input), 2)
        self.assertEqual(len(self.writes()), 1)

    def test_invalid_status_and_blank_note(self):
        app = self.open()
        app.text_area[0].input("   ")
        button(app, "메모 남기기").click().run()
        self.assertTrue(app.warning)
        self.assertFalse(self.writes())
        self.failure["PATCH", "/api/admin/violations/73"] = 422
        app.segmented_control[0].set_value("prog").run()
        button(app, "처리 상태 저장").click().run()
        self.assertIn("입력 형식", app.error[0].value)
        self.assertEqual(app.session_state[AUTH].review.detail["status"], "미처리")
        self.assertEqual(app.segmented_control[0].value, "prog")
        self.assertEqual(len(self.writes()), 1)

    def test_duplicate_button_event(self):
        app = self.open()
        app.text_area[0].input("한 번만").run()
        event = WidgetStates()
        event.widgets.add(id=button(app, "메모 남기기").proto.id, trigger_value=True)
        for _ in range(2):
            app._run(widget_state=event)
            self.assertFalse(app.exception)
        self.assertEqual(self.writes(), [("POST", "/api/admin/violations/73/logs")])
