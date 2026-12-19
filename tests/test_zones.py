from unittest.mock import patch
import unittest
import os
from test_field import FieldTests, session, BASE, timers
from test_map import html
from data.api_repository import ApiRepository, AUTH
from data.api_client import ApiError

ZONE = dict(lot_id=66, name="우선 구역", category=None, district=None, distance_m=None,
 disabled_spaces=None, disabled_estimated=True, disabled_occupied=0, disabled_free=None,
 disabled_demand=None, additional_needed=None, status="부족", observed_at=None,
 violations_today=1, unconfirmed=1, in_progress=0, recent_30min=True, priority=99,
 devices=0, devices_issue=0, lat=None, lon=None)

@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class ZoneTests(FieldTests):
    def test_zone_selection_and_refresh(self):
        rows = [dict(ZONE, lot_id=i, name=f"구역{i}", priority=99-i) for i in [88,66,3,4,5,6]]
        self.payloads["/api/admin/festivals/23/zones"] = rows
        app = self.open_field()
        self.assertIn("데이터 없음", html(app))
        self.assertNotIn("구역6</h3>", html(app))
        app.toggle[0].set_value(True).run()
        self.assertIn("구역6</h3>", html(app))
        app.button(key="api-zone-66").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key="lot-field-23-202612241800").value,66)
        before = sum(p.endswith("/shortage") for p,_ in self.calls)
        app.run()
        for fragment in timers(app):
            app._run(fragment_id=fragment)
        self.assertEqual(sum(p.endswith("/shortage") for p,_ in self.calls),before)
        self.assertTrue(app.toggle[0].value)

    def test_validation(self):
        repo = ApiRepository({AUTH:session()})
        path = "/api/admin/festivals/23/zones"
        for bad in ([dict(ZONE,status="정상")], [ZONE,ZONE], [dict(ZONE,priority=True)]):
            self.payloads[path]=bad
            with self.assertRaises(ApiError) as error:
                repo.festival_zones()
            self.assertEqual(error.exception.code,"invalid")
        self.payloads[path]=[ZONE]
        self.assertEqual(repo.festival_zones(),[ZONE])

    def test_shortage_retry(self):
        path="/api/admin/festivals/23/shortage"
        self.payloads[path]=503
        app=self.open_field()
        app.run()
        self.assertEqual(sum(p==path for p,_ in self.calls),1)
        self.payloads[path]={"total_by_day":[],"lots":[]}
        app.button(key="shortage-retry").click().run()
        self.assertEqual(sum(p==path for p,_ in self.calls),2)
        self.assertFalse(app.exception)

    def test_shortage_summary(self):
        self.payloads["/api/admin/festivals/23/shortage"]={
            "total_by_day":[dict(day="2026-12-24",peak_hour=19,lots=2,capacity=8,peak_demand=11,additional_needed=3)],
            "lots":[dict(lot_id=66,name="주차장",category=None,distance_m=None,disabled_spaces=None,
                         disabled_estimated=None,peak_demand=None,additional_needed=7,short_hours=2,
                         peak_at=None,lat=None,lon=None)]}
        app=self.open_field()
        self.assertFalse(app.exception)
        self.assertTrue(any("최대 3면" in e.label for e in app.expander))
        self.assertEqual(self.calls[-2][1],{"radius":500})

    def test_new_http_block(self):
        os.environ["API_BASE_URL"]="http://api.invalid"
        current=session()
        current.base=os.environ["API_BASE_URL"]
        repo=ApiRepository({AUTH:current})
        for fn in (repo.festival_zones,repo.festival_shortage):
            with self.assertRaises(ApiError) as e:
                fn()
            self.assertEqual(e.exception.code,"insecure")
        self.assertFalse(self.calls)

    def test_new_401(self):
        for suffix in ("zones","shortage"):
            with self.subTest(suffix=suffix):
                self.payloads[f"/api/admin/festivals/23/{suffix}"]=401
                app=self.open_field()
                self.assertNotIn(AUTH,app.session_state)
                self.payloads[f"/api/admin/festivals/23/{suffix}"]=[] if suffix=="zones" else {"total_by_day":[],"lots":[]}


def load_tests(loader, tests, pattern):
    # Base field tests are discovered in test_field.py.
    return unittest.TestSuite(ZoneTests(name) for name in ZoneTests.__dict__ if name.startswith("test_"))
