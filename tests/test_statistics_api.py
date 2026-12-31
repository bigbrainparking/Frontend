"""ADM-08 statistics. Every HTTP response is simulated."""
import os
import re
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

from data.api_client import ApiError
from data.api_repository import AUTH, DISTRICTS, ApiRepository
from test_api import response
from test_field import BASE, session
from test_map import EVENT, html

KPI, AREA = "/api/admin/kpi/daily", "/api/admin/stats/districts"
FOUR = ("2026-11-27", "2026-12-24")


def days(params):
    first, last = (date.fromisoformat(params[key]) for key in ("from", "to"))
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def kpi_row(day, **values):
    return dict(dict(day=day, violations=2, no_sign=1, sign_misuse=1, obstruction=0, unhandled=1, in_progress=0,
                     normal_use=0, warned=1, fined=0, false_alarm=0, handled_rate=50.0, avg_duration_min=None),
                **values)


def summary_row(day, total=1):
    hours = [0] * 24
    hours[8], hours[9], hours[22] = 1, 2, 3
    return dict(day=day, total=total, completed=total, in_progress=0, unreviewed=0, hourly_counts=hours,
                zone_counts={})


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE)
class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.events = [
            dict(EVENT, festival_id=11, short_name="가을축제", district="동구",
                 start_date="2026-10-07", end_date="2026-10-11"),
            dict(EVENT, festival_id=12, short_name="겨울축제", district="남구",
                 start_date="2026-11-20", end_date="2026-12-23"),
            dict(EVENT, festival_id=23, short_name="양림", district="동구",
                 start_date="2026-12-01", end_date="2026-12-31"),
            dict(EVENT, festival_id=30, short_name="새해축제", district="동구",
                 start_date="2027-01-01", end_date="2027-01-02")]
        self.replies = {
            # The last selected day differs, so week and type sums are distinguishable.
            KPI: lambda p: response([
                kpi_row(d, **dict(violations=5, obstruction=3, unhandled=3, in_progress=1)
                        if d == "2026-12-24" else {}) for d in days(p)]),
            AREA: lambda p: response([dict(district=name, total=10 * i, unreviewed=0, in_progress=0, completed=10 * i)
                                      for i, name in enumerate(DISTRICTS, 1)]),
            "event": lambda p: response([summary_row(d) for d in days(p)])}
        mock = patch("requests.Session.request", side_effect=self.request)
        mock.start()
        self.addCleanup(mock.stop)

    def request(self, method, url, **kwargs):
        self.assertEqual(method, "GET")
        path = url.removeprefix(BASE)
        if path == "/api/festivals":
            return response(self.events)
        self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        self.calls.append((path, kwargs["params"]))
        reply = self.replies.get(path, self.replies["event"])(kwargs["params"])
        if isinstance(reply, Exception):
            raise reply
        return reply

    def params(self, path):
        return [params for name, params in self.calls if name == path]

    def event_calls(self):
        return [(int(path.split("/")[4]), params["from"], params["to"])
                for path, params in self.calls if path.endswith("/daily-summary")]

    def open(self, role="viewer"):
        app = AppTest.from_file("../app.py", default_timeout=15)
        app.session_state[AUTH] = session()
        app.session_state[AUTH].user["role"] = role
        app.run()
        links = {e.proto.page: e.proto for e in app.sidebar if e.type == "page_link"}
        self.assertEqual(len(links), 8 if role == "admin" else 7)  # Account management is admin-only.
        self.assertFalse(any(link.disabled for link in links.values()))
        app._page_hash = links["api-statistics"].page_script_hash
        app.run()
        self.assertFalse(app.exception)
        return app

    def pick(self, app, key, value):
        widget = app.segmented_control if key == "period" else app.selectbox
        widget(key=f"api_stats_{key}").set_value(value).run()
        self.assertFalse(app.exception)

    def panel(self, app, name):
        return re.search(rf'<section class="stats-{name}[^"]*">(.*?)</section>', html(app)).group(1)

    def table(self, app, group):
        rows = app.dataframe[-1].value
        rows = rows[rows["구분"] == group]
        return dict(zip(rows["항목"], rows["건수"], strict=True))

    def test_periods(self):
        for role in ("admin", "officer", "viewer"):
            app = self.open(role)
        self.assertIn('<div class="dashboard-page-title"><strong>전체 통계</strong></div>', html(app))
        self.assertNotIn("<span>ADM-08</span>", html(app))
        self.calls.clear()
        app = self.open()
        self.pick(app, "period", "12w")
        self.pick(app, "period", "season")
        ranges = [("2026-11-27", "2026-12-24"), ("2026-10-02", "2026-12-24"), ("2026-09-01", "2026-12-24")]
        self.assertEqual(self.params(KPI), [{"from": a, "to": b, "radius": 500} for a, b in ranges])
        self.assertEqual(self.params(AREA), [{"from": a, "to": b} for a, b in ranges])
        self.assertEqual([len(days(p)) for p in self.params(KPI)[:2]], [28, 84])

    def test_cache_and_refresh(self):
        app = self.open()
        count = len(self.calls)
        app.run()
        self.assertEqual(len(self.calls), count)
        self.pick(app, "period", "12w")
        count = len(self.calls)
        self.pick(app, "period", "4w")
        self.pick(app, "district", "남구")
        self.pick(app, "district", "all")
        self.assertEqual(len(self.calls), count)
        app.button(key="api_stats_refresh").click().run()
        self.assertEqual(len(self.calls), count + 4)  # KPI, districts and the two visible festivals.
        self.pick(app, "period", "12w")
        self.assertEqual(len(self.calls), count + 4)

    def test_tiles_status_and_types(self):
        app = self.open()
        page = html(app)
        for text in ("누적 위반 의심</span><strong>59<", "28<small>건</small></strong>처리율 47%",
                     "31<small>건</small></strong>미확인 30 · 확인 중 1"):
            self.assertIn(text, page)
        self.assertEqual(self.table(app, "확인 상태"), {"확인 완료": "28", "확인 중": "1", "미확인": "30"})
        types = self.table(app, "위반 유형")
        self.assertEqual(types, {"무표지주차": "28", "표지부당사용": "28", "주차방해": "3"})
        self.assertEqual(sum(map(int, types.values())), 59)
        self.assertIn("28건 · 47%", self.panel(app, "type"))
        self.assertIn("3건 · 5%", self.panel(app, "type"))

    def test_weeks(self):
        app = self.open()
        self.assertEqual(list(self.table(app, "주간 탐지").items()), [
            ("2026-11-27 ~ 2026-12-03", "14"), ("2026-12-04 ~ 2026-12-10", "14"),
            ("2026-12-11 ~ 2026-12-17", "14"), ("2026-12-18 ~ 2026-12-24", "17")])
        self.assertNotIn("stats-dense", html(app))
        self.pick(app, "period", "season")
        weeks = self.table(app, "주간 탐지")
        self.assertEqual(len(weeks), 17)
        self.assertEqual(weeks["2026-12-22 ~ 2026-12-24"], "9")
        self.assertIn("stats-dense", html(app))

    def test_zero_is_not_missing(self):
        zero = dict.fromkeys(("violations", "no_sign", "sign_misuse", "unhandled", "warned"), 0)
        self.replies[KPI] = lambda p: response([kpi_row(d, **zero, handled_rate=None) for d in days(p)])
        app = self.open()
        self.assertIn("0<small>건</small></strong>기록 없음", html(app))
        self.assertNotIn("처리율", html(app))
        for name in ("weeks", "review", "type"):
            self.assertIn("기록 없음", self.panel(app, name))
        self.assertEqual(self.table(app, "위반 유형")["주차방해"], "0")

    def test_missing_day_is_format_error(self):
        self.replies[KPI] = lambda p: response([kpi_row(d) for d in days(p)[1:]])
        app = self.open()
        self.assertIn("일별 KPI: 데이터 형식 오류입니다.", app.error[0].value)
        self.assertIn("<strong>—</strong>데이터 없음", html(app))
        for name in ("weeks", "review", "type"):
            self.assertIn("조회 실패", self.panel(app, name))
        self.assertEqual(self.table(app, "주간 탐지"), {"전체": "데이터 없음"})
        self.assertIn("50건", self.panel(app, "district"))

    def test_event_filter(self):
        app = self.open()
        self.assertEqual(app.selectbox(key="api_stats_festival").options, ["전체 행사", "겨울축제", "양림"])
        self.assertIn("행사를 선택하면", self.panel(app, "hour"))
        self.calls.clear()
        self.pick(app, "festival", 23)
        # The comparison already holds this festival, so only the KPI is requested.
        self.assertEqual(self.calls, [(KPI, {"from": FOUR[0], "to": FOUR[1], "radius": 500, "festivalId": 23})])
        hours = self.table(app, "시간대별 탐지")
        self.assertEqual(list(hours), [f"{h:02d}시" for h in range(9, 23)])
        self.assertEqual({k: v for k, v in hours.items() if v != "0"}, {"09시": "48", "22시": "72"})
        self.assertIn("그 외 시간대 24건", self.panel(app, "hour"))
        self.assertIn("행사 필터는 지역별·행사별 블록에는 적용되지 않습니다", [c.value for c in app.caption])
        self.pick(app, "festival", "all")
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.table(app, "시간대별 탐지").keys() - {"전체"})

    def test_event_resets_when_period_excludes_it(self):
        app = self.open()
        self.pick(app, "period", "season")
        self.pick(app, "festival", 11)
        count = len(self.calls)
        self.pick(app, "period", "4w")
        self.assertEqual(app.selectbox(key="api_stats_festival").value, "all")
        self.assertIn("전체 주차장", html(app))
        self.assertEqual(len(self.calls), count)  # The unfiltered four weeks are already held.

    def test_district_filter(self):
        app = self.open()
        note = "지역 필터는 지역별·행사별 블록에만 적용됩니다"
        self.assertNotIn(note, [c.value for c in app.caption])
        self.assertNotIn("stats-selected", html(app))
        tiles = re.search(r'<div class="stats-tiles">.*?</strong>.*?</div></div>', html(app)).group()
        self.calls.clear()
        self.pick(app, "district", "남구")
        self.assertFalse(self.calls)
        self.assertIn(note, [c.value for c in app.caption])
        self.assertIn(tiles, html(app))
        areas = self.panel(app, "district")
        self.assertEqual(areas.count("stats-selected"), 1)
        self.assertIn('aria-label="남구 · 30건 · 선택됨"', areas)
        self.assertEqual(areas.count('role="img"'), 5)
        self.assertEqual(self.table(app, "행사별 탐지"), {"겨울축제": "27"})
        self.pick(app, "district", "북구")
        self.assertIn("조건에 해당하는 축제가 없습니다", self.panel(app, "event"))

    def test_event_comparison(self):
        app = self.open()
        self.assertEqual(self.event_calls(), [(12, "2026-11-27", "2026-12-23"), (23, "2026-12-01", "2026-12-24")])
        self.assertEqual(list(self.table(app, "행사별 탐지").items()), [("겨울축제", "27"), ("양림", "24")])
        self.pick(app, "period", "season")
        self.assertEqual(self.event_calls()[2:], [(11, "2026-10-07", "2026-10-11"), (12, "2026-11-20", "2026-12-23")])

    def test_one_failed_event(self):
        good = self.replies["event"]
        self.replies["event"] = lambda p: response({}, 500) if p["to"] == "2026-12-23" else good(p)
        app = self.open()
        self.assertEqual(self.table(app, "행사별 탐지"), {"양림": "24", "겨울축제": "데이터 없음"})
        self.assertIn("데이터 없음", self.panel(app, "event"))
        self.assertIn("행사별 1곳", app.error[0].value)
        self.pick(app, "festival", 12)
        self.assertIn("조회 실패", self.panel(app, "hour"))

    def test_failures_wait_for_the_button(self):
        for reply, message in ((lambda p: response({}, 400), "조회 기간을 확인"),
                               (lambda p: response({}, 403), "조회 권한"),
                               (lambda p: response({}, 500), "서버 내부 오류"),
                               (lambda p: requests.Timeout(), "초과")):
            original, self.replies = self.replies, dict.fromkeys(self.replies, reply)
            app = self.open()
            self.assertIn(message, app.error[0].value)
            self.assertIn("<strong>—</strong>", html(app))
            count = len(self.calls)
            app.run()
            self.assertEqual(len(self.calls), count)
            self.replies = original
            app.button(key="api_stats_refresh").click().run()
            self.assertEqual(len(self.calls), count + 4)
            self.assertFalse(app.error)

    def test_unauthorized(self):
        for path, original in list(self.replies.items()):
            self.replies[path] = lambda p: response({}, 401)
            app = AppTest.from_file("../app.py", default_timeout=15)
            app.session_state[AUTH] = session()
            app.run()
            app._page_hash = next(e.proto.page_script_hash for e in app.sidebar
                                  if e.type == "page_link" and e.proto.page == "api-statistics")
            app.run()
            self.assertFalse(app.exception)
            self.assertNotIn(AUTH, app.session_state)
            self.assertEqual(len(app.text_input), 2)
            self.replies[path] = original

    def test_server_text_is_escaped(self):
        self.events[1]["short_name"] = "<i>이름</i>"
        app = self.open()
        self.pick(app, "festival", 12)
        self.assertNotIn("<i>이름", html(app))
        self.assertIn("&lt;i&gt;이름", html(app))

    def test_repository_validation(self):
        repo = ApiRepository({AUTH: session()})
        first, last = date(2026, 12, 1), date(2026, 12, 2)
        for code, call in ((400, lambda: repo.kpi_daily(last, first)), (400, lambda: repo.district_totals(last, first)),
                           (422, lambda: repo.kpi_daily("2026-12-01", last)), (422, lambda: repo.kpi_daily(first, last, 0)),
                           (422, lambda: repo.kpi_daily(first, None))):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, code)
        self.assertFalse(self.calls)
        rows = [kpi_row("2026-12-01"), kpi_row("2026-12-02")]
        areas = self.replies[AREA](None).json()
        for path, call, payloads in (
                (KPI, repo.kpi_daily, (
                    {}, rows[:1], rows + rows[:1], [rows[0], rows[0]], [rows[0], kpi_row("2026-12-03")],
                    [rows[0], dict(rows[1], fined=None)], [rows[0], dict(rows[1], fined=-1)],
                    [rows[0], dict(rows[1], handled_rate="50")])),
                (AREA, repo.district_totals, (
                    [], areas[:4], areas[:4] + areas[:1], areas[:4] + [dict(areas[4], district="다른 구")],
                    areas[:4] + [dict(areas[4], total=None)])),
                ("event", lambda a, b: repo.daily_summary(11, a, b), ([summary_row("2026-12-01")],))):
            for payload in payloads:
                self.replies[path] = lambda p, payload=payload: response(payload)
                with self.subTest(path=path, payload=payload), self.assertRaises(ApiError) as error:
                    call(first, last)
                self.assertEqual(error.exception.code, "invalid")

    def test_http_blocked(self):
        current = session()
        os.environ["API_BASE_URL"] = current.base = "http://api.invalid"
        repo = ApiRepository({AUTH: current})
        for call in (repo.kpi_daily, repo.district_totals):
            with self.assertRaises(ApiError) as error:
                call(date(2026, 12, 1), date(2026, 12, 2))
            self.assertEqual(error.exception.code, "insecure")
        self.assertFalse(self.calls)
