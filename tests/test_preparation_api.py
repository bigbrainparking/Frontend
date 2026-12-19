import os
import unittest
from unittest.mock import patch
import requests
from streamlit.testing.v1 import AppTest
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from data.api_repository import AUTH, ApiRepository
from data.api_client import ApiError
from test_field import BASE, session
from test_map import EVENT, html
from test_api import AT, response
from test_zones import ZONE

@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE)
class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        self.failure=None
        self.get_failure=None
        self.zones=[]
        self.past=[]
        self.events=[dict(EVENT,start_date="2026-12-25"),dict(EVENT,festival_id=24,start_date="2027-03-01",end_date="2027-03-02")]
        self.checks=[dict(item_no=i,label=f"점검 {i}",checked=False,checked_by=None,
                          checked_by_name=None,checked_at=None) for i in range(1,7)]
        p=patch("requests.Session.request",side_effect=self.request)
        p.start()
        self.addCleanup(p.stop)

    def request(self,method,url,**kw):
        path=url.removeprefix(BASE)
        self.calls.append((method,path))
        if path=="/api/festivals": return response(self.events)
        if method=="PUT":
            if isinstance(self.failure,Exception): raise self.failure
            if self.failure: return response({},self.failure)
            item = int(path.rsplit('/',1)[1])
            self.checks[item-1].update(checked=kw["json"]["checked"],checked_by=1,checked_by_name="담당자",checked_at=AT)
            return response({k:v for k,v in self.checks[item-1].items() if k not in ('label','checked_by_name')})
        if path.endswith("/checklist"): return response(self.checks if not self.get_failure else {},self.get_failure or 200)
        if path.endswith("/zones"): return response(self.zones)
        if path.endswith("/past-counts"): return response(self.past)
        if path.endswith("/shortage"): return response({"total_by_day":[],"lots":[]})
        raise AssertionError(path)

    def open(self,role="officer"):
        app=AppTest.from_file("../app.py",default_timeout=15)
        current=session()
        current.user["role"]=role
        app.session_state[AUTH]=current
        app.run()
        app._page_hash=next(e.proto.page_script_hash for e in app.sidebar if e.type=="page_link" and e.proto.page=="api-preparation")
        app.run()
        self.assertFalse(app.exception)
        return app

    def detail(self,role="officer"):
        app=self.open(role)
        app.button(key="prep-open-23").click().run()
        self.assertFalse(app.exception)
        return app

    def test_list_and_cache(self):
        app=self.open()
        self.assertFalse(any(b.key=="prep-open-24" for b in app.button))
        n=self.calls.count(("GET","/api/admin/festivals/23/checklist"))
        self.assertEqual(n,1)
        app.run()
        self.assertEqual(self.calls.count(("GET","/api/admin/festivals/23/checklist")),n)

    def test_save_and_duplicate(self):
        app=self.detail()
        event=WidgetStates()
        event.widgets.add(id=app.checkbox[0].proto.id,bool_value=True)
        for _ in range(2): app._run(widget_state=event)
        self.assertFalse(app.exception)
        self.assertEqual(sum(m=="PUT" for m,p in self.calls),1)
        self.assertTrue(app.checkbox[0].value)
        self.assertTrue(any("담당자" in c.value for c in app.caption))

    def test_failed_save(self):
        for failure in (400,403,404,422,500,503,requests.Timeout(),requests.ConnectionError()):
            with self.subTest(failure=type(failure).__name__):
                self.failure=failure
                app=self.detail()
                app.checkbox[0].check().run()
                self.assertFalse(app.exception)
                self.assertFalse(app.checkbox[0].value)
                self.assertTrue(any(b.label=="서버 기록 다시 조회" for b in app.button))
                n=sum(m=="PUT" for m,p in self.calls)
                app.run()
                self.assertEqual(sum(m=="PUT" for m,p in self.calls),n)

    def test_viewer_http(self):
        app=self.detail("viewer")
        self.assertTrue(all(c.disabled for c in app.checkbox))
        repo=ApiRepository({AUTH:session()})
        with self.assertRaises(ApiError): repo.set_checklist(23,1,True)
        current=session()
        current.user["role"]="admin"
        os.environ["API_BASE_URL"]=current.base="http://api.invalid"
        repo=ApiRepository({AUTH:current})
        n=len(self.calls)
        for fn in (lambda:repo.checklist(23),lambda:repo.set_checklist(23,1,True)):
            with self.assertRaises(ApiError) as e: fn()
            self.assertEqual(e.exception.code,"insecure")
        self.assertEqual(len(self.calls),n)

    def test_401(self):
        app=self.detail()
        self.failure=401
        app.checkbox[0].check().run()
        self.assertNotIn(AUTH,app.session_state)
        self.assertFalse(app.exception)

    def test_window_readiness_empty_and_failure(self):
        self.checks[0]['checked']=True
        self.events=[dict(EVENT,festival_id=i,start_date=start,end_date='2027-03-01')
                     for i,start in [(23,'2026-12-25'),(24,'2027-02-07'),(25,'2027-02-08'),(26,'2026-12-23'),(27,'2026-12-24')]]
        app=self.open()
        self.assertEqual([b.key for b in app.button if b.key and b.key.startswith('prep-open')],['prep-open-23','prep-open-24'])
        self.assertIn('준비율 17%',html(app))
        self.get_failure=503
        app=self.open()
        self.assertIn('준비율 데이터 없음',html(app))
        self.assertNotIn('준비율 0%',html(app))
        self.events=[dict(EVENT,start_date='2026-12-23')]
        app=self.open()
        self.assertTrue(any('45일 안에 시작하는 축제가 없어요' in i.value for i in app.info))

    def test_detail_join_and_shared_cache(self):
        self.zones=[dict(ZONE,disabled_spaces=0),dict(ZONE,lot_id=88,name='다른 구역')]
        self.past=[dict(lot_id=66,name=None,distance_m=None,disabled_spaces=None,past_count=0,
                        past_start=None,past_end=None,is_dummy=True)]
        app=self.open()
        current=app.session_state[AUTH]
        current.shortage=(23,500,{'total_by_day':[],'lots':[]})
        app.button(key='prep-open-23').click().run()
        self.assertFalse(app.exception)
        self.assertIn('0건 · 추정(더미)',html(app))
        self.assertIn('장애인면 0면 (추정치)',html(app))
        self.assertIn('지난 회차 위반 의심 데이터 없음',html(app))
        self.assertFalse(any(p.endswith('/shortage') for m,p in self.calls))
        app.run()
        for ending in ('zones','past-counts'):
            self.assertEqual(sum(p.endswith('/'+ending) for m,p in self.calls),1)
        self.assertEqual(sum(p.endswith('/checklist') for m,p in self.calls),2)
        # Only the local expiry check and the header badge may run on a timer.
        for message in app._last_run_msgs:
            if message.HasField('auto_rerun'):
                self.assertIn(message.auto_rerun.interval,(5,30))
                before=len(self.calls)
                app._run(fragment_id=message.auto_rerun.fragment_id)
                self.assertEqual(len(self.calls),before)
        next(b for b in app.button if b.label=='사전 준비 목록').click().run()
        app.button(key='prep-open-23').click().run()
        self.assertEqual(sum(p.endswith('/checklist') for m,p in self.calls),3)

    def test_uncheck_and_list_refresh(self):
        app=self.detail('admin')
        app.checkbox[0].check().run()
        self.assertIn('준비율 17%',html(app))
        self.assertTrue(any('담당자' in c.value and 'KST' in c.value for c in app.caption))
        app.checkbox[0].uncheck().run()
        self.assertFalse(app.checkbox[0].value)
        self.assertEqual(sum(m=='PUT' for m,p in self.calls),2)
        next(b for b in app.button if b.label=='사전 준비 목록').click().run()
        self.assertIn('준비율 0%',html(app))

    def test_repository_validation(self):
        current=session()
        current.user['role']='officer'
        repo=ApiRepository({AUTH:current})
        original=self.checks
        for rows in (original[:5],original+[original[0]],original[:5]+[original[0]],
                     [dict(r,checked=1) for r in original],[dict(r,item_no=True) for r in original],
                     [dict(r,checked_at='bad') for r in original]):
            self.checks=rows
            with self.assertRaises(ApiError) as e: repo.checklist(23)
            self.assertEqual(e.exception.code,'invalid')

        self.checks=original
        before=len(self.calls)
        for item,value in ((True,True),(0,True),(7,False),(1,1),(1,None)):
            with self.assertRaises(ApiError) as e: repo.set_checklist(23,item,value)
            self.assertEqual(e.exception.code,422)
        self.assertEqual(len(self.calls),before)
        row=dict(lot_id=66,name=None,distance_m=None,disabled_spaces=0,past_count=0,
                 past_start=None,past_end=None,is_dummy=True)
        self.past=[row]
        self.assertEqual(repo.past_counts(23),[row])
        for rows in ([row,row],[dict(row,past_count=None)],[dict(row,is_dummy=1)],
                     [dict(row,past_start='bad')],[dict(row,lot_id=True)]):
            self.past=rows
            with self.assertRaises(ApiError) as e: repo.past_counts(23)
            self.assertEqual(e.exception.code,'invalid')
        with patch.object(repo,'_protected',return_value=dict(item_no=2,checked=True,checked_by=None,checked_at=None)):
            with self.assertRaises(ApiError) as e: repo.set_checklist(23,1,True)
            self.assertEqual(e.exception.code,'invalid')

    @patch.dict(os.environ,DATA_MODE='mock')
    def test_mock_checklist_unchanged(self):
        app=AppTest.from_file('../app.py').run()
        app.switch_page('views/preparation.py').run()
        next(b for b in app.button if b.key and b.key.startswith('prep-open-')).click().run()
        checkbox=app.checkbox[0]
        value=not checkbox.value
        checkbox.set_value(value).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.checkbox[0].value,value)
        app.run()
        self.assertEqual(app.checkbox[0].value,value)
        self.assertFalse(self.calls)
