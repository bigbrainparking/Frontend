import os
import secrets
import unittest
from datetime import date
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository


def response(payload, status=200):
    import json
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(payload).encode()
    return r


AT = "2026-12-24T18:00:00+09:00"
INFO = dict(server_time=AT, occupancy_from="2026-09-01T00:00:00+09:00",
            occupancy_to="2027-01-31T23:00:00+09:00", occupancy_rows=0,
            violations_total=0, violations_ai=0, violations_officer=0,
            real_occupancy_last=None, ai_violation_last=None, festivals=23,
            parking_lots=0, disabled_spaces=0)
FESTIVAL = dict(name="테스트", start_date="2026-12-01", end_date="2026-12-31",
                status="진행중", d_day=-23, has_data=True, venue=None, district=None,
                lat=None, lon=None, lots_1km=0, disabled_spaces_1km=0)
KPI = dict(festival_id=23, name="테스트", phase="중", observed_at=None, lots=0,
           lots_with_data=None, disabled_capacity=None, disabled_occupied=None,
           disabled_free=None, disabled_demand=None, additional_needed=None,
           avg_general_occupancy=None, violations_today=0, violations_unhandled=0)


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL="https://api.invalid/")
class ApiTests(unittest.TestCase):
    def setUp(self):
        request = patch("requests.Session.request")
        self.http = request.start()
        self.addCleanup(request.stop)
        self.secret = secrets.token_hex(16)
        self.user = dict(login_id="example", user_id=1, role="officer")
        self.payload = dict(access_token=secrets.token_hex(16), token_type="bearer",
                            expires_in=600, user=dict(self.user, must_change_password=True))

    def test_auth(self):
        repo = ApiRepository({})
        self.http.return_value = response(self.payload)
        repo.login("example", self.secret)
        self.assertTrue(self.http.call_args.kwargs["json"] == dict(login_id="example", password=self.secret))
        self.assertFalse(self.http.call_args.kwargs["allow_redirects"])
        self.assertIsNone(ApiRepository({}).session)
        self.http.return_value = response(self.user)
        self.assertEqual(repo.me(), self.user)
        self.assertTrue(repo.session.user["must_change_password"])
        with self.assertRaises(ApiError):
            repo.kpi()
        self.http.return_value = response({"status": "ok"})
        new = secrets.token_hex(12)
        repo.change_password(self.secret, new)
        self.assertTrue(self.http.call_args.kwargs["json"] == dict(old_password=self.secret, new_password=new))
        self.http.return_value = response(KPI)
        row = repo.kpi()
        self.assertIsNone(row["disabled_free"])
        self.assertEqual(row["violations_today"], 0)
        args = self.http.call_args
        self.assertTrue(args.kwargs["headers"]["Authorization"] == "Bearer " + self.payload["access_token"])
        self.assertEqual(args.args, ("GET", "https://api.invalid/api/admin/festivals/23/kpi"))
        self.assertEqual(args.kwargs["params"], dict(at=AT, radius=500))
        self.http.return_value = response({}, 401)
        with self.assertRaises(ApiError):
            repo.kpi()
        self.assertNotIn(AUTH, repo.state)

    def test_expiry_and_roles(self):
        repo = ApiRepository({})
        for role in ("admin", "officer", "viewer"):
            self.payload["user"]["role"] = role
            self.http.return_value = response(self.payload)
            repo.login("example", self.secret)
            repo.session.expires = 0
            with self.assertRaises(ApiError):
                repo.me()
            self.assertNotIn(AUTH, repo.state)
        self.assertEqual(self.http.call_count, 3)

    def test_http_is_blocked(self):
        os.environ["API_BASE_URL"] = "http://api.invalid"
        app = AppTest.from_file("../app.py", default_timeout=15).run()
        self.assertTrue(app.warning)
        self.assertFalse(app.text_input)
        self.assertTrue(app.button[0].disabled)
        client = ApiRepository({}).client
        for kwargs in (dict(token=self.secret), dict(body={"password": self.secret})):
            with self.assertRaises(ApiError) as error:
                client.request("/api/auth/login", **kwargs)
            self.assertEqual(error.exception.code, "insecure")
        self.http.assert_not_called()

    def test_password_gate_fails_closed(self):
        repo = ApiRepository({})
        self.http.return_value = response(self.payload)
        repo.login("example", self.secret)
        for reply in (response({}, 400), response({"status": "unexpected"})):
            self.http.return_value = reply
            with self.assertRaises(ApiError):
                repo.change_password(self.secret, secrets.token_hex(12))
            self.assertTrue(repo.session.user["must_change_password"])
        self.http.return_value = response(dict(self.payload, user=self.user))
        with self.assertRaises(ApiError):
            repo.login("example", self.secret)
        self.assertNotIn(AUTH, repo.state)

    @patch("data.provider.get_repository", side_effect=AssertionError("Mock 조회 금지"))
    def test_no_fallback(self, mock_repo):
        self.payload["user"]["must_change_password"] = False
        self.http.side_effect = [response(self.payload), response(INFO), response({"count": 0}),
                                 requests.Timeout()]
        app = AppTest.from_file("../app.py", default_timeout=15).run()
        app.text_input[0].input("example")
        app.text_input[1].input(self.secret)
        app.button[0].click().run()
        self.assertTrue(app.error)
        self.assertFalse(app.selectbox)
        mock_repo.assert_not_called()
        self.assertFalse(any('<p class="home-stage-value">' in h.value for h in app.get("html")))
        app.session_state[AUTH].expires = 0
        app.run()
        self.assertNotIn(AUTH, app.session_state)
        self.assertEqual(len(app.text_input), 2)

    def test_public_data(self):
        repo = ApiRepository({})
        self.http.return_value = response({"status": "ok"})
        self.assertEqual(repo.health()["status"], "ok")
        self.http.return_value = response(INFO)
        self.assertEqual(repo.data_info(), INFO)
        self.http.return_value = response([])
        self.assertEqual(repo.festivals(), [])
        self.http.return_value = response([dict(FESTIVAL, festival_id=23)])
        self.assertEqual(repo.festivals()[0]["short_name"], "테스트")
        self.assertEqual(self.http.call_args.kwargs["params"], {"today": "2026-12-24"})
        geo = dict(type="FeatureCollection", features=[dict(type="Feature", properties={},
                   geometry=dict(type="Point", coordinates=[126.91, 35.14]))])
        self.http.return_value = response(geo)
        self.assertEqual(repo.festival_map(), geo)
        self.assertEqual(self.http.call_args.kwargs["params"], dict(at=AT, radius=500))
        for call in self.http.call_args_list:
            self.assertNotIn("Authorization", call.kwargs["headers"])

    def test_errors(self):
        repo = ApiRepository({})
        for code in (400, 401, 403, 404, 422, 423, 500, 503, 307):
            self.http.return_value = response({}, code)
            with self.assertRaises(ApiError) as error:
                repo.health()
            self.assertEqual(error.exception.code, code)
        for exc, code in [(requests.Timeout, "timeout"), (requests.ConnectionError, "network")]:
            self.http.side_effect = exc
            with self.assertRaises(ApiError) as error:
                repo.health()
            self.assertEqual(error.exception.code, code)
        self.http.side_effect = None
        invalid = response({})
        invalid._content = b"<html>"
        for r in (invalid, response(None), response([{}])):
            self.http.return_value = r
            with self.assertRaises(ApiError) as error:
                repo.festivals()
            self.assertEqual(error.exception.code, "invalid")

    def test_login_ui(self):
        rows = [dict(FESTIVAL, festival_id=i, name=str(i)) for i in range(1, 24)]
        self.http.side_effect = [response(self.payload), response({"status": "ok"}),
                                 response(INFO), response({"count": 0}), response(rows), response([])]
        app = AppTest.from_file("../app.py", default_timeout=15).run()
        app.text_input[0].input("example")
        app.text_input[1].input(self.secret)
        app.button[0].click().run()
        self.assertEqual(len(app.text_input), 3)
        self.assertFalse(app.date_input)
        self.assertFalse(app.sidebar.button)
        self.assertEqual(self.http.call_count, 1)
        new = secrets.token_hex(12)
        for field, value in zip(app.text_input, (self.secret, new, new)):
            field.input(value)
        app.button[-1].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox[0].value, 23)
        self.assertEqual(len(app.selectbox[0].options), 23)
        self.assertEqual(app.date_input[0].value.isoformat(), "2026-12-24")
        app.button[0].click().run()
        self.assertNotIn(AUTH, app.session_state)
        self.assertEqual(len(app.text_input), 2)

    def _home(self, info, *lists):
        self.payload["user"]["must_change_password"] = False
        self.http.side_effect = [response(self.payload), response(info), response({"count": 0}),
                                 *map(response, lists)]
        app = AppTest.from_file("../app.py", default_timeout=15).run()
        self.assertFalse(app.sidebar.button)
        self.assertFalse(app.date_input)
        self.assertEqual(self.http.call_count, 0)
        app.text_input[0].input("example")
        app.text_input[1].input(self.secret)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        return app

    @patch("data.provider.get_repository", side_effect=AssertionError("Mock 조회 금지"))
    def test_api_home(self, mock_repo):
        rows = [dict(FESTIVAL, festival_id=23, district="남구", venue="양림오거리"),
                dict(FESTIVAL, festival_id=8, status="예정", d_day=4, name="겨울",
                     start_date="2026-12-28"),
                dict(FESTIVAL, festival_id=2, status="종료", d_day=-30, name="가을",
                     start_date="2026-11-24", end_date="2026-11-25")]
        updated = [dict(rows[1], status="진행중", d_day=0), dict(rows[0], d_day=-27), rows[2]]
        app = self._home(INFO, rows, [], rows, [], updated, [])
        html = "".join(h.value for h in app.get("html"))
        self.assertNotIn("<span>ADM-", html)
        for value in ("<strong>메인 대시보드</strong>", "dashboard-brand", "18:00 KST", "500m", "D-4", "가을"):
            self.assertIn(value, html)
        self.assertEqual(html.count("· 데이터 없음"), 4)
        self.assertIn("남구 · 양림오거리", app.text[0].value)
        self.assertEqual(app.dataframe[0].value["D-day"].tolist(), ["D+23", "D-4", "D+30"])
        self.assertEqual(len(app.selectbox[0].options), 3)
        app.radio[0].set_value(19).run()
        self.assertTrue(any("19:00 KST" in h.value for h in app.get("html")))
        app.date_input[0].set_value(date(2026, 12, 28)).run()
        self.assertFalse(app.exception)
        self.assertEqual(self.http.call_args_list[-2].kwargs["params"], {"today": "2026-12-28"})
        self.assertEqual(self.http.call_args.kwargs["params"], {"at": "2026-12-28T19:00:00+09:00", "radius": 500})
        self.assertEqual(app.dataframe[0].value.iloc[0]["D-day"], "D-day")
        self.assertEqual(app.selectbox[0].value, 23)
        mock_repo.assert_not_called()

    def test_dynamic_range_and_empty_list(self):
        info = dict(INFO, occupancy_from="2027-03-01T15:00:00+00:00",
                    occupancy_to="2027-03-03T23:00:00+09:00")
        app = self._home(info, [])
        self.assertEqual(app.date_input[0].value, date(2027, 3, 2))
        self.assertEqual(app.date_input[0].max, date(2027, 3, 3))
        self.assertFalse(app.selectbox)
        self.assertIn("조회된 축제가 없습니다", app.info[0].value)

    def test_missing_range(self):
        app = self._home(dict(INFO, occupancy_from=None, occupancy_to=None))
        self.assertEqual(self.http.call_count, 2)
        self.assertFalse(app.date_input)
        self.assertIn("기간", app.info[0].value)

    def test_invalid_configuration(self):
        for key, value in (("API_BASE_URL", ""), ("DATA_MODE", "invalid")):
            with patch.dict(os.environ, {key: value}):
                app = AppTest.from_file("../app.py", default_timeout=15).run()
                self.assertTrue(app.error)
                self.assertFalse(app.sidebar.button)
        self.http.assert_not_called()


MOCK_TITLES = {1: "메인 대시보드", 2: "사전 준비", 3: "현장 관리", 5: "관리 지도", 6: "운영 결과", 7: "장비 현황",
               8: "전체 통계"}


class MockRegression(unittest.TestCase):
    @patch.dict(os.environ, DATA_MODE="mock")
    @patch("requests.Session.request")
    def test_adm_pages_and_detection_dialog(self, http):
        app = AppTest.from_file("../app.py", default_timeout=15).run()
        for index, page in enumerate(("dashboard", "preparation", "field_operations", None,
                                      "management_map", "results", "equipment", "statistics"), 1):
            with self.subTest(adm=index):
                if page is None:
                    app.button(key="field-list-all").click().run()
                    next(b for b in app.button if (b.key or "").startswith("field-open-record-")).click().run()
                    self.assertTrue(any("adm04-notice" in h.value for h in app.get("html")))
                else:
                    if index > 1:
                        app.switch_page(f"views/{page}.py").run()
                    page_html = "".join(h.value for h in app.get("html"))
                    self.assertIn(f'<div class="dashboard-page-title"><strong>{MOCK_TITLES[index]}</strong></div>',
                                  page_html)
                    for text in ("<span>ADM-", "실시간 아님", "dashboard-demo-tag", "시연용 프로토타입",
                                 "dashboard-sidebar-note"):
                        self.assertNotIn(text, page_html)
                    labels = [m.delta.add_block.popover.label for m in app._last_run_msgs
                              if m.delta.add_block.popover.label]
                    self.assertTrue(any(label.startswith("시연 기준일") for label in labels))
                self.assertFalse(app.exception)
                self.assertFalse(app.error)
        http.assert_not_called()
