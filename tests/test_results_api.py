"""ADM-06 reports and ADM-04 confidence. Every HTTP response is simulated."""
import os
import unittest
from datetime import date
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

import test_detection
from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository
from test_api import response
from test_field import BASE, session
from test_map import EVENT, html
from views.api_results import _notes


def day(value, total, done, progress, pending, hours=None):
    counts = [0] * 24
    for hour, count in (hours or {}).items():
        counts[hour] = count
    return dict(day=value, total=total, completed=done, in_progress=progress, unreviewed=pending,
                hourly_counts=counts, zone_counts={"204": total})


def phase(name, days=7, **values):
    row = dict(phase=name, phase_start="2026-10-07", phase_end="2026-10-11", days=days,
               avg_general_occupancy=.636, avg_disabled_occupancy=.416, disabled_capacity=221,
               peak_disabled_demand=262, peak_additional_needed=41, violations=508, violations_per_day=101.6)
    if not days:
        row.update(dict.fromkeys(list(row)[4:]))
    return dict(row, **values)


LOT = dict(rank=1, lot_id=204, name="호남동 공영주차장", district="동구", distance_m=447, disabled_spaces=6,
           violations=11, unhandled=3, top_type="무표지주차", lat=35.1, lon=126.9)


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE)
class ResultsTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.events = [
            dict(EVENT, festival_id=11, name="먼저 끝난 축제", start_date="2026-10-07", end_date="2026-10-11"),
            dict(EVENT, festival_id=12, name="최근 끝난 축제", start_date="2026-12-01", end_date="2026-12-23"),
            dict(EVENT, festival_id=23, name="오늘 끝나는 축제", end_date="2026-12-24")]
        self.daily = [day("2026-10-08", 7, 4, 1, 2, {8: 1, 9: 2, 18: 3, 22: 1}),
                      day("2026-10-07", 3, 1, 1, 1, {18: 2, 23: 1})]
        self.replies = {"daily-summary": lambda: response(self.daily),
                        "phases": lambda: response([phase("전", 0), phase("중"), phase("후")]),
                        "violations/top": lambda: response([LOT])}
        mock = patch("requests.Session.request", side_effect=self.request)
        mock.start()
        self.addCleanup(mock.stop)

    def request(self, method, url, **kwargs):
        self.assertEqual(method, "GET")
        path = url.removeprefix(BASE)
        if path == "/api/festivals":
            return response(self.events)
        self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        fid, name = path.removeprefix("/api/admin/festivals/").split("/", 1)
        self.calls.append((int(fid), name, kwargs["params"]))
        reply = self.replies[name]()
        if isinstance(reply, Exception):
            raise reply
        return reply

    def names(self, fid):
        return [name for number, name, _ in self.calls if number == fid]

    def open(self, role="viewer", **results):
        app = AppTest.from_file("../app.py", default_timeout=15)
        current = session()
        current.user["role"] = role
        current.results.update(results)
        app.session_state[AUTH] = current
        app.run()
        link = next(e.proto for e in app.sidebar if e.type == "page_link" and e.proto.page == "api-results")
        self.assertFalse(link.disabled)
        app._page_hash = link.page_script_hash
        app.run()
        self.assertFalse(app.exception)
        return app

    def report(self):
        app = self.open()
        app.button(key="results-open-11").click().run()
        self.assertFalse(app.exception)
        return app

    def test_list(self):
        for role in ("admin", "officer", "viewer"):
            self.calls.clear()
            app = self.open(role)
            self.assertEqual([b.key for b in app.button if (b.key or "").startswith("results-open")],
                             ["results-open-12", "results-open-11"])
            self.assertIn('<div class="dashboard-page-title"><strong>운영 결과</strong></div>', html(app))
            self.assertNotIn("<span>ADM-06</span>", html(app))
            self.assertIn("10<small>건", html(app))
            self.assertIn("처리율 50%", html(app))
            self.assertIn("열람 표시는 이 브라우저 세션에만 저장됩니다", [c.value for c in app.caption])
            app.run()
            self.assertEqual(self.calls, [(fid, "daily-summary", {"radius": 500}) for fid in (12, 11)])

    def test_no_ended(self):
        self.events = self.events[2:]
        app = self.open()
        self.assertEqual([i.value for i in app.info], ["선택한 날짜 기준으로 종료된 축제가 없습니다."])
        self.assertFalse(self.calls)

    def test_zero_empty_failure_differ(self):
        for reply, label in ((lambda: response([day("2026-10-07", 0, 0, 0, 0)]), "기록 없음"),
                             (lambda: response([]), "집계 없음"),
                             (lambda: response({}, 500), "데이터 없음")):
            self.replies["daily-summary"] = reply
            app = self.open()
            self.assertIn(f"위반 의심 총계 · {label}", html(app))
            self.assertNotIn("처리율", html(app))
            self.assertEqual(any(b.key == "results-retry" for b in app.button), label == "데이터 없음")
            app.button(key="results-open-11").click().run()
            self.assertFalse(app.exception)
            self.assertIn(f'처리율</dt><dd>—</dd><dd class="res-rate">{label}', html(app))
        self.calls.clear()
        app = self.open()
        app.run()
        self.assertEqual(len(self.calls), 2)
        self.replies["daily-summary"] = lambda: response(self.daily)
        app.button(key="results-retry").click().run()
        self.assertEqual(len(self.calls), 4)
        self.assertIn("처리율 50%", html(app))
        self.assertFalse(app.error)

    def test_report(self):
        app = self.report()
        self.assertEqual(sorted(self.names(11)), ["daily-summary", "phases", "violations/top"])
        self.assertEqual(self.calls[-1][2], {"radius": 500, "phase": "중", "limit": 10})
        page = html(app)
        for text in ("위반 의심 총계</dt><dd>10<", "확인 완료</dt><dd>5<", "확인중</dt><dd>2<", "미처리</dt><dd>3<",
                     "처리율</dt><dd>50<", "호남동 공영주차장", "미처리 3건 · 무표지주차", "18시 최다", "· 41면"):
            self.assertIn(text, page)
        self.assertIn("그 외 시간대 2건", " ".join(c.value for c in app.caption))
        self.assertNotIn("검토용", " ".join(b.label for b in app.button))
        app.run()
        self.assertEqual(len(self.names(11)), 3)
        app.button(key="results-refresh").click().run()
        self.assertEqual(len(self.names(11)), 6)
        self.assertEqual(len(self.names(12)), 1)

    def test_chart_values(self):
        with patch("views.api_results.render_report_bars") as bars, \
                patch("views.api_results.render_report_stacked_days") as stacked:
            self.report()
        items = bars.call_args.args[0]
        self.assertEqual([label for label, _ in items], [str(h) for h in range(9, 23)])
        self.assertEqual({label: n for label, n in items if n}, {"9": 2, "18": 5, "22": 1})
        self.assertEqual(stacked.call_args.args[0], [("10.7", 3, 1, 1, 1), ("10.8", 7, 4, 1, 2)])

    def test_phase_table(self):
        rows = self.report().table[0].value
        self.assertEqual(rows["구분"].str[0].tolist(), ["전", "중", "후"])
        self.assertEqual(set(rows.iloc[0, 1:]), {"데이터 없음"})
        self.assertEqual(rows.iloc[1, 1:].tolist(), ["41.6%", "262면", "41면", "101.6건"])

    def test_invalid_block_is_isolated(self):
        self.replies["phases"] = lambda: response([phase("전"), phase("중")])
        app = self.report()
        self.assertEqual([e.value for e in app.error], ["전·중·후 비교 조회 실패 · 데이터 형식 오류입니다."])
        self.assertIn("호남동 공영주차장", html(app))
        self.assertNotIn("추가 필요 면수", html(app))

    def test_notes(self):
        rows = [phase("전"), phase("중", peak_additional_needed=0), phase("후")]
        hours = [0] * 24
        self.assertEqual(_notes(hours, rows, []), [("축제 중 최대 추가 필요 면수 · 0면", "1시간 평균 기준 최댓값")])
        self.assertEqual(_notes(None, "실패", "실패"), [])
        self.assertEqual(_notes(None, [phase("전"), phase("중", 0), phase("후")], []), [])
        hours[8], hours[10], hours[12] = 9, 4, 4
        self.assertIn("10시·12시", _notes(hours, "실패", [])[0][0])
        self.replies["violations/top"] = lambda: response([])
        app = self.report()
        self.assertNotIn("주차장 1위", html(app))
        self.assertEqual(html(app).count("<li><b>"), 2)

    def test_read_mark_is_session_only(self):
        app = self.report()
        app.button(key="results-back").click().run()
        self.assertEqual(html(app).count(">열람</span>"), 1)
        self.assertEqual(app.session_state[AUTH].results["read"], {11})
        self.assertNotIn(">열람</span>", html(self.open()))

    def test_server_text_is_escaped(self):
        self.events[0]["name"] = "<b>가을</b>"
        self.replies["violations/top"] = lambda: response([dict(LOT, name="<i>이름</i>", top_type="<u>유형</u>")])
        page = html(self.report())
        self.assertIn("&lt;i&gt;이름", page)
        for tag in ("<b>가을", "<i>이름", "<u>유형"):
            self.assertNotIn(tag, page)

    def test_errors(self):
        for reply, message in ((lambda: response({}, 404), "축제를 찾을 수 없습니다."),
                               (lambda: response({}, 403), "조회 권한이 없습니다."),
                               (lambda: response({}, 500), "서버 내부 오류"),
                               (lambda: requests.Timeout(), "초과")):
            self.replies = dict.fromkeys(self.replies, reply)
            app = self.report()
            self.assertEqual(len(app.error), 3)
            self.assertTrue(all(message in e.value for e in app.error))
            count = len(self.calls)
            app.run()
            self.assertEqual(len(self.calls), count)
            app.button(key="results-refresh").click().run()
            self.assertEqual(len(self.calls), count + 3)

    def test_unauthorized(self):
        for name, original in list(self.replies.items()):
            self.replies[name] = lambda: response({}, 401)
            app = self.open(day=date(2026, 12, 24), selected=11)
            self.assertNotIn(AUTH, app.session_state)
            self.assertEqual(len(app.text_input), 2)
            self.assertNotIn("결과 보고서", html(app))
            self.replies[name] = original

    def test_repository(self):
        repo = ApiRepository({AUTH: session()})
        repo.daily_summary(11, date(2026, 10, 7), date(2026, 10, 8))
        self.assertEqual(self.calls[-1][2], {"radius": 500, "from": "2026-10-07", "to": "2026-10-08"})
        count = len(self.calls)
        for code, call in ((400, lambda: repo.daily_summary(11, date(2026, 10, 8), date(2026, 10, 7))),
                           (422, lambda: repo.daily_summary(11, "2026-10-08")), (422, lambda: repo.phases(0)),
                           (422, lambda: repo.violation_top(11, "모두")),
                           (422, lambda: repo.violation_top(11, limit=0))):
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, code)
        self.assertEqual(len(self.calls), count)
        good = self.daily[0]
        three = [phase(name) for name in "전중후"]
        for name, call, payloads in (
                ("daily-summary", repo.daily_summary, (
                    {}, [good, good], [dict(good, hourly_counts=[0] * 23)], [dict(good, zone_counts={"1": "2"})],
                    [dict(good, total=None)], [dict(good, total=True)], [dict(good, day="2026-10-8")])),
                ("phases", repo.phases, (
                    three[:2], three + three[:1], [three[0]] * 3, [dict(three[0], days=None), *three[1:]],
                    [dict(three[0], violations_per_day="1"), *three[1:]])),
                ("violations/top", repo.violation_top, (
                    [dict(LOT, rank=2), dict(LOT, lot_id=1)], [LOT, LOT], [dict(LOT, violations=None)],
                    [dict(LOT, name=1)]))):
            for payload in payloads:
                self.replies[name] = lambda payload=payload: response(payload)
                with self.subTest(name=name, payload=payload), self.assertRaises(ApiError) as error:
                    call(11)
                self.assertEqual(error.exception.code, "invalid")

    def test_http_blocked(self):
        current = session()
        os.environ["API_BASE_URL"] = current.base = "http://api.invalid"
        repo = ApiRepository({AUTH: current})
        for call in (repo.daily_summary, repo.phases, repo.violation_top):
            with self.assertRaises(ApiError) as error:
                call(11)
            self.assertEqual(error.exception.code, "insecure")
        self.assertFalse(self.calls)


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class ConfidenceTests(test_detection.DetectionTests):
    """Reuses the ADM-04 drawer harness; inherited cases are removed by load_tests below."""

    def test_confidence_and_device(self):
        for values, expected in (
                (dict(detected_by="ai", confidence=87, device_id="CAM-0066"),
                 ("AI 신뢰도(참고) 87%", "장비 CAM-0066 · 영상 · 미제공")),
                (dict(detected_by="ai", confidence=0, device_id=None), ("AI 신뢰도(참고) 0%", "장비 정보 미제공")),
                (dict(detected_by="officer", confidence=None, device_id=None), ("해당 없음(담당자 등록)",))):
            self.detail.update(values)
            page = html(self.open())
            for text in expected:
                self.assertIn(text, page)
        del self.detail["confidence"], self.detail["device_id"]
        self.detail["detected_by"] = "ai"
        page = html(self.open())
        self.assertIn('AI 신뢰도 · 장비 정보</p><p class="adm04-information-value">미제공', page)
        self.assertIn("장비 정보 미제공", page)

    def test_confidence_validation(self):
        repo = ApiRepository({AUTH: session()})
        for values in (dict(confidence=101), dict(confidence=-1), dict(confidence=87.5), dict(confidence=True),
                       dict(confidence=None, device_id=66)):
            self.detail.update(values)
            with self.assertRaises(ApiError) as error:
                repo.violation_detail(73)
            self.assertEqual(error.exception.code, "invalid")


def load_tests(loader, tests, pattern):
    inherited = set(loader.getTestCaseNames(test_detection.DetectionTests))
    suite = loader.loadTestsFromTestCase(ResultsTests)
    suite.addTests(ConfidenceTests(name) for name in loader.getTestCaseNames(ConfidenceTests)
                   if name not in inherited)
    return suite
