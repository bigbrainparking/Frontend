"""API-only contract. Never synthesize unavailable ADM records."""
from dataclasses import dataclass, field
from datetime import date, datetime
from math import isfinite
from time import monotonic
from zoneinfo import ZoneInfo

from data.api_client import ApiClient, ApiError

SEOUL = ZoneInfo("Asia/Seoul")
DEMO_AT = datetime(2026, 12, 24, 18, tzinfo=SEOUL)
DEMO_ID = 23
RADIUS = 500
AUTH = "_api_auth"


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


def number(value):
    return type(value) in (float, int) and isfinite(value)


def validate_user(user):
    fields(user, int, "user_id")
    fields(user, str, "login_id role")
    require(user["role"] in ("admin", "officer", "viewer"))
    for key, kind in (("org_id", int), ("name", str), ("org_name", str)):
        require(user.get(key) is None or type(user[key]) is kind)


@dataclass
class Session:
    base: str
    token: str = field(repr=False)
    expires: float
    user: dict
    info: dict | None = None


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

    def _protected(self, path, **kwargs):
        current = self.session
        if not current:
            raise ApiError(401)
        if current.user["must_change_password"] and not path.startswith("/api/auth/"):
            raise ApiError(403)
        try:
            result = self.client.request(path, token=current.token, **kwargs)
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
