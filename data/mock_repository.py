# 로컬 JSON을 읽고 화면에 원본과 독립적인 조회 결과를 반환합니다.
from copy import deepcopy
import json
from pathlib import Path

from domain.models import (
    DailySummary, Detection, Device, DeviceSnapshot, Festival, ParkingZone,
    Preparation, Scenario,
)

MOCKS_DIR = Path(__file__).resolve().parents[1] / "mocks"


def _read_json(directory: Path, name: str):
    with (directory / f"{name}.json").open(encoding="utf-8") as file:
        return json.load(file)


class MockRepository:
    def __init__(self, directory: Path = MOCKS_DIR) -> None:
        self._scenario: Scenario = _read_json(directory, "scenario")
        self._festivals: list[Festival] = _read_json(directory, "festivals")
        self._zones: list[ParkingZone] = _read_json(directory, "parking_zones")
        self._devices: list[Device] = _read_json(directory, "devices")
        self._snapshots: list[DeviceSnapshot] = _read_json(directory, "device_snapshots")
        self._detections: list[Detection] = _read_json(directory, "detections")
        self._summaries: list[DailySummary] = _read_json(directory, "daily_summaries")
        self._preparation: Preparation = _read_json(directory, "preparation")

    def get_scenario(self) -> Scenario:
        return deepcopy(self._scenario)

    def list_festivals(self) -> list[Festival]:
        return deepcopy(self._festivals)

    def list_parking_zones(self, festival_id: str | None = None) -> list[ParkingZone]:
        return deepcopy([
            zone for zone in self._zones
            if festival_id is None or zone["festival_id"] == festival_id
        ])

    def list_devices(self, zone_id: str | None = None) -> list[Device]:
        return deepcopy([
            device for device in self._devices
            if zone_id is None or device["zone_id"] == zone_id
        ])

    def list_device_snapshots(self, date: str) -> list[DeviceSnapshot]:
        return deepcopy([row for row in self._snapshots if row["date"] == date])

    def list_detections(self, date: str, festival_id: str | None = None) -> list[Detection]:
        return deepcopy([
            row for row in self._detections
            if row["date"] == date and (festival_id is None or row["festival_id"] == festival_id)
        ])

    def list_daily_summaries(self, festival_id: str | None = None) -> list[DailySummary]:
        return deepcopy([
            row for row in self._summaries
            if festival_id is None or row["festival_id"] == festival_id
        ])

    def get_preparation(self, date: str, festival_id: str | None = None) -> Preparation:
        zone_ids = {zone["id"] for zone in self.list_parking_zones(festival_id)}
        return deepcopy({
            "checklist_items": self._preparation["checklist_items"],
            "past_counts": [
                row for row in self._preparation["past_counts"] if row["zone_id"] in zone_ids
            ],
            "initial_checklists": [
                row for row in self._preparation["initial_checklists"]
                if row["date"] == date and (festival_id is None or row["festival_id"] == festival_id)
            ],
        })
