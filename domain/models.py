# 화면과 데이터 연결 모듈이 공유하는 임시 조회 모델입니다.
from typing import Literal, TypedDict

DeviceStatus = Literal["ok", "warn", "unk"]
DetectionStatus = Literal["unc", "prog", "done"]


class Preset(TypedDict):
    date: str
    label: str


class Scenario(TypedDict):
    default_date: str
    reference_time: str
    min_date: str
    max_date: str
    districts: list[str]
    presets: list[Preset]
    detection_types: list[str]
    review_results: list[str]


class Festival(TypedDict):
    id: str
    name: str
    short_name: str
    district: str
    venue: str
    start_date: str
    end_date: str
    map_x: int
    map_y: int


class ParkingZone(TypedDict):
    id: str
    festival_id: str
    name: str
    accessible_spaces: int
    map_x: int
    map_y: int


class Device(TypedDict):
    id: str
    zone_id: str
    device_type: str
    installed_on: str
    map_x: int
    map_y: int


class DeviceSnapshot(TypedDict):
    date: str
    device_id: str
    status: DeviceStatus
    last_received_time: str | None
    hourly_statuses: list[DeviceStatus]


class DetectionLog(TypedDict):
    time: str
    message: str


class Illustration(TypedDict):
    car_index: int
    position: float


class Detection(TypedDict):
    id: str
    date: str
    festival_id: str
    zone_id: str
    device_id: str | None
    detected_time: str
    number: int
    type_index: int
    confidence_pct: int
    status: DetectionStatus
    result_index: int | None
    illustration: Illustration
    logs: list[DetectionLog]


class DailySummary(TypedDict):
    date: str
    festival_id: str
    total: int
    unreviewed: int
    completed: int
    hourly_counts: list[int]
    zone_counts: dict[str, int]


class ZoneHistory(TypedDict):
    zone_id: str
    count: int


class InitialChecklist(TypedDict):
    date: str
    festival_id: str
    checked: list[bool]


class Preparation(TypedDict):
    checklist_items: list[str]
    past_counts: list[ZoneHistory]
    initial_checklists: list[InitialChecklist]
