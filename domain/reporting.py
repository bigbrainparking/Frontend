# 종료 보고서와 전체 통계에 사용할 시연용 임시 집계입니다.
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Sequence

from domain.models import DailySummary, Detection, Festival, ParkingZone
from domain.operations import festival_status


@dataclass(frozen=True)
class DetectionTotals:
    completed: int
    unreviewed: int
    in_progress: int

    @property
    def total(self) -> int:
        return self.completed + self.unreviewed + self.in_progress


def report_totals(summaries: Iterable[DailySummary]) -> DetectionTotals:
    """종료 보고서는 행사 기간의 일별 집계를 사용합니다."""
    completed = unreviewed = 0
    for row in summaries:
        completed += row["completed"]
        unreviewed += row["unreviewed"]
    return DetectionTotals(completed, unreviewed, 0)


def ended_festivals(festivals: Iterable[Festival], selected: date) -> list[Festival]:
    return sorted(
        (festival for festival in festivals if festival_status(festival, selected) == "end"),
        key=lambda festival: festival["end_date"], reverse=True,
    )


@dataclass(frozen=True)
class FestivalReport:
    days: tuple[tuple[date, DailySummary | None], ...]
    totals: DetectionTotals | None
    hourly_counts: tuple[int, ...] | None
    zone_counts: tuple[tuple[ParkingZone, int | None], ...]

    @property
    def review_percent(self) -> int | None:
        if self.totals is None or self.totals.total == 0:
            return None
        return _percent(self.totals.completed, self.totals.total)

    @property
    def peak_hour(self) -> int | None:
        if self.hourly_counts and any(self.hourly_counts):
            return self.hourly_counts.index(max(self.hourly_counts)) + 9
        return None


def _percent(count: int, total: int) -> int:
    return (200 * count + total) // (2 * total)


def build_festival_report(
    festival: Festival, summaries: Iterable[DailySummary], zones: Sequence[ParkingZone] = (),
) -> FestivalReport:
    start = date.fromisoformat(festival["start_date"])
    end = date.fromisoformat(festival["end_date"])
    by_day = {}
    for row in summaries:
        if row["festival_id"] != festival["id"]:
            continue
        day = date.fromisoformat(row["date"])
        if start <= day <= end:
            by_day[day] = row if day not in by_day else None
    dates = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    days = tuple((day, by_day.get(day)) for day in dates)
    available = [row for _, row in days if row is not None]
    complete = bool(days) and len(available) == len(days)
    hourly = (
        tuple(sum(row["hourly_counts"][index] for row in available) for index in range(14))
        if complete and all(len(row["hourly_counts"]) == 14 for row in available) else None
    )
    zone_counts = [
        (zone, sum(row["zone_counts"][zone["id"]] for row in available)
         if complete and all(zone["id"] in row["zone_counts"] for row in available) else None)
        for zone in zones
    ]
    zone_counts.sort(key=lambda item: (item[1] is not None, item[1] or 0), reverse=True)
    return FestivalReport(days, report_totals(available) if complete else None, hourly, tuple(zone_counts))


def report_notes(
    report: FestivalReport, uninstalled: Sequence[ParkingZone],
) -> list[tuple[str, str]]:
    notes = []
    if (peak := report.peak_hour) is not None:
        notes.append((f"{peak}시~{peak + 1}시 탐지 최다", "이 시간대에 현장 확인 순회를 집중하는 방안을 검토하세요."))
    if report.totals is not None:
        total = report.totals.total
        if total and report.zone_counts and all(count is not None for _, count in report.zone_counts):
            zone, count = report.zone_counts[0]
            if count:
                notes.append((f"{zone['name']} {count}건 ({_percent(count, total)}%)",
                              "안내 표지 보강·사전 홍보 대상 구역으로 검토하세요."))
        recorded = [(day, row["total"]) for day, row in report.days if row is not None]
        if total and recorded:
            day, count = max(recorded, key=lambda item: item[1])
            weekday = "월화수목금토일"[day.weekday()]
            notes.append((f"{day.month}.{day.day} ({weekday}) 하루 {count}건으로 최다",
                          "같은 요일·일정에 현장 확인을 늘리는 방안을 검토하세요."))
        unreviewed = report.totals.unreviewed
        notes.append((
            f"미확인 {unreviewed}건 남음",
            "행사 종료 후 미확인 기록 정리 절차를 점검하세요." if unreviewed else
            "모든 기록이 확인되었어요." if total else "탐지 기록이 없습니다.",
        ))
    if uninstalled:
        names = ", ".join(zone["name"] for zone in uninstalled)
        notes.append((f"장비 미설치 {len(uninstalled)}곳",
                      f"{names} — 다음 행사 전 장비 설치 여부를 검토하세요."))
    return notes


def statistics_totals(
    historical_summaries: Iterable[DailySummary],
    current_detections: Iterable[Detection],
) -> DetectionTotals:
    """필터링된 기준일 이전 집계와 기준일 상세 기록을 합산합니다."""
    historical = report_totals(historical_summaries)
    current = Counter(row["status"] for row in current_detections)
    return DetectionTotals(
        historical.completed + current["done"],
        historical.unreviewed + current["unc"],
        current["prog"],
    )


@dataclass(frozen=True)
class StatisticsSummary:
    totals: DetectionTotals | None
    weeks: tuple[tuple[date, int | None], ...]
    hourly_counts: tuple[int, ...] | None
    districts: tuple[tuple[str, int | None], ...]
    festivals: tuple[tuple[str, int | None], ...]
    missing_days: int

    @property
    def review_percent(self) -> int | None:
        if self.totals is None:
            return None
        return _percent(self.totals.completed, self.totals.total) if self.totals.total else 0


def statistics_start(selected: date, period: str, season_start: date) -> date:
    days = {"4w": 28, "12w": 84}.get(period)
    return selected - timedelta(days=days - 1) if days else season_start


def build_statistics(
    start: date,
    end: date,
    festivals: Sequence[Festival],
    districts: Sequence[str],
    daily_summaries: Iterable[DailySummary],
    current_detections: Iterable[Detection],
) -> StatisticsSummary:
    """원본과 같이 과거 집계와 기준일 상세 기록을 서로 다른 날짜에 사용합니다."""
    historical: dict[tuple[str, str], DailySummary | None] = {}
    for row in daily_summaries:
        key = row["festival_id"], row["date"]
        historical[key] = row if key not in historical else None
    current: dict[str, list[Detection]] = {}
    for record in current_detections:
        if record["date"] == end.isoformat():
            current.setdefault(record["festival_id"], []).append(record)

    weeks = [0] * max(1, (end - start).days // 7 + 1)
    hours = [0] * 14
    area_counts: Counter[str] = Counter()
    event_counts: Counter[str] = Counter()
    missing_weeks, missing_districts, missing_festivals = set(), set(), set()
    available_history, active_records = [], []
    missing_days = 0
    hours_complete = True
    for festival in festivals:
        fid, district = festival["id"], festival["district"]
        day = max(start, date.fromisoformat(festival["start_date"]))
        until = min(end, date.fromisoformat(festival["end_date"]))
        while day <= until:
            week = (day - start).days // 7
            if day == end:
                records = current.get(fid, [])
                active_records.extend(records)
                total = len(records)
                for record in records:
                    hour = int(record["detected_time"].split(":")[0])
                    hours[min(13, max(0, hour - 9))] += 1
            else:
                summary = historical.get((fid, day.isoformat()))
                if summary is None:
                    missing_days += 1
                    missing_weeks.add(week)
                    missing_districts.add(district)
                    missing_festivals.add(fid)
                    day += timedelta(days=1)
                    continue
                available_history.append(summary)
                total = summary["total"]
                hourly = summary["hourly_counts"]
                if len(hourly) == 14:
                    for index, count in enumerate(hourly):
                        hours[index] += count
                else:
                    hours_complete = False
            weeks[week] += total
            area_counts[district] += total
            event_counts[fid] += total
            day += timedelta(days=1)

    def sorted_counts(rows: Iterable[tuple[str, int | None]]) -> tuple[tuple[str, int | None], ...]:
        return tuple(sorted(rows, key=lambda item: (item[1] is not None, item[1] or 0), reverse=True))

    return StatisticsSummary(
        totals=None if missing_days else statistics_totals(available_history, active_records),
        weeks=tuple(
            (start + timedelta(weeks=index), None if index in missing_weeks else count)
            for index, count in enumerate(weeks)
        ),
        hourly_counts=tuple(hours) if hours_complete and not missing_days else None,
        districts=sorted_counts(
            (district, None if district in missing_districts else area_counts[district])
            for district in districts
        ),
        festivals=sorted_counts(
            (festival["short_name"], None if festival["id"] in missing_festivals else event_counts[festival["id"]])
            for festival in festivals if festival["id"] in missing_festivals or event_counts[festival["id"]]
        ),
        missing_days=missing_days,
    )
