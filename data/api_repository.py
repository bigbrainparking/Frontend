"""API-only contract. Never synthesize unavailable ADM records."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from math import isfinite
from re import ASCII, fullmatch
from secrets import token_hex
from time import monotonic
from zoneinfo import ZoneInfo
from urllib.parse import quote

from data.api_client import ApiClient, ApiError

SEOUL = ZoneInfo("Asia/Seoul")
DEMO_AT = datetime(2026, 12, 24, 18, tzinfo=SEOUL)
DEMO_ID = 23
RADIUS = 500
AUTH = "_api_auth"
VIOLATION_STAGES = {
    "미처리": "미확인", "확인중": "확인중", "정상이용": "완료",
    "계도": "완료", "과태료부과": "완료", "오탐": "완료",
}

DISTRICTS = ("동구", "서구", "남구", "북구", "광산구")
ROLES = ("admin", "officer", "viewer")
LOGIN_RESULTS = ("ok", "wrong_password", "no_user", "locked", "inactive")


def require(condition):
    if not condition:
        raise ApiError("invalid")


def fields(row, kind, names, *, nullable=False):
    require(isinstance(row, dict))
    for key in names.split():
        require(key in row)
        value = row[key]
        if nullable and value is None:
            continue
        require(type(value) is kind)


def timestamp(value):
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ApiError("invalid") from None
    require(parsed.tzinfo is not None)
    return parsed.astimezone(SEOUL)


def media_path(value, kind):
    """Encode a server-provided evidence path, rejecting anything but a plain relative file."""
    suffixes = {"image": (".jpg", ".jpeg", ".png"), "video": (".mp4",)}
    require(kind in suffixes and isinstance(value, str) and value.isprintable())
    require(not any(mark in value for mark in ("\\", "://", "?", "#")))
    require(not any(part in ("", ".", "..") for part in value.split("/")))
    require(value.lower().endswith(suffixes[kind]))
    return "/api/admin/media/" + quote(value, safe="/")


def iso_day(value):
    try:
        require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value)
    except ValueError:
        raise ApiError("invalid") from None


def date_range(start, end):
    """Query parameters for an inclusive range; rejects bad input before any request."""
    if type(start) is not date or type(end) is not date:
        raise ApiError(422)
    if start > end:
        raise ApiError(400)
    return {"from": start.isoformat(), "to": end.isoformat()}


def every_day(rows, start, end):
    """The response must hold each day of the range exactly once."""
    expected = {(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)}
    require(len(rows) == len(expected) and {row["day"] for row in rows} == expected)


def number(value):
    return type(value) in (float, int) and isfinite(value)


def validate_user(user):
    fields(user, int, "user_id")
    fields(user, str, "login_id role")
    require(user["role"] in ROLES)
    for key, kind in (("org_id", int), ("name", str), ("org_name", str)):
        require(user.get(key) is None or type(user[key]) is kind)


def valid_login_id(value):
    return isinstance(value, str) and fullmatch(r"[A-Za-z0-9_.-]{3,30}", value, ASCII) is not None


def valid_password(value):
    return isinstance(value, str) and 8 <= len(value) <= 200


def check_account(values):
    """Reject bad account fields before any request. None clears email, phone or org_id."""
    limits = {"name": 50, "email": 200, "phone": 50}
    for key, value in values.items():
        if value is None and key in ("email", "phone", "org_id"):
            valid = True
        elif key in limits:
            valid = isinstance(value, str) and bool(value.strip()) and len(value) <= limits[key]
        elif key == "role":
            valid = value in ROLES
        elif key == "org_id":
            valid = type(value) is int and value > 0
        else:
            valid = key == "is_active" and type(value) is bool
        if not valid:
            raise ApiError(422)


@dataclass(repr=False)
class Review:
    violation_id: int
    key: str = field(default_factory=lambda: token_hex(12))
    opening: bool = True
    detail: dict | None = None
    logs: list | None = None
    action: str | None = None
    revision: int = 0
    memo_version: int = 0
    notice: str = ""
    # kind -> (source path, received bytes or error message). Dies with this review.
    media: dict[str, tuple[str, bytes | str]] = field(default_factory=dict)


@dataclass
class Session:
    base: str
    token: str = field(repr=False)
    expires: float
    user: dict
    info: dict | None = None
    field_map: tuple[int, datetime, dict] | None = field(default=None, repr=False)
    review: Review | None = field(default=None, repr=False)
    shortage: tuple[int, int, dict | str] | None = field(default=None, repr=False)
    equipment: dict = field(default_factory=dict, repr=False)
    preparation: dict = field(default_factory=dict, repr=False)
    results: dict = field(default_factory=dict, repr=False)
    statistics: dict = field(default_factory=dict, repr=False)
    notices: dict = field(default_factory=dict, repr=False)
    accounts: dict = field(default_factory=dict, repr=False)
    home: dict = field(default_factory=dict, repr=False)


class ApiRepository:
    def __init__(self, state):
        self.client = ApiClient()
        self.state = state

    def logout(self):
        self.state.pop(AUTH, None)

    @property
    def session(self) -> Session | None:
        current = self.state.get(AUTH)
        if current and (current.base != self.client.base or monotonic() >= current.expires):
            self.logout()
            return None
        return current

    def login(self, login_id, password):
        self.logout()
        started = monotonic()
        result = self.client.request("/api/auth/login", body={"login_id": login_id, "password": password})
        fields(result, str, "access_token token_type")
        fields(result, int, "expires_in")
        token = result["access_token"]
        require(token and token.isascii() and token.isprintable() and " " not in token)
        require(result["token_type"] == "bearer" and 0 < result["expires_in"] <= 2**53)
        user = result.get("user")
        validate_user(user)
        fields(user, bool, "must_change_password")
        self.state[AUTH] = Session(self.client.base, token, started + result["expires_in"], user)
        return user

    def _protected(self, path, *, send=None, **kwargs):
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["must_change_password"] and not path.startswith("/api/auth/"):
            raise ApiError(403)
        try:
            result = (send or self.client.request)(path, token=current.token, **kwargs)
        except ApiError as error:
            if error.code == 401:
                self.logout()
            raise
        if self.session is None:
            raise ApiError(401)
        return result

    def me(self):
        user = self._protected("/api/auth/me")
        validate_user(user)
        return user  # CurrentUser omits the login-only password flag.

    def change_password(self, old, new):
        if not 1 <= len(old) <= 200 or not 8 <= len(new) <= 200:
            raise ApiError(400)
        result = self._protected("/api/auth/password", body={"old_password": old, "new_password": new})
        require(isinstance(result, dict) and result.get("status") == "ok")
        self.state[AUTH].user["must_change_password"] = False

    def health(self):
        result = self.client.request("/health/db")
        fields(result, str, "status")
        return result

    def data_info(self):
        info = self.client.request("/api/data-info")
        fields(info, int, "occupancy_rows violations_total violations_ai violations_officer "
                          "festivals parking_lots disabled_spaces")
        fields(info, str, "server_time")
        fields(info, str, "occupancy_from occupancy_to real_occupancy_last ai_violation_last", nullable=True)
        for key in ("server_time", "real_occupancy_last", "ai_violation_last"):
            timestamp(info[key])
        start, end = timestamp(info["occupancy_from"]), timestamp(info["occupancy_to"])
        require(not start or not end or start <= end)
        return info

    def festivals(self, today: date = DEMO_AT.date()):
        rows = self.client.request("/api/festivals", params={"today": today.isoformat()})
        require(isinstance(rows, list))
        for row in rows:
            fields(row, int, "festival_id d_day lots_1km disabled_spaces_1km")
            fields(row, str, "name status start_date end_date")
            fields(row, str, "venue district", nullable=True)
            fields(row, bool, "has_data")
            for key in ("lat", "lon"):
                require(key in row and (row[key] is None or number(row[key])))
            try:
                require(date.fromisoformat(row["start_date"]) <= date.fromisoformat(row["end_date"]))
            except ValueError:
                raise ApiError("invalid") from None
            require(row.get("short_name") is None or isinstance(row["short_name"], str))
            row["short_name"] = row.get("short_name") or row["name"]
        require(len({row["festival_id"] for row in rows}) == len(rows))
        return rows

    @staticmethod
    def _params(festival_id, at, radius):
        if (type(festival_id) is not int or type(radius) is not int or not 1 <= radius <= 2000
                or not isinstance(at, datetime) or at.tzinfo is None):
            raise ApiError(422)
        return {"at": at.astimezone(SEOUL).isoformat(), "radius": radius}

    @staticmethod
    def _check_lot(row, time_key):
        fields(row, int, "lot_id")
        fields(row, str, f"name category {time_key}", nullable=True)
        fields(row, int, "distance_m disabled_spaces", nullable=True)
        fields(row, bool, "disabled_estimated", nullable=True)
        timestamp(row[time_key])
        for key in ("lat", "lon"):
            require(key in row and (row[key] is None or number(row[key])))

    def festival_zones(self, festival_id=DEMO_ID, at=DEMO_AT, radius=RADIUS):
        params = self._params(festival_id, at, radius)
        if festival_id < 1:
            raise ApiError(422)
        rows = self._protected(f"/api/admin/festivals/{festival_id}/zones", params=params)
        require(isinstance(rows, list))
        seen = set()
        for row in rows:
            self._check_lot(row, "observed_at")
            fields(row, int, "violations_today unconfirmed in_progress priority devices devices_issue")
            fields(row, bool, "recent_30min")
            fields(row, str, "status")
            fields(row, str, "district", nullable=True)
            fields(row, int, "disabled_occupied disabled_free disabled_demand additional_needed", nullable=True)
            require(row["status"] in ("부족", "혼잡", "여유", "정보없음"))
            require(row["lot_id"] not in seen)
            seen.add(row["lot_id"])
        return rows

    @staticmethod
    def _device_check(row):
        fields(row, str, "device_id")
        require(1 <= len(row["device_id"]) <= 50)
        fields(row, str, "device_type installed_on memo lot_name district status last_received_at", nullable=True)
        fields(row, int, "lot_id distance_m", nullable=True)
        fields(row, bool, "is_real")
        require(row["status"] in ("ok", "warn", "unk", None))
        timestamp(row["last_received_at"])
        if row["installed_on"] is not None:
            try:
                require(date.fromisoformat(row["installed_on"]).isoformat() == row["installed_on"])
            except ValueError:
                raise ApiError("invalid") from None
        fields(row, list, "hourly_statuses", nullable=True)
        if row["hourly_statuses"] is not None:
            require(all(value in ("ok", "warn", "unk", None) for value in row["hourly_statuses"]))
        for key in ("lat", "lon"):
            require(key in row and (row[key] is None or number(row[key])))

    @staticmethod
    def _check_item(row):
        fields(row, int, "item_no")
        require(1 <= row["item_no"] <= 6)
        fields(row, bool, "checked")
        fields(row, int, "checked_by", nullable=True)
        fields(row, str, "checked_at", nullable=True)
        timestamp(row["checked_at"])

    def checklist(self, festival_id):
        self._params(festival_id, DEMO_AT, RADIUS)
        if festival_id < 1:
            raise ApiError(422)
        rows = self._protected(f"/api/admin/festivals/{festival_id}/checklist")
        require(isinstance(rows, list) and len(rows) == 6)
        for row in rows:
            self._check_item(row)
            fields(row, str, "label")
            fields(row, str, "checked_by_name", nullable=True)
        require({row["item_no"] for row in rows} == set(range(1, 7)))
        return rows

    def set_checklist(self, festival_id, item_no, checked):
        self._params(festival_id, DEMO_AT, RADIUS)
        if festival_id < 1 or type(item_no) is not int or not 1 <= item_no <= 6 or type(checked) is not bool:
            raise ApiError(422)
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["role"] not in ("admin", "officer"):
            raise ApiError(403)
        result = self._protected(f"/api/admin/festivals/{festival_id}/checklist/{item_no}",
                                 method="PUT", body={"checked": checked})
        self._check_item(result)
        require(result["item_no"] == item_no and result["checked"] == checked)
        return result

    def past_counts(self, festival_id, radius=RADIUS):
        self._params(festival_id, DEMO_AT, radius)
        if festival_id < 1:
            raise ApiError(422)
        rows = self._protected(f"/api/admin/festivals/{festival_id}/past-counts", params={"radius": radius})
        require(isinstance(rows, list))
        for row in rows:
            fields(row, int, "lot_id past_count")
            fields(row, str, "name past_start past_end", nullable=True)
            fields(row, int, "distance_m disabled_spaces", nullable=True)
            fields(row, bool, "is_dummy")
            for key in ("past_start", "past_end"):
                if row[key] is not None:
                    try:
                        require(date.fromisoformat(row[key]).isoformat() == row[key])
                    except ValueError:
                        raise ApiError("invalid") from None
        require(len({row["lot_id"] for row in rows}) == len(rows))
        return rows

    def devices(self, festival_id=None, at=DEMO_AT, radius=RADIUS):
        params = self._params(1 if festival_id is None else festival_id, at, radius)
        if festival_id is not None:
            if festival_id < 1:
                raise ApiError(422)
            params["festivalId"] = festival_id
        rows = self._protected("/api/admin/devices", params=params)
        require(isinstance(rows, list))
        for row in rows:
            self._device_check(row)
        require(len({row["device_id"] for row in rows}) == len(rows))
        return rows

    def device(self, device_id, at=DEMO_AT):
        if not isinstance(device_id, str) or not 1 <= len(device_id) <= 50:
            raise ApiError(422)
        params = {"at": self._params(1, at, RADIUS)["at"]}
        row = self._protected("/api/admin/devices/" + quote(device_id, safe=""), params=params)
        self._device_check(row)
        require(row["device_id"] == device_id)
        return row

    def festival_shortage(self, festival_id=DEMO_ID, radius=RADIUS):
        if type(festival_id) is not int or festival_id < 1 or type(radius) is not int or not 1 <= radius <= 2000:
            raise ApiError(422)
        result = self._protected(f"/api/admin/festivals/{festival_id}/shortage", params={"radius": radius})
        fields(result, list, "total_by_day lots")
        for row in result["total_by_day"]:
            fields(row, str, "day")
            fields(row, int, "peak_hour lots capacity peak_demand additional_needed")
            try:
                require(date.fromisoformat(row["day"]).isoformat() == row["day"])
            except ValueError:
                raise ApiError("invalid") from None
            require(0 <= row["peak_hour"] <= 23)
        for row in result["lots"]:
            self._check_lot(row, "peak_at")
            fields(row, int, "additional_needed short_hours")
            fields(row, int, "peak_demand", nullable=True)
        return result

    def _report(self, festival_id, path, radius, **params):
        self._params(festival_id, DEMO_AT, radius)
        if festival_id < 1:
            raise ApiError(422)
        rows = self._protected(f"/api/admin/festivals/{festival_id}/{path}", params={"radius": radius, **params})
        require(isinstance(rows, list))
        return rows

    def daily_summary(self, festival_id, start=None, end=None, radius=RADIUS):
        """One row per day. Omitted dates mean the whole festival period."""
        if any(day is not None and type(day) is not date for day in (start, end)):
            raise ApiError(422)
        if start and end and start > end:
            raise ApiError(400)
        params = {key: day.isoformat() for key, day in (("from", start), ("to", end)) if day}
        rows = self._report(festival_id, "daily-summary", radius, **params)
        for row in rows:
            fields(row, int, "total unreviewed in_progress completed")
            fields(row, list, "hourly_counts")
            fields(row, dict, "zone_counts")
            iso_day(row.get("day"))
            require(len(row["hourly_counts"]) == 24)
            counts = [row[key] for key in ("total", "unreviewed", "in_progress", "completed")]
            require(all(type(count) is int and count >= 0
                        for count in (*counts, *row["hourly_counts"], *row["zone_counts"].values())))
        require(len({row["day"] for row in rows}) == len(rows))
        if start and end:
            every_day(rows, start, end)
        return rows

    def kpi_daily(self, start, end, festival_id=None, radius=RADIUS):
        params = date_range(start, end)
        self._params(1 if festival_id is None else festival_id, DEMO_AT, radius)
        params["radius"] = radius
        if festival_id is not None:
            if festival_id < 1:
                raise ApiError(422)
            params["festivalId"] = festival_id
        rows = self._protected("/api/admin/kpi/daily", params=params)
        require(isinstance(rows, list))
        names = ("violations no_sign sign_misuse obstruction unhandled in_progress "
                 "normal_use warned fined false_alarm")
        for row in rows:
            fields(row, int, names)
            require(all(row[key] >= 0 for key in names.split()))
            iso_day(row.get("day"))
            for key in ("handled_rate", "avg_duration_min"):
                require(key in row and (row[key] is None or number(row[key])))
        every_day(rows, start, end)
        return rows

    def district_totals(self, start, end):
        rows = self._protected("/api/admin/stats/districts", params=date_range(start, end))
        require(isinstance(rows, list) and len(rows) == len(DISTRICTS))
        names = "total unreviewed in_progress completed"
        for row in rows:
            fields(row, str, "district")
            fields(row, int, names)
            require(all(row[key] >= 0 for key in names.split()))
        require({row["district"] for row in rows} == set(DISTRICTS))
        return rows

    def phases(self, festival_id, radius=RADIUS):
        rows = self._report(festival_id, "phases", radius)
        for row in rows:
            fields(row, str, "phase")
            fields(row, int, "days")
            require(row["days"] >= 0)
            fields(row, int, "disabled_capacity peak_disabled_demand peak_additional_needed violations", nullable=True)
            for key in ("phase_start", "phase_end"):
                iso_day(row.get(key))
            for key in ("avg_general_occupancy", "avg_disabled_occupancy", "violations_per_day"):
                require(key in row and (row[key] is None or number(row[key])))
        require(sorted(row["phase"] for row in rows) == sorted("전중후"))
        return rows

    def violation_top(self, festival_id, phase="중", radius=RADIUS, limit=10):
        if phase not in ("전", "중", "후", "all") or type(limit) is not int or not 1 <= limit <= 100:
            raise ApiError(422)
        rows = self._report(festival_id, "violations/top", radius, phase=phase, limit=limit)
        for row in rows:
            fields(row, int, "rank lot_id violations unhandled")
            fields(row, str, "name district top_type", nullable=True)
            fields(row, int, "distance_m disabled_spaces", nullable=True)
            require(row["rank"] >= 1 and row["violations"] >= 0 and row["unhandled"] >= 0)
            for key in ("lat", "lon"):
                require(key in row and (row[key] is None or number(row[key])))
        ranks = [row["rank"] for row in rows]
        require(len(rows) <= limit and ranks == sorted(ranks))
        require(len({row["lot_id"] for row in rows}) == len(rows))
        return rows

    def kpi(self, festival_id=DEMO_ID, at=DEMO_AT, radius=RADIUS):
        params = self._params(festival_id, at, radius)
        row = self._protected(f"/api/admin/festivals/{festival_id}/kpi", params=params)
        fields(row, int, "festival_id lots violations_today violations_unhandled")
        require(row["festival_id"] == festival_id)
        fields(row, str, "name phase")
        fields(row, int, "lots_with_data disabled_capacity disabled_occupied disabled_free "
                         "disabled_demand additional_needed", nullable=True)
        fields(row, str, "observed_at", nullable=True)
        timestamp(row["observed_at"])
        key = "avg_general_occupancy"
        require(key in row and (row[key] is None or number(row[key])))
        return row

    def festival_map(self, festival_id=DEMO_ID, at=DEMO_AT, radius=RADIUS):
        params = self._params(festival_id, at, radius)
        geo = self.client.request(f"/api/festivals/{festival_id}/map", params=params)
        require(isinstance(geo, dict) and geo.get("type") == "FeatureCollection")
        fields(geo, list, "features")
        for feature in geo["features"]:
            fields(feature, dict, "geometry properties")
            geometry = feature["geometry"]
            require(feature.get("type") == "Feature" and geometry.get("type") == "Point")
            fields(geometry, list, "coordinates")
            coords = geometry["coordinates"]
            require(len(coords) == 2 and all(number(v) for v in coords))
            require(-180 <= coords[0] <= 180 and -90 <= coords[1] <= 90)
        return geo  # GeoJSON [longitude, latitude] until the Kakao rendering boundary.

    def list_violations(self, festival_id=DEMO_ID, at=DEMO_AT, radius=RADIUS, *,
                        status=None, limit=50, offset=0):
        """Selected KST day through the fixed demo time, newest first."""
        params = self._params(festival_id, at, radius)
        if (type(limit) is not int or not 1 <= limit <= 500
                or type(offset) is not int or offset < 0):
            raise ApiError(422)
        if status is not None:
            if not isinstance(status, str) or status not in VIOLATION_STAGES:
                raise ApiError(422)
            params["status"] = status
        start = at.astimezone(SEOUL).replace(hour=0, minute=0, second=0, microsecond=0)
        params.update({"festivalId": festival_id, "from": start.isoformat(),
                       "to": params.pop("at"), "limit": limit, "offset": offset})
        rows = self._protected("/api/admin/violations", params=params)
        require(isinstance(rows, list) and len(rows) <= limit)
        for row in rows:
            fields(row, int, "violation_id lot_id")
            require(row["violation_id"] > 0)
            fields(row, str, "detected_at violation_type status detected_by")
            fields(row, str, "lot_name ended_at", nullable=True)
            fields(row, int, "slot_no distance_m duration_min", nullable=True)
            fields(row, bool, "ongoing")
            timestamp(row["detected_at"])
            timestamp(row["ended_at"])
            require(row["status"] in VIOLATION_STAGES)
        return rows

    def _violation(self, violation_id, *, logs=False, body=None):
        if type(violation_id) is not int or violation_id < 1:
            raise ApiError(422)
        path = f"/api/admin/violations/{violation_id}" + ("/logs" if logs else "")
        if body is None:
            return self._protected(path)
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["role"] not in ("admin", "officer"):
            raise ApiError(403)
        return self._protected(path, body=body, method="POST" if logs else "PATCH",
                               expected=201 if logs else 200)

    @staticmethod
    def _check_status(row, violation_id):
        fields(row, int, "violation_id")
        fields(row, str, "status")
        require(row["violation_id"] == violation_id and row["status"] in VIOLATION_STAGES)
        fields(row, int, "handled_by", nullable=True)
        fields(row, str, "handled_at handled_by_name handle_memo", nullable=True)
        timestamp(row["handled_at"])

    def violation_detail(self, violation_id):
        row = self._violation(violation_id)
        self._check_status(row, violation_id)
        fields(row, str, "detected_at violation_type detected_by")
        fields(row, bool, "ongoing")
        fields(row, int, "lot_id")
        fields(row, int, "slot_no duration_min", nullable=True)
        fields(row, str, "ended_at plate_number lot_name district address image_path video_path", nullable=True)
        # Servers deployed before these fields existed omit them.
        row.setdefault("confidence", None)
        row.setdefault("device_id", None)
        fields(row, int, "confidence", nullable=True)
        fields(row, str, "device_id", nullable=True)
        require(row["confidence"] is None or 0 <= row["confidence"] <= 100)
        timestamp(row["detected_at"])
        timestamp(row["ended_at"])
        return row

    def violation_media(self, violation_id, kind):
        """Evidence bytes; the path comes only from the currently opened detail response."""
        current = self.session
        if not current:
            raise ApiError(401)
        review = current.review
        require(review and review.violation_id == violation_id and review.detail)
        path = media_path(review.detail.get(f"{kind}_path"), kind)
        return self._protected(path, send=self.client.request_media, kind=kind)

    def set_violation_status(self, violation_id, status):
        if not isinstance(status, str) or status not in VIOLATION_STAGES:
            raise ApiError(422)
        result = self._violation(violation_id, body={"status": status})
        self._check_status(result, violation_id)
        require(result["status"] == status)
        return result

    def unread_count(self):
        result = self._protected("/api/admin/notifications/unread-count")
        fields(result, int, "count")
        require(result["count"] >= 0)
        return result["count"]

    def notifications(self, unread_only=False, limit=20, offset=0):
        """Newest first. Shared by every officer, so the read state is shared too."""
        if (type(unread_only) is not bool or type(limit) is not int or not 1 <= limit <= 200
                or type(offset) is not int or offset < 0):
            raise ApiError(422)
        rows = self._protected("/api/admin/notifications", params={
            "unreadOnly": "true" if unread_only else "false", "limit": limit, "offset": offset})
        require(isinstance(rows, list) and len(rows) <= limit)
        for row in rows:
            fields(row, int, "notification_id")
            fields(row, str, "type title created_at")
            fields(row, str, "body read_at read_by_name", nullable=True)
            fields(row, bool, "is_read")
            fields(row, int, "violation_id festival_id lot_id", nullable=True)
            for key in ("lat", "lon"):
                require(key in row and (row[key] is None or number(row[key])))
            timestamp(row["created_at"])
            timestamp(row["read_at"])
        require(len({row["notification_id"] for row in rows}) == len(rows))
        return rows

    def _mark_read(self, path):
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["role"] not in ("admin", "officer"):
            raise ApiError(403)
        result = self._protected(f"/api/admin/notifications/{path}", method="PATCH")
        fields(result, int, "updated")
        require(result["updated"] >= 0)
        return result["updated"]

    def read_notification(self, notification_id):
        if type(notification_id) is not int or notification_id < 1:
            raise ApiError(422)
        return self._mark_read(f"{notification_id}/read")

    def read_all_notifications(self):
        return self._mark_read("read-all")

    @staticmethod
    def _check_log(row):
        fields(row, int, "log_id")
        fields(row, str, "at action")
        fields(row, int, "user_id", nullable=True)
        fields(row, str, "memo", nullable=True)
        timestamp(row["at"])

    def violation_logs(self, violation_id):
        rows = self._violation(violation_id, logs=True)
        require(isinstance(rows, list))
        for row in rows:
            self._check_log(row)
            fields(row, str, "status user_name", nullable=True)
            fields(row, bool, "is_dummy")
        return rows

    def add_violation_memo(self, violation_id, memo):
        if not isinstance(memo, str) or not memo.strip() or len(memo) > 500:
            raise ApiError(422)
        result = self._violation(violation_id, logs=True, body={"memo": memo.strip()})
        self._check_log(result)
        return result

    def _admin(self):
        """Every account API starts here, so other roles never send a request."""
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["role"] != "admin":
            raise ApiError(403)

    @staticmethod
    def _positive(value):
        if type(value) is not int or value < 1:
            raise ApiError(422)

    def users(self):
        self._admin()
        rows = self._protected("/api/admin/users")
        require(isinstance(rows, list))
        for row in rows:
            fields(row, int, "user_id")
            fields(row, str, "login_id role")
            fields(row, int, "org_id", nullable=True)
            fields(row, str, "name org_name email phone last_login_at created_at", nullable=True)
            fields(row, bool, "is_active locked")
            require(row["role"] in ROLES)
            timestamp(row["last_login_at"])
            timestamp(row["created_at"])
        require(len({row["user_id"] for row in rows}) == len(rows))
        return rows

    def create_user(self, login_id, temp_password, name, role="officer", org_id=None, email=None, phone=None):
        self._admin()
        values = {key: value for key, value in (("name", name), ("role", role), ("org_id", org_id),
                                                ("email", email), ("phone", phone))
                  if value is not None or key in ("name", "role")}
        check_account(values)
        if not valid_login_id(login_id) or not valid_password(temp_password):
            raise ApiError(422)
        result = self._protected("/api/admin/users", expected=201, method="POST",
                                 body={"login_id": login_id, "temp_password": temp_password, **values})
        fields(result, int, "user_id")
        return result["user_id"]

    def update_user(self, user_id, changes):
        """Send only changed fields. A null email, phone or org_id clears it on the server."""
        self._admin()
        self._positive(user_id)
        check_account(changes)
        if not changes:
            return False
        result = self._protected(f"/api/admin/users/{user_id}", method="PATCH", body=dict(changes))
        require(isinstance(result, dict) and result.get("status") == "ok")
        return True

    def reset_password(self, user_id, temp_password):
        self._admin()
        self._positive(user_id)
        if not valid_password(temp_password):
            raise ApiError(422)
        result = self._protected(f"/api/admin/users/{user_id}/reset-password", method="POST",
                                 body={"temp_password": temp_password})
        require(isinstance(result, dict) and result.get("status") == "ok")

    def orgs(self):
        self._admin()
        rows = self._protected("/api/admin/orgs")
        require(isinstance(rows, list))
        for row in rows:
            fields(row, int, "org_id users")
            fields(row, str, "name")
            fields(row, str, "district", nullable=True)
            require(row["users"] >= 0)
        require(len({row["org_id"] for row in rows}) == len(rows))
        return rows

    def create_org(self, name, district=None):
        self._admin()
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ApiError(422)
        if district is not None and (not isinstance(district, str) or not 1 <= len(district) <= 20):
            raise ApiError(422)
        body = {"name": name} if district is None else {"name": name, "district": district}
        result = self._protected("/api/admin/orgs", method="POST", body=body, expected=201)
        fields(result, int, "org_id")
        return result["org_id"]

    def login_logs(self, user_id=None, limit=100):
        """Newest first, as the server orders them."""
        self._admin()
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ApiError(422)
        params = {"limit": limit}
        if user_id is not None:
            self._positive(user_id)
            params["userId"] = user_id
        rows = self._protected("/api/admin/login-logs", params=params)
        require(isinstance(rows, list) and len(rows) <= limit)
        for row in rows:
            fields(row, int, "log_id")
            fields(row, str, "logged_at login_id result")
            fields(row, str, "user_name ip", nullable=True)
            require(row["result"] in LOGIN_RESULTS)
            timestamp(row["logged_at"])
        require(len({row["log_id"] for row in rows}) == len(rows))
        return rows

    def activity_logs(self, user_id=None, days=30, limit=200):
        """Logins, views, violation handling and account changes, newest first."""
        self._admin()
        if type(limit) is not int or not 1 <= limit <= 1000 or type(days) is not int or days < 1:
            raise ApiError(422)
        params = {"from": (datetime.now(SEOUL) - timedelta(days=days)).isoformat(timespec="seconds"), "limit": limit}
        if user_id is not None:
            self._positive(user_id)
            params["userId"] = user_id
        rows = self._protected("/api/admin/activity-logs", params=params)
        require(isinstance(rows, list) and len(rows) <= limit)
        for row in rows:
            fields(row, str, "at action")
            fields(row, int, "user_id", nullable=True)
            fields(row, str, "login_id employee_no target_type target_id", nullable=True)
            fields(row, dict, "detail", nullable=True)
            timestamp(row["at"])
        return rows
