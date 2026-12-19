"""ADM-01 links and device counts in API mode. Every HTTP response is simulated."""
import os
import unittest
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

from data.api_repository import AUTH
from test_api import AT, response
from test_equipment_api import DEVICE
from test_field import BASE, session
from test_map import EVENT, html

DEVICES = "/api/admin/devices"
LINKS = {"준비할 일 보기": "api-preparation", "현장 관리 시작": "api-field", "결과 보고서 보기": "api-results",
         "오늘 확인 완료": "api-field", "현장 확인 중": "api-field",
         "장비 확인 필요": "api-equipment", "장비 상태 미확인": "api-equipment"}


def devices(*statuses):
    return [dict(DEVICE, device_id=f"D-{i}", status=status) for i, status in enumerate(statuses)]


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class HomeTests(unittest.TestCase):
    def setUp(self):
        self.festivals = [EVENT]
        self.devices = devices("ok", "warn", "warn", "unk", None)
        self.calls = []
        for target in (patch("requests.Session.request", side_effect=self.request),
                       patch("data.provider.get_repository", side_effect=AssertionError("Mock 조회 금지"))):
            target.start()
            self.addCleanup(target.stop)

    def request(self, method, url, **kwargs):
        self.assertEqual(method, "GET")
        path = url.removeprefix(BASE)
        self.calls.append((path, kwargs["params"]))
        if path == "/api/festivals":
            return response(self.festivals)
        self.assertEqual(path, DEVICES)
        if isinstance(self.devices, Exception):
            raise self.devices
        return response(self.devices) if isinstance(self.devices, list) else response({}, self.devices)

    def open(self, role="viewer"):
        app = AppTest.from_file("../app.py", default_timeout=15)
        app.session_state[AUTH] = session()
        app.session_state[AUTH].user["role"] = role
        app.session_state[AUTH].home.clear()
        app.run()
        self.assertFalse(app.exception)
        return app

    @staticmethod
    def links(app):
        return [e.proto for e in app.main if e.type == "page_link"]

    def requested(self):
        return [params for path, params in self.calls if path == DEVICES]

    def tiles(self, app):
        return {link.label.split(" · ")[0]: link.label.split(" · ")[1] for link in self.links(app)[3:]}

    def test_links_for_every_role(self):
        for role in ("admin", "officer", "viewer"):
            with self.subTest(role=role):
                app = self.open(role)
                found = {link.label.split(" · ")[0]: link.page for link in self.links(app)}
                self.assertEqual(found, LINKS)
                self.assertEqual(len(self.links(app)), 7)
                self.assertFalse(any(link.disabled for link in self.links(app)))
                menu = {e.proto.page: e.proto.page_script_hash for e in app.sidebar if e.type == "page_link"}
                for link in self.links(app):  # Same registered pages as the sidebar.
                    self.assertEqual(link.page_script_hash, menu[link.page])
        self.festivals = [dict(EVENT, status="예정", d_day=4)]
        self.assertIn("현장 관리 화면 보기", [link.label for link in self.links(self.open())])

    def test_device_counts(self):
        app = self.open()
        self.assertEqual(self.requested(), [{"at": AT, "radius": 500}])  # Every device, not one festival.
        tiles = self.tiles(app)
        self.assertEqual((tiles["장비 확인 필요"], tiles["장비 상태 미확인"]), ("2대", "1대"))
        self.assertIn("데이터 없음", tiles["오늘 확인 완료"])
        self.assertIn("데이터 없음", tiles["현장 확인 중"])
        self.assertEqual(html(app).count("· 데이터 없음"), 2)
        self.devices = devices("ok")
        self.assertEqual(self.tiles(self.open())["장비 확인 필요"], "0대")  # A real zero.

    def test_no_devices_is_not_zero(self):
        for self.devices in ([], devices(None, None)):
            app = self.open()
            self.assertEqual(html(app).count("· 데이터 없음"), 4)
            self.assertFalse(app.error)

    def test_failure_and_retry(self):
        for failure in (403, 500, requests.Timeout(), [dict(DEVICE, status="bad")]):
            with self.subTest(failure=failure):
                self.devices = failure
                self.calls.clear()
                app = self.open()
                self.assertIn("장비 상태 조회 실패", app.error[0].value)
                self.assertEqual(html(app).count("· 데이터 없음"), 4)
                self.assertEqual(len(self.links(app)), 7)
                app.run()
                self.assertEqual(len(self.requested()), 1)  # No automatic retry.
                self.devices = devices("warn")
                app.button(key="home-equipment-retry").click().run()
                self.assertFalse(app.error)
                self.assertEqual(self.tiles(app)["장비 확인 필요"], "1대")
        self.devices = 401
        self.assertNotIn(AUTH, self.open().session_state)

    def test_requests_and_selection(self):
        self.festivals = [EVENT, dict(EVENT, festival_id=8, short_name="겨울")]
        app = self.open()
        app.selectbox(key="api_festival").set_value(8).run()
        app.run()
        self.assertEqual(len(self.requested()), 1)
        app.radio(key="api_hour").set_value(19).run()
        self.assertEqual([p["at"] for p in self.requested()], [AT, "2026-12-24T19:00:00+09:00"])
        app._page_hash = next(link.page_script_hash for link in self.links(app) if link.page == "api-field")
        with patch("views.api_field.render_field") as field:
            app.run()
        self.assertEqual(field.call_args.args[1]["festival_id"], 8)
        self.assertEqual(field.call_args.args[2].hour, 19)
        self.assertFalse(app.session_state[AUTH].home)
        app._page_hash = next(e.proto.page_script_hash for e in app.sidebar
                              if e.type == "page_link" and e.proto.page == "")
        app.run()
        self.assertEqual(len(self.requested()), 3)  # One more for the new visit.
        self.assertEqual((app.selectbox(key="api_festival").value, app.radio(key="api_hour").value), (8, 19))


if __name__ == "__main__":
    unittest.main()
