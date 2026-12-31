"""Admin account management. Every HTTP response is simulated and every account is fake."""
import json
import os
import secrets
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import requests
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from streamlit.testing.v1 import AppTest

from data.api_client import ApiError
from data.api_repository import AUTH, ApiRepository
from test_api import AT, response
from test_detection import button
from test_field import BASE, session
from test_map import EVENT, html
from views.api_accounts import PASSWORD_RULE, SELF_LIMIT, TAB_KEY, TABS, UNCERTAIN, _submit_reset

USERS, ORGS, LOGS, ACTIVITIES = ("/api/admin/" + name for name in ("users", "orgs", "login-logs", "activity-logs"))


def user(number, login_id, role="officer", **values):
    return dict(dict(user_id=number, login_id=login_id, name=f"이름{number}", role=role, org_id=None, org_name=None,
                     email=f"mail{number}@example.invalid", phone=f"000-0000-000{number}", is_active=True,
                     locked=False, last_login_at="2026-12-24T09:00:00+00:00", created_at=None), **values)


def log(number, result, **values):
    return dict(dict(log_id=number, logged_at=AT, login_id="officer1", user_name=None, result=result,
                     ip="192.0.2.1"), **values)


def activity(action, **values):
    return dict(dict(at=AT, user_id=2, login_id="officer1", employee_no=None, action=action, target_type=None,
                     target_id=None, ip="192.0.2.1", detail=None), **values)


@patch.dict(os.environ, DATA_MODE="api", API_BASE_URL=BASE, KAKAO_MAP_JS_KEY="")
class AccountTests(unittest.TestCase):
    def setUp(self):
        self.users = [user(1, "example", "admin"), user(2, "officer1", org_id=7, org_name="테스트 기관"),
                      user(3, "viewer1", "viewer", is_active=False), user(4, "officer2", locked=True, name=None,
                                                                          last_login_at=None)]
        self.orgs = [dict(org_id=7, name="테스트 기관", district="남구", users=1),
                     dict(org_id=8, name="다른 기관", district=None, users=0)]
        self.logs = [log(i, result) for i, result in
                     enumerate(("ok", "wrong_password", "no_user", "locked", "inactive"), 1)]
        self.activities = [
            activity("로그인"), activity("로그인 실패", user_id=None, login_id="ghost", detail={"result": "no_user"}),
            activity("위반 목록 조회"), activity("위반 상세 조회", target_type="violation", target_id="31"),
            activity("증거 파일 열람", target_type="media", target_id="ai/20261224/a.jpg", employee_no="E-1"),
            activity("위반 처리: 계도", target_type="violation", target_id="31"),
            activity("권한 변경", user_id=1, login_id="example", target_type="user", target_id="3",
                     detail={"role": ["officer", "viewer"], "phone": "바뀜"}),
            activity("계정 삭제", user_id=None, login_id=None, target_type="user", target_id="99",
                     detail={"login_id": "gone", "role": "viewer"}),
            activity("계정 비활성화", target_type="user", target_id="98", detail={"is_active": [True, False]})]
        self.calls = []
        self.failure = {}
        self.secret = secrets.token_hex(12)
        request = patch("requests.Session.request", side_effect=self.request)
        request.start()
        self.addCleanup(request.stop)

    def request(self, method, url, **kwargs):
        path = url.removeprefix(BASE)
        self.calls.append((method, path, kwargs["json"] if method != "GET" else kwargs["params"]))
        self.assertFalse(kwargs["allow_redirects"])
        if path.startswith("/api/admin/"):
            self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        failure = self.failure.get((method, path))
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return response({"detail": "서버 내부 문구"}, failure)
        if method == "GET":
            return response({USERS: self.users, ORGS: self.orgs, LOGS: self.logs,
                             ACTIVITIES: self.activities,
                             "/api/festivals": [EVENT], "/api/admin/devices": []}[path])
        if path == USERS:
            self.users.append(user(9, kwargs["json"]["login_id"]))
            return response({"user_id": 9}, 201)
        if path == ORGS:
            self.orgs.append(dict(org_id=9, district=None, users=0) | kwargs["json"])
            return response({"org_id": 9}, 201)
        if method == "PATCH":
            row = next(row for row in self.users if path == f'{USERS}/{row["user_id"]}')
            row.update(kwargs["json"])
            if "org_id" in kwargs["json"]:
                row["org_name"] = next((o["name"] for o in self.orgs if o["org_id"] == row["org_id"]), None)
        else:
            self.assertEqual(method, "POST")
            self.assertTrue(path.endswith("/reset-password"))
        return response({"status": "ok"})

    def open(self, role="admin"):
        app = AppTest.from_file("../app.py", default_timeout=15)
        current = session()
        current.user.update(role=role, user_id=1)
        app.session_state[AUTH] = current
        app.run()
        # A direct link resolves to the page script whether or not the menu shows it.
        pages = next(m.navigation for m in app._last_run_msgs if m.HasField("navigation")).app_pages
        app.account_page = next(p.page_script_hash for p in pages if p.url_pathname == "api-accounts")
        app.home_page = next(p.page_script_hash for p in pages if p.is_default)
        self.calls.clear()
        app._page_hash = app.account_page
        app.run()
        self.assertFalse(app.exception)
        return app

    def tab(self, app, name):
        proto = next(m.delta.add_block.tab_container for m in reversed(app._last_run_msgs)
                     if m.delta.add_block.tab_container.id)
        event = WidgetStates()
        event.widgets.add(id=proto.id, string_value=name)
        app._run(widget_state=event)
        self.assertFalse(app.exception)
        return app

    def select(self, app, index):
        event = WidgetStates()
        event.widgets.add(id=app.dataframe[0].proto.id, string_value=json.dumps(
            {"selection": {"rows": [index], "columns": [], "cells": []}}))
        app._run(widget_state=event)
        self.assertFalse(app.exception)
        return app

    def click(self, app, label):
        button(app, label).click().run()
        self.assertFalse(app.exception)
        return app

    def clear_org(self, app):
        """Submit the form as a browser does. AppTest cannot send an option whose value is None."""
        chosen = [w for w in app.selectbox if w.label == "기관"][-1]
        button(app, "변경 저장").click()
        states = app._tree.get_widget_states()
        next(w for w in states.widgets if w.id == chosen.id).string_value = "선택 안 함"
        app._run(widget_state=states)
        self.assertFalse(app.exception)

    @staticmethod
    def field(app, label):
        return next(w for w in (*app.text_input, *app.selectbox) if w.label.startswith(label))

    def fill(self, app, **values):
        labels = dict(login_id="아이디 (", name="이름", email="이메일", phone="전화번호", role="권한", org="기관",
                      password="임시 비밀번호 (", confirm="임시 비밀번호 확인")
        for name, value in values.items():
            found = [w for w in (*app.text_input, *app.selectbox) if w.label.startswith(labels[name])]
            found[-1].set_value(value)  # The panel follows the list filters.

    def writes(self):
        return [call for call in self.calls if call[0] != "GET"]

    def gets(self):
        return [path for method, path, _ in self.calls if method == "GET"]

    @staticmethod
    def alerts(app):
        return " ".join(e.value for kind in ("error", "warning", "info", "success") for e in app.get(kind))

    def assert_no_password(self, app, *values):
        """Neither the browser messages nor anything left in the session may hold a password."""
        sent = b"".join(message.SerializeToString() for message in app._last_run_msgs)
        state = app.session_state._state._state
        held = "".join(map(repr, (state._new_session_state, state._old_state, state._new_widget_state.states,
                                  app.session_state[AUTH].accounts)))
        self.assertIn(TAB_KEY, held)  # The scan does reach the widget state.
        for value in values:
            self.assertNotIn(value.encode(), sent)
            self.assertNotIn(value, held)
        for widget in app.text_input:
            if widget.proto.type == widget.proto.PASSWORD:
                self.assertFalse(widget.value)

    # ---------- menu and roles ----------
    def test_menu_and_direct_access(self):
        for role in ("officer", "viewer"):
            app = self.open(role)
            self.assertFalse(self.calls)
            self.assertIn("관리자만 볼 수 있습니다.", self.alerts(app))
            self.assertNotIn("계정 관리", [e.proto.label for e in app.sidebar if e.type == "page_link"])
            self.assertFalse(app.dataframe)
        app = self.open()
        links = [e.proto.label for e in app.sidebar if e.type == "page_link"]
        self.assertEqual((len(links), links[-1]), (8, "계정 관리"))
        self.assertIn('<div class="dashboard-page-title"><strong>계정 관리</strong></div>', html(app))
        self.assertNotIn("<span>ADMIN</span>", html(app))
        self.assertNotIn("실시간 아님", html(app))
        self.assertEqual(self.gets(), [USERS, ORGS])
        app.run()
        self.assertEqual(len(self.calls), 2)  # Cached until a save or an explicit retry.
        self.click(app, "다시 조회")
        self.assertEqual(len(self.calls), 4)

    def test_other_page_inputs_survive_and_data_is_dropped(self):
        app = self.open()
        app._page_hash = app.home_page
        app.run()
        self.assertFalse(app.session_state[AUTH].accounts)
        app.radio(key="api_hour").set_value(19).run()
        app._page_hash = app.account_page
        app.run().run()
        app._page_hash = app.home_page
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio(key="api_hour").value, 19)
        self.assertFalse(app.warning)

    # ---------- repository ----------
    def test_repository_is_admin_only(self):
        current = session()
        repo = ApiRepository({AUTH: current})
        calls = (repo.users, repo.orgs, repo.login_logs, lambda: repo.update_user(2, {"name": "이름"}),
                 lambda: repo.create_user("officer9", self.secret, "이름"),
                 lambda: repo.reset_password(2, self.secret), lambda: repo.create_org("기관"))
        for role, code in (("officer", 403), ("viewer", 403), ("admin", "insecure")):
            current.user["role"] = role
            if role == "admin":  # Plain HTTP never carries the token or a password.
                os.environ["API_BASE_URL"] = current.base = "http://api.invalid"
                repo.client.__init__()
            for call in calls:
                with self.assertRaises(ApiError) as error:
                    call()
                self.assertEqual(error.exception.code, code)
        repo.logout()
        with self.assertRaises(ApiError) as error:
            repo.users()
        self.assertEqual(error.exception.code, 401)
        self.assertFalse(self.calls)

    def test_repository_validation(self):
        current = session()
        current.user["role"] = "admin"
        repo = ApiRepository({AUTH: current})
        good = ("officer9", self.secret, "이름")
        bad = [lambda v=v: repo.create_user(v, *good[1:]) for v in ("ab", "a" * 31, "한글아이디", "a b c", "abc\n", None)]
        bad += [lambda v=v: repo.create_user("officer9", v, "이름") for v in ("a" * 7, "a" * 201, None)]
        bad += [lambda v=v: repo.create_user("officer9", self.secret, v) for v in ("", " ", "a" * 51, None)]
        bad += [lambda v=v: repo.update_user(2, v) for v in (
            {"role": "root"}, {"role": None}, {"org_id": 0}, {"org_id": True}, {"is_active": 1}, {"is_active": None}, {"email": ""},
            {"name": None}, {"login_id": "x"})]
        bad += [lambda: repo.create_user(*good, role="root"), lambda: repo.update_user(0, {"name": "이름"}),
                lambda: repo.reset_password(2, "short"), lambda: repo.reset_password(True, self.secret),
                lambda: repo.create_org(" "), lambda: repo.create_org("a" * 101), lambda: repo.create_org("기관", ""),
                lambda: repo.login_logs(0), lambda: repo.login_logs(limit=0), lambda: repo.login_logs(limit=1001),
                lambda: repo.activity_logs(0), lambda: repo.activity_logs(days=0),
                lambda: repo.activity_logs(limit=1001)]
        for number, call in enumerate(bad):
            with self.subTest(number=number), self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code, 422)
            self.assertNotIn(self.secret, str(error.exception))
        self.assertFalse(repo.update_user(2, {}))
        self.assertFalse(self.calls)
        self.assertEqual(repo.create_user(*good), 9)
        self.assertEqual(self.calls.pop(), ("POST", USERS, dict(login_id="officer9", temp_password=self.secret,
                                                             name="이름", role="officer")))
        row, org, entry = user(1, "example"), self.orgs[0], self.logs[0]
        for name, call, rows in (
                ("users", repo.users, ([row, row], [dict(row, role="root")], [dict(row, locked=None)],
                                       [dict(row, last_login_at="어제")], [dict(row, user_id="1")], {})),
                ("orgs", repo.orgs, ([org, org], [dict(org, users=None)], [dict(org, name=None)])),
                ("logs", repo.login_logs, ([entry, entry], [dict(entry, result="other")],
                                           [dict(entry, logged_at=None)], [dict(entry, ip=1)])),
                ("activities", repo.activity_logs, ([activity(None)], [activity("로그인", at="어제")],
                                                    [activity("로그인", detail="x")], {}))):
            for payload in rows:
                setattr(self, name, payload)
                with self.subTest(name=name, payload=payload), self.assertRaises(ApiError) as error:
                    call()
                self.assertEqual(error.exception.code, "invalid")

    # ---------- accounts ----------
    def test_list_filters_and_private_fields(self):
        self.users[1]["name"] = "<b>이름</b>"
        app = self.open()
        table = app.dataframe[0].value
        self.assertEqual(list(table.columns), ["아이디", "이름", "권한", "기관", "상태", "마지막 로그인"])
        self.assertEqual(list(table["상태"]), ["사용 중", "사용 중", "비활성", "잠김"])
        self.assertEqual(table["마지막 로그인"][0], "2026-12-24 18:00 KST")
        sent = b"".join(message.SerializeToString() for message in app._last_run_msgs)
        for row in self.users:
            self.assertNotIn(row["email"].encode(), sent)
            self.assertNotIn(row["phone"].encode(), sent)
        for key, value, expected in (("accounts-role", "viewer", ["viewer1"]), ("accounts-role", "전체", None),
                                     ("accounts-status", "잠김", ["officer2"]), ("accounts-status", "전체", None)):
            app.selectbox(key=key).set_value(value).run()
            if expected:
                self.assertEqual(list(app.dataframe[0].value["아이디"]), expected)
        app.text_input(key="accounts-search").set_value("OFFICER").run()
        self.assertEqual(list(app.dataframe[0].value["아이디"]), ["officer1", "officer2"])
        self.select(app, 0)  # The index refers to the filtered rows.
        self.assertIn("mail2@example.invalid", html(app))
        self.assertIn("000-0000-0002", html(app))
        self.assertIn("&lt;b&gt;이름&lt;/b&gt;", html(app))
        self.assertNotIn("mail1@example.invalid", html(app))
        self.assertEqual(len(self.calls), 2)

    def test_update_sends_only_changes(self):
        app = self.select(self.open(), 1)
        self.calls.clear()
        self.click(app, "변경 저장")
        self.assertIn("바뀐 항목이 없습니다.", self.alerts(app))
        self.fill(app, name=" ", phone="")
        self.click(app, "변경 저장")
        self.assertIn("이름은 비울 수 없습니다.", self.alerts(app))
        self.assertFalse(self.calls)
        self.fill(app, name="새 이름", phone="000-0000-0002", org=8)
        self.click(app, "변경 저장")
        self.assertEqual(self.writes(), [("PATCH", USERS + "/2", {"name": "새 이름", "org_id": 8})])
        self.assertEqual(self.gets(), [USERS, ORGS])
        self.assertIn("변경 내용을 저장했습니다.", self.alerts(app))
        self.assertIn("새 이름", html(app))

    def test_clearing_needs_confirmation(self):
        both = "officer1 계정의 이메일, 전화번호를 지웁니다."
        role = "officer1 계정의 권한을 담당 공무원에서 조회 전용(으)로 바꿉니다. officer1 계정의 전화번호를 지웁니다."
        for values, message, body, lists in (
                (dict(email=""), "officer1 계정의 이메일을 지웁니다.", {"email": None}, [USERS]),
                (dict(org=None), "officer1 계정의 소속 기관을 지웁니다.", {"org_id": None}, [USERS, ORGS]),
                (dict(email=" ", phone=""), both, {"email": None, "phone": None}, [USERS]),
                (dict(role="viewer", phone=""), role, {"role": "viewer", "phone": None}, [USERS]),
                (dict(name="새 이름", phone=""), "함께 수정한 다른 항목도 저장됩니다.",
                 {"name": "새 이름", "phone": None}, [USERS])):
            with self.subTest(body=body):
                self.users[1] = user(2, "officer1", org_id=7, org_name="테스트 기관")
                app = self.select(self.open(), 1)
                self.calls.clear()
                if "org" in values:
                    self.clear_org(app)
                else:
                    self.fill(app, **values)
                    self.click(app, "변경 저장")
                self.assertIn(message, " ".join(w.value for w in app.warning).replace("\\", ""))
                self.assertFalse(self.calls)
                self.click(app, "취소")
                self.assertFalse(self.calls)
                self.click(app, "변경 저장")
                self.click(app, "확인하고 저장")
                self.assertEqual(self.writes(), [("PATCH", USERS + "/2", body)])
                self.assertEqual(self.gets(), lists)
                self.assertIn("변경 내용을 저장했습니다.", self.alerts(app))
                if "org_id" in body:
                    self.assertIn("<span>기관</span><b>기관 없음</b>", html(app))
                if "email" in body:
                    self.assertIn("<span>이메일</span><b>미등록</b>", html(app))
        # A missing name does not block other fields.
        self.users[1] = user(2, "officer1", name=None)
        app = self.select(self.open(), 1)
        self.fill(app, phone="000-0000-0009")
        self.click(app, "변경 저장")
        self.assertEqual(self.writes(), [("PATCH", USERS + "/2", {"phone": "000-0000-0009"})])
        # An uncertain result is reported and never sent again.
        self.users[1] = user(2, "officer1")
        self.failure["PATCH", USERS + "/2"] = requests.Timeout()
        app = self.select(self.open(), 1)
        self.calls.clear()
        self.fill(app, email="")
        self.click(app, "변경 저장")
        self.click(app, "확인하고 저장")
        app.run().run()
        self.assertIn(UNCERTAIN, self.alerts(app))
        self.assertEqual(self.calls, [("PATCH", USERS + "/2", {"email": None})])

    def test_role_and_active_need_confirmation(self):
        app = self.select(self.open(), 1)
        self.calls.clear()
        self.fill(app, role="viewer")
        self.click(app, "변경 저장")
        self.assertIn("officer1 계정의 권한을", self.alerts(app))
        self.click(app, "취소")
        self.assertFalse(self.calls)
        self.click(app, "변경 저장")  # The unsaved choice is still in the form.
        self.click(app, "확인하고 저장")
        self.assertEqual(self.writes(), [("PATCH", USERS + "/2", {"role": "viewer"})])
        self.calls.clear()
        self.click(app, "계정 비활성화")
        self.assertIn("officer1 계정을 비활성화합니다. 이 사용자는 로그인할 수 없게 됩니다.", self.alerts(app))
        self.assertFalse(self.calls)
        self.click(app, "확인하고 저장")
        self.assertEqual(self.writes(), [("PATCH", USERS + "/2", {"is_active": False})])
        self.click(app, "다시 사용")
        self.assertEqual(self.writes()[-1], ("PATCH", USERS + "/2", {"is_active": True}))

    def test_own_account(self):
        app = self.select(self.open(), 0)
        self.assertTrue(button(app, "계정 비활성화").disabled)
        self.assertTrue([w for w in app.selectbox if w.label == "권한"][-1].disabled)
        self.assertIn(SELF_LIMIT, [c.value for c in app.caption])
        self.failure["PATCH", USERS + "/1"] = 400
        self.fill(app, name="새 이름")
        self.click(app, "변경 저장")
        self.assertIn(SELF_LIMIT, self.alerts(app))
        self.assertEqual(len(self.writes()), 1)
        self.assertNotIn("서버 내부 문구", self.alerts(app))

    def test_write_failures_never_repeat(self):
        path = USERS + "/2"
        for failure, message in ((403, "관리자만 처리할 수 있습니다."), (404, "없는 사용자입니다."),
                                 (422, "입력 형식을 확인해 주세요."), (500, UNCERTAIN), (503, UNCERTAIN),
                                 (requests.Timeout(), UNCERTAIN), (requests.ConnectionError(), UNCERTAIN)):
            with self.subTest(failure=failure):
                app = self.select(self.open(), 1)
                self.failure["PATCH", path] = failure
                self.calls.clear()
                self.fill(app, name="새 이름")
                self.click(app, "변경 저장")
                app.run().run()
                self.assertIn(message, self.alerts(app))
                self.assertNotIn("저장했습니다", self.alerts(app))
                self.assertEqual(self.calls, [("PATCH", path, {"name": "새 이름"})])
                if message == UNCERTAIN:
                    self.click(app, "목록 다시 조회")
                    self.assertEqual(self.gets(), [USERS, ORGS])
                    self.assertEqual(len(self.writes()), 1)

    def test_unauthorized_returns_to_login(self):
        self.failure["GET", USERS] = 401
        self.assertEqual([b.label for b in self.open().button], ["로그인"])
        self.failure = {("PATCH", USERS + "/2"): 401}
        app = self.select(self.open(), 1)
        self.fill(app, name="새 이름")
        self.click(app, "변경 저장")
        self.assertNotIn(AUTH, app.session_state)
        self.assertEqual([b.label for b in app.button], ["로그인"])
        self.assertEqual(len(self.writes()), 1)

    # ---------- passwords ----------
    def test_reset_password(self):
        path = USERS + "/4/reset-password"
        for failure, message in ((None, "비밀번호를 초기화했습니다."), (404, "없는 사용자입니다."),
                                 (requests.Timeout(self.secret), UNCERTAIN)):
            with self.subTest(failure=failure):
                app = self.select(self.open(), 3)
                self.failure["POST", path] = failure
                self.calls.clear()
                self.click(app, "비밀번호 초기화")
                self.assertIn("officer2 계정의 비밀번호를 초기화합니다", self.alerts(app))
                for password, confirm in (("short", "short"), (self.secret, self.secret + "x")):
                    self.fill(app, password=password, confirm=confirm)
                    self.click(app, "비밀번호 초기화 확인")
                    self.assertIn(PASSWORD_RULE, self.alerts(app))
                    self.assert_no_password(app, self.secret)
                self.assertFalse(self.calls)
                self.fill(app, password=self.secret, confirm=self.secret)
                self.click(app, "비밀번호 초기화 확인")
                self.assertIn(message, self.alerts(app))
                self.assert_no_password(app, self.secret)
                app.run()
                self.assertEqual(self.writes(), [("POST", path, {"temp_password": self.secret})])

    def test_duplicate_click_is_ignored(self):
        key = "account-4-3"
        current = session()
        state = {AUTH: current}
        current.accounts.update(revision=3, confirm=("reset", None))
        with patch("views.api_accounts.st.session_state", state):
            for _ in range(2):
                state.update({f"{key}-password": self.secret, f"{key}-confirm": self.secret})
                _submit_reset(3, key, self.users[3])
                self.assertEqual(set(state), {AUTH})  # Dropped even when the click is ignored.
                action = current.accounts.pop("action", None)
                self.assertEqual(action is not None, _ == 0)
        self.assertEqual(current.accounts["revision"], 4)

    def test_button_is_disabled_while_sending(self):
        app = self.select(self.open(), 1)
        self.fill(app, name="새 이름")
        seen = []
        original = self.request

        def spy(method, url, **kwargs):
            if method == "PATCH":
                seen.append(True)
                self.assertNotIn("action", app.session_state[AUTH].accounts)
            return original(method, url, **kwargs)

        with patch("requests.Session.request", side_effect=spy), \
                patch("views.api_accounts.st.button", wraps=__import__("streamlit").button) as drawn:
            self.click(app, "변경 저장")
        self.assertEqual(seen, [True])
        busy = [c for c in drawn.call_args_list if c.args[0] == "처리 중…"]
        self.assertEqual(len(busy), 1)
        self.assertTrue(busy[0].kwargs["disabled"])

    # ---------- create ----------
    def test_create(self):
        app = self.tab(self.open(), "계정 만들기")
        self.assertEqual(self.field(app, "권한").value, "officer")
        self.assertIsNone(self.field(app, "기관").value)
        self.calls.clear()
        good = dict(login_id="officer9", name="새 사용자", password=self.secret, confirm=self.secret)
        for values, message in ((dict(login_id="한글"), "3~30자"), (dict(name=" "), "이름을 입력"),
                                (dict(password="short", confirm="short"), PASSWORD_RULE),
                                (dict(confirm=self.secret + "x"), PASSWORD_RULE)):
            self.fill(app, **(good | values))
            self.click(app, "계정 만들기")
            self.assertIn(message, self.alerts(app))
            self.assert_no_password(app, self.secret)
        self.assertFalse(self.calls)
        self.fill(app, email="new@example.invalid", org=7, **good)
        self.failure["POST", USERS] = 409
        self.click(app, "계정 만들기")
        self.assertIn("이미 있는 아이디입니다", self.alerts(app))
        self.assert_no_password(app, self.secret)
        self.assertEqual([self.field(app, label).value for label in ("아이디", "이름", "이메일", "기관")],
                         ["officer9", "새 사용자", "new@example.invalid", 7])
        self.failure["POST", USERS] = requests.Timeout(self.secret)
        self.fill(app, password=self.secret, confirm=self.secret)
        self.click(app, "계정 만들기")
        app.run()
        self.assertIn(UNCERTAIN, self.alerts(app))
        self.assert_no_password(app, self.secret)
        self.assertEqual(len(self.writes()), 2)
        self.failure.clear()
        self.fill(app, password=self.secret, confirm=self.secret)
        self.click(app, "계정 만들기")
        self.assertIn("계정을 만들었습니다. 첫 로그인 때 비밀번호를 바꾸게 됩니다.", self.alerts(app))
        self.assertEqual(self.writes()[-1], ("POST", USERS, dict(
            login_id="officer9", temp_password=self.secret, name="새 사용자", role="officer", org_id=7,
            email="new@example.invalid")))
        self.assert_no_password(app, self.secret)
        self.assertFalse(self.field(app, "아이디").value)
        self.calls.clear()
        self.tab(app, "계정")
        self.assertIn(USERS, self.gets())
        self.assertIn("officer9", list(app.dataframe[0].value["아이디"]))

    def test_uncertain_create_opens_the_list(self):
        app = self.tab(self.open(), "계정 만들기")
        self.failure["POST", USERS] = 503
        self.fill(app, login_id="officer9", name="새 사용자", password=self.secret, confirm=self.secret)
        self.click(app, "계정 만들기")
        self.calls.clear()
        self.click(app, "목록 다시 조회")
        self.assertEqual(app.session_state[TAB_KEY], TABS[0])
        self.assertEqual(self.gets(), [USERS, ORGS])
        self.assertTrue(app.dataframe)

    # ---------- organizations and login history ----------
    def test_orgs(self):
        app = self.tab(self.open(), "기관")
        self.assertEqual(list(app.dataframe[0].value.columns), ["기관명", "구", "소속 인원"])
        self.calls.clear()
        self.click(app, "기관 추가")
        self.assertIn("기관명을 입력해 주세요.", self.alerts(app))
        self.assertFalse(self.calls)
        self.field(app, "기관명").set_value("새 기관")
        self.field(app, "구").set_value("북구")
        self.click(app, "기관 추가")
        self.assertEqual(self.calls, [("POST", ORGS, {"name": "새 기관", "district": "북구"}), ("GET", ORGS, None)])
        self.assertIn("기관을 추가했습니다.", self.alerts(app))
        self.assertIn("새 기관", list(app.dataframe[0].value["기관명"]))

    def test_login_logs(self):
        app = self.open()
        self.calls.clear()
        self.tab(app, "로그인 기록")
        self.assertEqual(self.calls, [("GET", LOGS, {"limit": 100})])
        table = app.dataframe[0].value
        self.assertEqual(list(table["결과"]), ["성공", "⚠ 비밀번호 틀림", "⚠ 없는 아이디", "⚠ 잠김", "⚠ 비활성"])
        self.assertIn("#fdebed", app.dataframe[0].proto.arrow_data.styler.styles
                      if hasattr(app.dataframe[0].proto, "arrow_data") else app.dataframe[0].proto.styler.styles)
        app.selectbox(key="accounts-log-user").set_value(2).run()
        app.selectbox(key="accounts-log-limit").set_value(50).run()
        self.assertEqual(self.calls[1:], [("GET", LOGS, {"limit": 100, "userId": 2}),
                                          ("GET", LOGS, {"limit": 50, "userId": 2})])
        app.run()
        self.assertEqual(len(self.calls), 3)
        self.failure["GET", LOGS] = 500
        self.click(app, "다시 조회")
        self.assertIn("로그인 기록 조회 실패", self.alerts(app))
        app.run()
        self.assertEqual(len(self.calls), 4)

    def test_activity_logs(self):
        app = self.open()
        self.calls.clear()
        self.tab(app, "활동 기록")
        (method, path, params), = self.calls
        self.assertEqual((method, path, params["limit"], set(params)), ("GET", ACTIVITIES, 200, {"from", "limit"}))
        since = datetime.now(timezone.utc) - datetime.fromisoformat(params["from"])
        self.assertAlmostEqual(since.total_seconds(), 7 * 86400, delta=60)
        table = app.dataframe[0].value
        self.assertEqual(list(table.columns), ["시각 (KST)", "아이디", "사번", "종류", "활동", "대상", "내용"])
        self.assertEqual(list(table["종류"]), ["로그인", "로그인", "조회", "조회", "조회", "위반 처리", *["계정 변경"] * 3])
        self.assertEqual(list(table["대상"]), ["-", "-", "-", "위반 #31", "증거 파일 a.jpg", "위반 #31", "계정 viewer1",
                                             "계정 gone", "계정 #98"])
        self.assertEqual(list(table["내용"]), ["-", "없는 아이디", *["-"] * 4,
                                             "권한 담당 공무원 → 조회 전용 · 전화번호 바뀜",
                                             "권한 조회 전용 · 아이디 gone", "-"])
        self.assertEqual(table["아이디"][7], "알 수 없음")
        # The address is the dashboard server, not the user's PC, so it must not be shown.
        self.assertNotIn(b"192.0.2.1", b"".join(m.SerializeToString() for m in app._last_run_msgs))
        app.selectbox(key="accounts-activity-kind").set_value("조회").run()
        self.assertEqual(len(app.dataframe[0].value), 3)
        self.assertEqual(len(self.calls), 1)  # The kind filter works on the rows already loaded.
        app.selectbox(key="accounts-activity-user").set_value(2).run()
        app.selectbox(key="accounts-activity-days").set_value(30).run()
        self.assertEqual([call[2].get("userId") for call in self.calls], [None, 2, 2])
        self.failure["GET", ACTIVITIES] = 500
        self.click(app, "다시 조회")
        self.assertIn("활동 기록 조회 실패", self.alerts(app))
        self.failure.clear()
        self.activities = []
        self.click(app, "다시 조회")
        self.assertIn("활동 기록이 없습니다", self.alerts(app))


if __name__ == "__main__":
    unittest.main()
