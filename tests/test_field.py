import os
import secrets
import unittest
from time import monotonic
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

from data.api_client import ApiError
from data.api_repository import AUTH, DEMO_AT, ApiRepository, Session, VIOLATION_STAGES
from test_api import AT, INFO, KPI, response
from test_map import EVENT, PROPS, geo, html

BASE = "https://api.invalid"
RECORD = dict(violation_id=1, detected_at=AT, lot_id=66, lot_name="양림 주차장",
              slot_no=None, distance_m=166, plate_number="비공개번호", violation_type="주차방해",
              status="미처리", detected_by="dummy", image_path=None, lat=None, lon=None,
              video_path=None, ended_at=None, ongoing=True, duration_min=0)


def session():
    user = dict(login_id="example", role="viewer", must_change_password=False)
    return Session(BASE, secrets.token_hex(16), monotonic() + 600, user, INFO,
                   notices={"count": 0, "checked": monotonic()},
                   home={"at": DEMO_AT, "counts": {}, "error": None})


def timers(app):
    return [msg.auto_rerun.fragment_id for msg in app._last_run_msgs
            if msg.HasField("auto_rerun") and msg.auto_rerun.interval == 10]


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class FieldTests(unittest.TestCase):
    def setUp(self):
        self.payloads = {
            "/api/admin/festivals/23/zones": [],
            "/api/admin/festivals/23/shortage": {"total_by_day": [], "lots": []},
            "/api/festivals": [EVENT],
            "/api/admin/festivals/23/kpi": dict(KPI, observed_at=AT, disabled_capacity=19,
                disabled_occupied=15, disabled_free=0, disabled_demand=24, additional_needed=7,
                violations_today=12, violations_unhandled=2),
            "/api/festivals/23/map": geo(PROPS, dict(PROPS, lot_id=88, name="두 번째 주차장")),
            "/api/admin/violations": [dict(RECORD, violation_id=i, status=s)
                                      for i, s in enumerate(VIOLATION_STAGES, 1)],
        }
        self.calls = []
        request = patch("requests.Session.request", side_effect=self.request)
        request.start()
        self.addCleanup(request.stop)

    def request(self, method, url, **kwargs):
        self.assertEqual(method, "GET")
        path = url.removeprefix(BASE)
        self.assertEqual("Authorization" in kwargs["headers"], "/admin/" in path)
        self.calls.append((path, kwargs["params"]))
        payload = self.payloads[path]
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, int):
            return response({}, payload)
        return response(payload)

    def open_field(self):
        app = AppTest.from_file("../app.py", default_timeout=15)
        app.session_state[AUTH] = session()
        app.run()
        link = next(e.proto for e in app.sidebar if e.type == "page_link" and e.proto.page == "api-field")
        app._page_hash = link.page_script_hash
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_kpi_and_list(self):
        app = self.open_field()
        self.assertFalse(app.error)
        self.assertNotIn("<span>ADM-", html(app))
        for label in ("<strong>현장 관리</strong>", "전체 장애인면 19면", "사용 중 15면", "수요 24면", "미처리 2건",
                      ">7<small>면", ">0<small>면", ">12<small>건"):
            self.assertIn(label, html(app))
        self.assertTrue(any("18:00:00 KST" in x.value for x in app.caption))
        table = app.dataframe[-1].value
        self.assertEqual(table["확인 단계"].tolist(), ["미확인", "확인중"] + ["완료"] * 4)
        self.assertNotIn("비공개번호", table.to_string())
        self.assertEqual(self.calls[-1][1], {"festivalId": 23, "radius": 500, "limit": 20,
                         "offset": 0, "from": "2026-12-24T00:00:00+09:00", "to": AT})

    def test_partial_refresh_preserves_inputs(self):
        app = self.open_field()
        app.radio[0].set_value(19).run()
        app.selectbox(key="field_list_status").set_value("정상이용")
        app.selectbox(key="field_list_limit").set_value(10).run()
        app.number_input(key="field_list_page").set_value(3).run()
        scheduled = timers(app)
        self.assertEqual(len(set(scheduled)), 3)
        picker = "lot-field-23-202612241900"
        app.selectbox(key=picker).set_value(88).run()
        self.calls.clear()
        self.payloads["/api/admin/festivals/23/kpi"]["additional_needed"] = 8
        # Simulate the three Streamlit timer events without a browser or wall-clock sleep.
        for fragment in scheduled:
            app._run(fragment_id=fragment)
            self.assertFalse(app.exception)
        self.assertEqual(len(self.calls), 4)
        selected = "2026-12-24T19:00:00+09:00"
        for path, params in self.calls:
            self.assertEqual(params["radius"], 500)
            if path.endswith("violations"):
                self.assertEqual(params["to"], selected)
                self.assertEqual((params["limit"], params["offset"], params["status"]), (10, 20, "정상이용"))
            else:
                self.assertEqual(params["at"], selected)
        self.assertIn(">8<small>면", html(app))
        self.assertEqual(app.selectbox(key=picker).value, 88)
        self.assertEqual(app.number_input(key="field_list_page").value, 3)
        self.assertEqual(app.selectbox(key="field_list_status").value, "정상이용")
        self.assertEqual(app.radio[0].value, 19)
        app.selectbox(key="field_list_status").set_value("오탐").run()
        self.assertEqual(self.calls[-1][1]["offset"], 0)

    def test_errors_isolated(self):
        self.payloads["/api/admin/festivals/23/kpi"] = 503
        self.payloads["/api/admin/violations"] = requests.Timeout()
        app = self.open_field()
        self.assertEqual(len(app.error), 2)
        self.assertIn("양림 주차장", html(app))
        self.assertFalse(app.dataframe)
        self.payloads["/api/festivals/23/map"] = requests.Timeout()
        app.run()
        self.assertTrue(any("마지막 성공" in item.value for item in app.warning))

    def test_missing_and_empty(self):
        self.payloads["/api/admin/festivals/23/kpi"] = KPI
        self.payloads["/api/admin/violations"] = []
        app = self.open_field()
        self.assertIn("<small>데이터 없음</small>", html(app))
        self.assertIn(">0<small>건", html(app))
        self.assertTrue(any("기록이 없습니다" in x.value for x in app.info))
        self.assertFalse(app.error)

    def test_unauthorized(self):
        self.payloads["/api/admin/festivals/23/kpi"] = 401
        app = self.open_field()
        self.assertNotIn(AUTH, app.session_state)
        self.assertFalse(app.dataframe)
        self.assertEqual(len(app.text_input), 2)

    def test_auth_revoked_on_refresh(self):
        app = self.open_field()
        self.payloads["/api/admin/violations"] = 401
        app._run(fragment_id=timers(app)[-1])
        self.assertFalse(app.exception)
        self.assertNotIn(AUTH, app.session_state)
        self.assertFalse(app.dataframe)
        self.assertFalse(app.sidebar.button)

    def test_http_never_sends_protected_requests(self):
        os.environ["API_BASE_URL"] = "http://api.invalid"
        user_session = session()
        user_session.base = os.environ["API_BASE_URL"]
        repo = ApiRepository({AUTH: user_session})
        for call in (repo.list_violations, repo.kpi):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, "insecure")
        self.assertFalse(self.calls)

    def test_contract(self):
        repo = ApiRepository({AUTH: session()})
        for status in VIOLATION_STAGES:
            repo.list_violations(status=status, limit=500)
            self.assertEqual(self.calls[-1][1]["status"], status)
        for params in (dict(status="완료"), dict(limit=501), dict(limit=0), dict(offset=-1)):
            with self.assertRaises(ApiError) as error:
                repo.list_violations(**params)
            self.assertEqual(error.exception.code, 422)
        self.assertEqual(len(self.calls), 6)
        self.payloads["/api/admin/violations"] = [dict(RECORD, status="정상")]
        with self.assertRaises(ApiError) as error:
            repo.list_violations()
        self.assertEqual(error.exception.code, "invalid")
