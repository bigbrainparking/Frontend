# 축제 상태와 구역 확인 우선순위의 시연용 임시 규칙입니다.
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Iterable, Literal, Sequence

from domain.models import (
    Detection, DetectionStatus, Device, DeviceSnapshot, DeviceStatus, Festival, ParkingZone, Preparation,
)


def festival_status(festival: Festival, on: date) -> Literal["up", "on", "end"]:
    if on < date.fromisoformat(festival["start_date"]):
        return "up"
    if on > date.fromisoformat(festival["end_date"]):
        return "end"
    return "on"


def upcoming_festivals(on: date, festivals: Sequence[Festival]) -> list[Festival]:
    cutoff = (on + timedelta(days=45)).isoformat()
    return sorted(
        (festival for festival in festivals if on.isoformat() < festival["start_date"] <= cutoff),
        key=lambda festival: festival["start_date"],
    )


ZonePreparationStatus = Literal["uninstalled", "needs_check", "missing", "normal"]


def preparation_zone_status(statuses: Sequence[DeviceStatus | None]) -> ZonePreparationStatus:
    if not statuses:
        return "uninstalled"
    if "warn" in statuses or "unk" in statuses:
        return "needs_check"
    if None in statuses:
        return "missing"
    return "normal"


@dataclass(frozen=True)
class PreparationZone:
    zone: ParkingZone
    devices: list[Device]
    status: ZonePreparationStatus
    past_count: int | None


@dataclass(frozen=True)
class FestivalPreparation:
    festival: Festival
    days_until_start: int
    zones: list[PreparationZone]
    installed_zones: int | None
    zones_needing_checks: int | None
    past_count: int | None
    checklist: tuple[bool, ...] | None


def preparation_overview(
    on: date,
    festivals: Sequence[Festival],
    zones: Sequence[ParkingZone],
    devices: Sequence[Device],
    snapshots: Sequence[DeviceSnapshot],
    preparation: Preparation,
) -> list[FestivalPreparation]:
    devices_by_zone = defaultdict(list)
    for device in devices:
        devices_by_zone[device["zone_id"]].append(device)
    status_by_device = {row["device_id"]: row["status"] for row in snapshots}
    past_by_zone = {row["zone_id"]: row["count"] for row in preparation["past_counts"]}
    checklist_by_festival = {
        row["festival_id"]: tuple(row["checked"])
        for row in preparation["initial_checklists"]
        if row["date"] == on.isoformat()
    }
    result = []
    for festival in upcoming_festivals(on, festivals):
        festival_zones = []
        for zone in zones:
            if zone["festival_id"] != festival["id"]:
                continue
            installed = devices_by_zone[zone["id"]]
            status = preparation_zone_status([status_by_device.get(device["id"]) for device in installed])
            festival_zones.append(PreparationZone(zone, installed, status, past_by_zone.get(zone["id"])))
        checklist = checklist_by_festival.get(festival["id"])
        if not checklist or len(checklist) != len(preparation["checklist_items"]):
            checklist = None
        past_counts = [zone.past_count for zone in festival_zones if zone.past_count is not None]
        result.append(FestivalPreparation(
            festival=festival,
            days_until_start=(date.fromisoformat(festival["start_date"]) - on).days,
            zones=festival_zones,
            installed_zones=sum(bool(zone.devices) for zone in festival_zones) if festival_zones else None,
            zones_needing_checks=(
                sum(zone.status in ("uninstalled", "needs_check") for zone in festival_zones)
                if festival_zones and all(zone.status != "missing" for zone in festival_zones)
                else None
            ),
            past_count=sum(past_counts) if festival_zones and len(past_counts) == len(festival_zones) else None,
            checklist=checklist,
        ))
    return result


def readiness_percent(checks: Sequence[bool] | None) -> int | None:
    if not checks:
        return None
    return (200 * sum(checks) + len(checks)) // (2 * len(checks))


@dataclass(frozen=True)
class DashboardSummary:
    upcoming: list[Festival]
    ongoing: list[Festival]
    ended: list[Festival]
    zones_needing_checks: int | None
    completed: int
    in_progress: int
    equipment_warning: int | None
    equipment_unknown: int | None


def equipment_status_counts(statuses: Iterable[DeviceStatus | None]) -> dict[DeviceStatus, int | None]:
    counts = Counter(statuses)
    # 장비의 스냅샷이 하나라도 빠지면 상태별 전체 건수는 확정할 수 없습니다.
    codes: tuple[DeviceStatus, ...] = ("ok", "warn", "unk")
    return {code: None if counts[None] else counts[code] for code in codes}


@dataclass(frozen=True)
class EquipmentRow:
    device: Device
    zone: ParkingZone | None
    festival: Festival | None
    snapshot: DeviceSnapshot | None

    @property
    def status(self) -> DeviceStatus | None:
        return self.snapshot["status"] if self.snapshot is not None else None


def equipment_inventory(
    devices: Sequence[Device], zones: Sequence[ParkingZone], festivals: Sequence[Festival],
    snapshots: Sequence[DeviceSnapshot],
) -> list[EquipmentRow]:
    by_zone = {row["id"]: row for row in zones}
    by_festival = {row["id"]: row for row in festivals}
    by_device = {row["device_id"]: row for row in snapshots}
    rows = []
    for device in devices:
        zone = by_zone.get(device["zone_id"])
        festival = by_festival.get(zone["festival_id"]) if zone else None
        rows.append(EquipmentRow(device, zone, festival, by_device.get(device["id"])))
    order = {"warn": 0, "unk": 1, "ok": 2, None: 3}
    return sorted(rows, key=lambda row: order[row.status])


def summarize_dashboard(
    on: date,
    festivals: Sequence[Festival],
    zones: Sequence[ParkingZone],
    devices: Sequence[Device],
    snapshots: Sequence[DeviceSnapshot],
    detections: Sequence[Detection],
) -> DashboardSummary:
    upcoming = upcoming_festivals(on, festivals)
    ongoing, ended = [], []
    for festival in festivals:
        status = festival_status(festival, on)
        if status == "on":
            ongoing.append(festival)
        elif status == "end":
            ended.append(festival)
    ongoing.sort(key=lambda festival: festival["start_date"])
    ended.sort(key=lambda festival: festival["end_date"], reverse=True)

    ongoing_ids = {festival["id"] for festival in ongoing}
    review_counts = Counter(row["status"] for row in detections if row["festival_id"] in ongoing_ids)
    status_by_device = {row["device_id"]: row["status"] for row in snapshots}
    equipment_counts = equipment_status_counts(status_by_device.get(row["id"]) for row in devices)

    devices_by_zone = defaultdict(list)
    for device in devices:
        devices_by_zone[device["zone_id"]].append(status_by_device.get(device["id"]))
    upcoming_ids = {festival["id"] for festival in upcoming}
    zones_needing_checks = 0
    unresolved_zone = False
    for zone in zones:
        if zone["festival_id"] not in upcoming_ids:
            continue
        statuses = devices_by_zone[zone["id"]]
        status = preparation_zone_status(statuses)
        if status in ("uninstalled", "needs_check"):
            zones_needing_checks += 1
        elif status == "missing":
            unresolved_zone = True

    return DashboardSummary(
        upcoming, ongoing, ended,
        None if unresolved_zone else zones_needing_checks,
        review_counts["done"], review_counts["prog"],
        equipment_counts["warn"], equipment_counts["unk"],
    )


@dataclass(frozen=True)
class ZonePriority:
    status: Literal["urgent", "prog", "unknown", "ok"]
    score: int
    last_detected_time: str | None


def zone_priority(
    detections: Sequence[Detection],
    device_snapshots: Sequence[DeviceSnapshot],
    reference_time: time,
) -> ZonePriority:
    """같은 구역과 기준일로 필터링한 기록을 집계합니다."""
    unreviewed = sum(row["status"] == "unc" for row in detections)
    in_progress = sum(row["status"] == "prog" for row in detections)
    last = max((row["detected_time"] for row in detections), default=None)
    recent = False
    if last is not None:
        detected = time.fromisoformat(last)
        age = (reference_time.hour - detected.hour) * 60 + reference_time.minute - detected.minute
        recent = 0 <= age <= 30

    if unreviewed:
        status = "urgent"
    elif in_progress:
        status = "prog"
    elif all(row["status"] == "unk" for row in device_snapshots):
        status = "unknown"
    else:
        status = "ok"
    return ZonePriority(status, unreviewed * 3 + in_progress + 2 * recent, last)


@dataclass(frozen=True)
class FieldZone:
    zone: ParkingZone
    devices: list[Device]
    records: list[Detection]
    priority: ZonePriority


def management_zone_status(festival_state: str, row: FieldZone) -> str:
    if festival_state == "up":
        return "prep"
    if festival_state == "end":
        return "ended"
    return row.priority.status


def field_zones(
    zones: Sequence[ParkingZone],
    devices: Sequence[Device],
    snapshots: Sequence[DeviceSnapshot],
    records: Sequence[Detection],
    reference_time: time,
) -> list[FieldZone]:
    devices_by_zone = defaultdict(list)
    records_by_zone = defaultdict(list)
    by_device = {row["device_id"]: row for row in snapshots}
    for device in devices:
        devices_by_zone[device["zone_id"]].append(device)
    for record in records:
        records_by_zone[record["zone_id"]].append(record)

    result = []
    for zone in zones:
        zone_devices = devices_by_zone[zone["id"]]
        zone_records = records_by_zone[zone["id"]]
        priority = zone_priority(
            zone_records,
            [by_device[device["id"]] for device in zone_devices if device["id"] in by_device],
            reference_time,
        )
        result.append(FieldZone(zone, zone_devices, zone_records, priority))
    return sorted(
        result,
        key=lambda row: (row.priority.score, row.priority.last_detected_time or ""),
        reverse=True,
    )


DETECTION_STATUS_LABELS = {"unc": "미확인", "prog": "확인 중", "done": "확인 완료"}


def change_detection_status(record: Detection, status: DetectionStatus, at: str) -> Detection:
    if status == record["status"]:
        return record
    previous = DETECTION_STATUS_LABELS[record["status"]]
    current = DETECTION_STATUS_LABELS[status]
    return {
        **append_detection_log(record, at, f"상태 변경: {previous} → {current} (시연)"),
        "status": status,
        "result_index": record["result_index"] if status == "done" else None,
    }


def change_detection_result(record: Detection, index: int, label: str, at: str) -> Detection:
    if record["status"] != "done" or record["result_index"] == index:
        return record
    return {
        **append_detection_log(record, at, f"확인 결과 기록: {label} (시연)"),
        "result_index": index,
    }


def append_detection_log(record: Detection, at: str, message: str) -> Detection:
    return {**record, "logs": [*record["logs"], {"time": at, "message": message}]}
