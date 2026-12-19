"""ADM-01 links and device counts in API mode. Every HTTP response is simulated."""
import os
import unittest
from unittest.mock import DEFAULT, patch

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

    # ---------- shared preparation window, tile filters, festival selector ----------
    def go(self, app, page, **query):
        app._page_hash = next(e.proto.page_script_hash for e in app.sidebar
                              if e.type == "page_link" and e.proto.page == page)
        app.query_params.clear()
        app.query_params.update(query)
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_upcoming_matches_preparation(self):
        def event(number, start, status):
            return dict(EVENT, festival_id=number, short_name=f"축제{number}", start_date=start,
                        end_date="2027-06-30", status=status)
        started = event(1, "2026-12-23", "진행중")
        today = event(2, "2026-12-24", "진행중")
        last, outside = event(3, "2027-02-07", "예정"), event(4, "2027-02-08", "예정")  # 45 and 46 days.
        near = event(5, "2026-12-25", "예정")
        for rows, expected, days in (([outside, last, near, today, started], [5, 3], 1), ([last, outside], [3], 45),
                                     ([outside, started, today], [], None)):
            with self.subTest(expected=expected):
                self.festivals = rows
                app = self.open()
                card, rest = html(app).split("진행 중인 행사", 1)
                # A festival starting today is ongoing only.
                self.assertNotIn("축제2", card)
                self.assertEqual("축제2" in rest.split("종료 행사")[0], today in rows)
                self.assertIn(f'<p class="home-stage-value">{len(expected)}<small>', card)
                if expected:
                    self.assertIn(f">D-{days}</span>", card)
                    self.assertIn(f"축제{expected[0]}", card)
                else:
                    self.assertIn("45일 안에 예정된 행사가 없어요", card)
                with patch("data.api_repository.ApiRepository.checklist", return_value=[{"checked": False}]):
                    self.go(app, "api-preparation")
                self.assertEqual([int(b.key.rsplit("-", 1)[1]) for b in app.button
                                  if (b.key or "").startswith("prep-open-")], expected)

    def test_equipment_opens_with_tile_status(self):
        for status, shown in (("warn", ["D-1", "D-2"]), ("unk", ["D-3"])):
            app = self.open()
            self.calls.clear()
            self.go(app, "api-equipment", status=status)
            self.assertEqual(app.radio(key="api_eq_scope").value, "전체 장비")
            self.assertEqual(app.segmented_control[0].value, status)
            self.assertEqual([b.key.removeprefix("api-eq-open-") for b in app.button
                              if (b.key or "").startswith("api-eq-open-")], shown)
            self.assertEqual(self.requested(), [{"at": AT, "radius": 500}])
            self.assertNotIn("status", app.query_params)
        app.segmented_control[0].set_value("ok").run()
        app.run()
        app.button(key="api_eq_retry").click().run()
        self.assertEqual(app.segmented_control[0].value, "ok")
        app.radio(key="api_eq_scope").set_value("선택 축제 반경 내").run()
        app.run()
        self.assertEqual(app.radio(key="api_eq_scope").value, "선택 축제 반경 내")
        self.go(self.go(app, ""), "api-equipment", status="warn")  # A new tile click applies again.
        self.assertEqual((app.radio(key="api_eq_scope").value, app.segmented_control[0].value), ("전체 장비", "warn"))

    def test_unknown_tile_status_is_ignored(self):
        for status in ("bad", "", "all", "done", None):
            app = self.go(self.open(), "api-equipment", **({} if status is None else {"status": status}))
            self.assertEqual(app.radio(key="api_eq_scope").value, "선택 축제 반경 내")
            self.assertEqual(app.segmented_control[0].value, "all")
            self.assertFalse(app.error)

    def test_field_opens_with_tile_status(self):
        for status, expected in (("prog", "확인중"), ("done", "전체"), ("bad", "전체")):
            with patch.multiple("views.api_field", _kpis=DEFAULT, _map=DEFAULT, _shortage=DEFAULT,
                                _list=DEFAULT) as parts:
                app = self.go(self.open(), "api-field", status=status)
                self.assertEqual(app.selectbox(key="field_list_status").value, expected)
                self.assertEqual(parts["_list"].call_args.args[3], None if expected == "전체" else expected)
                self.assertNotIn("status", app.query_params)
                app.selectbox(key="field_list_status").set_value("오탐").run()
                app.run()
                self.assertEqual(app.selectbox(key="field_list_status").value, "오탐")

    def test_festival_selector_only_where_used(self):
        self.festivals = [dict(EVENT, festival_id=7), EVENT, dict(EVENT, festival_id=8, short_name="겨울")]
        app = self.open()
        app.selectbox(key="api_festival").set_value(8).run()
        app.radio(key="api_hour").set_value(19).run()
        renders = {"api-field": "field.render_field", "api-map": "map.render_map",
                   "api-equipment": "equipment.render_equipment"}
        hidden = {"api-preparation": "preparation.render_preparation", "api-results": "results.render_results",
                  "api-statistics": "statistics.render_statistics"}
        for page, target in hidden.items():
            with self.subTest(page=page), patch(f"views.api_{target}") as drawn:
                self.go(app, page)
                app.run().run()
                self.assertFalse([w for w in app.selectbox if w.key == "api_festival"])
                self.assertEqual(app.radio(key="api_hour").value, 19)
                self.assertTrue(drawn.called)
                for back, used in renders.items():
                    with patch(f"views.api_{used}") as shown:
                        self.go(app, back)
                    self.assertEqual(app.selectbox(key="api_festival").value, 8)
                    argument = shown.call_args.args[1]
                    self.assertEqual(argument if back == "api-equipment" else argument["festival_id"], 8)
                    self.assertFalse(app.warning)
        self.go(app, "")
        self.assertEqual(app.selectbox(key="api_festival").value, 8)


if __name__ == "__main__":
    unittest.main()
