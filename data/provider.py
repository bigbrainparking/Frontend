# 앱과 파일 기반 페이지가 공유하는 데이터 소스 선택 지점입니다.
from functools import cache

from data.mock_repository import MockRepository
from data.repository import Repository


@cache
def get_repository() -> Repository:
    return MockRepository()
