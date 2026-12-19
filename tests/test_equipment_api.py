import os
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from data.api_repository import ApiRepository, AUTH
from data.api_client import ApiError
from components.status import device_status_label
from test_field import BASE, session
from test_map import EVENT, html
from test_api import response, AT

DEVICE = dict(device_id="CAM-0066", device_type="카메라", installed_on=None, is_real=True,
 memo=None, lot_id=66, lot_name="양림", district=None, distance_m=0, status="ok",
 last_received_at=AT, hourly_statuses=["ok","warn","unk",None,"ok","ok"], lat=None, lon=None)

@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE)
class EquipmentTests(unittest.TestCase):
    def setUp(self):
        self.rows = [DEVICE, dict(DEVICE, device_id="D/2", is_real=False, status=None)]
        self.calls=[]
        self.code=200
        p=patch("requests.Session.request",side_effect=self.request)
        p.start()
        self.addCleanup(p.stop)

    def request(self, method,url,**kw):
        self.assertEqual(method,"GET")
        path=url.removeprefix(BASE)
        self.calls.append((path,kw["params"]))
        if path=="/api/festivals":
            return response([EVENT])
        self.assertIn("Authorization",kw["headers"])
        if path=="/api/admin/devices":
            return response(self.rows,self.code)
        return response(dict(DEVICE,device_id="D/2"),self.code)

    def open(self):
        app=AppTest.from_file("../app.py",default_timeout=15)
        app.session_state[AUTH]=session()
        app.run()
        app._page_hash=next(e.proto.page_script_hash for e in app.sidebar if e.type=="page_link" and e.proto.page=="api-equipment")
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_ui_cache_detail(self):
        app=self.open()
        self.assertIn("실제 AI 카메라",html(app))
        self.assertTrue(any("설치 전 1대" in e.value for e in app.caption))
        self.assertEqual(self.calls[-1][1],dict(at=AT,radius=500,festivalId=23))
        count=len(self.calls)
        app.text_input[0].input("양림").run()
        app.button(key="api-eq-open-D/2").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(self.calls),count)
        self.assertIn("데이터 없음",html(app))
        self.code=404
        next(b for b in app.button if b.label=="최신 정보 다시 조회").click().run()
        self.assertIn("장비를 찾을 수 없습니다",app.error[0].value)
        self.assertEqual(self.calls[-1],("/api/admin/devices/D%2F2",{"at":AT}))

    def test_scope_and_retry(self):
        app=self.open()
        app.radio(key="api_eq_scope").set_value("전체 장비").run()
        self.assertNotIn("festivalId",self.calls[-1][1])
        self.code=503
        app.button(key="api_eq_retry").click().run()
        n=sum(p=="/api/admin/devices" for p,_ in self.calls)
        app.run()
        self.assertEqual(sum(p=="/api/admin/devices" for p,_ in self.calls),n)
        self.assertTrue(app.error)

    def test_validation(self):
        repo=ApiRepository({AUTH:session()})
        for bad in (dict(DEVICE,status="bad"),dict(DEVICE,is_real=1),dict(DEVICE,hourly_statuses=["bad"])):
            self.rows=[bad]
            with self.assertRaises(ApiError) as e: repo.devices()
            self.assertEqual(e.exception.code,"invalid")
        self.rows=[DEVICE,DEVICE]
        with self.assertRaises(ApiError): repo.devices()
        self.assertEqual(device_status_label(None),"상태 데이터 없음")

    def test_filters_refresh_and_context(self):
        app=self.open()
        n=len(self.calls)
        app.button(key="api-eq-ok").click().run()
        app.selectbox(key="api_eq_region").set_value("지역 정보 없음").run()
        self.assertEqual(len(self.calls),n)
        self.assertFalse(any(b.key=="api-eq-open-D/2" for b in app.button))
        app.button(key="api-eq-open-CAM-0066").click().run()
        app.button(key="api_eq_retry").click().run()
        self.assertEqual(app.session_state[AUTH].equipment["selected"],"CAM-0066")
        app.radio(key="api_hour").set_value(19).run()
        self.assertFalse(app.exception)
        self.assertIsNone(app.session_state[AUTH].equipment["selected"])
        self.assertEqual(app.segmented_control[0].value,"all")
        self.assertEqual(self.calls[-1][1]["at"],"2026-12-24T19:00:00+09:00")

    def test_empty_and_auth(self):
        self.rows=[]
        app=self.open()
        self.assertTrue(any("선택 범위에 장비가 없습니다" in e.value for e in app.info))
        self.code=401
        app.button(key="api_eq_retry").click().run()
        self.assertNotIn(AUTH,app.session_state)
        self.assertFalse(app.exception)

    def test_http(self):
        os.environ["API_BASE_URL"]="http://api.invalid"
        current=session()
        current.base=os.environ["API_BASE_URL"]
        repo=ApiRepository({AUTH:current})
        for fn in (lambda:repo.devices(),lambda:repo.device("D/2")):
            with self.assertRaises(ApiError) as e: fn()
            self.assertEqual(e.exception.code,"insecure")
        self.assertFalse(self.calls)
