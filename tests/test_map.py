import os
import secrets
import unittest
from time import monotonic
from unittest.mock import patch

import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

from data.api_repository import AUTH, Session
from test_api import AT, FESTIVAL, INFO, response
from views.api_map import COLORS, select_marker


EVENT = dict(FESTIVAL, festival_id=23, short_name="양림", lat=35.14, lon=126.91)
PROPS = dict(lot_id=66, name="양림 주차장", distance_m=166, disabled_spaces=1,
             disabled_occupied=1, disabled_free=0, additional_needed=0,
             disabled_estimated=True, status="혼잡", observed_at=AT)


def geo(*lots):
    return dict(type="FeatureCollection", radius_m=500, festival={"festival_id": 23},
                features=[dict(type="Feature", geometry=dict(type="Point", coordinates=[126.915, 35.14]),
                               properties=p) for p in lots])


def html(app):
    return "".join(h.value for h in app.get("html") if not h.value.startswith("<style"))


@patch.dict(os.environ, API_BASE_URL="http://api.invalid", KAKAO_MAP_JS_KEY="", DATA_MODE="api")
class MapTests(unittest.TestCase):
    def setUp(self):
        request = patch("requests.Session.request")
        self.http = request.start()
        self.addCleanup(request.stop)
        option = st.get_option
        address = patch("streamlit.get_option", side_effect=lambda key:
                        "127.0.0.1" if key == "server.address" else option(key))
        address.start()
        self.addCleanup(address.stop)

    def preview(self, result):
        self.http.side_effect = [response([EVENT]), result]
        app = AppTest.from_file("../map_preview.py", default_timeout=15).run()
        self.assertFalse(app.exception)
        self.assertEqual(self.http.call_count, 2)
        for call, path in zip(self.http.call_args_list, ["/api/festivals", "/api/festivals/23/map"]):
            self.assertEqual(call.args, ("GET", "http://api.invalid" + path))
            self.assertNotIn("Authorization", call.kwargs["headers"])
        self.assertEqual(self.http.call_args.kwargs["params"], {"at": AT, "radius": 500})
        self.assertNotIn(AUTH, app.session_state)
        return app

    def test_preview_details(self):
        unknown = dict(PROPS, lot_id=2, name="미관측", disabled_free=None, observed_at=None,
                       status="정보없음", disabled_estimated=False)
        result = geo(PROPS, unknown)
        app = self.preview(response(result))
        self.assertIn("KAKAO_MAP_JS_KEY", app.warning[0].value)
        for value in ("양림 · 500m", "166m", "장애인전용 (추정)", "빈 면</dt><dd>0면"):
            self.assertIn(value, html(app))
        self.http.side_effect = [response([EVENT]), response(result)]
        app.selectbox[-1].set_value(2).run()
        self.assertFalse(app.exception)
        self.assertIn("미관측", html(app))
        self.assertIn("빈 면</dt><dd>데이터 없음", html(app))
        self.assertNotIn("장애인전용 (추정)", html(app))

    def test_no_results(self):
        app = self.preview(response(geo()))
        self.assertIn("주차장이 없습니다", app.info[0].value)
        self.assertFalse(app.error)

    def test_preview_rejects_nonlocal_bind(self):
        with patch("streamlit.get_option", return_value="0.0.0.0"):
            app = AppTest.from_file("../map_preview.py", default_timeout=15).run()
        self.assertFalse(app.exception)
        self.assertIn("127.0.0.1", app.error[0].value)
        self.http.assert_not_called()

    def test_connection_failure(self):
        app = self.preview(requests.Timeout())
        self.assertTrue(app.error)
        self.assertFalse(app.info)

    def test_mismatched_data(self):
        app = self.preview(response(dict(geo(PROPS), radius_m=1000)))
        self.assertTrue(app.error)

    def test_marker_selection(self):
        state = {"component": {"lot": 66}}
        with patch.object(st, "session_state", state):
            select_marker("component", "picker", {66: PROPS})
            self.assertEqual(state["picker"], 66)
            state["component"]["lot"] = 999
            select_marker("component", "picker", {66: PROPS})
            self.assertEqual(state["picker"], 66)
        self.assertEqual(len(set(COLORS.values())), 4)

    def test_authenticated_navigation(self):
        base = "https://api.invalid"
        os.environ.update(API_BASE_URL=base, KAKAO_MAP_JS_KEY=secrets.token_hex(16))
        app = AppTest.from_file("../app.py", default_timeout=15)
        user = dict(login_id="example", role="officer", must_change_password=False)
        app.session_state[AUTH] = Session(base, secrets.token_hex(16), monotonic()+600, user, INFO,
                                          notices={"count": 0, "checked": monotonic()})
        self.http.side_effect = [response([EVENT]), response([]), response([EVENT]), response(geo(PROPS))]
        app.run()
        link = next(e.proto for e in app.sidebar if e.type == "page_link" and e.proto.page == "api-map")
        self.assertFalse(link.disabled)
        # AppTest.switch_page only accepts file pages. Use the actual callable page's link hash.
        app._page_hash = link.page_script_hash
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertIn("<strong>관리 지도</strong>", html(app))
        self.assertNotIn("<span>ADM-", html(app))
        self.assertIn("양림 주차장", html(app))
        self.assertEqual(self.http.call_count, 4)
        app.session_state[AUTH].expires = 0
        app.run()
        self.assertNotIn(AUTH, app.session_state)
        self.assertFalse(app.sidebar.button)
        self.assertNotIn("양림 주차장", html(app))
        self.assertEqual(self.http.call_count, 4)
