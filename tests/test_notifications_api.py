"""Header notifications. Every HTTP response is simulated."""
import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import requests
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from streamlit.testing.v1 import AppTest

import test_detection
from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository
from test_api import AT, response
from test_detection import button
from test_field import BASE, session, timers
from test_map import html
from views.api_notifications import KEY

ROOT = "/api/admin/notifications"
COUNT = ROOT + "/unread-count"


def notice(number, **values):
    return dict(dict(notification_id=number, type="violation", title=f"알림 {number}", body="AI 감지", created_at=AT,
                     is_read=False, read_at=None, read_by_name=None, violation_id=73, festival_id=None, lot_id=66,
                     lat=35.123456, lon=126.654321), **values)


TITLES = {"": "메인 대시보드", "api-preparation": "사전 준비", "api-field": "현장 관리", "api-map": "관리 지도",
          "api-results": "운영 결과", "api-equipment": "장비 현황", "api-statistics": "전체 통계",
          "api-accounts": "계정 관리"}
HIDDEN = ("<span>ADM-", "<span>ADMIN</span>", "실시간 아님", "dashboard-demo-tag", "dashboard-sidebar-note",
          "시연용 프로토타입")
# Page bodies are not under test here; only the shared header and sidebar are drawn.
BODIES = ("views.api_dashboard._cards", "views.api_dashboard._festivals", "views.api_map.render_map",
          "views.api_field.render_field", "views.api_equipment.render_equipment",
          "views.api_preparation.render_preparation", "views.api_results.render_results",
          "views.api_statistics.render_statistics", "views.api_accounts.render_accounts")


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class NotificationTests(test_detection.DetectionTests):
    """Reuses the ADM-03/04 harness; inherited cases are removed by load_tests below."""

    def setUp(self):
        super().setUp()
        self.notices = [
            notice(1), notice(2, type="shortage", title="<i>부족</i>", body="<u>본문</u>", violation_id=None),
            notice(3, type="system", body=None, violation_id=None, is_read=True, read_by_name="<b>홍길동</b>",
                   read_at="2026-12-24T09:32:00+00:00"),
            notice(4, type="new-kind", violation_id=None)]
        self.requests = []
        self.count = None  # None follows the rows; anything else is returned or raised.
        self.updated = None
        self.error = {}

    def request(self, method, url, **kwargs):
        path = url.removeprefix(BASE)
        if not path.startswith(ROOT):
            return super().request(method, url, **kwargs)
        self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        self.assertFalse(kwargs["allow_redirects"])
        self.requests.append((method, path, kwargs["params"]))
        failure = self.error.get((method, path))
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return response({}, failure)
        if path == COUNT:
            unread = sum(not row["is_read"] for row in self.notices)
            return response({"count": unread if self.count is None else self.count})
        if method == "GET":
            params = kwargs["params"]
            rows = [row for row in self.notices if params["unreadOnly"] == "false" or not row["is_read"]]
            return response(rows[params["offset"]:params["offset"] + params["limit"]])
        self.assertIsNone(kwargs["json"])
        if self.updated is not None:
            return response({"updated": self.updated})
        chosen = [row for row in self.notices if not row["is_read"]
                  and path in (ROOT + "/read-all", f'{ROOT}/{row["notification_id"]}/read')]
        for row in chosen:
            row.update(is_read=True, read_by_name="담당자", read_at=AT)
        return response({"updated": len(chosen)})

    def start(self, role="officer"):
        """Open ADM-03 with the detail of record 73, then let the badge poll."""
        app = self.open(role)
        self.requests.clear()
        self.poll(app)
        return app

    def poll(self, app):
        app.session_state[AUTH].notices["checked"] -= 30
        app._run(fragment_id=self.bell(app))
        self.assertFalse(app.exception)

    @staticmethod
    def bell(app):
        # Fragment runs do not announce their timer again, and the id is stable.
        found = [m.auto_rerun.fragment_id for m in app._last_run_msgs
                 if m.HasField("auto_rerun") and m.auto_rerun.interval == 30]
        if found:
            app.bell_fragment = found[0]
        return app.bell_fragment

    @staticmethod
    def popover(app):
        return next(m.delta.add_block.popover for m in reversed(app._last_run_msgs)
                    if m.delta.add_block.popover.id)

    def toggle(self, app, opened=True):
        event = WidgetStates()
        event.widgets.add(id=self.popover(app).id, bool_value=opened)
        app._run(widget_state=event, fragment_id=self.bell(app))
        self.assertFalse(app.exception)

    def listing(self, role="officer"):
        app = self.start(role)
        self.requests.clear()
        self.toggle(app)
        return app

    def patches(self):
        return [path for method, path, _ in self.requests if method == "PATCH"]

    def click(self, app, label):
        button(app, label).click().run()
        self.assertFalse(app.exception)

    def test_badge(self):
        for count, expected in ((0, None), (5, ">5</span>"), (99, ">99</span>"), (100, ">99+</span>"),
                                (150, ">99+</span>")):
            self.count = count
            app = self.start()
            self.assertEqual(self.requests, [("GET", COUNT, None)])
            self.assertEqual("notice-badge" in html(app), expected is not None)
            self.assertIn(expected or "", html(app))
            self.assertNotIn("notice-failed", html(app))
        for failure in (500, 403, requests.Timeout()):
            self.error["GET", COUNT] = failure
            app = self.start()
            self.assertIn("알림 확인 실패", html(app))
            self.assertNotIn("notice-badge", html(app))
        self.error.clear()
        self.count = -1
        self.assertIn("알림 확인 실패", html(self.start()))

    def test_first_run_polls_once(self):
        fresh = session()
        fresh.notices.clear()
        with patch("test_detection.session", return_value=fresh):
            self.open()
        self.assertEqual([path for _, path, _ in self.requests], [COUNT])

    def test_badge_keeps_page_state(self):
        app = self.open()
        app.text_area[0].input("작성 중").run()
        app.selectbox(key="field_list_status").set_value("확인중").run()
        app.radio[0].set_value(19).run()
        self.assertFalse(self.requests)  # Interactions inside the interval do not poll.
        before = list(self.calls)
        self.poll(app)
        self.assertEqual(self.calls, before)  # The timer touches nothing but the badge.
        self.assertEqual(self.requests, [("GET", COUNT, None)])
        app.run()
        self.assertEqual(len(timers(app)), 3)
        self.assertEqual(app.text_area[0].value, "작성 중")
        self.assertEqual(app.selectbox(key="field_list_status").value, "확인중")
        self.assertEqual(app.radio[0].value, 19)
        self.assertIn("탐지 ID · 73", html(app))

    def test_list_loads_only_when_opened(self):
        app = self.start()
        self.assertNotIn("notice-item", html(app))
        self.requests.clear()
        self.toggle(app)
        self.assertEqual(self.requests, [("GET", ROOT, {"unreadOnly": "false", "limit": 20, "offset": 0})])
        self.assertEqual(html(app).count('class="notice-item'), 4)
        self.assertIn("알림은 실제 서버 시각 기준입니다", [c.value for c in app.caption])
        self.poll(app)
        self.assertEqual([path for _, path, _ in self.requests], [ROOT, COUNT])
        self.assertTrue(self.popover(app).open)
        self.count = 7  # A new number must not close the open popover.
        self.poll(app)
        self.assertIn(">7</span>", html(app))
        self.assertTrue(self.popover(app).open)
        self.assertIn("notice-item", html(app))
        self.toggle(app, False)
        self.assertNotIn("notice-item", html(app))
        self.requests.clear()
        self.toggle(app)
        self.assertEqual(len(self.requests), 1)

    def test_toggle_and_more(self):
        self.notices = [notice(i, is_read=i == 1) for i in range(1, 46)]
        app = self.listing()
        self.click(app, "더 보기")
        self.notices.insert(0, notice(99))  # Shifts the next page by one row.
        self.click(app, "더 보기")
        self.assertEqual([params["offset"] for _, _, params in self.requests], [0, 20, 40])
        self.assertEqual(html(app).count('class="notice-item'), 45)
        self.assertFalse([b for b in app.button if b.label == "더 보기"])
        app.toggle(key="notice-unread-only").set_value(True).run()
        self.assertFalse(app.exception)
        self.assertEqual(self.requests[-1][2], {"unreadOnly": "true", "limit": 20, "offset": 0})
        self.click(app, "다시 조회")
        self.assertEqual(self.requests[-1][2], {"unreadOnly": "true", "limit": 20, "offset": 0})
        self.assertEqual(len(self.requests), 5)

    def test_item_display(self):
        page = html(self.listing())
        for text in ("위반 의심</span>", "주차면 부족</span>", "시스템</span>", "기타</span>", "2026-12-24 18:00 KST",
                     "읽음 · &lt;b&gt;홍길동&lt;/b&gt; · 18:32", "&lt;i&gt;부족", "&lt;u&gt;본문", "안 읽음"):
            self.assertIn(text, page)
        for text in ("<i>부족", "<u>본문", "<b>홍길동", "35.12", "126.65", "new-kind"):
            self.assertNotIn(text, page)

    def test_read_one(self):
        app = self.listing()
        self.requests.clear()
        event = WidgetStates()
        event.widgets.add(id=button(app, "읽음").proto.id, trigger_value=True)
        app._run(widget_state=event)
        app._run(widget_state=event)
        self.assertFalse(app.exception)
        self.assertEqual([path for _, path, _ in self.requests], [ROOT + "/1/read", COUNT, ROOT])
        self.assertIn("읽음 · 담당자 · 18:00", html(app))
        self.assertIn(">2</span>", html(app))
        self.assertIn("1건을 읽음으로 표시했습니다.", [s.value for s in app.success])

    def test_buttons_disabled_while_writing(self):
        import streamlit as st
        app = self.listing()
        drawn, during = [], []
        original = st.button

        def spy(label, **kwargs):
            drawn.append((label, kwargs.get("disabled", False)))
            return original(label, **kwargs)

        write = ApiRepository._mark_read

        def send(repo, path):
            during.extend(drawn)
            return write(repo, path)

        click = button(app, "읽음").click()
        with patch("streamlit.button", side_effect=spy), patch.object(ApiRepository, "_mark_read", send):
            click.run()
        self.assertFalse(app.exception)
        states = {disabled for label, disabled in during if label in ("읽음", "모두 읽음", "위반 상세 열기")}
        self.assertEqual(states, {True})

    def test_already_read(self):
        app = self.listing()
        self.updated = 0
        self.requests.clear()
        self.click(app, "읽음")
        self.assertIn("이미 다른 담당자가 읽었거나 없는 알림입니다.", [i.value for i in app.info])
        self.assertEqual([path for _, path, _ in self.requests], [ROOT + "/1/read", COUNT, ROOT])

    def test_read_all_needs_confirmation(self):
        app = self.listing("admin")
        self.click(app, "모두 읽음")
        self.assertFalse(self.patches())
        self.assertIn("모든 담당자에게 읽음으로 표시됩니다. 계속할까요?", [w.value for w in app.warning])
        self.click(app, "취소")
        self.assertFalse(self.patches())
        self.click(app, "모두 읽음")
        event = WidgetStates()
        event.widgets.add(id=button(app, "계속").proto.id, trigger_value=True)
        for _ in range(2):
            app._run(widget_state=event)
            self.assertFalse(app.exception)
        self.assertEqual(self.patches(), [ROOT + "/read-all"])
        self.assertNotIn("notice-badge", html(app))
        self.assertNotIn("안 읽음", html(app))
        self.assertTrue(button(app, "모두 읽음").disabled)

    def test_viewer(self):
        app = self.listing("viewer")
        labels = [b.label for b in app.button]
        self.assertNotIn("읽음", labels)
        self.assertNotIn("모두 읽음", labels)
        self.assertIn("위반 상세 열기", labels)
        self.assertGreaterEqual([c.value for c in app.caption].count("조회 전용 계정입니다."), 1)
        repo = ApiRepository({AUTH: session()})
        for call in (lambda: repo.read_notification(1), repo.read_all_notifications):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, 403)
        self.assertFalse(self.patches())

    def test_write_failures_are_not_resent(self):
        for failure, message in ((requests.Timeout(), "처리 여부를 확인할 수 없습니다"), (503, "처리 여부를 확인할 수 없습니다"),
                                 (403, "권한이 없습니다"), (422, "요청 형식")):
            app = self.listing()
            self.error["PATCH", ROOT + "/1/read"] = failure
            self.requests.clear()
            self.click(app, "읽음")
            self.assertIn(message, app.error[0].value)
            self.assertIn("안 읽음", html(app))
            app.run()
            self.poll(app)
            self.assertEqual(self.patches(), [ROOT + "/1/read"])
            self.assertIn("다시 조회", [b.label for b in app.button])

    def test_list_failure(self):
        for failure, message in ((500, "서버 내부 오류"), (requests.Timeout(), "초과")):
            self.error["GET", ROOT] = failure
            app = self.listing()
            self.assertIn(message, app.error[0].value)
            self.assertNotIn("notice-item", html(app))
            app.run()
            self.assertEqual(len(self.requests), 1)
            self.error.clear()
            self.click(app, "다시 조회")
            self.assertFalse(app.error)
            self.assertIn("notice-item", html(app))
        self.notices[-1]["is_read"] = None
        app = self.listing()
        self.assertIn("데이터 형식 오류", app.error[0].value)
        self.assertNotIn("notice-item", html(app))

    def test_open_violation(self):
        for route in ("", "api-field", "api-statistics"):
            app = self.open()
            app.session_state[AUTH].review = None
            app._page_hash = next(e.proto.page_script_hash for e in app.sidebar
                                  if e.type == "page_link" and e.proto.page == route)
            with patch("views.api_statistics.render_statistics"):
                app.run()
                self.poll(app)
                self.assertNotIn("탐지 ID · 73", html(app))
                self.toggle(app)
                self.requests.clear()
                self.click(app, "위반 상세 열기")
            self.assertIn("<strong>현장 관리</strong>", html(app))
            self.assertIn("탐지 ID · 73", html(app))
            self.assertFalse(self.popover(app).open)
            self.assertEqual(app.session_state[AUTH].review.violation_id, 73)
            self.assertFalse(self.patches())
            self.assertFalse(self.notices[0]["is_read"])

    def test_unauthorized(self):
        for method, path in (("GET", COUNT), ("GET", ROOT), ("PATCH", ROOT + "/1/read")):
            self.error.clear()
            app = self.start()
            if path == COUNT:
                self.error[method, path] = 401
                app.session_state[AUTH].notices["checked"] -= 30
                app._run(fragment_id=self.bell(app))
            else:
                if method == "GET":
                    self.error[method, path] = 401
                event = WidgetStates()
                event.widgets.add(id=self.popover(app).id, bool_value=True)
                app._run(widget_state=event, fragment_id=self.bell(app))
                if method == "PATCH":
                    self.error[method, path] = 401
                    button(app, "읽음").click().run()
            self.assertFalse(app.exception)
            self.assertNotIn(AUTH, app.session_state)
            self.assertEqual(len(app.text_input), 2)
            self.assertNotIn("notice-item", html(app))

    def test_repository(self):
        current = session()
        current.user["role"] = "officer"
        repo = ApiRepository({AUTH: current})
        for call in (lambda: repo.notifications(1), lambda: repo.notifications(limit=0),
                     lambda: repo.notifications(limit=201), lambda: repo.notifications(offset=-1),
                     lambda: repo.read_notification(0), lambda: repo.read_notification(True)):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, 422)
        self.assertFalse(self.requests)
        good = self.notices[0]
        for rows in ([good, good], [dict(good, title=None)], [dict(good, created_at="어제")],
                     [dict(good, violation_id="73")], [dict(good, lat="35")], [dict(good, read_at="x")]):
            self.notices = rows
            with self.subTest(rows=rows), self.assertRaises(ApiError) as error:
                repo.notifications()
            self.assertEqual(error.exception.code, "invalid")
        for self.updated in (-1, "1", True):
            with self.assertRaises(ApiError) as error:
                repo.read_all_notifications()
            self.assertEqual(error.exception.code, "invalid")
        self.requests.clear()
        os.environ["API_BASE_URL"] = current.base = "http://api.invalid"
        repo = ApiRepository({AUTH: current})
        for call in (repo.unread_count, repo.notifications, repo.read_all_notifications,
                     lambda: repo.read_notification(1)):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, "insecure")
        self.assertFalse(self.requests)

    def test_header_and_sidebar_on_every_page(self):
        app = AppTest.from_file("../app.py", default_timeout=15)
        app.session_state[AUTH] = current = session()
        current.user["role"] = "admin"
        with ExitStack() as stack:
            for target in BODIES:
                stack.enter_context(patch(target))
            app.run()
            links = {e.proto.page: e.proto.page_script_hash for e in app.sidebar if e.type == "page_link"}
            self.assertEqual(set(links), set(TITLES))
            for route, title in TITLES.items():
                with self.subTest(route=route):
                    app._page_hash = links[route]
                    app.run()
                    self.assertFalse(app.exception)
                    page = html(app)
                    self.assertIn(f'<div class="dashboard-page-title"><strong>{title}</strong></div>', page)
                    for text in HIDDEN:
                        self.assertNotIn(text, page)
                    sidebar = "".join(e.value for e in app.sidebar.get("html"))
                    self.assertNotIn("분석용 기록 포함", sidebar)
                    self.assertNotIn("example · admin", sidebar)
                    self.assertEqual([b.label for b in app.sidebar.button], ["로그아웃"])
                    labels = [m.delta.add_block.popover.label for m in app._last_run_msgs
                              if m.delta.add_block.popover.label]
                    self.assertIn("알림", labels)
                    if route != "api-accounts":  # The account page has never had a date control.
                        self.assertIn("시연 기준일 및 시각", labels)


def load_tests(loader, tests, pattern):
    inherited = set(loader.getTestCaseNames(test_detection.DetectionTests))
    return unittest.TestSuite(NotificationTests(name) for name in loader.getTestCaseNames(NotificationTests)
                              if name not in inherited)
