"""Stateless JSON transport. Credentials never enter a shared requests session."""
import os
from urllib.parse import urlsplit

import requests


MESSAGES = {
    400: "요청 내용을 확인해 주세요.",
    401: "로그인이 필요하거나 인증이 만료되었습니다.",
    403: "계정이 비활성화되었거나 접근 권한이 없습니다.",
    404: "조회 대상 또는 API 경로를 찾을 수 없습니다.",
    422: "요청 값의 형식 또는 범위를 확인해 주세요.",
    423: "계정이 잠겼습니다. 잠시 후 다시 시도해 주세요.",
    500: "서버 내부 오류가 발생했습니다.",
    503: "현재 서버 또는 DB를 사용할 수 없습니다.",
    "config": "API_BASE_URL에 올바른 서버 주소를 설정해 주세요.",
    "insecure": "인증에는 HTTPS 연결이 필요합니다. 인증정보는 전송되지 않았습니다.",
    "timeout": "서버 응답 시간이 초과되었습니다.",
    "network": "서버에 연결할 수 없습니다.",
    "invalid": "서버 응답 형식이 올바르지 않습니다.",
    "too_large": "파일이 너무 커서 표시할 수 없습니다.",
}
# kind: (allowed content types, maximum bytes, read timeout in seconds)
MEDIA = {
    "image": (("image/jpeg", "image/png"), 10 * 1024 * 1024, 10),
    "video": (("video/mp4",), 50 * 1024 * 1024, 20),
}


class ApiError(Exception):
    def __init__(self, code: int | str):
        self.code = code
        super().__init__(MESSAGES.get(code, f"서버 요청 실패 (HTTP {code})"))


class ApiClient:
    def __init__(self):
        self.base = os.getenv("API_BASE_URL", "").strip().rstrip("/")
        try:
            url = urlsplit(self.base)
            valid = (url.scheme in ("http", "https") and url.hostname and url.port != 0
                     and url.username is None and not url.query and not url.fragment
                     and not any(c.isspace() or c == "\\" for c in self.base))
        except ValueError:
            valid = False
        if not valid:
            raise ApiError("config")
        self.secure = url.scheme == "https"

    def request(self, path, *, params=None, body=None, token=None, method=None, expected=200):
        method = method or ("GET" if body is None else "POST")
        if (method != "GET" or body is not None or token is not None) and not self.secure:
            raise ApiError("insecure")
        headers = {"Accept": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with requests.Session() as session:
                session.trust_env = False  # No implicit .netrc credentials or proxies.
                response = session.request(
                    method, self.base + path,
                    params=params, json=body, headers=headers,
                    timeout=(2, 5), allow_redirects=False,
                )
                if response.status_code != expected:
                    raise ApiError(response.status_code)
                return response.json()
        except requests.Timeout:
            raise ApiError("timeout") from None
        except (ValueError, requests.exceptions.InvalidHeader):
            raise ApiError("invalid") from None
        except requests.RequestException:
            raise ApiError("network") from None

    def request_media(self, path, *, token, kind):
        """Authenticated, size-limited GET. Returns bytes and never writes to disk."""
        if not self.secure:
            raise ApiError("insecure")
        types, limit, read_timeout = MEDIA[kind]
        headers = {"Accept": ", ".join(types), "Accept-Encoding": "identity",
                   "Authorization": f"Bearer {token}"}
        try:
            with requests.Session() as session:
                session.trust_env = False
                with session.request(
                    "GET", self.base + path, headers=headers, timeout=(2, read_timeout),
                    allow_redirects=False, stream=True,
                ) as response:
                    if response.status_code != 200:
                        raise ApiError(response.status_code)
                    if response.headers.get("Content-Type", "").split(";")[0].strip().lower() not in types:
                        raise ApiError("invalid")
                    if int(response.headers.get("Content-Length", 0)) > limit:
                        raise ApiError("too_large")
                    content = bytearray()
                    for chunk in response.iter_content(64 * 1024):
                        content += chunk
                        if len(content) > limit:
                            raise ApiError("too_large")
                    if not content:
                        raise ApiError("invalid")
                    return bytes(content)
        except requests.Timeout:
            raise ApiError("timeout") from None
        except (ValueError, requests.exceptions.InvalidHeader):
            raise ApiError("invalid") from None
        except requests.RequestException:
            raise ApiError("network") from None
