"""ADM-04 evidence viewing. Every HTTP response is simulated."""
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

import requests
import streamlit as st
from PIL import Image
from streamlit.proto.WidgetStates_pb2 import WidgetStates

import test_detection
from data.api_client import MEDIA, ApiError
from data.api_repository import AUTH, ApiRepository, Review
from test_detection import button
from test_field import BASE, session, timers
from test_map import html

IMAGE = "ai/2026 1224/증거_00003.jpg"
VIDEO = "ai/20261224/clip.mp4"
IMAGE_URL = "/api/admin/media/ai/2026%201224/%EC%A6%9D%EA%B1%B0_00003.jpg"
VIDEO_URL = "/api/admin/media/ai/20261224/clip.mp4"
NOTICE = "차량번호가 포함된 증거 자료입니다. 화면 캡처·외부 공유에 주의하세요."


def picture():
    output = BytesIO()
    Image.new("RGB", (8, 8)).save(output, "JPEG")
    return output.getvalue()


def binary(content=b"", kind="image/jpeg", status=200, **headers):
    result = requests.Response()
    result.status_code = status
    result.raw = BytesIO(content)
    result.headers.update({"Content-Type": kind}, **headers)
    return result


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class EvidenceTests(test_detection.DetectionTests):
    """Reuses the drawer harness; inherited cases are removed by load_tests below."""

    def setUp(self):
        super().setUp()
        self.media = []
        self.replies = {IMAGE_URL: lambda: binary(picture()),
                        VIDEO_URL: lambda: binary(b"\0\0\0\x18ftypmp42", "video/mp4")}
        self.detail.update(image_path=IMAGE, video_path=VIDEO)

    def request(self, method, url, **kwargs):
        path = url.removeprefix(BASE)
        if "/media/" not in path:
            return super().request(method, url, **kwargs)
        self.assertEqual(method, "GET")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertTrue(kwargs["stream"])
        self.assertRegex(kwargs["headers"]["Authorization"], "^Bearer .+")
        self.media.append((path, kwargs["timeout"]))
        reply = self.replies[path]()
        if isinstance(reply, Exception):
            raise reply
        return reply

    def labels(self, app):
        return [b.label for b in app.button]

    def assert_private(self, app):
        shown = "".join(str(m) for m in app._last_run_msgs) + html(app)
        shown += "".join(e.value for e in app.error)
        for secret in ("00003", "clip.mp4", "api/admin/media", "20261224/"):
            self.assertNotIn(secret, shown)

    def test_open_requests_nothing(self):
        for role in ("admin", "officer", "viewer"):
            app = self.open(role)
            self.assertIn("증거 사진 보기", self.labels(app))
            self.assertIn("증거 영상 보기", self.labels(app))
            self.assert_private(app)
        self.assertFalse(self.media)

    def test_missing_paths(self):
        self.detail.update(image_path=None, video_path=None)
        app = self.open()
        self.assertIn("탐지 이미지 미제공", html(app))
        self.assertIn("영상 · 미제공", html(app))
        self.assertFalse([x for x in self.labels(app) if x.startswith("증거")])

    def test_image_click_and_refresh(self):
        app = self.open("viewer")
        button(app, "증거 사진 보기").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.media, [(IMAGE_URL, (2, 10))])
        self.assertEqual(len(app.get("image")), 1)
        self.assertIn(NOTICE, [c.value for c in app.caption])
        self.assertNotIn("증거 사진 보기", self.labels(app))
        self.assert_private(app)
        for fragment in timers(app):
            app._run(fragment_id=fragment)
        app.run()
        self.assertEqual(len(app.get("image")), 1)
        button(app, "서버 기록 다시 조회").click().run()
        self.assertEqual(len(app.get("image")), 1)
        self.assertEqual(len(self.media), 1)

    def test_video_click(self):
        app = self.open()
        button(app, "증거 영상 보기").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.media, [(VIDEO_URL, (2, 20))])
        self.assertEqual(len(app.get("video")), 1)
        self.assertIn(NOTICE, [c.value for c in app.caption])
        self.assertIn("증거 사진 보기", self.labels(app))
        self.assert_private(app)

    def test_loading_button_disabled_and_duplicate_click(self):
        app = self.open()
        clicked = button(app, "증거 사진 보기").proto.id
        event = WidgetStates()
        event.widgets.add(id=clicked, trigger_value=True)
        drawn = []
        during = []

        def reply():
            during.extend(drawn)  # What the user can see while the request is in flight.
            return binary(picture())

        def spy(label, **kwargs):
            drawn.append((label, kwargs.get("disabled", False)))
            return original(label, **kwargs)

        self.replies[IMAGE_URL] = reply
        original = st.button
        with patch("streamlit.button", side_effect=spy):
            app._run(widget_state=event)
        self.assertIn(("증거 사진 불러오는 중…", True), during)
        self.assertNotIn("증거 사진 보기", [label for label, _ in during])
        self.assertEqual(len(app.get("image")), 1)
        app._run(widget_state=event)
        self.assertEqual(len(self.media), 1)

    def test_status_save_keeps_media_and_memo(self):
        app = self.open()
        app.text_area[0].input("작성 중")
        button(app, "증거 사진 보기").click().run()
        self.assertEqual(app.text_area[0].value, "작성 중")
        app.segmented_control[0].set_value("prog").run()
        button(app, "처리 상태 저장").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("image")), 1)
        self.assertEqual(app.text_area[0].value, "작성 중")
        self.assertEqual(len(self.media), 1)

    def test_media_dies_with_selection(self):
        app = self.open()
        button(app, "증거 사진 보기").click().run()
        first = app.session_state[AUTH].review
        self.assertIsInstance(first.media["image"][1], bytes)
        # AppTest cannot dismiss a dialog; apply what on_dismiss does, then select again.
        app.session_state[AUTH].review = None
        app.run()
        self.assertFalse(app.get("image"))
        event = WidgetStates()
        event.widgets.add(id=app.dataframe[0].proto.id, string_value=json.dumps(
            {"selection": {"rows": [1], "columns": [], "cells": []}}))
        app._run(widget_state=event, fragment_id=timers(app)[-1])
        self.assertIsNot(app.session_state[AUTH].review, first)
        self.assertEqual(app.session_state[AUTH].review.media, {})
        self.assertIn("증거 사진 보기", self.labels(app))
        self.assertEqual(len(self.media), 1)
        state = {AUTH: app.session_state[AUTH]}
        ApiRepository(state).logout()
        self.assertFalse(state)

    def test_changed_path_discards_media(self):
        app = self.open()
        button(app, "증거 사진 보기").click().run()
        self.detail["image_path"] = "ai/other.png"
        button(app, "서버 기록 다시 조회").click().run()
        self.assertFalse(app.get("image"))
        self.assertEqual(app.session_state[AUTH].review.media, {})
        self.assertEqual(len(self.media), 1)

    def test_bad_paths_never_sent(self):
        state = {AUTH: session()}
        repo = ApiRepository(state)
        review = state[AUTH].review = Review(73, detail={})
        for kind, path in [("image", p) for p in (
                "../x.jpg", "a/../x.jpg", "/abs.jpg", "a.exe", "http://h.invalid/x.jpg", "a\\x.jpg",
                "a.jpg?x=.jpg", "a#.jpg", "a\n.jpg", "\ud800.jpg", "a.mp4", "", None)] + [
                ("video", "a.jpg"), ("other", "a.jpg")]:
            review.detail = {f"{kind}_path": path}
            with self.subTest(path=path), self.assertRaises(ApiError) as error:
                repo.violation_media(73, kind)
            self.assertEqual(error.exception.code, "invalid")
        review.detail = {"image_path": IMAGE}
        with self.assertRaises(ApiError):
            repo.violation_media(74, "image")
        self.assertFalse(self.media)
        self.detail["image_path"] = "../x.jpg"
        app = self.open()
        button(app, "증거 사진 보기").click().run()
        self.assertEqual(app.error[0].value, "증거 파일 형식을 확인할 수 없습니다.")
        self.assertFalse(self.media)

    def test_rejected_content(self):
        big = MEDIA["image"][1] + 1
        invalid, large = "증거 파일 형식을 확인할 수 없습니다.", "파일이 너무 커서 표시할 수 없습니다."
        app = self.open()
        label = "증거 사진 보기"
        for reply, message in (
                (lambda: binary(b"<html>", "text/html"), invalid),
                (lambda: binary(picture(), "video/mp4"), invalid),
                (lambda: binary(b"broken"), invalid),
                (lambda: binary(b""), invalid),
                (lambda: binary(b"x", **{"Content-Length": str(big)}), large),
                (lambda: binary(b"x" * big), large)):
            self.replies[IMAGE_URL] = reply
            button(app, label).click().run()
            label = "다시 시도"
            self.assertFalse(app.exception)
            self.assertEqual([e.value for e in app.error], [message])
            self.assertFalse(app.get("image"))
            self.assertIsInstance(app.session_state[AUTH].review.media["image"][1], str)

    def test_failures_retry_only_on_click(self):
        app = self.open()
        label = "증거 사진 보기"
        failed = "증거 파일을 불러오지 못했습니다."
        for count, (reply, message) in enumerate((
                (binary(status=404), "증거 파일이 없습니다."),
                (binary(status=403), "열람 권한이 없습니다."),
                (requests.Timeout(IMAGE), failed),
                (requests.ConnectionError(IMAGE), failed),
                (binary(status=503), str(ApiError(503)))), 1):
            self.replies[IMAGE_URL] = lambda reply=reply: reply
            button(app, label).click().run()
            label = "다시 시도"
            self.assertFalse(app.exception)
            self.assertEqual([e.value for e in app.error], [message])
            self.assert_private(app)
            for fragment in timers(app):
                app._run(fragment_id=fragment)
            app.run()
            self.assertEqual(len(self.media), count)
        self.replies[IMAGE_URL] = lambda: binary(picture())
        button(app, label).click().run()
        self.assertEqual(len(app.get("image")), 1)
        self.assertFalse(app.error)

    def test_unauthorized(self):
        app = self.open()
        self.replies[IMAGE_URL] = lambda: binary(status=401)
        button(app, "증거 사진 보기").click().run()
        self.assertFalse(app.exception)
        self.assertNotIn(AUTH, app.session_state)
        self.assertEqual(len(app.text_input), 2)
        self.assertNotIn("비공개번호", html(app))
        self.assertEqual(len(self.media), 1)

    def test_http_blocked(self):
        os.environ["API_BASE_URL"] = "http://api.invalid"
        state = {AUTH: session()}
        state[AUTH].base = "http://api.invalid"
        state[AUTH].review = Review(73, detail={"image_path": IMAGE, "video_path": VIDEO})
        for kind in MEDIA:
            with self.assertRaises(ApiError) as error:
                ApiRepository(state).violation_media(73, kind)
            self.assertEqual(error.exception.code, "insecure")
        self.assertFalse(self.media)


def load_tests(loader, tests, pattern):
    inherited = set(loader.getTestCaseNames(test_detection.DetectionTests))
    return unittest.TestSuite(EvidenceTests(name) for name in loader.getTestCaseNames(EvidenceTests)
                              if name not in inherited)
